"""``ucli acl-rules``: what is an ACL rule's own at the command line, its
columns and ``move``; the commands every editable resource shares are tested
with networks."""

import json

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import ACL_RULES, FakeApi
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal

pytestmark = pytest.mark.usefixtures("home")

NETWORK = "00000000-0000-4000-8000-0000000000c1"


@pytest.fixture
def ids(api: FakeApi) -> list[str]:
    """The sample rules' IDs, in the order they apply."""
    return [api.add_acl_rule(wire) for wire in ACL_RULES]


@pytest.mark.usefixtures("ids")
def test_list_shows_what_each_matches(ucli: Ucli, snapshot):
    assert render_result(ucli("acl-rules", "list")) == snapshot


def test_create_in_the_editor_from_the_template_of_a_type(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    filled = {
        "name:  # text": "name: printers",
        "action:  # one of ALLOW, BLOCK": "action: ALLOW",
        "enabled:  # true or false": "enabled: true",
        "networkIdFilter:  # an ID": f"networkIdFilter: {NETWORK}",
    }

    def fill(text: str) -> str:
        for blank, value in filled.items():
            text = text.replace(blank, value)
        return text

    terminal.answers = ["mac"]
    terminal.edits = [fill]
    terminal.confirmations = [True]
    result = ucli("acl-rules", "create")
    assert result.exit_code == 0, result.output
    assert terminal.asked == ["Type (IPV4, MAC)", "Apply"]
    assert json.loads(api.requests[-1].content) == {
        "type": "MAC",
        "name": "printers",
        "action": "ALLOW",
        "enabled": True,
        "networkIdFilter": NETWORK,
    }


def test_move_shows_the_order_it_will_make(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal, ids: list[str]
):
    terminal.confirmations = [True]
    result = ucli("acl-rules", "move", "camera", "--before", "guests to servers")
    assert result.exit_code == 0, result.output
    assert f"-camera ({ids[2]})" in result.stderr
    assert f"+camera ({ids[2]})" in result.stderr
    assert terminal.asked == ["Apply"]
    request = api.requests[-2]
    assert (request.method, request.url.path.rsplit("/", 1)[1]) == ("PUT", "ordering")
    assert json.loads(request.content) == {
        "orderedAclRuleIds": [ids[2], ids[0], ids[1]]
    }
    assert [line.split()[1] for line in result.stdout.splitlines()[1:]] == [
        "camera",
        "guests",
        "allow",
    ]


@pytest.mark.usefixtures("ids")
def test_move_to_where_it_is_sends_nothing(ucli: Ucli, api: FakeApi):
    result = ucli("acl-rules", "move", "allow all", "--after", "guests to servers")
    assert result.exit_code == 0, result.output
    assert "already is there; nothing was sent" in result.stderr
    assert all(request.method == "GET" for request in api.requests)


@pytest.mark.parametrize(
    "options",
    [[], ["--before", "camera", "--after", "camera"]],
    ids=["neither", "both"],
)
@pytest.mark.usefixtures("ids")
def test_move_takes_one_side(ucli: Ucli, api: FakeApi, options: list[str]):
    result = ucli("acl-rules", "move", "allow all", *options, "--no-confirm")
    assert result.exit_code != 0
    assert "Give either --before or --after." in result.stderr
    assert api.requests == []
