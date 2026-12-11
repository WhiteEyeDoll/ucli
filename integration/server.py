"""The live suite's disposable test server: UniFi OS Server on rootless podman,
with an emulated gateway and switch adopted.

Usage: uv run python -m integration.server build
       uv run python -m integration.server up [--port PORT]
       uv run python -m integration.server status
       uv run python -m integration.server down

``build`` downloads Ubiquiti's Linux installer, pinned by its SHA-256,
extracts the OCI image inside it without running it, checks that too, and
builds ``integration/server/Containerfile`` on it. It downloads unifi-emu's
source, pinned by its SHA-256 too, and builds ``integration/devices/
Containerfile`` from it: the emulated devices.

``up`` runs the server and the devices on an internal podman network of their
own, with no route to anywhere else, waits for the Network application, and
sets it up headlessly: a local owner with a new random password, no UI.com
account, and an API key. It adopts a gateway and a switch, through the API,
turns on the zone-based firewall, and writes the server's address,
certificate, API key, default site, and devices to the state directory,
privately, for the live tests to read.
``down`` removes the containers, their network, and the state; the
containers have no volumes, so nothing is kept.

Nothing here talks to anything but the download servers and the containers,
which reach nothing but each other; the server is published on 127.0.0.1
only.
"""

import argparse
import asyncio
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import httpx
from pydantic import SecretStr, ValidationError

from ucli.models import Record
from ucli.transport import Trust, presented_certificate, tls_context

CONTAINER = "ucli-test-server"
IMAGE = "localhost/ucli-test-server:6.0.24"
DEVICES_CONTAINER = "ucli-test-devices"
DEVICES_IMAGE = "localhost/ucli-test-devices:0.6.1-switchcaps"
NETWORK = "ucli-test"
DEFAULT_PORT = 11443
HOST = "127.0.0.1"
INSTALLER_URL = (
    "https://fw-download.ubnt.com/data/unifi-os-server/"
    "e092-linux-x64-6.0.24-505c8a4f-4ea0-58f5-8d6b-51c934151388.24-x64"
)
INSTALLER_SHA256 = "521b5ba4c627ad8a67e847a7bc935927db98892c2f93188a8f88f803df1cbcd4"
IMAGE_SHA256 = "7c25567f62f111615ac19ebcd0239557134264e911497eff587ee185c3619862"
EMULATOR_COMMIT = "015e793555373de575ece7d57d6feb334049c4ab"
"""The switchcaps branch of a unifi-emu fork: v0.6.1 with a setting that lets
a fleet entry give a switch the capabilities it reports."""
EMULATOR_URL = (
    f"https://github.com/WhiteEyeDoll/unifi-emu/archive/{EMULATOR_COMMIT}.tar.gz"
)
EMULATOR_SHA256 = "f296c917a3b3d2a654ad06824ed9c2ed22104ee6d31877e4b4b6eb07de9b15e7"
GATEWAY_MAC = "00:27:22:e0:00:01"
SWITCH_MAC = "00:27:22:e0:00:02"
MACS = (GATEWAY_MAC, SWITCH_MAC)
DEVICES = (
    # A UniFi Gateway Lite, which a server can adopt, and a USW Pro Max 24,
    # which routes between VLANs, as it claims: the controller lets a switch
    # manage a network only once it reports routing, bit 0 of feature_caps,
    # and room for the network, max_l3_intf. The addresses are documentation
    # ones.
    {"mac": GATEWAY_MAC, "model": "UXG", "name": "ucli-test-gateway",
     "ip": "192.0.2.11"},
    {"mac": SWITCH_MAC, "model": "USPM24", "name": "ucli-test-switch",
     "ip": "192.0.2.12",
     "switchcaps": {"feature_caps": 1, "max_l3_intf": 32}},
)  # fmt: skip
STATE_FILENAME = "server.json"
OWNER = "ucli-owner"
INTEGRATION = "/proxy/network/integration/v1"
PRIVATE = "/proxy/network/v2/api"
"""The Network application's own API, which its UI uses; an API key reaches
it too."""
READY_WITHIN = 600.0
"""Seconds UniFi OS and its Network application have to start, about 70 on
eight cores, and the devices to be adopted, about 20 more."""

SERVER_CONTEXT = Path(__file__).resolve().parent / "server"
DEVICES_CONTEXT = Path(__file__).resolve().parent / "devices"

