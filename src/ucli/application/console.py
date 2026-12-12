"""The console a command works on: a client opened from a connection, and the
site its commands use, resolved when one first needs it."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx

from ucli.application.profiles import Connection
from ucli.client import Client
from ucli.resources.acl_rules import AclRules
from ucli.resources.clients import Clients
from ucli.resources.device_tags import DeviceTags
from ucli.resources.devices import Devices
from ucli.resources.dns_policies import DnsPolicies
from ucli.resources.firewall_policies import FirewallPolicies
from ucli.resources.firewall_zones import FirewallZones
from ucli.resources.networks import Networks
from ucli.resources.radius_profiles import RadiusProfiles
from ucli.resources.sites import SiteId
from ucli.resources.switching import Lags, McLagDomains, SwitchStacks
from ucli.resources.traffic_matching_lists import TrafficMatchingLists
from ucli.resources.vpn import SiteToSiteVpnTunnels, VpnServers
from ucli.resources.wans import Wans

DEFAULT_SITE = "default"
"""The site every console has, used when nothing names another."""


class Console:
    """An open console: ``client`` reaches it, and ``site`` names, by name or
    ID, the site its site's resources belong to."""

    def __init__(self, client: Client, *, site: str) -> None:
        self.client = client
        self._site = site
        self._site_id: SiteId | None = None

    async def site_id(self) -> SiteId:
        """The ID of the site, resolved by the first call."""
        if self._site_id is None:
            self._site_id = await self.client.sites.resolve(self._site)
        return self._site_id

    async def networks(self) -> Networks:
        """The site's networks."""
        return self.client.networks(await self.site_id())

    async def devices(self) -> Devices:
        """The devices the site has adopted."""
        return self.client.devices(await self.site_id())

    async def dns_policies(self) -> DnsPolicies:
        """The site's DNS policies."""
        return self.client.dns_policies(await self.site_id())

    async def traffic_matching_lists(self) -> TrafficMatchingLists:
        """The site's traffic matching lists."""
        return self.client.traffic_matching_lists(await self.site_id())

    async def acl_rules(self) -> AclRules:
        """The site's ACL rules."""
        return self.client.acl_rules(await self.site_id())

    async def firewall_zones(self) -> FirewallZones:
        """The site's firewall zones."""
        return self.client.firewall_zones(await self.site_id())

    async def firewall_policies(self) -> FirewallPolicies:
        """The site's firewall policies."""
        return self.client.firewall_policies(await self.site_id())

    async def clients(self) -> Clients:
        """The clients connected to the site."""
        return self.client.clients(await self.site_id())

    async def device_tags(self) -> DeviceTags:
        """The site's device tags."""
        return self.client.device_tags(await self.site_id())

    async def radius_profiles(self) -> RadiusProfiles:
        """The site's RADIUS profiles."""
        return self.client.radius_profiles(await self.site_id())

    async def vpn_servers(self) -> VpnServers:
        """The site's VPN servers."""
        return self.client.vpn_servers(await self.site_id())

    async def site_to_site_vpn_tunnels(self) -> SiteToSiteVpnTunnels:
        """The site's site-to-site VPN tunnels."""
        return self.client.site_to_site_vpn_tunnels(await self.site_id())

    async def wans(self) -> Wans:
        """The site's WANs."""
        return self.client.wans(await self.site_id())

    async def lags(self) -> Lags:
        """The site's LAGs."""
        return self.client.lags(await self.site_id())

    async def mc_lag_domains(self) -> McLagDomains:
        """The site's MC-LAG domains."""
        return self.client.mc_lag_domains(await self.site_id())

    async def switch_stacks(self) -> SwitchStacks:
        """The site's switch stacks."""
        return self.client.switch_stacks(await self.site_id())


@asynccontextmanager
async def opened(
    connection: Connection,
    *,
    site: str | None,
    http: httpx.AsyncBaseTransport | None = None,
) -> AsyncGenerator[Console]:
    """The console of ``connection``, open until the block ends. Its site is
    ``site``, else the connection's, else ``default``; ``http`` replaces the
    network, for tests."""
    async with connection.client(http=http) as client:
        yield Console(client, site=site or connection.site or DEFAULT_SITE)
