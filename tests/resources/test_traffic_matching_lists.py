"""Traffic matching lists: their models by type, finding one by name though
the console's total ignores the filter, and the ranges a write refuses."""

import json
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from tests.support.fake_api import SITE_ID, TRAFFIC_MATCHING_LISTS, FakeApi, Wire
from ucli.client import Client
from ucli.resources.traffic_matching_lists import (
    PortList,
    TrafficMatchingLists,
    TrafficMatchingListWrite,
)

WRITE = TypeAdapter(TrafficMatchingListWrite)


@pytest.fixture
def lists(client: Client) -> TrafficMatchingLists:
    return client.traffic_matching_lists(SITE_ID)


@pytest.mark.parametrize(
    "wire", TRAFFIC_MATCHING_LISTS, ids=lambda wire: str(wire["type"])
)
async def test_each_type_reads_and_writes_back_unchanged(
    lists: TrafficMatchingLists, api: FakeApi, wire: Wire
) -> None:
    list_id = UUID(api.add_traffic_matching_list(wire))

    [listed] = await lists.list()
    matching = await lists.get(list_id)
    after = await lists.update(list_id, matching.as_write())

    assert listed == matching == after
    assert matching.unknown_fields() == ()
    assert json.loads(api.requests[-1].content) == wire


async def test_a_list_is_found_by_name_though_the_total_counts_every_list(
    lists: TrafficMatchingLists, api: FakeApi
) -> None:
    # spec/known-differences.toml: unfiltered-total-count.
    for wire in TRAFFIC_MATCHING_LISTS:
        api.add_traffic_matching_list(wire)

    found = await lists.find("web")

    assert found.name == "web"
    assert api.requests[-1].url.params["filter"] == "name.eq('web')"


def range_of(start: object, stop: object, *, kind: str) -> Wire:
    if kind == "PORTS":
        return {"type": "PORT_NUMBER_RANGE", "start": start, "stop": stop}
    return {"type": "IP_ADDRESS_RANGE", "start": start, "stop": stop}


@pytest.mark.parametrize(
    ("kind", "start", "stop"),
    [
        ("PORTS", 8080, 8000),
        ("PORTS", 80, 80),
        ("IPV4_ADDRESSES", "192.0.2.20", "192.0.2.10"),
        ("IPV4_ADDRESSES", "192.0.2.10", "192.0.2.10"),
    ],
)
def test_a_write_refuses_a_range_that_does_not_rise(
    kind: str, start: object, stop: object
) -> None:
    # spec/known-differences.toml: ipv4-range-server-error.
    wire = {"type": kind, "name": "x", "items": [range_of(start, stop, kind=kind)]}

    with pytest.raises(ValidationError, match=r"items\[0\]: a range's stop"):
        WRITE.validate_json(json.dumps(wire))


async def test_a_range_the_console_holds_reads_whatever_its_order(
    lists: TrafficMatchingLists, api: FakeApi
) -> None:
    wire: Wire = {
        "type": "PORTS",
        "name": "x",
        "items": [range_of(80, 80, kind="PORTS")],
    }

    read = await lists.get(UUID(api.add_traffic_matching_list(wire)))

    assert isinstance(read, PortList)


@pytest.mark.parametrize(
    "item",
    [
        {"type": "SUBNET", "value": "198.51.100.7/24"},
        {"type": "IP_ADDRESS", "value": "2001:db8::1"},
    ],
)
def test_a_write_refuses_what_the_api_would(item: Wire) -> None:
    wire = {"type": "IPV4_ADDRESSES", "name": "x", "items": [item]}

    with pytest.raises(ValidationError):
        WRITE.validate_json(json.dumps(wire))
