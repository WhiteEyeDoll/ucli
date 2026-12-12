"""Devices: their overviews, details, and latest statistics, and filtering
by what they have."""

from uuid import UUID

import pytest

from tests.support.fake_api import DEVICES, SITE_ID, FakeApi
from ucli.client import Client
from ucli.errors import NotFoundError, ResponseError
from ucli.filters import field
from ucli.resources.devices import Devices, DeviceSummary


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
