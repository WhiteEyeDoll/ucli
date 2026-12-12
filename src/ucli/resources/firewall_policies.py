"""Firewall policies: what a site's gateway allows, blocks, or rejects from one
firewall zone to another.

A policy matches traffic from its source zone to its destination zone,
narrowed by the protocols of its IP version, by a filter at either end, such
as addresses, networks, ports, or regions, and by a schedule; its action
applies to what it matches. A policy is listed in full, so a list and a get
return the same model. An update replaces the whole policy. Several policies
may share a name.

The console makes policies of its own, derived from the site's settings,
which nobody may change or delete, and which may have no name. Within each
pair of zones, the policies apply in order, by their ``index``: the
user-defined ones before the system-defined ones from 10000, those after
them from 40000. A new policy goes last before the system-defined ones, and
only the ordering endpoint, of one pair of zones, moves one; it may move a
policy from before the system-defined ones to after them.
"""

import datetime
from collections.abc import Sequence
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from ucli.errors import InputError, UnwritableError
from ucli.filters import EQUALITY, Filterable, FilterProperty
from ucli.models import Metadata, Payload, Record, SetOf, Settings, WriteModel
from ucli.resources.devices import MacAddress
from ucli.resources.editable import (
    Editable,
    EditableDetails,
    kept_by_console,
    unchanged,
)
from ucli.resources.firewall_zones import FirewallZoneId
from ucli.resources.listing import BY_ID, BY_NAME, BY_ORIGIN, Endpoint
from ucli.resources.networks import NetworkId
from ucli.resources.ordering import Placement, placed
from ucli.resources.sites import SiteId
from ucli.resources.traffic_matching_lists import (
    PortMatching,
    TrafficMatchingListId,
)
from ucli.transport import Page, Transport

type FirewallPolicyId = UUID


# What a policy does with the traffic it matches.


class AllowAction(Settings):
    type: Literal["ALLOW"]
    allow_return_traffic: bool
    """Whether the replies to what is allowed are allowed too."""


class BlockAction(Settings):
    type: Literal["BLOCK"]


class RejectAction(Settings):
    type: Literal["REJECT"]


type PolicyAction = Annotated[
    AllowAction | BlockAction | RejectAction, Field(discriminator="type")
]


# The protocols a policy matches, by its IP version.

type Ipv4ProtocolName = Literal[
    "AH", "AX_25", "DCCP", "DDP", "EGP", "EIGRP", "ENCAP", "ESP", "ETHERIP", "FC",
    "GGP", "GRE", "HIP", "HMP", "IDPR_CMTP", "IDRP", "IGMP", "IGP", "IP", "IPCOMP",
    "IPENCAP", "IPIP", "ISIS", "ISO_TP4", "L2TP", "MANET", "MOBILITY_HEADER",
    "MPLS_IN_IP", "OSPF", "PIM", "PUP", "RDP", "ROHC", "RSPF", "RSVP", "SCTP",
    "SHIM6", "SKIP", "ST", "TCP", "UDP", "UDPLITE", "VMTP", "VRRP", "WESP",
    "XNS_IDP", "XTP",
]  # fmt: skip

type Ipv6ProtocolName = Literal[
    "AH", "DCCP", "EIGRP", "ESP", "GRE", "IPCOMP", "IPV6", "IPV6_FRAG",
    "IPV6_NONXT", "IPV6_OPTS", "IPV6_ROUTE", "ISIS", "L2TP", "MANET",
    "MOBILITY_HEADER", "MPLS_IN_IP", "OSPF", "PIM", "RSVP", "SCTP", "SHIM6", "TCP",
    "UDP", "VRRP",
]  # fmt: skip

type DualStackProtocolName = Literal[
    "AH", "DCCP", "EIGRP", "ESP", "GRE", "IPCOMP", "ISIS", "L2TP", "MANET",
    "MOBILITY_HEADER", "MPLS_IN_IP", "OSPF", "PIM", "RSVP", "SCTP", "SHIM6", "TCP",
    "UDP", "VRRP",
]  # fmt: skip

