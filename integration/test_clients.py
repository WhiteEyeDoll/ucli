"""Clients against the test server, which has none: the empty list, the
filters it takes, and its refusal of a guest action on a client it does not
have. What a client and an action's answer hold is not checked here."""

from uuid import UUID

import pytest

from integration.server import ServerState
from ucli.client import Client
from ucli.errors import NotFoundError
from ucli.filters import field
from ucli.resources.clients import Clients, UnauthorizeGuestAccess


@pytest.fixture
def clients(client: Client, server: ServerState) -> Clients:
    """The clients of the test server's default site."""
    return client.clients(UUID(server.site_id))


async def test_the_server_lists_no_clients(clients: Clients):
    assert await clients.list() == ()


async def test_the_server_takes_a_filter_by_mac_address_and_access(
    clients: Clients,
):
    where = field("macAddress").eq("00:00:5e:00:53:50") & field("access.type").eq(
        "GUEST"
    )
    assert await clients.list(where=where) == ()
    with pytest.raises(NotFoundError):
        await clients.find("00:00:5e:00:53:50")


async def test_a_guest_action_on_no_such_client_is_refused(clients: Clients):
    with pytest.raises(NotFoundError):
        await clients.act(
            UUID(int=1),
            action=UnauthorizeGuestAccess(action="UNAUTHORIZE_GUEST_ACCESS"),
        )
