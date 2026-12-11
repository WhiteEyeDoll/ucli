"""ACL rules: what a site's switches let through, or block, between addresses,
networks, and ports, or between MAC addresses.

A rule is IPv4 or MAC, a union by ``type``. A rule is listed in full, so a
list and a get return the same model. An update replaces the whole rule, its
type included. Several rules may share a name.

The rules apply in order: each has an ``index``, and the lowest applies
first. A new rule goes last, and only the ordering endpoint moves one; the
console ignores an ``index`` a write sends. The order holds every
user-defined rule, and a new order must hold each of them once.
"""

from collections.abc import Sequence
from ipaddress import IPv4Address, IPv4Network
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from ucli.errors import InputError
from ucli.filters import (
    EQUALITY,
    LIKE,
    MEMBERSHIP,
    ORDER,
    PRESENCE,
    SAME,
    Filterable,
    FilterProperty,
)
from ucli.models import Metadata, Payload, Record, Settings, WriteModel
from ucli.resources.devices import DeviceId, MacAddress
from ucli.resources.editable import (
    Editable,
    EditableDetails,
    kept_by_console,
    unchanged,
)
from ucli.resources.listing import Endpoint
from ucli.resources.networks import NetworkId
from ucli.resources.sites import SiteId
from ucli.resources.traffic_matching_lists import PortNumber
from ucli.transport import Page, Transport

type AclRuleId = UUID

type AclAction = Literal["ALLOW", "BLOCK"]

type Side = Literal["before", "after"]
"""Which side of another rule a moved rule goes to."""

type Ports = Annotated[tuple[PortNumber, ...], Field(min_length=1)]


# What a rule matches traffic by, and which switches enforce it. A port
# filter needs the rule's protocol filter, which the console checks itself:
# spec/known-differences.toml, acl-port-filter-needs-protocol.


class DeviceFilter(Settings):
    type: Literal["DEVICES"]
    device_ids: tuple[DeviceId, ...] = Field(min_length=1)
    """The IDs of the switches that enforce the rule, none twice."""


class AddressEndpoint(Settings):
    type: Literal["IP_ADDRESSES_OR_SUBNETS"]
    ip_addresses_or_subnets: tuple[IPv4Address | IPv4Network, ...] = Field(min_length=1)
    """The IPv4 addresses and subnets, such as 192.0.2.0/24, without host
    bits."""
    port_filter: Ports | None = None
    """The ports, none twice; absent for every port. Needs the rule's
    protocolFilter."""


class NetworkEndpoint(Settings):
    type: Literal["NETWORKS"]
    network_ids: tuple[NetworkId, ...] = Field(min_length=1)
    """The IDs of the networks, none twice."""
    port_filter: Ports | None = None
    """The ports, none twice; absent for every port. Needs the rule's
    protocolFilter."""


class PortEndpoint(Settings):
    type: Literal["PORTS"]
    port_filter: Ports
    """The ports, none twice, at any address. Needs the rule's
    protocolFilter."""


type IpEndpoint = Annotated[
    AddressEndpoint | NetworkEndpoint | PortEndpoint, Field(discriminator="type")
]


class MacEndpoint(Settings):
    type: Literal["MAC_ADDRESSES"]
    mac_addresses: tuple[MacAddress, ...] = Field(min_length=1)
    """The MAC addresses, such as aa:bb:cc:00:11:22."""
    prefix_length: int | None = Field(default=None, ge=1, le=48)
    """How many of each address's leading bits must match; absent for the
    whole address."""


# A rule's settings, by type: what its details and its write model share.


class _Rule(Settings):
    name: str = Field(min_length=1)
    """The rule's name."""
    description: str | None = None
    """What the rule is for."""
    action: AclAction
    """Whether the rule lets the traffic it matches through, or blocks it."""
    enabled: bool
    """Whether the rule applies."""
    enforcing_device_filter: DeviceFilter | None = None
    """The switches that enforce the rule; absent for every switch on the
    site."""


class _Ipv4(_Rule):
    protocol_filter: tuple[Literal["TCP", "UDP"], ...] | None = Field(
        default=None, min_length=1
    )
    """The protocols the rule matches, none twice; absent for every
    protocol."""
    source_filter: IpEndpoint | None = None
    """Where the traffic comes from; absent for anywhere."""
    destination_filter: IpEndpoint | None = None
    """Where the traffic goes; absent for anywhere."""


class _Mac(_Rule):
    network_id_filter: NetworkId
    """The ID of the network whose traffic the rule matches."""
    source_filter: MacEndpoint | None = None
    """Where the traffic comes from; absent for anywhere."""
    destination_filter: MacEndpoint | None = None
    """Where the traffic goes; absent for anywhere."""


# What a create or an update sends. It has no index: the console ignores
# one, and only the ordering endpoint moves a rule.


class Ipv4AclRuleWrite(_Ipv4, WriteModel):
    """A rule for IPv4 traffic, by address, network, protocol, and port."""

    type: Literal["IPV4"] = "IPV4"


class MacAclRuleWrite(_Mac, WriteModel):
    """A rule for a network's traffic, by MAC address."""

    type: Literal["MAC"] = "MAC"


type AclRuleWrite = Annotated[
    Ipv4AclRuleWrite | MacAclRuleWrite, Field(discriminator="type")
]


# What a list and a get return: a rule's settings, and what the console
# keeps itself.