type IcmpType = Literal[
    "ADDRESS_MASK_REPLY", "ADDRESS_MASK_REQUEST", "COMMUNICATION_PROHIBITED",
    "DESTINATION_UNREACHABLE", "ECHO_REPLY", "ECHO_REQUEST", "FRAGMENTATION_NEEDED",
    "HOST_PRECEDENCE_VIOLATION", "HOST_PROHIBITED", "HOST_REDIRECT", "HOST_UNKNOWN",
    "HOST_UNREACHABLE", "IP_HEADER_BAD", "NETWORK_PROHIBITED", "NETWORK_REDIRECT",
    "NETWORK_UNKNOWN", "NETWORK_UNREACHABLE", "PARAMETER_PROBLEM",
    "PORT_UNREACHABLE", "PRECEDENCE_CUTOFF", "PROTOCOL_UNREACHABLE", "REDIRECT",
    "REQUIRED_OPTION_MISSING", "ROUTER_ADVERTISEMENT", "ROUTER_SOLICITATION",
    "SOURCE_QUENCH", "SOURCE_ROUTE_FAILED", "TIME_EXCEEDED", "TIMESTAMP_REPLY",
    "TIMESTAMP_REQUEST", "TOS_HOST_REDIRECT", "TOS_HOST_UNREACHABLE",
    "TOS_NETWORK_REDIRECT", "TOS_NETWORK_UNREACHABLE", "TTL_ZERO_DURING_REASSEMBLY",
    "TTL_ZERO_DURING_TRANSIT",
]  # fmt: skip

type Icmpv6Type = Literal[
    "ADDRESS_UNREACHABLE", "BAD_HEADER", "BEYOND_SCOPE", "COMMUNICATION_PROHIBITED",
    "DESTINATION_UNREACHABLE", "ECHO_REPLY", "ECHO_REQUEST", "FAILED_POLICY",
    "NEIGHBOR_ADVERTISEMENT", "NEIGHBOR_SOLICITATION", "NO_ROUTE", "PACKET_TOO_BIG",
    "PARAMETER_PROBLEM", "PORT_UNREACHABLE", "REDIRECT", "REJECT_ROUTE",
    "ROUTER_ADVERTISEMENT", "ROUTER_SOLICITATION", "TIME_EXCEEDED",
    "TTL_ZERO_DURING_REASSEMBLY", "TTL_ZERO_DURING_TRANSIT", "UNKNOWN_HEADER_TYPE",
    "UNKNOWN_OPTION",
]  # fmt: skip


class Ipv4Protocol(Settings):
    name: Ipv4ProtocolName
    """The protocol."""


class Icmp(Settings):
    name: Literal["ICMP"]
    typename_filter: IcmpType | None = None
    """The ICMP message type; absent for every type."""


class Ipv6Protocol(Settings):
    name: Ipv6ProtocolName
    """The protocol."""


class Icmpv6(Settings):
    name: Literal["ICMPV6"]
    typename_filter: Icmpv6Type | None = None
    """The ICMPv6 message type; absent for every type."""


class DualStackProtocol(Settings):
    name: DualStackProtocolName
    """The protocol."""


type Ipv4NamedProtocol = Annotated[Ipv4Protocol | Icmp, Field(discriminator="name")]
type Ipv6NamedProtocol = Annotated[Ipv6Protocol | Icmpv6, Field(discriminator="name")]


class _Opposite(Settings):
    match_opposite: bool
    """Whether to match everything but what is given."""


class Ipv4NamedProtocolFilter(_Opposite):
    type: Literal["NAMED_PROTOCOL"]
    protocol: Ipv4NamedProtocol
    """The protocol, by name."""


class Ipv6NamedProtocolFilter(_Opposite):
    type: Literal["NAMED_PROTOCOL"]
    protocol: Ipv6NamedProtocol
    """The protocol, by name."""


class DualStackNamedProtocolFilter(_Opposite):
    type: Literal["NAMED_PROTOCOL"]
    protocol: DualStackProtocol
    """The protocol, by name."""


class TcpUdp(Settings):
    name: Literal["TCP_UDP"]


class PresetFilter(Settings):
    type: Literal["PRESET"]
    preset: TcpUdp
    """The protocols, as one preset."""


