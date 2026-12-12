"""``ucli networks``: reading a site's networks, and changing them only with
confirmation."""

import json
from pathlib import Path
from uuid import UUID

import pytest
import yaml

from tests.cli.conftest import Ucli
from tests.support.fake_api import SITE_ID, FakeApi, site, unmanaged
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal

pytestmark = pytest.mark.usefixtures("home")

LAB_ID = UUID("00000000-0000-4000-8000-0000000000b2")


@pytest.fixture
def iot(api: FakeApi) -> str:
    """A network named ``iot`` on VLAN 30; its ID."""
    return api.add_network(unmanaged("iot", 30))


def changes(api: FakeApi) -> list[str]:
    """The methods of the requests that would change something."""
    return [request.method for request in api.requests if request.method != "GET"]


def error_of(result) -> dict[str, str]:
    return json.loads(result.stdout)["error"]


class TestReading:
    def test_list(self, ucli: Ucli, api: FakeApi, snapshot):
        api.add_network(unmanaged("iot", 30))
        api.add_network(unmanaged("guests", 40, enabled=False))
        assert render_result(ucli("networks", "list")) == snapshot

    def test_list_shows_a_network_the_console_made_above_vlan_4009(
        self, ucli: Ucli, api: FakeApi
    ):
        api.add_network(unmanaged("Inter-VLAN routing", 4040))
        result = ucli("-o", "json", "networks", "list")
        assert result.exit_code == 0, result.output
        assert [network["vlanId"] for network in json.loads(result.stdout)] == [4040]

    def test_list_as_json_holds_the_apis_shapes(self, ucli: Ucli, iot: str):
        result = ucli("-o", "json", "networks", "list")
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == [
            {
                "id": iot,
                "metadata": {"origin": "USER_DEFINED"},
                "default": False,
                "management": "UNMANAGED",
                "name": "iot",
                "enabled": True,
                "vlanId": 30,
            }
        ]

    def test_list_filters_and_limits(self, ucli: Ucli, api: FakeApi):
        for vlan in (10, 20, 30):
            api.add_network(unmanaged(f"n{vlan}", vlan))
        result = ucli(
            "-o",
            "json",
            "networks",
            "list",
            "--filter",
            "vlanId.ge(20)",
            "--limit",
            "1",
        )
        assert [network["vlanId"] for network in json.loads(result.stdout)] == [20]

    def test_a_filter_with_a_mistake_is_refused_before_connecting(
        self, ucli: Ucli, api: FakeApi
    ):
        result = ucli("networks", "list", "--filter", "name.eq('iot'")
        assert result.exit_code == 2
        assert result.stderr.startswith("error[invalid_filter]:")
        assert api.requests == []

    def test_get_by_name_shows_every_field(self, ucli: Ucli, iot: str, snapshot):
        assert render_result(ucli("networks", "get", "iot")) == snapshot

    def test_get_by_id(self, ucli: Ucli, iot: str):
        result = ucli("-o", "yaml", "networks", "get", iot)
        assert result.exit_code == 0, result.output
        assert yaml.safe_load(result.stdout)["name"] == "iot"

    def test_an_unknown_name_fails(self, ucli: Ucli):
        result = ucli("-o", "json", "networks", "get", "missing")
        assert result.exit_code == 1
        assert error_of(result) == {
            "code": "not_found",
            "message": "No network is named 'missing'.",
        }

    def test_an_ambiguous_name_is_refused(self, ucli: Ucli, api: FakeApi):
        api.add_network(unmanaged("iot", 30))
        api.add_network(unmanaged("iot", 31))
        result = ucli("networks", "get", "iot")
        assert result.exit_code == 2
        assert (
            "error[ambiguous_name]: More than one network is named 'iot'"
            in result.stderr
        )

    def test_references(self, ucli: Ucli, api: FakeApi, iot: str, snapshot):
        api.references[iot] = {
            "referenceResources": [
                {
                    "resourceType": "WIFI",
                    "referenceCount": 1,
                    "references": [
                        {"referenceId": "00000000-0000-4000-8000-0000000000c1"}
                    ],
                }
            ]
        }
        assert render_result(ucli("networks", "references", "iot")) == snapshot

    def test_the_site_is_chosen_by_name_or_id(self, ucli: Ucli, api: FakeApi):
        api.sites.append(site("Lab", "lab", LAB_ID))
        api.networks[str(LAB_ID)] = {}
        api.add_network(unmanaged("lab-net", 50), LAB_ID)
        by_name = ucli("-o", "json", "--site", "Lab", "networks", "list")
        by_id = ucli("-o", "json", "--site", str(LAB_ID), "networks", "list")
        assert json.loads(by_name.stdout) == json.loads(by_id.stdout)
        assert [network["name"] for network in json.loads(by_id.stdout)] == ["lab-net"]

    def test_ucli_site_chooses_the_site(
        self, ucli: Ucli, api: FakeApi, environment: dict[str, str]
    ):
        environment["UCLI_SITE"] = "missing"
        result = ucli("networks", "list")
        assert result.exit_code == 1
        assert "No site is named 'missing'." in result.stderr


