"""``ucli vpn-servers`` and ``ucli site-to-site-vpn-tunnels``: the VPNs of a
site's gateway, by their overviews."""

from collections.abc import Mapping
from uuid import UUID

import typer

from ucli.application.console import Console
from ucli.cli.output import text
from ucli.cli.resources import ListingKind, add_listing
from ucli.resources.vpn import (
    DerivedTunnelMetadata,
    SiteToSiteVpnTunnel,
    SiteToSiteVpnTunnels,
    VpnServer,
    VpnServers,
)


class _VpnServers(ListingKind[VpnServer]):
    noun = "VPN server"
    plural = "VPN servers"
    filter_example = "type.eq('WIREGUARD')"
    columns = ("NAME", "TYPE", "ENABLED", "ORIGIN", "ID")

    async def opened(self, console: Console) -> VpnServers:
        return await console.vpn_servers()

    def row(self, item: VpnServer, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            item.name,
            item.type,
            text(item.enabled),
            item.metadata.origin,
            str(item.id),
        )


class _SiteToSiteVpnTunnels(ListingKind[SiteToSiteVpnTunnel]):
    noun = "site-to-site VPN tunnel"
    plural = "site-to-site VPN tunnels"
    filter_example = "type.eq('IPSEC')"
    columns = ("NAME", "TYPE", "ORIGIN", "SOURCE", "ID")

    async def opened(self, console: Console) -> SiteToSiteVpnTunnels:
        return await console.site_to_site_vpn_tunnels()

    def row(
        self, item: SiteToSiteVpnTunnel, named: Mapping[UUID, str]
    ) -> tuple[str, ...]:
        return (
            item.name,
            item.type,
            item.metadata.origin,
            _source(item),
            str(item.id),
        )


servers = typer.Typer(help="The VPN servers of a site's gateway.", no_args_is_help=True)
add_listing(servers, _VpnServers())

tunnels = typer.Typer(
    help="The site-to-site VPN tunnels of a site's gateway.", no_args_is_help=True
)
add_listing(tunnels, _SiteToSiteVpnTunnels())


def _source(tunnel: SiteToSiteVpnTunnel) -> str:
    match tunnel.metadata:
        case DerivedTunnelMetadata(source=source):
            return source
        case _:
            return ""