class ProtocolNumberFilter(_Opposite):
    type: Literal["PROTOCOL_NUMBER"]
    protocol_number: int = Field(ge=0, le=255)
    """The protocol, by its number as IANA assigns it."""


type Ipv4ProtocolFilter = Annotated[
    Ipv4NamedProtocolFilter | PresetFilter | ProtocolNumberFilter,
    Field(discriminator="type"),
]
type Ipv6ProtocolFilter = Annotated[
    Ipv6NamedProtocolFilter | PresetFilter | ProtocolNumberFilter,
    Field(discriminator="type"),
]
type DualStackProtocolFilter = Annotated[
    DualStackNamedProtocolFilter | PresetFilter | ProtocolNumberFilter,
    Field(discriminator="type"),
]


class Ipv4Scope(Settings):
    ip_version: Literal["IPV4"]
    protocol_filter: Ipv4ProtocolFilter | None = None
    """The protocols matched; absent for every protocol."""


class Ipv6Scope(Settings):
    ip_version: Literal["IPV6"]
    protocol_filter: Ipv6ProtocolFilter | None = None
    """The protocols matched; absent for every protocol."""


class DualStackScope(Settings):
    ip_version: Literal["IPV4_AND_IPV6"]
    protocol_filter: DualStackProtocolFilter | None = None
    """The protocols matched; absent for every protocol."""


type IpProtocolScope = Annotated[
    Ipv4Scope | Ipv6Scope | DualStackScope, Field(discriminator="ip_version")
]


# What either end of a policy matches, besides its zone.


class PortsFilter(_Opposite):
    type: Literal["PORTS"]
    items: tuple[PortMatching, ...] = Field(min_length=1)
    """The ports and port ranges, none twice. Needs a protocol filter of TCP,
    UDP, or both."""


class PortListFilter(_Opposite):
    type: Literal["TRAFFIC_MATCHING_LIST"]
    traffic_matching_list_id: TrafficMatchingListId
    """The ID of the traffic matching list of ports."""


type PortFilter = Annotated[PortsFilter | PortListFilter, Field(discriminator="type")]


class IpAddressMatch(Settings):
    type: Literal["IP_ADDRESS"]
    value: IPv4Address | IPv6Address
    """The address, of the policy's IP version."""


class IpRangeMatch(Settings):
    type: Literal["IP_ADDRESS_RANGE"]
    start: IPv4Address | IPv6Address
    """The range's first address, of the policy's IP version."""
    stop: IPv4Address | IPv6Address
    """The range's last address."""


class IpSubnetMatch(Settings):
    type: Literal["SUBNET"]
    value: IPv4Network | IPv6Network
    """The subnet, of the policy's IP version, without host bits."""


type IpMatching = Annotated[
    IpAddressMatch | IpRangeMatch | IpSubnetMatch, Field(discriminator="type")
]


class AddressesFilter(_Opposite):
    type: Literal["IP_ADDRESSES"]
    # The console gives them back grouped by type: the live suite.
    items: SetOf[IpMatching] = Field(min_length=1)
    """The addresses, ranges, and subnets."""


class AddressListFilter(_Opposite):
    type: Literal["TRAFFIC_MATCHING_LIST"]
    traffic_matching_list_id: TrafficMatchingListId
    """The ID of the traffic matching list of addresses."""


type AddressFilter = Annotated[
    AddressesFilter | AddressListFilter, Field(discriminator="type")
]


class NetworkFilter(_Opposite):
    network_ids: tuple[NetworkId, ...] = Field(min_length=1)
    """The IDs of the networks, none twice; for the External zone, of the WAN
    and VPN client networks it lists."""


class DomainsFilter(Settings):
    type: Literal["DOMAINS"]
    domains: tuple[str, ...] = Field(min_length=1, max_length=10_000)
    """The domain names, none twice."""


