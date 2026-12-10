"""``ucli profile``: adding a console with its certificate and key, and
managing what was saved."""

import json
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import SecretStr

from tests.cli.conftest import Certificates, Ucli
from tests.support.fake_api import API_KEY, URL, FakeApi, site
from tests.support.keyring import MemoryKeyring
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal
from tests.support.tls import CONSOLE_CERTIFICATE
from ucli.application.credentials import KEYRING_SERVICE
from ucli.application.profiles import NewProfile
from ucli.cli.runtime import Runtime
from ucli.transport import PresentedCertificate, fingerprint

LAB = UUID("00000000-0000-4000-8000-0000000000b2")


def saved(private_configuration: Path) -> str:
    return (private_configuration / "config.yaml").read_text()


def error_of(result) -> dict[str, str]:
    return json.loads(result.stdout)["error"]


class TestAdd:
    def test_asks_for_what_is_missing_and_trusts_the_accepted_certificate(
        self,
        ucli: Ucli,
        terminal: ScriptedTerminal,
        secrets: MemoryKeyring,
        private_configuration: Path,
        snapshot,
    ):
        terminal.answers = [URL, API_KEY]
        terminal.confirmations = [True]
        result = ucli("profile", "add", "home")
        assert result.exit_code == 0, result.output
        assert terminal.asked == [
            "Console address, such as https://192.0.2.1",
            "API key (hidden)",
            "Trust this certificate",
        ]
        assert fingerprint(CONSOLE_CERTIFICATE) in result.stderr
        assert secrets.secrets == {(KEYRING_SERVICE, "home"): API_KEY}
        assert (private_configuration / "certificates" / "home.pem").read_text() == (
            CONSOLE_CERTIFICATE
        )
        assert API_KEY not in result.output
        assert render_result(result) == snapshot

    def test_runs_unattended_with_options_and_the_fingerprint(
        self,
        ucli: Ucli,
        terminal: ScriptedTerminal,
        private_configuration: Path,
    ):
        terminal.is_interactive = False
        terminal.stdin = f"{API_KEY}\n"
        result = ucli(
            "-o",
            "json",
            "profile",
            "add",
            "home",
            "--url",
            URL,
            "--api-key-stdin",
            "--fingerprint",
            fingerprint(CONSOLE_CERTIFICATE).replace(":", "").lower(),
            "--timeout",
            "5",
        )
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == {
            "name": "home",
            "default": True,
            "url": URL,
            "site": "default",
            "certificate": "certificates/home.pem",
            "fingerprint": fingerprint(CONSOLE_CERTIFICATE),
            "timeout": 5.0,
        }
        assert "timeout: 5.0" in saved(private_configuration)

    def test_a_certificate_with_another_fingerprint_is_refused(
        self, ucli: Ucli, terminal: ScriptedTerminal, private_configuration: Path
    ):
        terminal.stdin = API_KEY
        result = ucli(
            "-o", "json", "profile", "add", "home", "--url", URL,
            "--api-key-stdin", "--fingerprint", "AB:CD",
        )  # fmt: skip
        assert result.exit_code == 2
        assert error_of(result)["code"] == "fingerprint_mismatch"
        assert not private_configuration.exists()

    def test_a_certificate_the_system_verifies_is_not_kept(
        self,
        ucli: Ucli,
        terminal: ScriptedTerminal,
        certificates: Certificates,
        private_configuration: Path,
    ):
        certificates.presented = PresentedCertificate(
            pem=CONSOLE_CERTIFICATE, verified=True
        )
        terminal.answers = [API_KEY]
        result = ucli("profile", "add", "home", "--url", URL)
        assert result.exit_code == 0, result.output
        assert "certificate" not in saved(private_configuration)
        assert terminal.asked == ["API key (hidden)"]

    def test_a_certificate_not_trusted_cancels(
        self, ucli: Ucli, terminal: ScriptedTerminal, private_configuration: Path
    ):
        terminal.answers = [API_KEY]
        terminal.confirmations = [False]
        result = ucli("profile", "add", "home", "--url", URL)
        assert result.exit_code == 1
        assert "error[cancelled]" in result.stderr
        assert not private_configuration.exists()

    @pytest.mark.parametrize(
        ("arguments", "missing"),
        [
            ((), "--url"),
            (("--url", URL), "--api-key-stdin"),
            (("--url", URL, "--api-key-stdin"), "--fingerprint"),
        ],
    )
    def test_without_a_terminal_every_answer_is_an_option(
        self,
        ucli: Ucli,
        terminal: ScriptedTerminal,
        arguments: tuple[str, ...],
        missing: str,
    ):
        terminal.is_interactive = False
        terminal.stdin = API_KEY
        result = ucli("profile", "add", "home", *arguments)
        assert result.exit_code == 2
        assert missing in result.stderr

    def test_an_empty_key_is_refused(self, ucli: Ucli, terminal: ScriptedTerminal):
        terminal.stdin = "\n"
        result = ucli("profile", "add", "home", "--url", URL, "--api-key-stdin")
        assert result.exit_code == 2
        assert "error[invalid_input]: The API key is empty." in result.stderr

    def test_a_key_the_console_refuses_saves_nothing(
        self, ucli: Ucli, terminal: ScriptedTerminal, private_configuration: Path
    ):
        terminal.answers = ["wrong-key"]
        terminal.confirmations = [True]
        result = ucli("profile", "add", "home", "--url", URL)
        assert result.exit_code == 1
        assert "error[authentication_failed]" in result.stderr
        assert not private_configuration.exists()

    def test_a_taken_name_is_refused_before_asking(
        self, ucli: Ucli, home: None, terminal: ScriptedTerminal
    ):
        result = ucli("profile", "add", "home")
        assert result.exit_code == 2
        assert "error[profile_exists]" in result.stderr
        assert terminal.asked == []

    def test_the_default_site_is_chosen_from_several(
        self,
        ucli: Ucli,
        api: FakeApi,
        terminal: ScriptedTerminal,
        private_configuration: Path,
    ):
        api.sites.append(site("Lab", "lab", LAB))
        terminal.answers = [API_KEY, "3", "2"]
        terminal.confirmations = [True]
        result = ucli("profile", "add", "home", "--url", URL)
        assert result.exit_code == 0, result.output
        assert "1. Default (default)\n2. Lab (lab)\n" in result.stderr
        assert "Choose a number from 1 to 2." in result.stderr
        assert "site: lab" in saved(private_configuration)

    def test_without_a_terminal_several_sites_leave_the_default(
        self,
        ucli: Ucli,
        api: FakeApi,
        terminal: ScriptedTerminal,
        private_configuration: Path,
    ):
        api.sites.append(site("Lab", "lab", LAB))
        terminal.is_interactive = False
        terminal.stdin = API_KEY
        result = ucli(
            "profile", "add", "home", "--url", URL, "--api-key-stdin",
            "--fingerprint", fingerprint(CONSOLE_CERTIFICATE),
        )  # fmt: skip
        assert result.exit_code == 0, result.output
        assert "site:" not in saved(private_configuration)

    def test_the_site_can_be_given_by_name(
        self,
        ucli: Ucli,
        api: FakeApi,
        terminal: ScriptedTerminal,
        private_configuration: Path,
    ):
        api.sites.append(site("Lab", "lab", LAB))
        terminal.answers = [API_KEY]
        terminal.confirmations = [True]
        result = ucli("profile", "add", "home", "--url", URL, "--site", "Lab")
        assert result.exit_code == 0, result.output
        assert "site: lab" in saved(private_configuration)