class TestCreate:
    def test_from_a_file(self, ucli: Ucli, api: FakeApi, tmp_path: Path):
        path = tmp_path / "network.yaml"
        path.write_text("management: UNMANAGED\nname: iot\nenabled: true\nvlanId: 30\n")
        result = ucli(
            "-o", "json", "networks", "create", "-f", str(path), "--no-confirm"
        )
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout)["name"] == "iot"
        assert "name: iot" in result.stderr
        assert json.loads(api.requests[-1].content) == unmanaged("iot", 30)

    def test_what_get_prints_can_be_created_again(
        self, ucli: Ucli, api: FakeApi, iot: str, terminal: ScriptedTerminal
    ):
        terminal.stdin = ucli("-o", "yaml", "networks", "get", "iot").stdout
        result = ucli("networks", "create", "-f", "-", "--no-confirm")
        assert result.exit_code == 0, result.output
        assert json.loads(api.requests[-1].content) == unmanaged("iot", 30)

    def test_a_file_with_a_mistake_is_refused_field_by_field(
        self, ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
    ):
        terminal.stdin = "management: UNMANAGED\nname: iot\nvlanId: 5000\nextra: 1\n"
        result = ucli("networks", "create", "-f", "-", "--no-confirm")
        assert result.exit_code == 2
        assert result.stderr == (
            "error[invalid_input]: UNMANAGED.enabled: Field required\n"
            "UNMANAGED.vlanId: Input should be less than or equal to 4009\n"
            "UNMANAGED.extra: Extra inputs are not permitted\n"
        )
        assert api.requests == []

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("", "The file is empty."),
            ("- a list\n", "must hold a mapping"),
            ("a: [\n", "Not valid YAML"),
            ("management: UNMANAGED\nname: 2026-01-01\n", "JSON cannot"),
        ],
    )
    def test_a_file_that_is_no_network_is_refused(
        self, ucli: Ucli, terminal: ScriptedTerminal, text: str, message: str
    ):
        terminal.stdin = text
        result = ucli("networks", "create", "-f", "-", "--no-confirm")
        assert result.exit_code == 2
        assert message in result.stderr

    def test_a_missing_file_is_refused(self, ucli: Ucli, tmp_path: Path):
        result = ucli(
            "networks", "create", "-f", str(tmp_path / "x.yaml"), "--no-confirm"
        )
        assert result.exit_code == 2
        assert "Cannot read" in result.stderr

    def test_in_the_editor_from_a_template(
        self, ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
    ):
        terminal.answers = ["unmanaged"]
        terminal.edits = [
            lambda text: (
                text.replace("name:  # text", "name: iot")
                .replace("enabled:  # true or false", "enabled: true")
                .replace("vlanId:  # an integer from 1 to 4009", "vlanId: 30")
            )
        ]
        terminal.confirmations = [True]
        result = ucli("networks", "create")
        assert result.exit_code == 0, result.output
        assert terminal.edited[0].startswith("# A VLAN nothing in UniFi routes.\n")
        assert terminal.asked == [
            "Management type (GATEWAY, SWITCH, UNMANAGED)",
            "Apply",
        ]
        assert json.loads(api.requests[-1].content) == unmanaged("iot", 30)

    def test_an_unknown_management_type_is_refused(
        self, ucli: Ucli, terminal: ScriptedTerminal
    ):
        terminal.answers = ["router"]
        result = ucli("networks", "create")
        assert result.exit_code == 2

    def test_an_untouched_template_cancels(
        self, ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
    ):
        terminal.answers = ["UNMANAGED"]
        terminal.edits = [lambda text: text]
        result = ucli("networks", "create")
        assert result.exit_code == 1
        assert "error[cancelled]" in result.stderr
        assert api.requests == []

    def test_declining_sends_nothing(
        self, ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
    ):
        terminal.stdin = yaml.safe_dump(unmanaged("iot", 30))
        terminal.confirmations = [False]
        result = ucli("networks", "create", "-f", "-")
        assert result.exit_code == 1
        assert changes(api) == []

    @pytest.mark.parametrize("arguments", [(), ("-f", "-")])
    def test_without_a_terminal_or_yes_nothing_is_sent(
        self,
        ucli: Ucli,
        api: FakeApi,
        terminal: ScriptedTerminal,
        arguments: tuple[str, ...],
    ):
        terminal.is_interactive = False
        result = ucli("-o", "json", "networks", "create", *arguments)
        assert result.exit_code == 2
        assert error_of(result)["code"] == "confirmation_required"
        assert api.requests == []

    def test_without_a_terminal_a_file_is_needed(
        self, ucli: Ucli, terminal: ScriptedTerminal
    ):
        terminal.is_interactive = False
        result = ucli("networks", "create", "--no-confirm")
        assert result.exit_code == 2
        assert "-f FILE" in result.stderr


