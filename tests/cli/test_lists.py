"""The commands of the read-only lists, from ``ucli countries`` to ``ucli
switch-stacks``: each lists, and takes a filter where its list can; a LAG
is got by its ID alone."""

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import DEVICES, LISTED, SWITCH_IDS, FakeApi
from tests.support.snapshots import render_result

pytestmark = pytest.mark.usefixtures("home")

COMMANDS = [
    ("countries", None),
    ("dpi-applications", None),
    ("dpi-categories", None),
    ("device-tags", "device-tags"),
    ("radius-profiles", "radius/profiles"),
    ("vpn-servers", "vpn/servers"),
    ("site-to-site-vpn-tunnels", "vpn/site-to-site-tunnels"),
    ("wans", "wans"),
    ("pending-devices", None),
    ("lags", "switching/lags"),
    ("mc-lag-domains", "switching/mc-lag-domains"),
    ("switch-stacks", "switching/switch-stacks"),
]


@pytest.mark.parametrize(("command", "path"), COMMANDS, ids=[c for c, _ in COMMANDS])
def test_list_shows_each_entry(
    ucli: Ucli, api: FakeApi, snapshot, command: str, path: str | None
):
    if path is not None:
        for wire in LISTED[path]:
            api.add_listed(path, wire)
    assert render_result(ucli(command, "list")) == snapshot


def test_a_filter_narrows_a_console_list(ucli: Ucli):
    result = ucli("countries", "list", "--filter", "code.eq('SE')")
    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines()[1:] == ["SE    Sweden"]


def test_a_list_that_cannot_be_filtered_says_so(ucli: Ucli, api: FakeApi):
    result = ucli("wans", "list", "--filter", "name.eq('Internet 1')")
    assert result.exit_code != 0
    assert "This list cannot be filtered." in result.stderr
    assert not any(request.url.path.endswith("/wans") for request in api.requests)


def test_a_lag_row_names_its_switches(ucli: Ucli, api: FakeApi):
    api.add_device({**DEVICES[1], "id": SWITCH_IDS[0]})
    for wire in LISTED["switching/lags"][:2]:
        api.add_listed("switching/lags", wire)

    result = ucli("lags", "list")

    assert result.exit_code == 0, result.output
    local, multi_chassis = result.stdout.splitlines()[1:]
    assert "Switch: 1,2" in local
    assert f"Switch: 3; {SWITCH_IDS[1]}: 3" in multi_chassis


def test_a_lag_is_got_by_its_id(ucli: Ucli, api: FakeApi, snapshot):
    lag_id = api.add_listed("switching/lags", LISTED["switching/lags"][2])
    assert render_result(ucli("lags", "get", lag_id)) == snapshot


def test_a_lag_is_not_got_by_a_name(ucli: Ucli):
    result = ucli("lags", "get", "uplink")
    assert result.exit_code != 0
    assert "A LAG has no name: give its ID, not 'uplink'." in result.stderr


def test_an_mc_lag_domain_is_got_by_its_name(ucli: Ucli, api: FakeApi, snapshot):
    api.add_listed("switching/mc-lag-domains", LISTED["switching/mc-lag-domains"][0])
    assert render_result(ucli("mc-lag-domains", "get", "core")) == snapshot
