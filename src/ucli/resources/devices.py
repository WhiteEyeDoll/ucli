"""Devices: the UniFi devices a site has adopted, such as its gateway,
switches, and access points.

A list shows each device's overview, a ``DeviceSummary``, whose ``features``
and ``interfaces`` name what it has; a get shows its details, a ``Device``,
with its ports and radios; and its latest statistics, a ``DeviceStatistics``.
A device pending adoption is adopted by its MAC address, a
``DeviceAdoption``; an adopted one is removed, which resets it to factory
defaults if it is online, or restarted, a ``DeviceRestart``. A port takes an
action: a PoE power cycle, ``PortPowerCycle``, its only one.

The devices pending adoption are the console's, not a site's: a
``PendingDevice`` has no ID until a site adopts it, and its MAC address tells
it apart.
"""

from ipaddress import IPv4Address, IPv6Address
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, Field, TypeAdapter

from ucli.errors import NotFoundError
from ucli.filters import (
    EMPTINESS,
    EQUALITY,
    LIKE,
    MEMBERSHIP,
    ORDER,
    PRESENCE,
    SAME,
    Filterable,
    FilterProperty,
    field,
)
from ucli.models import Entry, Item, Metadata, Payload, ResourceId, SetOf, WriteModel
from ucli.resources.listing import BY_ID, BY_NAME, Detailed, Endpoint, Listing
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type DeviceId = UUID

