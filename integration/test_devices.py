"""Devices against the test server: the emulated gateway and switch it
adopted, read through the models with their latest statistics, filtered by
what they have, and the refusals of a power cycle of a port that has no
PoE; the emulated switch has none, so no power cycle is sent that would
succeed."""

import asyncio
from uuid import UUID

import pytest

from integration.server import ServerState
from ucli.client import Client
from ucli.errors import ApiError, NotFoundError, UcliError
from ucli.filters import field
from ucli.resources.devices import Devices, PortPowerCycle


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


@pytest.mark.parametrize(
    ("device", "port", "code"),
    [
        ("switch", 1, "api.device.port.poe-not-supported"),
        ("switch", 99, "api.device.port.not-exists"),
        ("gateway", 1, "api.device.has-no-ports"),
    ],
    ids=["no PoE", "no such port", "no ports"],
)
async def test_the_server_refuses_to_power_cycle_a_port_without_poe(
    devices: Devices, server: ServerState, device: str, port: int, code: str
):
    device_id = UUID(getattr(server, f"{device}_id"))

    refused = await _refusal(devices, device_id, port)

    assert f"({code})" in str(refused)


async def _refusal(devices: Devices, device_id: UUID, port: int) -> UcliError:
    """The server's refusal of a power cycle of ``port`` of the device
    ``device_id``, once it no longer refuses for the device's state. A test
    that changes a switch network has the server provision the switch again,
    and until that ends the server refuses a port action whatever the port,
    even just after the device is listed online
    (spec/known-differences.toml: port-action-needs-online-device)."""
    cycle = PortPowerCycle(action="POWER_CYCLE")
    async with asyncio.timeout(120):
        while True:
            try:
                await devices.port_action(device_id, port, action=cycle)
            except (ApiError, NotFoundError) as error:
                if "(api.device.invalid-state)" not in str(error):
                    return error
            await asyncio.sleep(2)
