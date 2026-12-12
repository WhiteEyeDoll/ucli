"""Devices: their overviews, details, and latest statistics, filtering by
what they have, adopting, restarting, and removing one, and their ports'
actions."""

import json
from uuid import UUID

import pytest

from tests.support.fake_api import DEVICES, SITE_ID, FakeApi
from ucli.client import Client
from ucli.errors import ApiError, NotFoundError, ResponseError, UcliError
from ucli.filters import field
from ucli.resources.devices import (
    DeviceAdoption,
    DeviceRestart,
    Devices,
    DeviceSummary,
    PortPowerCycle,
)

POWER_CYCLE = PortPowerCycle(action="POWER_CYCLE")


@pytest.fixture
def devices(client: Client, api: FakeApi) -> Devices:
    for wire in DEVICES:
        api.add_device(wire)
    return client.devices(SITE_ID)


async def test_a_list_names_what_each_device_has(devices: Devices) -> None:
    summaries = await devices.list()

    assert [(summary.features, summary.interfaces) for summary in summaries] == [
        ((), ()),
        (("switching",), ("ports",)),
        (("accessPoint",), ("radios",)),
    ]
    assert all(isinstance(summary, DeviceSummary) for summary in summaries)
    assert [summary.unknown_fields() for summary in summaries] == [()] * 3


async def test_a_device_is_read_in_full(devices: Devices) -> None:
    switch = await devices.get(await devices.resolve("Switch"))
    access_point = await devices.get(await devices.resolve("Hall"))

    assert switch.unknown_fields() == access_point.unknown_fields() == ()
    ports = switch.interfaces.ports or ()
    assert [(port.idx, port.poe and port.poe.type) for port in ports] == [
        (1, None),
        (2, 2),
    ]
    assert switch.adopted_at is not None
    assert switch.adopted_at.tzinfo is not None
    radios = access_point.interfaces.radios or ()
    assert [radio.frequency_ghz for radio in radios] == [2.4, 6]
    assert access_point.firmware_version is None


async def test_a_list_is_filtered_by_what_a_device_has(
    devices: Devices, api: FakeApi
) -> None:
    found = await devices.list(where=field("features").contains("switching"))

    assert [summary.name for summary in found] == ["Switch"]
    assert api.requests[-1].url.params["filter"] == "features.contains('switching')"


async def test_a_radio_on_no_band_is_refused(client: Client, api: FakeApi) -> None:
    radio = {
        "wlanStandard": "802.11ax",
        "frequencyGHz": 3,
        "channelWidthMHz": 20,
        "txPowerMode": "AUTO",
    }
    hall = UUID(api.add_device({**DEVICES[2], "interfaces": {"radios": [radio]}}))

    with pytest.raises(ResponseError, match=r"interfaces\.radios\[0\]\.frequencyGHz"):
        await client.devices(SITE_ID).get(hall)


async def test_a_devices_latest_statistics_are_read(devices: Devices) -> None:
    latest = await devices.statistics(await devices.resolve("Hall"))

    assert latest.unknown_fields() == ()
    assert latest.load_average_1_min == 0.12
    assert latest.last_heartbeat_at is not None
    assert latest.last_heartbeat_at.tzinfo is not None
    radios = latest.interfaces.radios or ()
    assert [(radio.frequency_ghz, radio.tx_retries_pct) for radio in radios] == [
        (2.4, 1.5),
        (5, None),
    ]


async def test_no_statistics_are_read_of_a_device_not_adopted(
    devices: Devices,
) -> None:
    with pytest.raises(NotFoundError):
        await devices.statistics(UUID(int=1))


async def test_a_port_is_power_cycled(devices: Devices, api: FakeApi) -> None:
    switch = await devices.resolve("Switch")

    await devices.port_action(switch, 2, action=POWER_CYCLE)

    [sent] = [request for request in api.requests if request.method == "POST"]
    assert sent.url.path.endswith(f"/devices/{switch}/interfaces/ports/2/actions")
    assert json.loads(sent.content) == {"action": "POWER_CYCLE"}


@pytest.mark.parametrize(
    ("device", "port", "refused"),
    [
        ("Switch", 1, ApiError),
        ("Switch", 9, NotFoundError),
        ("Hall", 1, NotFoundError),
    ],
    ids=["no PoE", "no such port", "no ports"],
)
async def test_the_console_refuses_a_port_that_cannot_power_cycle(
    devices: Devices, device: str, port: int, refused: type[UcliError]
) -> None:
    with pytest.raises(refused):
        await devices.port_action(
            await devices.resolve(device), port, action=POWER_CYCLE
        )


async def test_an_adopted_device_leaves_the_pending_ones(
    client: Client, devices: Devices
) -> None:
    pending = await client.pending_devices.find("00:00:5E:00:53:21", site_id=SITE_ID)

    adopted = await devices.adopt(
        DeviceAdoption(mac_address=pending.mac_address, ignore_device_limit=False)
    )

    assert (adopted.mac_address, adopted.name, adopted.state) == (
        pending.mac_address,
        "U7 Pro",
        "ADOPTING",
    )
    assert adopted.unknown_fields() == ()
    assert await devices.get(adopted.id) == adopted
    with pytest.raises(NotFoundError, match="No device pending adoption"):
        await client.pending_devices.find(pending.mac_address, site_id=SITE_ID)


async def test_a_device_another_site_is_to_adopt_is_not_found(client: Client) -> None:
    with pytest.raises(NotFoundError, match="not one the site may adopt"):
        await client.pending_devices.find("00:00:5e:00:53:22", site_id=SITE_ID)


async def test_the_console_refuses_to_adopt_a_device_it_does_not_know(
    devices: Devices,
) -> None:
    with pytest.raises(ApiError) as raised:
        await devices.adopt(
            DeviceAdoption(mac_address="00:00:5e:00:53:99", ignore_device_limit=False)
        )

    assert raised.value.api_code == "api.device.adoption.unknown-device"


async def test_a_device_is_restarted_and_removed(
    devices: Devices, api: FakeApi
) -> None:
    switch = await devices.resolve("Switch")

    await devices.act(switch, action=DeviceRestart(action="RESTART"))
    await devices.remove(switch)

    sent = [(r.method, r.content) for r in api.requests if r.method != "GET"]
    assert sent == [("POST", b'{"action":"RESTART"}'), ("DELETE", b"")]
    with pytest.raises(NotFoundError):
        await devices.get(switch)