# What runs UniFi OS rootless without --privileged: systemd as PID 1, and one
# interface named eth0, which it restarts in a loop without. A podman network
# names its interface so, and lets the devices reach the server.
RUN_FLAGS = (
    "--systemd=always",
    f"--network={NETWORK}",
    "--tmpfs=/var/opt/unifi/tmp:size=64m",
)


class ServerError(Exception):
    """A step failed; the message names it, and holds no secret."""


class ServerState(Record):
    """What ``up`` leaves for the live tests."""

    url: str
    certificate: str
    api_key: SecretStr
    site_id: str
    application_version: str
    gateway_id: str
    """The adopted gateway's device ID."""
    switch_id: str
    """The adopted switch's device ID; it routes between VLANs."""


def cache_directory() -> Path:
    """Where the downloads are kept between builds."""
    xdg = Path(os.environ.get("XDG_CACHE_HOME", ""))
    base = xdg if xdg.is_absolute() else Path.home() / ".cache"
    return base / "ucli" / "test-server"


def state_directory() -> Path:
    """Where ``up`` leaves the running server's state."""
    xdg = Path(os.environ.get("XDG_STATE_HOME", ""))
    base = xdg if xdg.is_absolute() else Path.home() / ".local" / "state"
    return base / "ucli" / "test-server"


def load_state(directory: Path) -> ServerState:
    """The state ``up`` left in ``directory``."""
    path = directory / STATE_FILENAME
    try:
        return ServerState.model_validate_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ServerError(
            f"No test server is up ({path} is missing); run "
            "'uv run python -m integration.server up'."
        ) from None
    except ValidationError:
        raise ServerError(
            f"{path} is not a test server's state; run "
            "'uv run python -m integration.server down', then up."
        ) from None


def podman(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["podman", *arguments], capture_output=True, text=True, check=False
    )
    if check and result.returncode != 0:
        raise ServerError(f"podman {arguments[0]} failed: {result.stderr.strip()}")
    return result


def build() -> None:
    """Build the server's image from the pinned installer's own image, and the
    devices' from the pinned unifi-emu source."""
    cache = cache_directory()
    cache.mkdir(parents=True, exist_ok=True)
    image = cache / "image.tar"
    if not _matches(image, IMAGE_SHA256):
        _extract(cache, image)
    source = cache / "unifi-emu.tar.gz"
    _download(EMULATOR_URL, source, EMULATOR_SHA256, what="the unifi-emu source")
    _build(IMAGE, SERVER_CONTEXT, image)
    _build(DEVICES_IMAGE, DEVICES_CONTEXT, source, f"EMULATOR_COMMIT={EMULATOR_COMMIT}")


def _extract(cache: Path, image: Path) -> None:
    """Download the installer, check it, and keep only the image inside."""
    installer = cache / "installer"
    _download(
        INSTALLER_URL,
        installer,
        INSTALLER_SHA256,
        what="the UniFi OS Server installer, about 760 MB",
    )
    # The installer is a program with a ZIP archive appended, which zipfile
    # reads past the program; its image.tar is an OCI image.
    with (
        zipfile.ZipFile(installer) as archive,
        archive.open("image.tar") as source,
        image.open("wb") as target,
    ):
        shutil.copyfileobj(source, target, 1 << 20)
    if not _matches(image, IMAGE_SHA256):
        image.unlink()
        raise ServerError("The installer's image.tar is not the pinned one.")
    installer.unlink()


def _download(url: str, target: Path, expected: str, *, what: str) -> None:
    """Download ``url`` to ``target``, unless it is there already, and check
    its SHA-256."""
    if _matches(target, expected):
        return
    print(f"Downloading {what}.")
    with (
        httpx.stream("GET", url, follow_redirects=True, timeout=60) as got,
        target.open("wb") as file,
    ):
        got.raise_for_status()
        for chunk in got.iter_bytes(1 << 20):
            file.write(chunk)
    if not _matches(target, expected):
        target.unlink()
        raise ServerError(f"The SHA-256 of {what} is not the pinned one.")


def _matches(path: Path, expected: str) -> bool:
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest() == expected


def _build(tag: str, directory: Path, archive: Path, *arguments: str) -> None:
    """Build ``directory``'s Containerfile with its other files and ``archive``
    in the build context, which is the only place podman reads them from."""
    with tempfile.TemporaryDirectory(dir=archive.parent) as context:
        os.link(archive, Path(context) / archive.name)
        for file in directory.iterdir():
            if file.name != "Containerfile":
                shutil.copy2(file, context)
        result = subprocess.run(
            ["podman", "build", "--file", str(directory / "Containerfile"),
             *(f"--build-arg={argument}" for argument in arguments),
             "--tag", tag, context],
            check=False,
        )  # fmt: skip
    if result.returncode != 0:
        raise ServerError(f"podman build of {tag} failed.")
    print(f"Built {tag}.")