class TestEdit:
    def test_field_by_field(self, ucli: Ucli, api: FakeApi, iot: str, snapshot):
        result = ucli(
            "networks", "edit", "iot", "--set", "vlanId=31", "--set", "enabled=false",
            "--no-confirm",
        )  # fmt: skip
        assert render_result(result) == snapshot
        assert json.loads(api.requests[-1].content) == unmanaged(
            "iot", 31, enabled=False
        )

    def test_a_setting_reaches_into_mappings_and_null_removes(
        self, ucli: Ucli, api: FakeApi
    ):
        api.add_network(
            unmanaged(
                "iot", 30, dhcpGuarding={"trustedDhcpServerIpAddresses": ["192.0.2.1"]}
            )
        )
        result = ucli(
            "networks", "edit", "iot",
            "--set", "dhcpGuarding.trustedDhcpServerIpAddresses=[192.0.2.2]",
            "--no-confirm",
        )  # fmt: skip
        assert result.exit_code == 0, result.output
        sent = json.loads(api.requests[-1].content)
        assert sent["dhcpGuarding"] == {"trustedDhcpServerIpAddresses": ["192.0.2.2"]}
        ucli("networks", "edit", "iot", "--set", "dhcpGuarding=null", "--no-confirm")
        assert "dhcpGuarding" not in json.loads(api.requests[-1].content)

    @pytest.mark.parametrize(
        ("setting", "message"),
        [
            ("vlanId", "FIELD=VALUE"),
            ("=1", "FIELD=VALUE"),
            ("name.first=x", "name is not a mapping"),
            ("vlanId=[", "The value of vlanId"),
        ],
    )
    def test_a_setting_with_a_mistake_is_refused(
        self, ucli: Ucli, api: FakeApi, iot: str, setting: str, message: str
    ):
        result = ucli("networks", "edit", "iot", "--set", setting, "--no-confirm")
        assert result.exit_code == 2
        assert message in result.stderr
        assert changes(api) == []

    def test_from_a_file(self, ucli: Ucli, api: FakeApi, iot: str, tmp_path: Path):
        path = tmp_path / "iot.json"
        path.write_text(json.dumps(unmanaged("iot", 32)))
        result = ucli("networks", "edit", iot, "-f", str(path), "--no-confirm")
        assert result.exit_code == 0, result.output
        assert json.loads(api.requests[-1].content)["vlanId"] == 32

    def test_no_change_sends_nothing(
        self, ucli: Ucli, api: FakeApi, iot: str, terminal: ScriptedTerminal
    ):
        terminal.stdin = yaml.safe_dump(unmanaged("iot", 30))
        result = ucli("networks", "edit", "iot", "-f", "-", "--no-confirm")
        assert result.exit_code == 0, result.output
        assert result.stderr == "The network already is as given; nothing was sent.\n"
        assert changes(api) == []

    def test_in_the_editor_a_mistake_reopens_it(
        self, ucli: Ucli, api: FakeApi, iot: str, terminal: ScriptedTerminal
    ):
        terminal.edits = [
            lambda text: text.replace("vlanId: 30", "vlanId: 0"),
            lambda text: text.replace("vlanId: 0", "vlanId: 33"),
        ]
        terminal.confirmations = [True]
        result = ucli("networks", "edit", "iot")
        assert result.exit_code == 0, result.output
        assert terminal.edited[0] == (
            "management: UNMANAGED\nname: iot\nenabled: true\nvlanId: 30\n"
        )
        assert terminal.edited[1].startswith(
            "# ucli: UNMANAGED.vlanId: Input should be greater than or equal to 1\n"
        )
        assert "-vlanId: 30\n+vlanId: 33\n" in result.stderr
        assert json.loads(api.requests[-1].content)["vlanId"] == 33

    @pytest.mark.parametrize(
        "edit", ["", "management: UNMANAGED\nname: iot\nenabled: true\nvlanId: 30\n"]
    )
    def test_an_emptied_or_unchanged_file_cancels(
        self, ucli: Ucli, api: FakeApi, iot: str, terminal: ScriptedTerminal, edit: str
    ):
        terminal.edits = [edit]
        result = ucli("networks", "edit", "iot")
        assert result.exit_code == 1
        assert "error[cancelled]: Nothing was changed." in result.stderr
        assert changes(api) == []

    def test_declining_sends_nothing(
        self, ucli: Ucli, api: FakeApi, iot: str, terminal: ScriptedTerminal
    ):
        terminal.confirmations = [False]
        result = ucli("networks", "edit", "iot", "--set", "vlanId=31")
        assert result.exit_code == 1
        assert changes(api) == []

    def test_a_network_the_api_cannot_write_back_is_refused_unsent(
        self, ucli: Ucli, api: FakeApi
    ):
        api.add_network(unmanaged("Inter-VLAN routing", 4040))
        result = ucli(
            "networks", "edit", "Inter-VLAN routing", "--set", "name=x", "--no-confirm"
        )
        assert result.exit_code == 1
        assert result.stderr.startswith("error[unwritable_values]:")
        assert changes(api) == []

    def test_a_file_and_settings_together_are_refused(self, ucli: Ucli, api: FakeApi):
        result = ucli("networks", "edit", "iot", "-f", "x", "--set", "a=1")
        assert result.exit_code == 2
        assert api.requests == []

    def test_without_a_terminal_or_yes_nothing_is_sent(
        self, ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
    ):
        terminal.is_interactive = False
        result = ucli("networks", "edit", "iot", "--set", "vlanId=31")
        assert result.exit_code == 2
        assert api.requests == []

    def test_without_a_terminal_the_editor_is_refused(
        self, ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
    ):
        terminal.is_interactive = False
        result = ucli("networks", "edit", "iot", "--no-confirm")
        assert result.exit_code == 2
        assert "-f FILE or --set" in result.stderr