@pytest.mark.usefixtures("home")
class TestSaved:
    def test_list(self, ucli: Ucli, snapshot):
        assert render_result(ucli("profile", "list")) == snapshot

    def test_list_as_yaml(self, ucli: Ucli, snapshot):
        assert render_result(ucli("-o", "yaml", "profile", "list")) == snapshot

    def test_show(self, ucli: Ucli, snapshot):
        assert render_result(ucli("profile", "show")) == snapshot

    def test_show_names_another(self, ucli: Ucli):
        result = ucli("-o", "json", "profile", "show", "missing")
        assert result.exit_code == 2
        assert error_of(result)["code"] == "profile_not_found"

    def test_default_and_remove(self, ucli: Ucli, runtime: Runtime):
        runtime.profiles().add("lab", NewProfile(url=URL, api_key=SecretStr(API_KEY)))
        result = ucli("profile", "default", "lab")
        assert result.exit_code == 0, result.output
        assert result.stderr == "Commands now use the profile 'lab' by default.\n"
        assert runtime.profiles().config().default == "lab"
        result = ucli("profile", "remove", "home")
        assert result.exit_code == 0, result.output
        assert result.stderr == "Removed the profile 'home'.\n"
        assert list(runtime.profiles().config().profiles) == ["lab"]

    def test_check(self, ucli: Ucli, snapshot):
        assert render_result(ucli("profile", "check")) == snapshot

    def test_check_as_json(self, ucli: Ucli):
        result = ucli("-o", "json", "profile", "check", "home")
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == {
            "profile": "home",
            "url": URL,
            "applicationVersion": "11.1.61",
            "sites": [site("Default", "default")],
        }
