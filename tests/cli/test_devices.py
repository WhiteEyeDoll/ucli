"""``ucli devices``: reading the devices a site has adopted, and their latest
statistics."""

import json

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import DEVICE_STATISTICS, DEVICES, FakeApi
from tests.support.snapshots import render_result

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
