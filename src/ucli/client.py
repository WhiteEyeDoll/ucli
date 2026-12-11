"""``Client``, the library's entry point: one session to one console."""

from types import TracebackType
from typing import Self

import httpx
from pydantic import SecretStr, TypeAdapter

from ucli.models import Payload
from ucli.resources.acl_rules import AclRules
from ucli.resources.devices import Devices
from ucli.resources.dns_policies import DnsPolicies
from ucli.resources.firewall_policies import FirewallPolicies
from ucli.resources.firewall_zones import FirewallZones
from ucli.resources.networks import Networks
from ucli.resources.sites import SiteId, Sites
from ucli.resources.traffic_matching_lists import TrafficMatchingLists
from ucli.transport import DEFAULT_TIMEOUT, Tls, Transport


class ApplicationInfo(Payload):
    """The UniFi Network application the console runs."""

    application_version: str


_INFO = TypeAdapter(ApplicationInfo)


class Client:
    """The integration API of the console at ``url``, such as
    ``https://192.0.2.1``, reached with ``api_key``.

    Use it in ``async with``, which closes its session on leaving. ``tls``
    says how to check the console's certificate, and ``timeout`` how many
    seconds to wait for it; ``http`` replaces the network, for tests.
    """

    def __init__(
        self,
        url: str,
        *,
        api_key: SecretStr,
        tls: Tls = "verify",
        timeout: float = DEFAULT_TIMEOUT,
        http: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._transport = Transport(
            url, api_key=api_key, tls=tls, timeout=timeout, http=http
        )
        self.sites = Sites(self._transport)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._transport.aclose()

    async def info(self) -> ApplicationInfo:
        """The version of the Network application the console runs."""
        return await self._transport.get("info", _INFO)

    def networks(self, site_id: SiteId) -> Networks:
        """The networks of the site ``site_id``; this sends nothing."""
        return Networks(self._transport, site_id)

    def dns_policies(self, site_id: SiteId) -> DnsPolicies:
        """The DNS policies of the site ``site_id``; this sends nothing."""
        return DnsPolicies(self._transport, site_id)

    def devices(self, site_id: SiteId) -> Devices:
        """The devices the site ``site_id`` has adopted; this sends nothing."""
        return Devices(self._transport, site_id)

    def traffic_matching_lists(self, site_id: SiteId) -> TrafficMatchingLists:
        """The traffic matching lists of the site ``site_id``; this sends
        nothing."""
        return TrafficMatchingLists(self._transport, site_id)

    def acl_rules(self, site_id: SiteId) -> AclRules:
        """The ACL rules of the site ``site_id``; this sends nothing."""
        return AclRules(self._transport, site_id)

    def firewall_zones(self, site_id: SiteId) -> FirewallZones:
        """The firewall zones of the site ``site_id``; this sends nothing."""
        return FirewallZones(self._transport, site_id)

    def firewall_policies(self, site_id: SiteId) -> FirewallPolicies:
        """The firewall policies of the site ``site_id``; this sends nothing."""
        return FirewallPolicies(self._transport, site_id)
