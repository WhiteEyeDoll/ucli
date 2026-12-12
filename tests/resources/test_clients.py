"""Clients: their overviews and details by type, finding one by its MAC
address, and a guest's actions and what they answer."""

import json
from uuid import UUID

import pytest
from pydantic import ValidationError

from tests.support.fake_api import CLIENTS, SITE_ID, FakeApi
from ucli.client import Client
from ucli.resources.clients import (
    AuthorizeGuestAccess,
    Clients,
    GuestAccess,
    GuestAuthorized,
    GuestUnauthorized,
    TeleportClient,
    UnauthorizeGuestAccess,
    VpnClient,
    WiredClient,
    WirelessClient,
)


@pytest.fixture
def clients(client: Client, api: FakeApi) -> Clients:
    for wire in CLIENTS:
        api.add_client(wire)
    return client.clients(SITE_ID)


async def test_a_list_reads_each_client_by_its_type(clients: Clients) -> None:
    listed = await clients.list()

    assert [type(client) for client in listed] == [
        WiredClient,
        WirelessClient,
        WirelessClient,
        VpnClient,
        TeleportClient,
    ]
    assert all(client.unknown_fields() == () for client in listed)
    assert listed[0].access == GuestAccess(type="GUEST", authorized=True)


async def test_a_guests_details_hold_its_authorization(clients: Clients) -> None:
    guest = await clients.get(await clients.resolve("00:00:5e:00:53:50"))

    assert isinstance(guest.access, GuestAccess)
    assert guest.access.authorization is not None
    assert guest.access.authorization.authorization_method == "VOUCHER"
    assert guest.access.authorization.usage is not None


async def test_a_client_is_found_by_its_mac_address(
    clients: Clients, api: FakeApi
) -> None:
    found = await clients.find("00:00:5E:00:53:52")

    assert found.name == "laptop"
    filtered = api.requests[-1].url.params["filter"]
    assert filtered == "macAddress.eq('00:00:5e:00:53:52')"


async def test_authorizing_a_guest_answers_what_it_granted_and_revoked(
    clients: Clients, api: FakeApi
) -> None:
    guest = await clients.resolve("00:00:5e:00:53:50")

    result = await clients.act(
        guest,
        action=AuthorizeGuestAccess(
            action="AUTHORIZE_GUEST_ACCESS",
            time_limit_minutes=60,
            data_usage_limit_mbytes=1024,
        ),
    )

    assert isinstance(result, GuestAuthorized)
    assert result.unknown_fields() == ()
    assert result.granted_authorization.data_usage_limit_mbytes == 1024
    assert result.revoked_authorization is not None
    assert result.revoked_authorization.authorization_method == "VOUCHER"
    [sent] = [request for request in api.requests if request.method == "POST"]
    assert json.loads(sent.content) == {
        "action": "AUTHORIZE_GUEST_ACCESS",
        "timeLimitMinutes": 60,
        "dataUsageLimitMBytes": 1024,
    }


async def test_unauthorizing_a_guest_answers_what_it_revoked(
    clients: Clients,
) -> None:
    guest = await clients.resolve("00:00:5e:00:53:50")

    result = await clients.act(
        guest, action=UnauthorizeGuestAccess(action="UNAUTHORIZE_GUEST_ACCESS")
    )

    assert isinstance(result, GuestUnauthorized)
    assert result.revoked_authorization.voucher_id == UUID(
        "00000000-0000-4000-8000-0000000000e3"
    )


@pytest.mark.parametrize(
    "limits",
    [
        {"time_limit_minutes": 0},
        {"data_usage_limit_mbytes": 1_048_577},
        {"rx_rate_limit_kbps": 1},
        {"tx_rate_limit_kbps": 100_001},
    ],
    ids=["no time", "too much data", "too slow", "too fast"],
)
def test_a_limit_out_of_range_is_refused(limits: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        AuthorizeGuestAccess(action="AUTHORIZE_GUEST_ACCESS", **limits)
