"""``ucli clients``: reading what is connected to a site, a client named by
its MAC address, and a guest authorized or unauthorized, confirmed."""

import json

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import CLIENTS, FakeApi
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal

pytestmark = pytest.mark.usefixtures("home")

GUEST = "00:00:5e:00:53:50"


@pytest.fixture(autouse=True)
def connected(api: FakeApi) -> None:
    for wire in CLIENTS:
        api.add_client(wire)


def posts(api: FakeApi) -> list[object]:
    return [json.loads(r.content) for r in api.requests if r.method == "POST"]


def test_list(ucli: Ucli, snapshot):
    assert render_result(ucli("clients", "list")) == snapshot


def test_get_by_mac_address(ucli: Ucli, snapshot):
    assert render_result(ucli("clients", "get", GUEST)) == snapshot


def test_authorize_guest_shows_what_it_granted_and_revoked(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal, snapshot
):
    terminal.confirmations = [True]

    result = ucli(
        "clients",
        "authorize-guest",
        GUEST,
        "--time-limit-minutes",
        "60",
        "--rx-rate-limit-kbps",
        "5000",
    )

    assert render_result(result) == snapshot
    assert posts(api) == [
        {
            "action": "AUTHORIZE_GUEST_ACCESS",
            "timeLimitMinutes": 60,
            "rxRateLimitKbps": 5000,
        }
    ]


def test_a_limit_out_of_range_is_refused_before_connecting(ucli: Ucli, api: FakeApi):
    result = ucli("clients", "authorize-guest", GUEST, "--tx-rate-limit-kbps", "1")

    assert result.exit_code == 2
    assert "tx_rate_limit_kbps: Input should be greater than or equal to 2" in (
        result.stderr
    )
    assert api.requests == []


def test_unauthorize_guest_declined_sends_nothing(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.confirmations = [False]

    result = ucli("clients", "unauthorize-guest", GUEST)

    assert result.exit_code != 0
    assert "will lose its guest authorization and be disconnected" in result.stderr
    assert posts(api) == []
