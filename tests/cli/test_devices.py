"""``ucli devices``: reading the devices a site has adopted and their latest
statistics, and power-cycling a port, confirmed."""

import json

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import DEVICE_STATISTICS, DEVICES, FakeApi
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal

pytestmark = pytest.mark.usefixtures("home")


@pytest.fixture(autouse=True)
def adopted(api: FakeApi) -> None:
    for wire in DEVICES:
        api.add_device(wire)


def test_list(ucli: Ucli, snapshot):
    assert render_result(ucli("devices", "list")) == snapshot


def test_list_filters_by_what_a_device_has(ucli: Ucli):
    result = ucli(
        "-o", "json", "devices", "list", "--filter", "features.contains('switching')"
    )
    assert result.exit_code == 0, result.output
    assert [device["name"] for device in json.loads(result.stdout)] == ["Switch"]


def test_a_set_filter_with_a_value_of_another_type_is_refused(ucli: Ucli, api: FakeApi):
    result = ucli("devices", "list", "--filter", "features.contains(1)")
    assert result.exit_code == 2
    assert "'features' is a set of string; a number does not fit it." in result.stderr
    assert [r for r in api.requests if r.url.path.endswith("/devices")] == []


@pytest.mark.parametrize("name", ["Switch", "Hall"])
def test_get_shows_ports_and_radios_as_tables(ucli: Ucli, name: str, snapshot):
    assert render_result(ucli("devices", "get", name)) == snapshot


def test_get_as_json_holds_the_apis_shape(ucli: Ucli):
    result = ucli("-o", "json", "devices", "get", "Hall")
    assert result.exit_code == 0, result.output
    shown = json.loads(result.stdout)
    assert {key: value for key, value in shown.items() if key != "id"} == DEVICES[2]


def test_devices_cannot_be_changed(ucli: Ucli):
    assert ucli("devices", "edit", "Switch").exit_code == 2


def test_statistics_show_radios_as_a_table(ucli: Ucli, snapshot):
    assert render_result(ucli("devices", "statistics", "Hall")) == snapshot


def test_statistics_as_json_hold_the_apis_shape(ucli: Ucli):
    result = ucli("-o", "json", "devices", "statistics", "Switch")
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == DEVICE_STATISTICS


def posts(api: FakeApi) -> list[str]:
    return [r.url.path for r in api.requests if r.method == "POST"]


def test_power_cycle_asks_first(ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal):
    terminal.confirmations = [True]

    result = ucli("devices", "power-cycle", "Switch", "2")

    assert result.exit_code == 0, result.output
    assert "Port 2 of the device 'Switch' will lose its PoE power" in result.stderr
    assert "Power-cycled port 2 of the device 'Switch'." in result.stderr
    assert [path.rsplit("/", 3)[-3:] for path in posts(api)] == [
        ["ports", "2", "actions"]
    ]


def test_power_cycle_declined_sends_nothing(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.confirmations = [False]

    result = ucli("devices", "power-cycle", "Switch", "2")

    assert result.exit_code != 0
    assert posts(api) == []


def test_power_cycle_with_nobody_to_confirm_is_refused_before_connecting(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.is_interactive = False

    result = ucli("devices", "power-cycle", "Switch", "2")

    assert result.exit_code == 2
    assert "give --no-confirm" in result.stderr
    assert api.requests == []


def test_power_cycle_of_a_port_without_poe_shows_the_consoles_refusal(ucli: Ucli):
    result = ucli("devices", "power-cycle", "Switch", "1", "--no-confirm")

    assert result.exit_code != 0
    assert "Port does not support PoE (api.device.port.poe-not-supported)" in (
        result.stderr
    )


def test_adopt_shows_the_pending_device_first(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.confirmations = [True]

    result = ucli("devices", "adopt", "00:00:5E:00:53:21")

    assert result.exit_code == 0, result.output
    assert "The U7 Pro at 192.0.2.21, 00:00:5e:00:53:21, will be adopted" in (
        result.stderr
    )
    assert "Adopting the device 'U7 Pro'" in result.stderr
    assert "it is ADOPTING." in result.stderr
    assert posts(api)[-1].endswith("/devices")


@pytest.mark.parametrize(
    ("mac_address", "refusal"),
    [
        ("00:00:5e:00:53:99", "No device pending adoption has the MAC address"),
        ("00:00:5e:00:53:22", "is not one the site may adopt"),
        ("00-00-5e-00-53-21", "A MAC address is six pairs"),
    ],
)
def test_adopt_of_a_device_the_site_cannot_adopt_asks_nothing(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal, mac_address, refusal
):
    result = ucli("devices", "adopt", mac_address)

    assert result.exit_code != 0
    assert refusal in result.stderr
    assert terminal.asked == []
    assert posts(api) == []


def test_restart_asks_first(ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal):
    terminal.confirmations = [True]

    result = ucli("devices", "restart", "Switch")

    assert result.exit_code == 0, result.output
    assert "The device 'Switch' will restart" in result.stderr
    assert posts(api)[-1].endswith("/actions")


def test_remove_needs_the_devices_name_typed(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.answers = ["Switch"]

    result = ucli("devices", "remove", "Switch")

    assert result.exit_code == 0, result.output
    assert "reset to factory defaults" in result.stderr
    assert terminal.asked == ["Type the device's name to remove it"]
    assert [r.method for r in api.requests if r.method != "GET"] == ["DELETE"]


def test_remove_with_another_name_typed_removes_nothing(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.answers = ["switch"]

    result = ucli("devices", "remove", "Switch")

    assert result.exit_code != 0
    assert "That did not match; nothing was changed." in result.stderr
    assert all(request.method == "GET" for request in api.requests)