def up(port: int, directory: Path) -> None:
    """Start the server and the devices, set them up, and leave the state in
    ``directory``."""
    for kind, name in (
        ("container", CONTAINER),
        ("container", DEVICES_CONTAINER),
        ("network", NETWORK),
    ):
        if podman(kind, "exists", name, check=False).returncode == 0:
            raise ServerError(f"The {kind} {name} exists; run down first.")
    started = time.monotonic()
    try:
        # Internal: no route out, so the server reports nothing to Ubiquiti or
        # anyone else, and the suite needs no internet; the published port
        # still reaches it from 127.0.0.1.
        podman("network", "create", "--internal", NETWORK)
        podman(
            "run", "--detach", "--name", CONTAINER, *RUN_FLAGS,
            "--publish", f"{HOST}:{port}:443", IMAGE,
        )  # fmt: skip
        address = podman(
            "container", "inspect", CONTAINER, "--format",
            f'{{{{(index .NetworkSettings.Networks "{NETWORK}").IPAddress}}}}',
        ).stdout.strip()  # fmt: skip
        # The devices inform the server until it answers; they wait for
        # adoption, which _set_up asks for. The inform URL must be an address,
        # not a name.
        podman(
            "run", "--detach", "--name", DEVICES_CONTAINER,
            f"--network={NETWORK}", "--env", f"SIM_DEVICES={json.dumps(DEVICES)}",
            DEVICES_IMAGE, "-inform", f"http://{address}:8080/inform",
        )  # fmt: skip
        url = f"https://{HOST}:{port}"
        state = _set_up(url)
    except BaseException:
        _remove()
        raise
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / STATE_FILENAME
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    document = state.model_dump(mode="json") | {
        "api_key": state.api_key.get_secret_value()
    }
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        json.dump(document, file, indent=2)
    print(
        f"UniFi Network {state.application_version} is up at {url}, with a "
        f"gateway and a switch, after {time.monotonic() - started:.0f} s; its "
        f"state is in {path}."
    )


def _set_up(url: str) -> ServerState:
    # Until it is set up, the server holds nothing worth protecting, and its
    # certificate does not exist before it first starts.
    with httpx.Client(
        base_url=url, verify=tls_context("insecure"), timeout=10
    ) as waiting:
        _eventually("UniFi OS", lambda: _answers(waiting, "/api/ping", 204))
        _eventually("the Network application", lambda: _refuses_without_key(waiting))
    certificate = asyncio.run(presented_certificate(url, timeout=10)).pem
    trusted = tls_context(Trust(certificate=certificate))
    password = secrets.token_urlsafe(24)
    with httpx.Client(base_url=url, verify=trusted, timeout=30) as session:
        _expect(
            session.post(
                "/api/setup",
                json={
                    "name": "ucli-test",
                    "username": OWNER,
                    "password": password,
                    "timezone": "UTC",
                    "updateFirmware": False,
                    "sendDiagnostics": "none",
                },
            ),
            "Setting up the owner",
        )
    # Setup signs the owner in without a CSRF token, which every later change
    # needs; a fresh sign-in hands one out.
    with httpx.Client(base_url=url, verify=trusted, timeout=30) as session:
        signed_in = _expect(
            session.post(
                "/api/auth/login",
                json={"username": OWNER, "password": password, "rememberMe": False},
            ),
            "Signing in",
        )
        session.headers["X-CSRF-Token"] = signed_in.headers["X-CSRF-Token"]
        owner = signed_in.json()["id"]
        created = _expect(
            session.post(
                f"/proxy/users/api/v2/user/{owner}/keys",
                json={"name": "ucli-live-suite"},
            ),
            "Creating an API key",
        )
        key = created.json()["data"]["full_api_key"]
    with httpx.Client(
        base_url=url + INTEGRATION,
        verify=trusted,
        timeout=30,
        headers={"X-API-KEY": key},
    ) as api:
        info = _expect(api.get("/info"), "Reading the version").json()
        sites = _expect(api.get("/sites"), "Listing the sites").json()["data"]
        site = next(site for site in sites if site["internalReference"] == "default")
        devices = _adopt(api, site["id"])
    # A new site has the legacy firewall, and the integration API's firewall
    # endpoints refuse every request until the site uses zones; the UI's
    # upgrade to them is this request, and cannot be undone.
    with httpx.Client(
        base_url=url + PRIVATE, verify=trusted, timeout=60, headers={"X-API-KEY": key}
    ) as private:
        _expect(
            private.post("/site/default/firewall/migrate"),
            "Turning on the zone-based firewall",
        )
    return ServerState(
        url=url,
        certificate=certificate,
        api_key=SecretStr(key),
        site_id=site["id"],
        application_version=info["applicationVersion"],
        gateway_id=devices[GATEWAY_MAC],
        switch_id=devices[SWITCH_MAC],
    )


