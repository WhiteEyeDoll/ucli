"""Networks: a site's networks, each managed by its gateway, by a switch, or
by neither.

A list shows each network's overview, a ``NetworkSummary``; a get shows its
details, a ``Network``; a create or an update sends a ``NetworkWrite``. Each
is a union by management type, as in the API reference
(docs/design/client.md#models). An update replaces the whole network.
"""

from ipaddress import IPv4Address, IPv4Interface, IPv6Address, IPv6Interface
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, TypeAdapter, ValidationError

from ucli.errors import UnwritableError
from ucli.filters import (
    EQUALITY,
    LIKE,
    ORDER,
    PRESENCE,
    Filterable,
    FilterProperty,
)
from ucli.models import AnyVlanId, Payload, ResourceId, Settings, VlanId, WriteModel
from ucli.resources.listing import Listing
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type NetworkId = UUID

_LEASE_TIME = Field(ge=0, le=31_536_000)


class Metadata(Payload):
    """Where a network came from."""

    origin: Literal["USER_DEFINED", "SYSTEM_DEFINED", "ORCHESTRATED"]
    # Sent, though the specification has no such field:
    # spec/known-differences.toml, metadata-configurable.
    configurable: bool | None = None


# The parts of a network below are both read and written: a get returns them
# and an update sends them back.


def _without_placeholders(
    addresses: tuple[IPv4Address | Literal[""], ...],
) -> tuple[IPv4Address, ...]:
    return tuple(address for address in addresses if address != "")


def _absent_if_empty(text: str | None) -> str | None:
    return text or None


class DhcpGuarding(Settings):
    """The DHCP servers the network trusts; others' offers are dropped."""

    # The console pads the list with empty strings:
    # spec/known-differences.toml, trusted-dhcp-server-placeholders.
    trusted_dhcp_server_ip_addresses: Annotated[
        tuple[IPv4Address | Literal[""], ...], AfterValidator(_without_placeholders)
    ]
    """The DHCP servers whose offers clients on the network may take."""


class AddressRange(Settings):
    start: IPv4Address
    """The range's first address."""
    stop: IPv4Address
    """The range's last address."""


class PxeConfiguration(Settings):
    server_ip_address: IPv4Address
    """The address of the server clients boot from."""
    filename: str = Field(min_length=1)
    """The boot file clients ask that server for."""


class DhcpRelay(Settings):
    """DHCP requests are relayed to other servers."""

    mode: Literal["RELAY"]
    dhcp_server_ip_addresses: tuple[IPv4Address, ...]
    """The DHCP servers clients' requests are relayed to."""


class DhcpServer(Settings):
    """The network's own DHCP server, as a switch runs it."""

    mode: Literal["SERVER"]
    ip_address_range: AddressRange
    """The addresses the server hands out."""
    lease_time_seconds: int = _LEASE_TIME
    """How long a DHCP lease lasts, in seconds."""
    dns_server_ip_addresses_override: tuple[IPv4Address, ...] | None = None
    """The DNS servers the server gives clients; without them, it chooses
    some itself."""
    # The console returns an empty string for no domain name:
    # spec/known-differences.toml, empty-domain-name.
    domain_name: Annotated[str | None, AfterValidator(_absent_if_empty)] = None
    """The domain name the server gives clients."""
    gateway_ip_address_override: IPv4Address | None = None
    """The default gateway the server gives clients; without it, the
    network's own."""


class GatewayDhcpServer(DhcpServer):
    """The network's own DHCP server, as a gateway runs it."""

    ping_conflict_detection_enabled: bool
    """Whether the server pings an address before it hands it out, to find
    one already in use."""
    ntp_server_ip_addresses: tuple[IPv4Address, ...] | None = None
    """The NTP servers the server gives clients."""
    option43_value: str | None = None
    """DHCP option 43, which must be the Network application's address."""
    pxe_configuration: PxeConfiguration | None = None
    """Network boot (PXE) for clients."""
    tftp_server_address: str | None = None
    """The TFTP server the server gives clients: a host name, URL, or IP
    address."""
    time_offset_seconds: int | None = Field(default=None, ge=-86_400, le=86_400)
    """Clients' time offset from UTC, in seconds."""
    wins_server_ip_addresses: tuple[IPv4Address, ...] | None = None
    """The WINS servers the server gives clients."""
    wpad_url: str | None = None
    """The web proxy auto-discovery (WPAD) URL the server gives clients."""


