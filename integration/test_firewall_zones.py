"""Firewall zones against the test server: a custom zone created, changed,
and deleted; a gateway network moved between zones; and the system-defined
zones no update may change."""

from collections.abc import Callable
from uuid import UUID

import pytest
from pydantic import TypeAdapter

from integration.server import ServerState
from integration.test_api import written
from ucli.errors import ApiError, NotFoundError, UnwritableError
from ucli.filters import field
from ucli.resources.firewall_zones import (
    FirewallZone,
    FirewallZones,
    FirewallZoneWrite,
)
from ucli.resources.networks import GatewayNetwork, Networks
from ucli.transport import Transport, Trust


async def test_a_custom_zone_is_created_changed_and_deleted(
    zones: FirewallZones, name: Callable[[str], str]
):
    wanted = FirewallZoneWrite(name=name("zone"), network_ids=())

    created = await zones.create(wanted)
    assert created.as_write() == wanted
    assert created.unknown_fields() == ()
    assert created.metadata.origin == "USER_DEFINED"
    # The server's total counts every zone: unfiltered-total-count.
    assert (await zones.find(wanted.name)).id == created.id

    changed = wanted.model_copy(update={"name": name("zone-changed")})
    assert (await zones.update(created.id, changed)).as_write() == changed

    await zones.delete(created.id)
    with pytest.raises(NotFoundError):
        await zones.get(created.id)


async def test_a_network_is_in_one_zone_and_goes_back_to_internal(
    zones: FirewallZones,
    networks: Networks,
    name: Callable[[str], str],
    server: ServerState,
    internal_zone: UUID,
):
    network = await networks.create(
        written("GATEWAY", name("zoned"), server, zone_id=internal_zone)
    )
    zone = await zones.create(
        FirewallZoneWrite(name=name("zone"), network_ids=(network.id,))
    )

    assert network.id not in (await zones.get(internal_zone)).network_ids
    moved = await networks.get(network.id)
    assert isinstance(moved, GatewayNetwork)
    assert moved.zone_id == zone.id

    await zones.delete(zone.id)
    assert network.id in (await zones.get(internal_zone)).network_ids
    await networks.delete(network.id)


async def test_a_zone_nobody_may_configure_fails_on_the_server(
    zones: FirewallZones, server: ServerState
):
    """spec/known-differences.toml: unconfigurable-zone-server-error."""
    [gateway] = await zones.list(
        where=field("name").eq("Gateway")
        & field("metadata.origin").eq("SYSTEM_DEFINED")
    )
    assert gateway.metadata.configurable is False
    with pytest.raises(UnwritableError):
        gateway.as_write()

    transport = Transport(
        server.url, api_key=server.api_key, tls=Trust(certificate=server.certificate)
    )
    unchanged = FirewallZoneWrite(name=gateway.name, network_ids=gateway.network_ids)
    try:
        with pytest.raises(ApiError) as raised:
            await transport.send(
                "PUT",
                f"sites/{server.site_id}/firewall/zones/{gateway.id}",
                body=unchanged,
                parsed=TypeAdapter(FirewallZone),
            )
    finally:
        await transport.aclose()
    assert raised.value.status == 500
