"""Traffic matching lists: named lists of ports, or of IPv4 or IPv6 addresses,
that firewall policies and other rules match traffic against.

A list is one of three types, a union by ``type``, each holding items of its
own kinds. A list is listed in full, so a list and a get return the same
model. An update replaces the whole list, its type included. Names are
unique on a site: the console refuses a second list of the same name.
"""

from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, Field, TypeAdapter

from ucli.filters import EQUALITY, LIKE, Filterable, FilterProperty
from ucli.models import Settings, WriteModel
from ucli.resources.editable import (
    Editable,
    EditableDetails,
    kept_by_console,
    unchanged,
)
from ucli.resources.listing import Endpoint
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type TrafficMatchingListId = UUID

type PortNumber = Annotated[int, Field(ge=1, le=65_535)]


# The items a list holds, by the list's type.


class PortMatch(Settings):
    type: Literal["PORT_NUMBER"]
    value: PortNumber
    """The port."""


class PortRangeMatch(Settings):
    type: Literal["PORT_NUMBER_RANGE"]
    start: PortNumber
    """The range's first port."""
    stop: PortNumber
    """The range's last port, above its first."""


type PortMatching = Annotated[PortMatch | PortRangeMatch, Field(discriminator="type")]


class Ipv4AddressMatch(Settings):
    type: Literal["IP_ADDRESS"]
    value: IPv4Address
    """The address."""


class Ipv4RangeMatch(Settings):
    type: Literal["IP_ADDRESS_RANGE"]
    start: IPv4Address
    """The range's first address."""
    stop: IPv4Address
    """The range's last address, above its first."""


class Ipv4SubnetMatch(Settings):
    type: Literal["SUBNET"]
    value: IPv4Network
    """The subnet, such as 192.0.2.0/24, without host bits."""


type Ipv4Matching = Annotated[
    Ipv4AddressMatch | Ipv4RangeMatch | Ipv4SubnetMatch, Field(discriminator="type")
]


class Ipv6AddressMatch(Settings):
    type: Literal["IP_ADDRESS"]
    value: IPv6Address
    """The address."""


class Ipv6SubnetMatch(Settings):
    type: Literal["SUBNET"]
    value: IPv6Network
    """The subnet, such as 2001:db8:1::/64, without host bits."""


type Ipv6Matching = Annotated[
    Ipv6AddressMatch | Ipv6SubnetMatch, Field(discriminator="type")
]


# A list's settings, by type: what its details and its write model share.


class _Named(Settings):
    name: str = Field(min_length=1)
    """The list's name, unique on the site."""


class _Ports(_Named):
    items: tuple[PortMatching, ...] = Field(min_length=1)
    """The ports and port ranges, none twice."""


class _Ipv4(_Named):
    items: tuple[Ipv4Matching, ...] = Field(min_length=1)
    """The IPv4 addresses, ranges, and subnets, none twice."""


class _Ipv6(_Named):
    items: tuple[Ipv6Matching, ...] = Field(min_length=1)
    """The IPv6 addresses and subnets, none twice."""


# What a create or an update sends.


def _rising[T: tuple[object, ...]](items: T) -> T:
    # The console refuses a port range that does not rise, and fails with 500
    # on such an IPv4 range: spec/known-differences.toml,
    # ipv4-range-server-error.
    for index, item in enumerate(items):
        falls = (isinstance(item, PortRangeMatch) and item.start >= item.stop) or (
            isinstance(item, Ipv4RangeMatch) and item.start >= item.stop
        )
        if falls:
            raise ValueError(f"items[{index}]: a range's stop must be above its start")
    return items


class PortListWrite(_Ports, WriteModel):
    """A list of ports."""

    type: Literal["PORTS"] = "PORTS"
    items: Annotated[
        tuple[PortMatching, ...], Field(min_length=1), AfterValidator(_rising)
    ]
    """The ports and port ranges, none twice; a range's stop is above its
    start."""


class Ipv4ListWrite(_Ipv4, WriteModel):
    """A list of IPv4 addresses."""

    type: Literal["IPV4_ADDRESSES"] = "IPV4_ADDRESSES"
    items: Annotated[
        tuple[Ipv4Matching, ...], Field(min_length=1), AfterValidator(_rising)
    ]
    """The IPv4 addresses, ranges, and subnets, none twice; a range's stop
    is above its start."""


class Ipv6ListWrite(_Ipv6, WriteModel):
    """A list of IPv6 addresses."""

    type: Literal["IPV6_ADDRESSES"] = "IPV6_ADDRESSES"


type TrafficMatchingListWrite = Annotated[
    PortListWrite | Ipv4ListWrite | Ipv6ListWrite, Field(discriminator="type")
]


# What a list and a get return: a list's settings and its ID.


KEPT_BY_CONSOLE = kept_by_console(EditableDetails)
"""What of a traffic matching list a file read for a write may hold, and is
ignored."""


class PortList(_Ports, EditableDetails):
    type: Literal["PORTS"]

    def as_write(self) -> PortListWrite:
        """What an update would send to keep the list as it is."""
        return unchanged(self, PortListWrite)


class Ipv4List(_Ipv4, EditableDetails):
    type: Literal["IPV4_ADDRESSES"]

    def as_write(self) -> Ipv4ListWrite:
        """What an update would send to keep the list as it is."""
        return unchanged(self, Ipv4ListWrite)


class Ipv6List(_Ipv6, EditableDetails):
    type: Literal["IPV6_ADDRESSES"]

    def as_write(self) -> Ipv6ListWrite:
        """What an update would send to keep the list as it is."""
        return unchanged(self, Ipv6ListWrite)


type TrafficMatchingList = Annotated[
    PortList | Ipv4List | Ipv6List, Field(discriminator="type")
]


TRAFFIC_MATCHING_LIST_FILTERS = Filterable(
    properties=(
        FilterProperty(name="id", type="UUID", functions=EQUALITY),
        FilterProperty(name="name", type="STRING", functions=EQUALITY | LIKE),
    )
)

_PAGE = TypeAdapter(Page[TrafficMatchingList])
_LIST = TypeAdapter(TrafficMatchingList)


class TrafficMatchingLists(
    Editable[TrafficMatchingList, TrafficMatchingList, TrafficMatchingListWrite]
):
    """The traffic matching lists of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/traffic-matching-lists",
                filters=TRAFFIC_MATCHING_LIST_FILTERS,
                noun="traffic matching list",
                # spec/known-differences.toml, unfiltered-total-count.
                total_counts_filter=False,
            ),
            page=_PAGE,
            details=_LIST,
        )
