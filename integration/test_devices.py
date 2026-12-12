"""Devices against the test server: the emulated gateway and switch it
adopted, read through the models with their latest statistics, and filtered
by what they have."""

from uuid import UUID

import pytest

from integration.server import ServerState
from ucli.client import Client
from ucli.filters import field
from ucli.resources.devices import Devices


@pytest.fixture
def devices(client: Client, server: ServerState) -> Devices:
    """The devices of the test server's default site."""
    return client.devices(UUID(server.site_id))


async def test_the_adopted_devices_read_in_full(devices: Devices, server: ServerState):
    summaries = await devices.list()
    assert {str(summary.id) for summary in summaries} == {
        server.gateway_id,
        server.switch_id,
    }
    assert [summary.unknown_fields() for summary in summaries] == [()] * 2
    for summary in summaries:
        device = await devices.get(summary.id)
        assert device.unknown_fields() == ()
        assert (device.name, device.mac_address) == (
            summary.name,
            summary.mac_address,
        )
    switch = await devices.get(UUID(server.switch_id))
    assert switch.features.switching is not None
    assert switch.interfaces.ports


async def test_devices_are_filtered_by_what_they_have(
    devices: Devices, server: ServerState
):
    switching = await devices.list(where=field("features").contains("switching"))
    assert [str(device.id) for device in switching] == [server.switch_id]
    portless = await devices.list(where=field("interfaces").is_empty())
    assert [str(device.id) for device in portless] == [server.gateway_id]


async def test_the_adopted_devices_latest_statistics_read(
    devices: Devices, server: ServerState
):
    gateway = await devices.statistics(UUID(server.gateway_id))
    switch = await devices.statistics(UUID(server.switch_id))

    assert gateway.unknown_fields() == switch.unknown_fields() == ()
    assert gateway.uptime_sec is not None
    assert gateway.last_heartbeat_at is not None
    assert gateway.uplink is not None
    assert gateway.uplink.tx_rate_bps is not None
