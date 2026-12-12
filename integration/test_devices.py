"""Devices against the test server: the emulated gateway and switch it
adopted, read through the models with their latest statistics, filtered by
what they have; the switch restarted, removed, and adopted again; and the
refusals of a power cycle of a port that has no PoE; the emulated switch has
none, so no power cycle is sent that would succeed."""

import asyncio
from collections.abc import Callable
from uuid import UUID

import pytest

from integration.server import ServerState
from ucli.client import Client
from ucli.errors import ApiError, NotFoundError, UcliError
from ucli.filters import field
from ucli.resources.devices import (
    DeviceAdoption,
    DeviceRestart,
    Devices,
    PendingDevice,
    PendingDevices,
    PortPowerCycle,
)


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


async def test_the_switch_is_restarted_removed_and_adopted_again(
    client: Client, devices: Devices, server: ServerState
):
    switch = await devices.get(UUID(server.switch_id))
    try:
        await devices.act(switch.id, action=DeviceRestart(action="RESTART"))
        await _until(lambda state: state != "ONLINE", devices, switch.id)
        await _until(lambda state: state == "ONLINE", devices, switch.id)

        await devices.remove(switch.id)
        pending = await _pending(client.pending_devices, switch.mac_address)
        adopted = await devices.adopt(
            DeviceAdoption(mac_address=switch.mac_address, ignore_device_limit=False)
        )
    finally:
        await _adopted(client, devices, switch.mac_address)
        await _until(lambda state: state == "ONLINE", devices, switch.id)

    assert pending.unknown_fields() == ()
    assert pending.state == "PENDING_ADOPTION"
    assert adopted.unknown_fields() == ()
    assert adopted.id == switch.id


async def _until(
    reached: Callable[[str], bool], devices: Devices, device_id: UUID
) -> None:
    """Wait until the state of the device ``device_id`` is ``reached``; the
    emulated switch takes about 20 s to restart and 30 s to be adopted."""
    async with asyncio.timeout(180):
        # No event signals the server's state, so it is polled.
        while not reached((await devices.get(device_id)).state):  # noqa: ASYNC110
            await asyncio.sleep(2)


async def _pending(pending: PendingDevices, mac_address: str) -> PendingDevice:
    """The device ``mac_address`` once it is pending adoption, which a
    removed device is after its reset, about 12 s."""
    async with asyncio.timeout(120):
        while True:
            try:
                return await pending.find(mac_address)
            except NotFoundError:
                await asyncio.sleep(2)


async def _adopted(client: Client, devices: Devices, mac_address: str) -> None:
    """Adopt the device ``mac_address`` again if a failed test left it
    removed, so the tests after it find it as ``up`` left it."""
    adopted = await devices.list(where=field("macAddress").eq(mac_address))
    if adopted:
        return
    await _pending(client.pending_devices, mac_address)
    await devices.adopt(
        DeviceAdoption(mac_address=mac_address, ignore_device_limit=False)
    )