type SwitchDhcpConfiguration = Annotated[
    DhcpServer | DhcpRelay, Field(discriminator="mode")
]
type GatewayDhcpConfiguration = Annotated[
    GatewayDhcpServer | DhcpRelay, Field(discriminator="mode")
]


class AddressSelector(Settings):
    type: Literal["IP_ADDRESS"]
    value: IPv4Address
    """The address."""


class AddressRangeSelector(AddressRange):
    type: Literal["IP_ADDRESS_RANGE"]


type IpAddressSelector = Annotated[
    AddressSelector | AddressRangeSelector, Field(discriminator="type")
]


class AutoNatOutbound(Settings):
    """Outbound traffic through a WAN takes the address the gateway picks."""

    type: Literal["AUTO"]
    wan_interface_id: ResourceId
    """The ID of the WAN whose addresses the gateway picks from."""
    ip_address_selection_mode: Literal["MAIN", "ALL"]
    """Which of the WAN's addresses the gateway picks from: its main one, or
    all of them."""


class StaticNatOutbound(Settings):
    """Outbound traffic through a WAN takes one of the given addresses."""

    type: Literal["STATIC"]
    wan_interface_id: ResourceId
    """The ID of the WAN the addresses belong to."""
    ip_address_selectors: tuple[IpAddressSelector, ...]
    """The addresses and address ranges outbound traffic takes."""


type NatOutboundConfiguration = Annotated[
    AutoNatOutbound | StaticNatOutbound, Field(discriminator="type")
]


class _Ipv4Configuration(Settings):
    auto_scale_enabled: bool
    """Whether the subnet resizes itself to the number of active DHCP
    leases."""
    host_ip_address: IPv4Address
    """The address the managing device takes on the network."""
    prefix_length: int = Field(ge=8, le=30)
    """The subnet's prefix length, such as 24 for 255.255.255.0."""
    additional_host_ip_subnets: tuple[IPv4Interface, ...] | None = None
    """More subnets on the same VLAN, each as the managing device's address
    and prefix length, such as 198.51.100.1/24."""


class SwitchIpv4Configuration(_Ipv4Configuration):
    dhcp_configuration: SwitchDhcpConfiguration | None = None
    """The switch's DHCP server or relay for the network; without it,
    clients take addresses statically or from another server on the VLAN."""


class GatewayIpv4Configuration(_Ipv4Configuration):
    dhcp_configuration: GatewayDhcpConfiguration | None = None
    """The gateway's DHCP server or relay for the network; without it,
    clients take addresses statically or from another server on the VLAN."""
    nat_outbound_ip_address_configuration: (
        tuple[NatOutboundConfiguration, ...] | None
    ) = None
    """The addresses outbound traffic takes, by WAN; it must name every WAN
    with a static or PPPoE IPv4 connection."""


class Ipv6SuffixRange(Settings):
    start: IPv6Address
    """The suffix of the first address the DHCPv6 server hands out."""
    stop: IPv6Address
    """The suffix of the last address the DHCPv6 server hands out."""


class Ipv6DhcpConfiguration(Settings):
    ip_address_suffix_range: Ipv6SuffixRange
    """The suffixes of the addresses the server hands out."""
    lease_time_seconds: int = _LEASE_TIME
    """How long a DHCPv6 lease lasts, in seconds."""


class Ipv6ClientAddressAssignment(Settings):
    slaac_enabled: bool
    """Whether clients may configure their own addresses (SLAAC). SLAAC,
    DHCPv6, or both must be on."""
    dhcp_configuration: Ipv6DhcpConfiguration | None = None
    """The gateway's DHCPv6 server for the network; without it, SLAAC must
    be on."""


class RouterAdvertisement(Settings):
    priority: Literal["LOW", "MEDIUM", "HIGH"]
    """The priority the gateway's router advertisements carry."""


class _Ipv6Configuration(Settings):
    client_address_assignment: Ipv6ClientAddressAssignment
    """How clients get their IPv6 addresses."""
    additional_host_ip_subnets: tuple[IPv6Interface, ...] | None = None
    """More IPv6 subnets on the same VLAN, each as the gateway's address and
    prefix length."""
    dns_server_ip_addresses_override: tuple[IPv6Address, ...] | None = None
    """The IPv6 DNS servers clients are given; without them, the gateway
    chooses some itself."""
    router_advertisement: RouterAdvertisement | None = None
    """Router advertisements; without them, clients configure no addresses
    themselves and learn no default route, even with DHCPv6."""


class PrefixDelegationIpv6Configuration(_Ipv6Configuration):
    """Addresses from a prefix a WAN delegates."""

    interface_type: Literal["PREFIX_DELEGATION"]
    prefix_delegation_wan_interface_id: ResourceId
    """The ID of the WAN the prefix is delegated from."""