type Region = Literal[
    "AD", "AE", "AF", "AG", "AI", "AL", "AM", "AO", "AQ", "AR", "AS", "AT", "AU",
    "AW", "AX", "AZ", "BA", "BB", "BD", "BE", "BF", "BG", "BH", "BI", "BJ", "BL",
    "BM", "BN", "BO", "BQ", "BR", "BS", "BT", "BW", "BY", "BZ", "CA", "CC", "CD",
    "CF", "CG", "CH", "CI", "CK", "CL", "CM", "CN", "CO", "CR", "CU", "CV", "CW",
    "CX", "CY", "CZ", "DE", "DJ", "DK", "DM", "DO", "DZ", "EC", "EE", "EG", "EH",
    "ER", "ES", "ET", "FI", "FJ", "FK", "FM", "FO", "FR", "GA", "GB", "GD", "GE",
    "GF", "GG", "GH", "GI", "GL", "GM", "GN", "GP", "GQ", "GR", "GS", "GT", "GU",
    "GW", "GY", "HK", "HN", "HR", "HT", "HU", "ID", "IE", "IL", "IM", "IN", "IO",
    "IQ", "IR", "IS", "IT", "JE", "JM", "JO", "JP", "KE", "KG", "KH", "KI", "KM",
    "KN", "KP", "KR", "KW", "KY", "KZ", "LA", "LB", "LC", "LI", "LK", "LR", "LS",
    "LT", "LU", "LV", "LY", "MA", "MC", "MD", "ME", "MF", "MG", "MH", "MK", "ML",
    "MM", "MN", "MO", "MP", "MQ", "MR", "MS", "MT", "MU", "MV", "MW", "MX", "MY",
    "MZ", "NA", "NC", "NE", "NF", "NG", "NI", "NL", "NO", "NP", "NR", "NU", "NZ",
    "OM", "PA", "PE", "PF", "PG", "PH", "PK", "PL", "PM", "PN", "PR", "PS", "PT",
    "PW", "PY", "QA", "RE", "RO", "RS", "RU", "RW", "SA", "SB", "SC", "SD", "SE",
    "SG", "SH", "SI", "SJ", "SK", "SL", "SM", "SN", "SO", "SR", "SS", "ST", "SV",
    "SX", "SY", "SZ", "TC", "TD", "TF", "TG", "TH", "TJ", "TK", "TL", "TM", "TN",
    "TO", "TR", "TT", "TV", "TW", "TZ", "UA", "UG", "UM", "US", "UY", "UZ", "VA",
    "VC", "VE", "VG", "VI", "VN", "VU", "WF", "WS", "XK", "YE", "YT", "ZA", "ZM",
    "ZW",
]  # fmt: skip
"""A region, by its ISO 3166-1 alpha-2 country code."""


class RegionFilter(Settings):
    regions: SetOf[Region] = Field(min_length=1)
    """The regions, by their ISO 3166-1 alpha-2 country codes."""


class ApplicationFilter(Settings):
    application_ids: tuple[int, ...] = Field(min_length=1, max_length=100)
    """The IDs of the DPI applications, none twice."""


class ApplicationCategoryFilter(Settings):
    application_category_ids: tuple[int, ...] = Field(min_length=1)
    """The IDs of the DPI application categories, none twice."""


class Ipv6IidFilter(_Opposite):
    ipv6_iid: str = Field(min_length=1)
    """The IPv6 interface identifier."""


class MacAddressesFilter(Settings):
    mac_addresses: tuple[MacAddress, ...] = Field(min_length=1)
    """The MAC addresses, none twice."""


class VpnServerFilter(_Opposite):
    vpn_server_ids: tuple[UUID, ...] = Field(min_length=1)
    """The IDs of the VPN servers, none twice."""


class SiteToSiteVpnTunnelFilter(Settings):
    site_to_site_vpn_tunnel_id: UUID
    """The ID of the site-to-site VPN tunnel."""


class _Ported(Settings):
    port_filter: PortFilter | None = None
    """The ports matched as well; absent for every port."""


class PortTraffic(Settings):
    type: Literal["PORT"]
    port_filter: PortFilter
    """The ports matched."""


class DomainTraffic(_Ported):
    type: Literal["DOMAIN"]
    domain_filter: DomainsFilter
    """The domains matched."""


class RegionTraffic(_Ported):
    type: Literal["REGION"]
    region_filter: RegionFilter
    """The regions matched."""


class VpnServerTraffic(_Ported):
    type: Literal["VPN_SERVER"]
    vpn_server_filter: VpnServerFilter
    """The VPN servers matched."""


