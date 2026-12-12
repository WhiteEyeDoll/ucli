"""VPN servers and site-to-site VPN tunnels: the VPNs of a site's gateway,
which a firewall policy's traffic filters name by their IDs.

Neither list has a get, and both list a VPN's overview: its type, name, and
origin, not its configuration.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from ucli.filters import EQUALITY, PRESENCE, SAME, Filterable, FilterProperty
from ucli.models import Item, Metadata, Payload
from ucli.resources.listing import BY_ID, BY_NAME, BY_ORIGIN, Endpoint, Identified
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type VpnServerId = UUID
type SiteToSiteVpnTunnelId = UUID


class VpnServer(Item):
    """A VPN server, as the list of them shows it."""

    id: VpnServerId
    type: Literal["L2TP", "OPENVPN", "PPTP", "UID", "WIREGUARD"]
    name: str
    enabled: bool
    metadata: Metadata


class UserDefinedTunnelMetadata(Payload):
    """Where a site-to-site VPN tunnel a user made came from."""

    origin: Literal["USER_DEFINED"]


class DerivedTunnelMetadata(Payload):
    """Where a site-to-site VPN tunnel the console derived came from."""

    origin: Literal["DERIVED"]
    source: Literal["SDWAN"]
    """What the tunnel is derived from: SD-WAN."""


type TunnelMetadata = Annotated[
    UserDefinedTunnelMetadata | DerivedTunnelMetadata, Field(discriminator="origin")
]


class SiteToSiteVpnTunnel(Item):
    """A site-to-site VPN tunnel, as the list of them shows it."""

    id: SiteToSiteVpnTunnelId
    type: Literal["IPSEC", "OPENVPN", "WIREGUARD"]
    name: str
    metadata: TunnelMetadata


_KNOWN_BY = (
    FilterProperty(name="type", type="STRING", functions=EQUALITY),
    BY_ID,
    BY_NAME,
    BY_ORIGIN,
)

VPN_SERVER_FILTERS = Filterable(
    properties=(
        *_KNOWN_BY,
        FilterProperty(name="enabled", type="BOOLEAN", functions=SAME),
    )
)

SITE_TO_SITE_VPN_TUNNEL_FILTERS = Filterable(
    properties=(
        *_KNOWN_BY,
        FilterProperty(
            name="metadata.source", type="STRING", functions=EQUALITY | PRESENCE
        ),
    )
)


class VpnServers(Identified[VpnServer]):
    """The VPN servers of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/vpn/servers",
                filters=VPN_SERVER_FILTERS,
                noun="VPN server",
            ),
            page=TypeAdapter(Page[VpnServer]),
        )


class SiteToSiteVpnTunnels(Identified[SiteToSiteVpnTunnel]):
    """The site-to-site VPN tunnels of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/vpn/site-to-site-tunnels",
                filters=SITE_TO_SITE_VPN_TUNNEL_FILTERS,
                noun="site-to-site VPN tunnel",
            ),
            page=TypeAdapter(Page[SiteToSiteVpnTunnel]),
        )
