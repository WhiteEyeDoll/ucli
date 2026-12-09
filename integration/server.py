"""The live suite's disposable test server: UniFi OS Server on rootless podman.

Usage: uv run python -m integration.server build
       uv run python -m integration.server up [--port PORT]
       uv run python -m integration.server status
       uv run python -m integration.server down

``build`` downloads Ubiquiti's Linux installer, pinned by its SHA-256,
extracts the OCI image inside it without running it, checks that too, and
builds ``integration/server/Containerfile`` on it. ``up`` runs one container,
waits for the Network application, and sets it up headlessly: a local owner
with a new random password, no UI.com account, and an API key. It writes the
server's address, certificate, API key, and default site to the state
directory, privately, for the live tests to read. ``down`` removes the
container and the state; the container has no volumes, so nothing is kept.

Nothing here talks to anything but Ubiquiti's download server and the
container, on 127.0.0.1.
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
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
from pydantic import SecretStr, ValidationError

from ucli.models import Record
from ucli.transport import Trust, presented_certificate, tls_context

CONTAINER = "ucli-test-server"
IMAGE = "localhost/ucli-test-server:6.0.24"
DEFAULT_PORT = 11443
HOST = "127.0.0.1"
INSTALLER_URL = (
    "https://fw-download.ubnt.com/data/unifi-os-server/"
    "e092-linux-x64-6.0.24-505c8a4f-4ea0-58f5-8d6b-51c934151388.24-x64"
)
INSTALLER_SHA256 = "521b5ba4c627ad8a67e847a7bc935927db98892c2f93188a8f88f803df1cbcd4"
IMAGE_SHA256 = "7c25567f62f111615ac19ebcd0239557134264e911497eff587ee185c3619862"
STATE_FILENAME = "server.json"
OWNER = "ucli-owner"
INTEGRATION = "/proxy/network/integration/v1"
READY_WITHIN = 600.0
"""Seconds UniFi OS and its Network application have to start: about 70 on
eight cores."""

CONTEXT = Path(__file__).resolve().parent / "server"

# What runs UniFi OS rootless without --privileged: systemd as PID 1, and one
# interface named eth0, which it restarts in a loop without.
RUN_FLAGS = (
    "--systemd=always",
    "--network=pasta:--ns-ifname,eth0",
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


def cache_directory() -> Path:
    """Where the extracted image is kept between builds."""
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
        raise ServerError(f"{path} is not a test server's state.") from None


def podman(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["podman", *arguments], capture_output=True, text=True, check=False
    )
    if check and result.returncode != 0:
        raise ServerError(f"podman {arguments[0]} failed: {result.stderr.strip()}")
    return result


def build() -> None:
    """Build the image from the pinned installer's own image."""
    cache = cache_directory()
    image = cache / "image.tar"
    if not _matches(image, IMAGE_SHA256):
        _extract(cache, image)
    with tempfile.TemporaryDirectory(dir=cache) as context:
        # podman reads the base archive from the build context only.
        os.link(image, Path(context) / "image.tar")
        shutil.copy2(CONTEXT / "entrypoint.sh", Path(context) / "entrypoint.sh")
        result = subprocess.run(
            ["podman", "build", "--file", str(CONTEXT / "Containerfile"),
             "--tag", IMAGE, context],
            check=False,
        )  # fmt: skip
    if result.returncode != 0:
        raise ServerError("podman build failed.")
    print(f"Built {IMAGE}.")


def _extract(cache: Path, image: Path) -> None:
    """Download the installer, check it, and keep only the image inside."""
    cache.mkdir(parents=True, exist_ok=True)
    installer = cache / "installer"
    if not _matches(installer, INSTALLER_SHA256):
        print("Downloading the UniFi OS Server installer, about 760 MB.")
        with (
            httpx.stream(
                "GET", INSTALLER_URL, follow_redirects=True, timeout=60
            ) as got,
            installer.open("wb") as file,
        ):
            got.raise_for_status()
            for chunk in got.iter_bytes(1 << 20):
                file.write(chunk)
        if not _matches(installer, INSTALLER_SHA256):
            installer.unlink()
            raise ServerError("The installer's SHA-256 is not the pinned one.")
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


def _matches(path: Path, expected: str) -> bool:
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest() == expected


def up(port: int, directory: Path) -> None:
    """Start the server, set it up, and leave its state in ``directory``."""
    if podman("container", "exists", CONTAINER, check=False).returncode == 0:
        raise ServerError(f"The container {CONTAINER} exists; run down first.")
    started = time.monotonic()
    podman(
        "run", "--detach", "--name", CONTAINER, *RUN_FLAGS,
        "--publish", f"{HOST}:{port}:443", IMAGE,
    )  # fmt: skip
    url = f"https://{HOST}:{port}"
    try:
        state = _set_up(url)
    except BaseException:
        podman("rm", "--force", "--time", "0", CONTAINER, check=False)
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
        f"UniFi Network {state.application_version} is up at {url} after "
        f"{time.monotonic() - started:.0f} s; its state is in {path}."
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
    default = next(site for site in sites if site["internalReference"] == "default")
    return ServerState(
        url=url,
        certificate=certificate,
        api_key=SecretStr(key),
        site_id=default["id"],
        application_version=info["applicationVersion"],
    )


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
    """Print whether the server runs and answers with its key."""
    shown = podman(
        "container", "inspect", "--format", "{{.State.Status}}", CONTAINER, check=False
    )
    print(f"container: {shown.stdout.strip() or 'absent'}")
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


def down(directory: Path) -> None:
    """Remove the container and its state."""
    podman("rm", "--force", "--time", "0", CONTAINER, check=False)
    shutil.rmtree(directory, ignore_errors=True)
    print(f"Removed {CONTAINER} and its state.")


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