class SiteToSiteVpnTunnelTraffic(_Ported):
    type: Literal["SITE_TO_SITE_VPN_TUNNEL"]
    site_to_site_vpn_tunnel_filter: SiteToSiteVpnTunnelFilter
    """The site-to-site VPN tunnel matched."""


class AddressTraffic(_Ported):
    type: Literal["IP_ADDRESS"]
    ip_address_filter: AddressFilter
    """The addresses matched."""


class Ipv6IidTraffic(_Ported):
    type: Literal["IPV6_IID"]
    ipv6_iid_filter: Ipv6IidFilter
    """The IPv6 interface identifier matched."""


class NetworkTraffic(_Ported):
    type: Literal["NETWORK"]
    network_filter: NetworkFilter
    """The networks matched."""


class ApplicationTraffic(_Ported):
    type: Literal["APPLICATION"]
    application_filter: ApplicationFilter
    """The DPI applications matched."""


class ApplicationCategoryTraffic(_Ported):
    type: Literal["APPLICATION_CATEGORY"]
    application_category_filter: ApplicationCategoryFilter
    """The DPI application categories matched."""


class _FromMac(Settings):
    mac_address_filter: MacAddress | None = None
    """The MAC address the traffic must come from as well; absent for any."""


class SourceAddressTraffic(AddressTraffic, _FromMac):
    pass


class SourceIpv6IidTraffic(Ipv6IidTraffic, _FromMac):
    pass


class SourceNetworkTraffic(NetworkTraffic, _FromMac):
    pass


class MacAddressTraffic(_Ported):
    type: Literal["MAC_ADDRESS"]
    mac_address_filter: MacAddressesFilter
    """The MAC addresses matched."""


type SourceTrafficFilter = Annotated[
    DomainTraffic
    | SourceIpv6IidTraffic
    | SourceAddressTraffic
    | MacAddressTraffic
    | SourceNetworkTraffic
    | PortTraffic
    | RegionTraffic
    | SiteToSiteVpnTunnelTraffic
    | VpnServerTraffic,
    Field(discriminator="type"),
]

type DestinationTrafficFilter = Annotated[
    ApplicationTraffic
    | ApplicationCategoryTraffic
    | DomainTraffic
    | Ipv6IidTraffic
    | AddressTraffic
    | NetworkTraffic
    | PortTraffic
    | RegionTraffic
    | SiteToSiteVpnTunnelTraffic
    | VpnServerTraffic,
    Field(discriminator="type"),
]


class PolicySource(Settings):
    zone_id: FirewallZoneId
    """The ID of the zone the traffic comes from."""
    traffic_filter: SourceTrafficFilter | None = None
    """What in the zone the traffic comes from; absent for anything."""


class PolicyDestination(Settings):
    zone_id: FirewallZoneId
    """The ID of the zone the traffic goes to."""
    traffic_filter: DestinationTrafficFilter | None = None
    """What in the zone the traffic goes to; absent for anything."""


# When a policy applies.

type Weekday = Literal[
    "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"
]

type ClockTime = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
"""A time of day, as HH:MM on the 24-hour clock."""


class ScheduleTime(Settings):
    start_time: ClockTime
    """When it starts each day, as HH:MM."""
    stop_time: ClockTime
    """When it stops each day, as HH:MM."""


class EveryDay(Settings):
    mode: Literal["EVERY_DAY"]
    time_filter: ScheduleTime
    """The time of day."""


class EveryWeek(Settings):
    mode: Literal["EVERY_WEEK"]
    repeat_on_days: SetOf[Weekday] = Field(min_length=1)
    """The days of the week."""
    time_filter: ScheduleTime | None = None
    """The time of day; absent for all day."""


class OneTimeOnly(Settings):
    mode: Literal["ONE_TIME_ONLY"]
    date: datetime.date
    """The day."""
    time_filter: ScheduleTime
    """The time of day."""


class CustomSchedule(Settings):
    mode: Literal["CUSTOM"]
    start_date: datetime.date
    """The first day."""
    stop_date: datetime.date
    """The last day."""
    repeat_on_days: SetOf[Weekday] = Field(min_length=1)
    """The days of the week between them."""
    time_filter: ScheduleTime | None = None
    """The time of day; absent for all day."""


