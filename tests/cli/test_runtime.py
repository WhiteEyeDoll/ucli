"""The real terminal and editor, and the root command's handling of what
reaches it: the system runtime, interruptions, and the environment."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.cli.conftest import Ucli
from tests.support.fake_api import API_KEY, URL, FakeApi
from ucli.cli.main import app
from ucli.cli.runtime import Runtime, SystemTerminal
from ucli.errors import UcliError


class TestSystemTerminal:
    def test_nobody_answers_under_pytest(self):
        assert not SystemTerminal().interactive()

    def test_prompts_and_confirmations_read_standard_input(self):
        terminal = SystemTerminal()
        with CliRunner().isolation(input="home\ny\nall of it\n") as (_, errors, _):
            assert terminal.prompt("Name") == "home"
            assert terminal.confirm("Apply")
            assert terminal.read_input() == "all of it\n"
            asked = errors.getvalue()
        assert asked.split() == [b"Name:Apply", b"[y/N]:"]

    def test_the_editor_changes_the_file(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("VISUAL", "sed -i s/30/31/")
        assert SystemTerminal().edit("vlanId: 30\n") == "vlanId: 31\n"

    def test_editor_falls_back_to_editor_then_vi(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        monkeypatch.delenv("VISUAL", raising=False)
        monkeypatch.setenv("EDITOR", "true")
        assert SystemTerminal().edit("kept\n") == "kept\n"
        monkeypatch.delenv("EDITOR")
        monkeypatch.setenv("PATH", str(tmp_path))
        with pytest.raises(UcliError) as raised:
            SystemTerminal().edit("x\n")
        assert raised.value.code == "editor_failed"

    def test_an_editor_that_fails_cancels(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("VISUAL", "false")
        with pytest.raises(UcliError) as raised:
            SystemTerminal().edit("x\n")
        assert raised.value.code == "cancelled"
        assert (
            raised.value.message
            == "The editor exited with status 1; nothing was changed."
        )

    def test_an_editor_setting_that_cannot_be_read_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VISUAL", "'unclosed")
        with pytest.raises(UcliError) as raised:
            SystemTerminal().edit("x\n")
        assert raised.value.code == "editor_failed"


def test_the_system_runtime_is_used_without_one_given():
    result = CliRunner().invoke(app, ["profile", "list"], prog_name="ucli")
    assert result.exit_code == 0, result.output
    assert result.stdout == "NAME  DEFAULT  URL  SITE\n"


def test_the_system_runtime_finds_the_keyring_when_needed():
    profiles = Runtime.system().profiles()
    assert profiles.directory.name == "ucli"


def test_an_interruption_ends_with_130(ucli: Ucli, monkeypatch: pytest.MonkeyPatch):
    def interrupted(*args: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("ucli.cli.commands.profile.Profiles.config", interrupted)
    result = ucli("profile", "list")
    assert result.exit_code == 130
    assert result.stderr == "Interrupted.\n"


def test_the_environment_stands_in_for_a_profile(
    ucli: Ucli, environment: dict[str, str]
):
    environment.update(UCLI_URL=URL, UCLI_API_KEY=API_KEY)
    result = ucli("-o", "json", "sites", "list")
    assert result.exit_code == 0, result.output
    assert [site["internalReference"] for site in json.loads(result.stdout)] == [
        "default"
    ]


@pytest.mark.parametrize(
    ("variable", "value"),
    [("UCLI_URL", "http://console.invalid"), ("UCLI_API_KEY", "")],
    ids=["not-https", "empty-key"],
)
def test_what_the_environment_gives_wrong_is_a_wrong_command(
    ucli: Ucli, environment: dict[str, str], variable: str, value: str
):
    environment.update(UCLI_URL=URL, UCLI_API_KEY=API_KEY)
    environment[variable] = value
    result = ucli("sites", "list")
    assert result.exit_code == 2


def test_a_console_that_fails_is_a_failure(
    ucli: Ucli, api: FakeApi, environment: dict[str, str]
):
    environment.update(UCLI_URL=URL, UCLI_API_KEY="another-key")
    result = ucli("-o", "yaml", "sites", "list")
    assert result.exit_code == 1
    assert result.stdout.startswith("error:\n  code: authentication_failed\n")


def test_a_broken_configuration_still_reports_as_a_table(
    ucli: Ucli, private_configuration: Path
):
    private_configuration.mkdir(parents=True)
    (private_configuration / "config.yaml").write_text("output: [\n")
    result = ucli("sites", "list")
    assert result.exit_code == 2
    assert result.stderr.startswith("error[invalid_configuration]:")


def test_the_configuration_chooses_the_output(ucli: Ucli, private_configuration: Path):
    private_configuration.mkdir(parents=True)
    (private_configuration / "config.yaml").write_text("output: json\n")
    assert ucli("profile", "list").stdout == "[]\n"
