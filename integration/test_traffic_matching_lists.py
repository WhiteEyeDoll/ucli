"""Traffic matching lists against the test server: each type created,
changed, and deleted, found by name though the server's total ignores the
filter."""

import json
from collections.abc import Callable
from uuid import UUID

import pytest
from pydantic import TypeAdapter

from integration.server import ServerState
from tests.support.fake_api import TRAFFIC_MATCHING_LISTS
from ucli.client import Client
from ucli.errors import NotFoundError
from ucli.filters import field
from ucli.resources.traffic_matching_lists import (
    TrafficMatchingList,
    TrafficMatchingLists,
    TrafficMatchingListWrite,
)
from ucli.transport import Page, Transport, Trust

WRITE = TypeAdapter(TrafficMatchingListWrite)
PAGE = TypeAdapter(Page[TrafficMatchingList])


@pytest.fixture
def lists(client: Client, server: ServerState) -> TrafficMatchingLists:
    """The traffic matching lists of the test server's default site."""
    return client.traffic_matching_lists(UUID(server.site_id))


@pytest.mark.parametrize(
    "wire", TRAFFIC_MATCHING_LISTS, ids=lambda wire: str(wire["type"])
)
async def test_a_list_of_each_type_is_created_changed_and_deleted(
    lists: TrafficMatchingLists, name: Callable[[str], str], wire: dict[str, object]
):
    wanted = WRITE.validate_json(
        json.dumps({**wire, "name": name(str(wire["type"]).lower())})
    )

    created = await lists.create(wanted)
    assert created.as_write() == wanted
    assert created.unknown_fields() == ()
    assert (await lists.get(created.id)) == created
    # The server's total counts every list: unfiltered-total-count.
    assert (await lists.find(wanted.name)).id == created.id
    assert [
        found.id for found in await lists.list(where=field("name").eq(wanted.name))
    ] == [created.id]

    changed = wanted.model_copy(update={"name": f"{wanted.name}-changed"})
    assert (await lists.update(created.id, changed)).as_write() == changed

    await lists.delete(created.id)
    with pytest.raises(NotFoundError):
        await lists.get(created.id)


async def test_the_total_counts_every_list_whatever_the_filter(
    lists: TrafficMatchingLists, name: Callable[[str], str], server: ServerState
):
    """spec/known-differences.toml: unfiltered-total-count."""
    for wire in TRAFFIC_MATCHING_LISTS[:2]:
        kind = str(wire["type"]).lower()
        await lists.create(
            WRITE.validate_json(json.dumps({**wire, "name": name(kind)}))
        )
    transport = Transport(
        server.url, api_key=server.api_key, tls=Trust(certificate=server.certificate)
    )
    try:
        page = await transport.get(
            f"sites/{server.site_id}/traffic-matching-lists",
            PAGE,
            params={"filter": f"name.eq('{name('none')}')"},
        )
    finally:
        await transport.aclose()
    assert page.data == ()
    assert page.total_count >= 2