class StaticIpv6Configuration(_Ipv6Configuration):
    interface_type: Literal["STATIC"]
    host_ip_address: IPv6Address
    """The gateway's IPv6 address on the network."""
    prefix_length: int = Field(ge=64, le=127)
    """The IPv6 subnet's prefix length."""


type Ipv6Configuration = Annotated[
    PrefixDelegationIpv6Configuration | StaticIpv6Configuration,
    Field(discriminator="interface_type"),
]


# A network's settings, by management type: what its details and its write
# model share.


class _Common(Settings):
    name: str = Field(min_length=1)
    """The network's name."""
    enabled: bool
    """Whether the network is enabled."""
    # A network the console made itself may have a VLAN ID a write refuses:
    # spec/known-differences.toml, inter-vlan-routing-network.
    vlan_id: AnyVlanId
    """The network's VLAN ID."""
    dhcp_guarding: DhcpGuarding | None = None
    """DHCP guarding; without it, clients may take any DHCP server's
    offer."""


class _Routed(_Common):
    cellular_backup_enabled: bool
    """Whether the network may use cellular data while the WAN connections
    are down."""
    isolation_enabled: bool
    """Whether the network is isolated from all other networks."""


class _Switched(_Routed):
    device_id: ResourceId
    """The ID of the layer 3 switch that manages the network."""
    ipv4_configuration: SwitchIpv4Configuration
    """The network's IPv4 subnet and DHCP, as the switch serves them."""


class _Gatewayed(_Routed):
    internet_access_enabled: bool
    """Whether clients on the network may reach the internet."""
    ipv4_configuration: GatewayIpv4Configuration
    """The network's IPv4 subnet, DHCP, and outbound NAT, as the gateway
    serves them."""
    ipv6_configuration: Ipv6Configuration | None = None
    """The network's IPv6 configuration; without it, the network has no
    IPv6."""
    zone_id: ResourceId | None = None
    """The ID of the firewall zone the network is in."""


# What a create or an update sends.


class _NetworkWrite(WriteModel):
    vlan_id: VlanId
    """The network's VLAN ID: 1 for the site's default network, 2 or more for
    any other."""


class GatewayNetworkWrite(_NetworkWrite, _Gatewayed):
    """A network the site's gateway manages: it routes the network and can
    serve it DHCP."""

    management: Literal["GATEWAY"] = "GATEWAY"
    mdns_forwarding_enabled: bool | None = None
    """Whether the network takes part in mDNS forwarding; without it, the
    site's mDNS setting decides."""


class SwitchNetworkWrite(_NetworkWrite, _Switched):
    """A network a layer 3 switch manages."""

    management: Literal["SWITCH"] = "SWITCH"


class UnmanagedNetworkWrite(_NetworkWrite, _Common):
    """A VLAN nothing in UniFi routes."""

    management: Literal["UNMANAGED"] = "UNMANAGED"


type NetworkWrite = Annotated[
    GatewayNetworkWrite | SwitchNetworkWrite | UnmanagedNetworkWrite,
    Field(discriminator="management"),
]


# What a get returns: a network's settings, and what the console keeps itself.


class _Read(Payload):
    id: NetworkId
    metadata: Metadata
    default: bool
    """Whether this is the site's default network."""


KEPT_BY_CONSOLE = frozenset(
    field.alias or name for name, field in _Read.model_fields.items()
)
"""The wire names of what a network's details hold that the console keeps
itself and a write never sends, which a file read for a write ignores."""


def _project[W: WriteModel](network: BaseModel, write: type[W]) -> W:
    # Every field a write model has, a network of the same type has too, but
    # it may hold a value the write refuses, such as a VLAN ID above 4009.
    try:
        return write(**{name: getattr(network, name) for name in write.model_fields})
    except ValidationError as error:
        refused = tuple(
            dict.fromkeys(
                write.model_fields[name].alias or name
                for name in (str(problem["loc"][0]) for problem in error.errors())
            )
        )
        raise UnwritableError(
            f"The network holds values the API refuses in a write, so it "
            f"cannot be updated: {', '.join(refused)}.",
            fields=refused,
            code="unwritable_values",
        ) from None


class GatewayNetwork(_Gatewayed, _Read):
    management: Literal["GATEWAY"]
    mdns_forwarding_enabled: bool

    def as_write(self) -> GatewayNetworkWrite:
        """What an update would send to keep the network as it is."""
        return _project(self, GatewayNetworkWrite)