class TestDelete:
    def test_typing_the_name_deletes(
        self, ucli: Ucli, api: FakeApi, iot: str, terminal: ScriptedTerminal, snapshot
    ):
        api.references[iot] = {
            "referenceResources": [{"resourceType": "CLIENT", "referenceCount": 2}]
        }
        terminal.answers = ["iot"]
        result = ucli("networks", "delete", "iot")
        assert render_result(result) == snapshot
        assert changes(api) == ["DELETE"]
        assert api.networks[str(SITE_ID)] == {}

    def test_another_name_cancels(
        self, ucli: Ucli, api: FakeApi, iot: str, terminal: ScriptedTerminal
    ):
        terminal.answers = ["IOT"]
        result = ucli("networks", "delete", "iot")
        assert result.exit_code == 1
        assert changes(api) == []

    def test_yes_confirms_in_advance(self, ucli: Ucli, api: FakeApi, iot: str):
        result = ucli("networks", "delete", iot, "--no-confirm")
        assert result.exit_code == 0, result.output
        assert changes(api) == ["DELETE"]

    def test_without_a_terminal_or_yes_nothing_is_sent(
        self, ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
    ):
        terminal.is_interactive = False
        result = ucli("networks", "delete", "iot")
        assert result.exit_code == 2
        assert api.requests == []
