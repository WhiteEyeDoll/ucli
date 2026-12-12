"""``ucli traffic-matching-lists``: what is a traffic matching list's own at
the command line; the commands every editable resource shares are tested
with networks."""

import json

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import TRAFFIC_MATCHING_LISTS, FakeApi
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal

pytestmark = pytest.mark.usefixtures("home")


def test_list_shows_what_each_holds(ucli: Ucli, api: FakeApi, snapshot):
    for wire in TRAFFIC_MATCHING_LISTS:
        api.add_traffic_matching_list(wire)
    assert render_result(ucli("traffic-matching-lists", "list")) == snapshot


def test_edit_by_name_though_the_total_counts_every_list(ucli: Ucli, api: FakeApi):
    for wire in TRAFFIC_MATCHING_LISTS:
        api.add_traffic_matching_list(wire)
    result = ucli(
        "traffic-matching-lists", "edit", "web", "--set", "name=https", "--no-confirm"
    )
    assert result.exit_code == 0, result.output
    assert json.loads(api.requests[-1].content)["name"] == "https"


def test_create_in_the_editor_from_the_template_of_a_type(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.answers = ["ports"]
    terminal.edits = [
        lambda text: text.replace("name:  # text", "name: dns").replace(
            "items:  # a list of: an object whose type is one of PORT_NUMBER, "
            "PORT_NUMBER_RANGE",
            "items: [{type: PORT_NUMBER, value: 53}]",
        )
    ]
    terminal.confirmations = [True]
    result = ucli("traffic-matching-lists", "create")
    assert result.exit_code == 0, result.output
    assert terminal.asked == ["Type (PORTS, IPV4_ADDRESSES, IPV6_ADDRESSES)", "Apply"]
    assert json.loads(api.requests[-1].content) == {
        "type": "PORTS",
        "name": "dns",
        "items": [{"type": "PORT_NUMBER", "value": 53}],
    }


def test_delete_asks_for_the_name(ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal):
    list_id = api.add_traffic_matching_list(TRAFFIC_MATCHING_LISTS[0])
    terminal.answers = ["web"]
    result = ucli("traffic-matching-lists", "delete", "web")
    assert result.exit_code == 0, result.output
    assert f"The traffic matching list 'web' ({list_id}) will be deleted." in (
        result.stderr
    )
    assert terminal.asked == ["Type the traffic matching list's name to delete it"]
    assert api.requests[-1].method == "DELETE"
