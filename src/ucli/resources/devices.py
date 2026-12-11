"""Devices: the UniFi devices a site has adopted, such as its gateway,
switches, and access points.

A list shows each device's overview, a ``DeviceSummary``, whose ``features``
and ``interfaces`` name what it has; a get shows its details, a ``Device``,
with its ports and radios. Devices are read here; adopting, removing, and
restarting one, and its statistics, are not in ucli yet.
"""

from ipaddress import IPv4Address, IPv6Address
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, Field, TypeAdapter

from ucli.filters import (
    EMPTINESS,
    EQUALITY,
    LIKE,
    MEMBERSHIP,
    ORDER,
    PRESENCE,
    Filterable,
    FilterProperty,
)
from ucli.models import Item, Metadata, Payload, ResourceId
from ucli.resources.listing import Detailed, Endpoint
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


class _Device(Item):
    """What a list and a get both show of a device."""

    id: DeviceId
    mac_address: MacAddress
    ip_address: IPv4Address | IPv6Address
    name: str
    model: str
    state: DeviceState
    supported: bool
    """Whether this Network application supports the device."""
    firmware_version: str | None = None
    firmware_updatable: bool
    """Whether newer firmware is available for the device."""


class DeviceSummary(_Device):
    """A device as a list shows it."""

    features: tuple[Literal["switching", "accessPoint", "gateway"], ...]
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


DEVICE_FILTERS = Filterable(
    properties=(
        FilterProperty(name="id", type="UUID", functions=EQUALITY),
        FilterProperty(name="macAddress", type="STRING", functions=EQUALITY),
        FilterProperty(name="ipAddress", type="STRING", functions=EQUALITY),
        FilterProperty(name="name", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(name="model", type="STRING", functions=EQUALITY),
        FilterProperty(name="state", type="STRING", functions=EQUALITY),
        FilterProperty(
            name="supported", type="BOOLEAN", functions=frozenset({"eq", "ne"})
        ),
        FilterProperty(
            name="firmwareVersion",
            type="STRING",
            functions=PRESENCE | EQUALITY | ORDER | LIKE,
        ),
        FilterProperty(
            name="firmwareUpdatable", type="BOOLEAN", functions=frozenset({"eq", "ne"})
        ),
        FilterProperty(
            name="features", type="SET(STRING)", functions=MEMBERSHIP | EMPTINESS
        ),
        FilterProperty(
            name="interfaces", type="SET(STRING)", functions=MEMBERSHIP | EMPTINESS
        ),
    )
)

_PAGE = TypeAdapter(Page[DeviceSummary])
_DEVICE = TypeAdapter(Device)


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
