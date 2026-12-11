"""Firewall zones: reading and writing one back, finding one by name though
the console's total ignores the filter, and the zones no update may change."""

import json
from uuid import UUID

import pytest

from tests.support.fake_api import FIREWALL_ZONES, SITE_ID, FakeApi, Wire
from ucli.client import Client
from ucli.errors import UnwritableError
from ucli.resources.firewall_zones import FirewallZones, FirewallZoneWrite


@pytest.fixture
def zones(client: Client) -> FirewallZones:
    return client.firewall_zones(SITE_ID)


@pytest.mark.parametrize(
    "wire", [FIREWALL_ZONES[0], FIREWALL_ZONES[2]], ids=["system", "custom"]
)
async def test_a_zone_reads_and_writes_back_unchanged(
    zones: FirewallZones, api: FakeApi, wire: Wire
) -> None:
    zone_id = UUID(api.add_firewall_zone(wire))

    [listed] = await zones.list()
    zone = await zones.get(zone_id)
    after = await zones.update(zone_id, zone.as_write())

    assert listed == zone == after
    assert zone.unknown_fields() == ()
    sent = {key: value for key, value in wire.items() if key != "metadata"}
    assert json.loads(api.requests[-1].content) == sent


async def test_a_zone_is_found_by_name_though_the_total_counts_every_zone(
    zones: FirewallZones, api: FakeApi
) -> None:
    # spec/known-differences.toml: unfiltered-total-count.
    for wire in FIREWALL_ZONES:
        api.add_firewall_zone(wire)

    found = await zones.find("cameras")

    assert found.metadata.origin == "USER_DEFINED"


async def test_a_zone_nobody_may_configure_is_not_updated(
    zones: FirewallZones, api: FakeApi
) -> None:
    # spec/known-differences.toml: unconfigurable-zone-server-error.
    zone_id = UUID(api.add_firewall_zone(FIREWALL_ZONES[1]))
    zone = await zones.get(zone_id)
    write = FirewallZoneWrite(name="External", network_ids=())

    with pytest.raises(UnwritableError, match="'External' is system-defined") as raised:
        await zones.update(zone_id, write)
    with pytest.raises(UnwritableError, match="'External' is system-defined"):
        zone.as_write()

    assert raised.value.code == "not_configurable"
    assert all(request.method == "GET" for request in api.requests)