def _adopt(api: httpx.Client, site: str) -> Mapping[str, str]:
    """Adopt the devices into ``site``, once they ask for it, and wait until
    they are ready: their IDs, by MAC address."""
    adopted = f"/sites/{site}/devices"
    _eventually(
        "the devices to ask for adoption",
        lambda: set(MACS) <= _listed(api, "/pending-devices").keys(),
    )
    for mac in MACS:
        _expect(
            api.post(adopted, json={"macAddress": mac, "ignoreDeviceLimit": False}),
            "Adopting a device",
        )
    _eventually("the devices to be ready", lambda: _ready(_listed(api, adopted)))
    return {mac: device["id"] for mac, device in _listed(api, adopted).items()}


def _ready(adopted: Mapping[str, Mapping[str, str]]) -> bool:
    """Whether every device is adopted, and the switch online: it reports
    what it can do once it is, and a network it manages is refused until
    then. The emulated gateway stays GETTING_READY (unifi-emu's issue 6),
    which a network it manages does not need."""
    return all(mac in adopted for mac in MACS) and (
        adopted[SWITCH_MAC]["state"] == "ONLINE"
    )


def _listed(api: httpx.Client, path: str) -> Mapping[str, Mapping[str, str]]:
    """The devices ``path`` lists, by MAC address."""
    listed = _expect(api.get(path), "Listing the devices").json()["data"]
    return {device["macAddress"]: device for device in listed}


def _answers(client: httpx.Client, path: str, status: int) -> bool:
    try:
        return client.get(path).status_code == status
    except httpx.TransportError:
        return False


def _refuses_without_key(client: httpx.Client) -> bool:
    """Whether the Network application itself answers: it refuses a request
    without a key with its own error; before it is up, UniFi OS answers with
    502 or its web application's page."""
    try:
        response = client.get(INTEGRATION + "/info")
        return (
            response.status_code == httpx.codes.UNAUTHORIZED
            and response.json().get("code") == "api.authentication.missing-credentials"
        )
    except httpx.TransportError, ValueError:
        return False


def _eventually(what: str, ready: Callable[[], bool]) -> None:
    deadline = time.monotonic() + READY_WITHIN
    while not ready():
        if time.monotonic() > deadline:
            raise ServerError(f"Timed out waiting for {what}.")
        time.sleep(2)


def _expect(response: httpx.Response, step: str) -> httpx.Response:
    if not response.is_success:
        raise ServerError(f"{step} answered {response.status_code}.")
    return response


def status(directory: Path) -> int:
    """Print whether the containers run and the server answers with its key."""
    for container in (CONTAINER, DEVICES_CONTAINER):
        shown = podman(
            "container", "inspect", "--format", "{{.State.Status}}", container,
            check=False,
        )  # fmt: skip
        print(f"{container}: {shown.stdout.strip() or 'absent'}")
    state = load_state(directory)
    with httpx.Client(
        verify=tls_context(Trust(certificate=state.certificate)), timeout=10
    ) as client:
        response = client.get(
            state.url + INTEGRATION + "/info",
            headers={"X-API-KEY": state.api_key.get_secret_value()},
        )
    print(f"Network application: {response.status_code} {response.text}")
    return 0 if response.is_success else 1


def _remove() -> None:
    for container in (DEVICES_CONTAINER, CONTAINER):
        podman("rm", "--force", "--time", "0", container, check=False)
    podman("network", "rm", NETWORK, check=False)


def down(directory: Path) -> None:
    """Remove the containers, their network, and the state."""
    _remove()
    shutil.rmtree(directory, ignore_errors=True)
    print(f"Removed {CONTAINER}, {DEVICES_CONTAINER}, and the state.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("build", "up", "status", "down"))
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    options = parser.parse_args(argv)
    try:
        match options.command:
            case "build":
                build()
            case "up":
                up(options.port, state_directory())
            case "status":
                return status(state_directory())
            case _:
                down(state_directory())
    except ServerError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
