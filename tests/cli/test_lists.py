"""The commands of the lists that have no get, from ``ucli countries`` to
``ucli wans``: each lists, and takes a filter where its list can."""

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import LISTED, FakeApi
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
