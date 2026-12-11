"""``ucli firewall-zones``: what is a firewall zone's own at the command
line; the commands every editable resource shares are tested with networks."""

import json

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import FIREWALL_ZONES, FakeApi
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal

pytestmark = pytest.mark.usefixtures("home")


def test_list_shows_each_zones_networks_and_origin(ucli: Ucli, api: FakeApi, snapshot):
    for wire in FIREWALL_ZONES:
        api.add_firewall_zone(wire)
    assert render_result(ucli("firewall-zones", "list")) == snapshot


def test_create_starts_from_the_only_template_without_asking(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.edits = [
        lambda text: text.replace("name:  # text", "name: printers").replace(
            "networkIds:  # a list of: an ID", "networkIds: []"
        )
    ]
    terminal.confirmations = [True]
    result = ucli("firewall-zones", "create")
    assert result.exit_code == 0, result.output
    assert terminal.asked == ["Apply"]
    assert json.loads(api.requests[-1].content) == {
        "name": "printers",
        "networkIds": [],
    }


def test_edit_of_a_zone_nobody_may_configure_is_refused_before_the_editor(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    api.add_firewall_zone(FIREWALL_ZONES[1])
    result = ucli("firewall-zones", "edit", "External")
    assert result.exit_code != 0
    assert "'External' is system-defined, and cannot be changed" in result.stderr
    assert terminal.edits == []
    assert all(request.method == "GET" for request in api.requests)