class SwitchNetwork(_Switched, _Read):
    management: Literal["SWITCH"]

    def as_write(self) -> SwitchNetworkWrite:
        """What an update would send to keep the network as it is."""
        return _project(self, SwitchNetworkWrite)


class UnmanagedNetwork(_Common, _Read):
    management: Literal["UNMANAGED"]

    def as_write(self) -> UnmanagedNetworkWrite:
        """What an update would send to keep the network as it is."""
        return _project(self, UnmanagedNetworkWrite)


type Network = Annotated[
    GatewayNetwork | SwitchNetwork | UnmanagedNetwork,
    Field(discriminator="management"),
]


# What a list returns.


class _Summary(_Read):
    name: str
    enabled: bool
    vlan_id: AnyVlanId


class GatewayNetworkSummary(_Summary):
    management: Literal["GATEWAY"]
    zone_id: ResourceId | None = None


class SwitchNetworkSummary(_Summary):
    management: Literal["SWITCH"]
    device_id: ResourceId


class UnmanagedNetworkSummary(_Summary):
    management: Literal["UNMANAGED"]


type NetworkSummary = Annotated[
    GatewayNetworkSummary | SwitchNetworkSummary | UnmanagedNetworkSummary,
    Field(discriminator="management"),
]


# What refers to a network.


class NetworkReference(Payload):
    reference_id: ResourceId


class NetworkReferenceResource(Payload):
    """The resources of one type that refer to a network."""

    resource_type: Literal[
        "CLIENT",
        "DEVICE",
        "STATIC_ROUTE",
        "OSPF_ROUTE",
        "NEXT_AI",
        "WIFI",
        "NAT_RULE",
        "SD_WAN",
        "WAN",
    ]
    reference_count: int = Field(ge=1)
    references: tuple[NetworkReference, ...] | None = None


class NetworkReferences(Payload):
    reference_resources: tuple[NetworkReferenceResource, ...]


NETWORK_FILTERS = Filterable(
    properties=(
        FilterProperty(name="management", type="STRING", functions=EQUALITY),
        FilterProperty(name="id", type="UUID", functions=EQUALITY),
        FilterProperty(name="name", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(
            name="enabled", type="BOOLEAN", functions=frozenset({"eq", "ne"})
        ),
        FilterProperty(name="vlanId", type="INTEGER", functions=EQUALITY | ORDER),
        FilterProperty(name="deviceId", type="UUID", functions=EQUALITY | PRESENCE),
        FilterProperty(name="metadata.origin", type="STRING", functions=EQUALITY),
    )
)

_PAGE = TypeAdapter(Page[NetworkSummary])
_NETWORK = TypeAdapter(Network)
_REFERENCES = TypeAdapter(NetworkReferences)


class Networks(Listing[NetworkSummary]):
    """The networks of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            f"sites/{site_id}/networks",
            page=_PAGE,
            filters=NETWORK_FILTERS,
            noun="network",
        )

    async def get(self, network_id: NetworkId) -> Network:
        """The network ``network_id``, in full."""
        return await self._transport.get(f"{self._path}/{network_id}", _NETWORK)

    async def create(self, network: NetworkWrite) -> Network:
        """Create ``network``, and return it as the console made it."""
        return await self._transport.send(
            "POST", self._path, body=network, parsed=_NETWORK
        )

    async def update(self, network_id: NetworkId, network: NetworkWrite) -> Network:
        """Replace the network ``network_id`` with ``network``: what
        ``network`` leaves out is reset to the console's default.

        A network the console holds fields of that ucli does not know is
        refused, because the update would reset them too.
        """
        unknown = (await self.get(network_id)).unknown_fields()
        if unknown:
            raise UnwritableError(
                f"The network has fields ucli does not know, which an update "
                f"would reset: {', '.join(unknown)}. Change it in UniFi Network "
                f"instead, or with a ucli that knows them.",
                fields=unknown,
            )
        return await self._transport.send(
            "PUT", f"{self._path}/{network_id}", body=network, parsed=_NETWORK
        )

    async def delete(self, network_id: NetworkId, *, force: bool = False) -> None:
        """Delete the network ``network_id``; ``force`` deletes it even
        while other resources refer to it."""
        await self._transport.delete(
            f"{self._path}/{network_id}", params={"force": "true"} if force else None
        )

    async def references(self, network_id: NetworkId) -> NetworkReferences:
        """What refers to the network ``network_id``, by resource type."""
        return await self._transport.get(
            f"{self._path}/{network_id}/references", _REFERENCES
        )