type Schedule = Annotated[
    EveryDay | EveryWeek | OneTimeOnly | CustomSchedule, Field(discriminator="mode")
]


# A policy's settings: what its details and its write model share.

type ConnectionState = Literal["NEW", "INVALID", "ESTABLISHED", "RELATED"]


class _Policy(Settings):
    description: str | None = None
    """What the policy is for."""
    enabled: bool
    """Whether the policy applies."""
    action: PolicyAction
    """What happens to the traffic the policy matches."""
    source: PolicySource
    """Where the traffic comes from."""
    destination: PolicyDestination
    """Where the traffic goes."""
    ip_protocol_scope: IpProtocolScope
    """The IP version, and the protocols, the policy matches."""
    connection_state_filter: SetOf[ConnectionState] | None = Field(
        default=None, min_length=1
    )
    """The connection states matched; absent for every state."""
    ipsec_filter: Literal["MATCH_ENCRYPTED", "MATCH_NOT_ENCRYPTED"] | None = None
    """Whether to match only traffic IPsec encrypts, or only what it does
    not; absent for both."""
    logging_enabled: bool
    """Whether traffic the policy matches is logged to a remote syslog
    server."""
    report_flow_enabled: bool | None = None
    """Whether traffic the policy matches is reported in Insights Flows;
    absent for the console's default. Network 10.6 refuses it."""
    schedule: Schedule | None = None
    """When the policy applies; absent for always."""


# What a create or an update sends.


class FirewallPolicyWrite(_Policy, WriteModel):
    """A firewall policy."""

    name: str = Field(min_length=1)
    """The policy's name."""


class ZonePair(Record):
    """Traffic's way from one firewall zone to another: a policy's source
    and destination zones, whose policies apply in an order of their own."""

    source: FirewallZoneId
    destination: FirewallZoneId


# What a list and a get return: a policy's settings, and what the console
# keeps itself.


class _Read(EditableDetails):
    id: FirewallPolicyId
    index: int
    metadata: Metadata


KEPT_BY_CONSOLE = kept_by_console(_Read)
"""What of a firewall policy a file read for a write may hold, and is
ignored."""


class FirewallPolicyPatch(WriteModel):
    """What a patch changes of a firewall policy, its logging; what is
    absent stays as it is."""

    logging_enabled: bool | None = None
    """Whether traffic the policy matches is logged to a remote syslog
    server."""
    report_flow_enabled: bool | None = None
    """Whether traffic the policy matches is reported in Insights Flows.
    Network 10.6 refuses it (spec/known-differences.toml:
    report-flow-unknown)."""


class FirewallPolicy(_Policy, _Read):
    # A derived policy may have no name: spec/known-differences.toml,
    # unnamed-derived-policy.
    name: str | None = None
    """The policy's name."""

    def as_write(self) -> FirewallPolicyWrite:
        """What an update would send to keep the policy as it is; refused for
        a derived policy."""
        self.require_changeable()
        return unchanged(self, FirewallPolicyWrite)

    def zone_pair(self) -> ZonePair:
        """The zones the policy is between, whose order it has a place in."""
        return ZonePair(
            source=self.source.zone_id, destination=self.destination.zone_id
        )

    def require_changeable(self) -> None:
        # The console refuses to change a policy it derives from other
        # settings, with 400 derived-firewall-policy-update-forbidden, or
        # -patch-forbidden for a patch, and one may have no name to write:
        # the test server.
        if self.metadata.origin == "DERIVED":
            raise UnwritableError(
                f"The firewall policy {self.id} is derived from other settings, "
                f"and cannot be changed.",
                fields=(),
                code="not_configurable",
            )


# The order the user-defined policies between one pair of zones apply in.


type Slot = FirewallPolicyId | Literal["SYSTEM_DEFINED"]
"""A place in a zone pair's order: a user-defined policy, or the
system-defined policies, which apply between those before and those after
them."""


