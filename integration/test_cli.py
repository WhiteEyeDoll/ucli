"""The ``ucli`` command, run as a process, against the test server: what a
script does without a terminal, from adding a profile to deleting a network.

Its configuration is the test's own, with ``credentials: file``, and its
keyring one that fails, so nothing reaches the developer's.
"""

import json
import random
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from integration.server import ServerState
from tests.support.process import run_python
from ucli.transport import fingerprint

type Ucli = Callable[..., subprocess.CompletedProcess[str]]


@pytest.fixture
def ucli(private_configuration: Path) -> Ucli:
    """Run ``ucli`` with the given arguments and ``stdin``, without a terminal."""
    private_configuration.mkdir(parents=True)
    (private_configuration / "config.yaml").write_text("credentials: file\n")

    def run(*arguments: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        return run_python(
            "-m",
            "ucli",
            *arguments,
            environment={"PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring"},
            timeout=60,
            stdin=stdin,
        )

    return run


def succeeded(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_a_script_adds_a_profile_and_changes_a_network(
    ucli: Ucli, server: ServerState, name: Callable[[str], str]
):
    key = server.api_key.get_secret_value()
    added = succeeded(
        ucli(
            "-o", "json", "profile", "add", "live", "--url", server.url,
            "--api-key-stdin", "--fingerprint", fingerprint(server.certificate),
            stdin=f"{key}\n",
        )
    )  # fmt: skip
    assert json.loads(added)["certificate"] == "certificates/live.pem"
    assert key not in added
    checked = json.loads(succeeded(ucli("-o", "json", "profile", "check")))
    assert checked["applicationVersion"] == server.application_version

    network = name("cli")
    vlan = random.randint(2000, 3999)  # noqa: S311 - not a secret
    created = yaml.safe_dump(
        {"management": "UNMANAGED", "name": network, "enabled": True, "vlanId": vlan}
    )
    refused = ucli("-o", "json", "networks", "create", "-f", "-", stdin=created)
    assert refused.returncode == 2
    assert json.loads(refused.stdout)["error"]["code"] == "confirmation_required"

    succeeded(ucli("networks", "create", "-f", "-", "--no-confirm", stdin=created))
    shown = yaml.safe_load(succeeded(ucli("-o", "yaml", "networks", "get", network)))
    assert (shown["name"], shown["vlanId"]) == (network, vlan)

    succeeded(
        ucli("networks", "edit", network, "--set", "enabled=false", "--no-confirm")
    )
    listed = json.loads(
        succeeded(
            ucli("-o", "json", "networks", "list", "--filter", f"name.eq('{network}')")
        )
    )
    assert [entry["enabled"] for entry in listed] == [False]

    succeeded(ucli("networks", "delete", network, "--no-confirm"))
    gone = ucli("networks", "get", network)
    assert gone.returncode == 1
    assert gone.stderr.startswith("error[not_found]:")


def test_the_environment_stands_in_for_a_profile(server: ServerState, tmp_path: Path):
    certificate = tmp_path / "server.pem"
    certificate.write_text(server.certificate)
    result = run_python(
        "-m", "ucli", "-o", "json", "sites", "list",
        environment={
            "UCLI_URL": server.url,
            "UCLI_API_KEY": server.api_key.get_secret_value(),
            "UCLI_CERTIFICATE": str(certificate),
            "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring",
        },
        timeout=60,
    )  # fmt: skip
    sites = json.loads(succeeded(result))
    assert server.site_id in [site["id"] for site in sites]


def test_a_wrong_fingerprint_saves_nothing(
    ucli: Ucli, server: ServerState, private_configuration: Path
):
    result = ucli(
        "profile", "add", "live", "--url", server.url, "--api-key-stdin",
        "--fingerprint", "00:11", stdin=server.api_key.get_secret_value(),
    )  # fmt: skip
    assert result.returncode == 2
    assert "fingerprint_mismatch" in result.stderr
    assert not (private_configuration / "credentials.yaml").exists()