type MacAddress = Annotated[str, Field(pattern=r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$")]
"""A MAC address, as six pairs of hexadecimal digits apart by colons."""

type DeviceState = Literal[
    "ONLINE",
    "OFFLINE",
    "PENDING_ADOPTION",
    "UPDATING",
    "GETTING_READY",
    "ADOPTING",
    "DELETING",
    "CONNECTION_INTERRUPTED",
    "ISOLATED",
    "U5G_INCORRECT_TOPOLOGY",
]

RADIO_FREQUENCIES = frozenset({0.9, 2.4, 5, 6, 60})
"""The bands a radio can use, in GHz."""


def _a_band(frequency: float) -> float:
    if frequency not in RADIO_FREQUENCIES:
        raise ValueError(f"not a band: one of {sorted(RADIO_FREQUENCIES)} GHz")
    return frequency


# A literal cannot hold a decimal number, such as 2.4, so the band is checked
# against the specification's values instead.
type RadioFrequency = Annotated[int | float, AfterValidator(_a_band)]


type DeviceFeature = Literal["switching", "accessPoint", "gateway"]


class _Hardware(Payload):
    """What the console shows of any device it knows, adopted or not."""

    mac_address: MacAddress
    ip_address: IPv4Address | IPv6Address
    model: str
    state: DeviceState
    supported: bool
    """Whether this Network application supports the device."""
    firmware_version: str | None = None
    firmware_updatable: bool
    """Whether newer firmware is available for the device."""


class _Device(_Hardware, Item):
    """What a list and a get both show of an adopted device."""

    id: DeviceId
    name: str


class PendingDevice(_Hardware, Entry):
    """A device waiting for a site to adopt it."""

    features: SetOf[DeviceFeature]
    """What the device does."""
    adoption_target_site_ids: SetOf[SiteId]
    """The IDs of the sites that may adopt the device."""

    def key(self) -> str:
        return self.mac_address


class DeviceSummary(_Device):
    """A device as a list shows it."""

    features: tuple[DeviceFeature, ...]
    """What the device does."""
    interfaces: tuple[Literal["ports", "radios"], ...]
    """What physical interfaces the device has."""


class Lag(Payload):
    """Ports a switch aggregates into one link."""

    id: ResourceId
    metadata: Metadata
    port_idxs: tuple[int, ...] = Field(min_length=1)


class SwitchingFeature(Payload):
    lags: tuple[Lag, ...]


class AccessPointFeature(Payload):
    """That the device is an access point; the API tells nothing more."""


class DeviceFeatures(Payload):
    access_point: AccessPointFeature | None = None
    switching: SwitchingFeature | None = None


class PortPoe(Payload):
    """Power over Ethernet on a port."""

    enabled: bool
    standard: Literal["802.3af", "802.3at", "802.3bt"]
    state: Literal["UP", "DOWN", "LIMITED", "UNKNOWN"]
    """Whether the port supplies power now."""
    # A number, though the specification lists the values as strings:
    # spec/known-differences.toml, poe-type-as-strings.
    type: Literal[1, 2, 3, 4]


class Port(Payload):
    idx: int = Field(ge=1)
    """The port's number on the device."""
    state: Literal["UP", "DOWN", "UNKNOWN"]
    connector: Literal["RJ45", "SFP", "SFPPLUS", "SFP28", "QSFP28"]
    max_speed_mbps: int
    speed_mbps: int | None = None
    """The speed of the port's link now."""
    poe: PortPoe | None = None


class Radio(Payload):
    wlan_standard: Literal[
        "802.11a",
        "802.11b",
        "802.11g",
        "802.11n",
        "802.11ac",
        "802.11ax",
        "802.11be",
        "802.11ah",
    ]
    frequency_ghz: RadioFrequency = Field(alias="frequencyGHz")
    channel_width_mhz: int = Field(alias="channelWidthMHz")
    channel: int | None = None
    tx_power_mode: Literal["AUTO", "LOW", "MEDIUM", "HIGH", "CUSTOM", "DISABLED"]


class DeviceInterfaces(Payload):
    ports: tuple[Port, ...] | None = None
    radios: tuple[Radio, ...] | None = None


class DeviceUplink(Payload):
    """The device's connection to the device it hangs off."""

    device_id: DeviceId


class Device(_Device):
    """A device in full."""

    configuration_id: str
    adopted_at: AwareDatetime | None = None
    provisioned_at: AwareDatetime | None = None
    features: DeviceFeatures
    interfaces: DeviceInterfaces
    uplink: DeviceUplink | None = None


class UplinkStatistics(Payload):
    """What a device's uplink carries, by the latest statistics."""

    tx_rate_bps: int | None = None
    rx_rate_bps: int | None = None


class RadioStatistics(Payload):
    """A radio's latest statistics."""

    frequency_ghz: RadioFrequency = Field(alias="frequencyGHz")
    tx_retries_pct: float | None = None


class InterfaceStatistics(Payload):
    """The latest statistics of a device's physical interfaces."""

    radios: tuple[RadioStatistics, ...] | None = None


class DeviceStatistics(Payload):
    """A device's latest statistics, as of its last heartbeat; what a
    device does not report is absent."""

    uptime_sec: int | None = None
    last_heartbeat_at: AwareDatetime | None = None
    next_heartbeat_at: AwareDatetime | None = None
    load_average_1_min: float | None = None
    load_average_5_min: float | None = None
    load_average_15_min: float | None = None
    cpu_utilization_pct: float | None = None
    memory_utilization_pct: float | None = None
    uplink: UplinkStatistics | None = None
    interfaces: InterfaceStatistics


class DeviceAdoption(WriteModel):
    """A device pending adoption, for a site to adopt."""

    mac_address: MacAddress
    """The MAC address of the device to adopt."""
    ignore_device_limit: bool
    """Whether to adopt the device even if the site has as many devices as
    it may."""


class DeviceRestart(WriteModel):
    """Restart a device."""

    action: Literal["RESTART"]


class PortPowerCycle(WriteModel):
    """Cut a port's PoE power and restore it, which restarts what the port
    powers."""

    action: Literal["POWER_CYCLE"]


_HARDWARE_FILTERS = (
    FilterProperty(name="macAddress", type="STRING", functions=EQUALITY),
    FilterProperty(name="ipAddress", type="STRING", functions=EQUALITY),
    FilterProperty(name="model", type="STRING", functions=EQUALITY),
    FilterProperty(name="state", type="STRING", functions=EQUALITY),
    FilterProperty(name="supported", type="BOOLEAN", functions=SAME),
    FilterProperty(
        name="firmwareVersion",
        type="STRING",
        functions=PRESENCE | EQUALITY | ORDER | LIKE,
    ),
    FilterProperty(name="firmwareUpdatable", type="BOOLEAN", functions=SAME),
    FilterProperty(
        name="features", type="SET(STRING)", functions=MEMBERSHIP | EMPTINESS
    ),
)

DEVICE_FILTERS = Filterable(
    properties=(
        BY_ID,
        BY_NAME,
        *_HARDWARE_FILTERS,
        FilterProperty(
            name="interfaces", type="SET(STRING)", functions=MEMBERSHIP | EMPTINESS
        ),
    )
)

PENDING_DEVICE_FILTERS = Filterable(properties=_HARDWARE_FILTERS)

_PAGE = TypeAdapter(Page[DeviceSummary])
_DEVICE = TypeAdapter(Device)
_STATISTICS = TypeAdapter(DeviceStatistics)


class Devices(Detailed[DeviceSummary, Device]):
    """The devices the site ``site_id`` has adopted."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/devices", filters=DEVICE_FILTERS, noun="device"
            ),
            page=_PAGE,
            details=_DEVICE,
        )

    async def adopt(self, adoption: DeviceAdoption, /) -> Device:
        """Adopt the device pending adoption that ``adoption`` names; the
        device as the console then has it, still being adopted."""
        return await self._transport.send(
            "POST", self._endpoint.path, body=adoption, parsed=_DEVICE
        )

    async def remove(self, device_id: DeviceId, /) -> None:
        """Remove the device ``device_id`` from the site; one that is online
        is reset to factory defaults, and is then pending adoption."""
        await self._transport.delete(self._item(device_id))

    async def act(self, device_id: DeviceId, /, *, action: DeviceRestart) -> None:
        """Have the device ``device_id`` take ``action``, such as restart."""
        await self._transport.perform(f"{self._item(device_id)}/actions", body=action)

    async def port_action(
        self, device_id: DeviceId, port_idx: int, /, *, action: PortPowerCycle
    ) -> None:
        """Have port ``port_idx`` of the device ``device_id`` take
        ``action``; the console refuses a port that cannot, such as one
        without PoE for a power cycle."""
        await self._transport.perform(
            f"{self._item(device_id)}/interfaces/ports/{port_idx}/actions",
            body=action,
        )

    async def statistics(self, device_id: DeviceId, /) -> DeviceStatistics:
        """The latest statistics of the device ``device_id``."""
        return await self._transport.get(
            f"{self._item(device_id)}/statistics/latest", _STATISTICS
        )


class PendingDevices(Listing[PendingDevice]):
    """The devices waiting for one of the console's sites to adopt them."""

    def __init__(self, transport: Transport) -> None:
        super().__init__(
            transport,
            Endpoint(
                path="pending-devices",
                filters=PENDING_DEVICE_FILTERS,
                noun="pending device",
            ),
            page=TypeAdapter(Page[PendingDevice]),
        )

    async def find(
        self, mac_address: MacAddress, /, *, site_id: SiteId
    ) -> PendingDevice:
        """The device pending adoption whose MAC address is ``mac_address``,
        if the site ``site_id`` may adopt it."""
        # The console keeps a MAC address in lower case, and its filter
        # matches case exactly (mac-address-filter-case).
        found = await self.list(where=field("macAddress").eq(mac_address.lower()))
        if not found:
            raise NotFoundError(
                f"No device pending adoption has the MAC address '{mac_address}'."
            )
        if site_id not in found[0].adoption_target_site_ids:
            raise NotFoundError(
                f"The device pending adoption with the MAC address '{mac_address}' "
                "is not one the site may adopt."
            )
        return found[0]