class PolicyOrder(Settings):
    """The user-defined policies of a zone pair, in the order they apply."""

    before_system_defined: tuple[FirewallPolicyId, ...]
    """The IDs of the policies that apply before the system-defined ones,
    the first first."""
    after_system_defined: tuple[FirewallPolicyId, ...]
    """The IDs of the policies that apply after the system-defined ones, the
    first first."""

    def slots(self) -> tuple[Slot, ...]:
        """The whole order, the system-defined policies in their place."""
        before, after = self.before_system_defined, self.after_system_defined
        return (*before, "SYSTEM_DEFINED", *after)

    def placed(
        self, moving: FirewallPolicyId, placement: Placement[Slot]
    ) -> PolicyOrder:
        """The order with ``moving`` where ``placement`` says, which may be
        on the other side of the system-defined policies."""
        if placement.other not in self.slots():
            raise InputError(
                f"The firewall policy {placement.other} is not a user-defined "
                f"policy between the same zones."
            )
        moved = placed(self.slots(), moving, placement, noun="firewall policy")
        at = moved.index("SYSTEM_DEFINED")
        return PolicyOrder(
            before_system_defined=_policies(moved[:at]),
            after_system_defined=_policies(moved[at + 1 :]),
        )


def _policies(slots: Sequence[Slot]) -> tuple[FirewallPolicyId, ...]:
    return tuple(slot for slot in slots if isinstance(slot, UUID))


class _Ordering(Settings):
    ordered_firewall_policy_ids: PolicyOrder
    """The user-defined policies, in the order they apply."""


class FirewallPolicyOrdering(_Ordering, Payload):
    pass


class FirewallPolicyOrderingWrite(_Ordering, WriteModel):
    """A new order of a zone pair's user-defined policies, each of them
    once."""


FIREWALL_POLICY_FILTERS = Filterable(
    properties=(
        BY_ID,
        BY_NAME,
        FilterProperty(name="source.zoneId", type="UUID", functions=EQUALITY),
        FilterProperty(name="destination.zoneId", type="UUID", functions=EQUALITY),
        BY_ORIGIN,
    )
)

_PAGE = TypeAdapter(Page[FirewallPolicy])
_POLICY = TypeAdapter(FirewallPolicy)
_ORDERING = TypeAdapter(FirewallPolicyOrdering)


class FirewallPolicies(Editable[FirewallPolicy, FirewallPolicy, FirewallPolicyWrite]):
    """The firewall policies of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/firewall/policies",
                filters=FIREWALL_POLICY_FILTERS,
                noun="firewall policy",
            ),
            page=_PAGE,
            details=_POLICY,
        )

    async def patch(
        self, policy_id: FirewallPolicyId, patch: FirewallPolicyPatch, /
    ) -> FirewallPolicy:
        """Change what ``patch`` sets of the policy ``policy_id``, leaving
        the rest; the policy then. The console refuses it for a derived
        policy."""
        return await self._transport.send(
            "PATCH", self._item(policy_id), body=patch, parsed=_POLICY
        )

    def order(self, pair: ZonePair) -> ZonePairOrder:
        """The order of the user-defined policies of ``pair``; opening it
        sends nothing."""
        return ZonePairOrder(
            self._transport, f"{self._endpoint.path}/ordering", pair=pair
        )


class ZonePairOrder:
    """The order the user-defined firewall policies of the zone pair
    ``pair`` apply in, at ``path``, which is read, and replaced, whole."""

    def __init__(self, transport: Transport, path: str, *, pair: ZonePair) -> None:
        self._transport = transport
        self._path = path
        self._params = {
            "sourceFirewallZoneId": str(pair.source),
            "destinationFirewallZoneId": str(pair.destination),
        }

    async def ordering(self) -> PolicyOrder:
        """The policies, in the order they apply."""
        found = await self._transport.get(self._path, _ORDERING, params=self._params)
        return found.ordered_firewall_policy_ids

    async def reorder(self, ordered: PolicyOrder, /) -> PolicyOrder:
        """Make the policies apply in the order ``ordered`` gives, which
        holds each of them once; the order the console then has."""
        changed = await self._transport.send(
            "PUT",
            self._path,
            body=FirewallPolicyOrderingWrite(ordered_firewall_policy_ids=ordered),
            parsed=_ORDERING,
            params=self._params,
        )
        return changed.ordered_firewall_policy_ids