class _Read(EditableDetails):
    id: AclRuleId
    index: int = Field(ge=0)
    metadata: Metadata


KEPT_BY_CONSOLE = kept_by_console(_Read)
"""What of an ACL rule a file read for a write may hold, and is ignored."""


class Ipv4AclRule(_Ipv4, _Read):
    type: Literal["IPV4"]

    def as_write(self) -> Ipv4AclRuleWrite:
        """What an update would send to keep the rule as it is."""
        return unchanged(self, Ipv4AclRuleWrite)


class MacAclRule(_Mac, _Read):
    type: Literal["MAC"]

    def as_write(self) -> MacAclRuleWrite:
        """What an update would send to keep the rule as it is."""
        return unchanged(self, MacAclRuleWrite)


type AclRule = Annotated[Ipv4AclRule | MacAclRule, Field(discriminator="type")]


# The order the user-defined rules apply in.


class _Ordering(Settings):
    ordered_acl_rule_ids: tuple[AclRuleId, ...]
    """The IDs of the user-defined rules, the one that applies first
    first."""


class AclRuleOrdering(_Ordering, Payload):
    pass


class AclRuleOrderingWrite(_Ordering, WriteModel):
    """A new order of the user-defined rules, each of them once."""


class Placement(Record):
    """Where a rule moves to: just before, or just after, another."""

    side: Side
    other: AclRuleId


def placed(
    order: Sequence[AclRuleId], moving: AclRuleId, placement: Placement
) -> tuple[AclRuleId, ...]:
    """``order`` with ``moving`` where ``placement`` says."""
    for rule_id in (moving, placement.other):
        if rule_id not in order:
            raise InputError(
                f"The ACL rule {rule_id} has no place in the order: only "
                f"user-defined rules have."
            )
    if moving == placement.other:
        raise InputError("An ACL rule cannot be moved before or after itself.")
    rest = [rule_id for rule_id in order if rule_id != moving]
    at = rest.index(placement.other) + (placement.side == "after")
    return (*rest[:at], moving, *rest[at:])


ACL_RULE_FILTERS = Filterable(
    properties=(
        FilterProperty(name="id", type="UUID", functions=EQUALITY),
        FilterProperty(name="name", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(
            name="description", type="STRING", functions=PRESENCE | EQUALITY | LIKE
        ),
        FilterProperty(name="metadata.origin", type="STRING", functions=EQUALITY),
        FilterProperty(name="type", type="STRING", functions=EQUALITY),
        FilterProperty(name="action", type="STRING", functions=EQUALITY),
        FilterProperty(name="enabled", type="BOOLEAN", functions=SAME),
        FilterProperty(name="index", type="INTEGER", functions=EQUALITY | ORDER),
        FilterProperty(
            name="protocolFilter",
            type="SET(STRING)",
            functions=PRESENCE | MEMBERSHIP,
        ),
        FilterProperty(name="networkId", type="UUID", functions=PRESENCE | EQUALITY),
        FilterProperty(
            name="enforcingDeviceFilter.deviceIds",
            type="SET(UUID)",
            functions=PRESENCE | MEMBERSHIP,
        ),
        *(
            entry
            for end in ("sourceFilter", "destinationFilter")
            for entry in (
                FilterProperty(
                    name=f"{end}.type", type="STRING", functions=PRESENCE | EQUALITY
                ),
                FilterProperty(
                    name=f"{end}.ipAddressesOrSubnets",
                    type="SET(STRING)",
                    functions=MEMBERSHIP,
                ),
                FilterProperty(
                    name=f"{end}.portFilter",
                    type="SET(INTEGER)",
                    functions=PRESENCE | MEMBERSHIP,
                ),
                FilterProperty(
                    name=f"{end}.networkIds", type="SET(UUID)", functions=MEMBERSHIP
                ),
                FilterProperty(
                    name=f"{end}.macAddresses",
                    type="SET(STRING)",
                    functions=MEMBERSHIP,
                ),
                FilterProperty(
                    name=f"{end}.prefixLength",
                    type="INTEGER",
                    functions=PRESENCE | EQUALITY | ORDER,
                ),
            )
        ),
    )
)

_PAGE = TypeAdapter(Page[AclRule])
_RULE = TypeAdapter(AclRule)
_ORDERING = TypeAdapter(AclRuleOrdering)


class AclRules(Editable[AclRule, AclRule, AclRuleWrite]):
    """The ACL rules of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/acl-rules",
                filters=ACL_RULE_FILTERS,
                noun="ACL rule",
            ),
            page=_PAGE,
            details=_RULE,
        )

    async def ordering(self) -> tuple[AclRuleId, ...]:
        """The IDs of the user-defined rules, in the order they apply."""
        found = await self._transport.get(self._ordering_path(), _ORDERING)
        return found.ordered_acl_rule_ids

    async def reorder(self, ordered: Sequence[AclRuleId], /) -> tuple[AclRuleId, ...]:
        """Make the user-defined rules apply in the order ``ordered`` gives,
        which holds each of them once; the order the console then has."""
        changed = await self._transport.send(
            "PUT",
            self._ordering_path(),
            body=AclRuleOrderingWrite(ordered_acl_rule_ids=tuple(ordered)),
            parsed=_ORDERING,
        )
        return changed.ordered_acl_rule_ids

    def _ordering_path(self) -> str:
        return f"{self._endpoint.path}/ordering"
