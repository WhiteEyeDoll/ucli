"""An in-memory fake of the integration API's sites, networks, DNS policies,
devices, traffic matching lists, ACL rules, firewall zones, and firewall
policies, served through ``httpx.MockTransport``, for tests of the client and
its resources.

It answers as the test server does: pages of at most ``limit`` items, the
filter syntax evaluated on each item's wire form, and the API's error bodies.
"""

import json
import re
from collections.abc import Callable, Mapping
from fnmatch import fnmatchcase
from uuid import UUID

import httpx
from pydantic import SecretStr

from ucli.application.profiles import Connection
from ucli.filters import Combination, Comparison, Expression, Negation, parse
from ucli.transport import Tls

API_KEY = "test-api-key"
URL = "https://console.invalid"
PREFIX = "/proxy/network/integration/v1/"
SITE_ID = UUID("00000000-0000-4000-8000-0000000000a1")
ITEM_IDS = UUID("00000000-0000-4000-8000-000000000100").int
"""Items the fake creates are numbered from here: ...0101, ...0102."""

type Wire = dict[str, object]
type Handler = Callable[..., httpx.Response]


def connection(
    *,
    profile: str | None = None,
    site: str | None = None,
    tls: Tls = "verify",
    timeout: float = 10,
) -> Connection:
    """A connection to the fake console, as a profile or the environment
    would give one."""
    return Connection(
        profile=profile,
        url=URL,
        api_key=SecretStr(API_KEY),
        tls=tls,
        timeout=timeout,
        site=site,
    )


def site(name: str, reference: str, site_id: UUID = SITE_ID) -> Wire:
    return {"id": str(site_id), "internalReference": reference, "name": name}


def unmanaged(name: str, vlan_id: int, **extra: object) -> Wire:
    """What a create sends for an unmanaged network."""
    return {
        "management": "UNMANAGED",
        "name": name,
        "enabled": True,
        "vlanId": vlan_id,
        **extra,
    }


def error_body(status: int, code: str, message: str) -> Wire:
    return {
        "statusCode": status,
        "statusName": httpx.codes.get_reason_phrase(status).upper(),
        "code": code,
        "message": message,
        "timestamp": "2026-01-02T03:04:05Z",
        "requestPath": "/integration/v1/",
        "requestId": "00000000-0000-4000-8000-00000000e001",
    }


def a_record(domain: str, address: str, **extra: object) -> Wire:
    """What a create sends for an A record."""
    return {
        "type": "A_RECORD",
        "domain": domain,
        "enabled": True,
        "ipv4Address": address,
        "ttlSeconds": 300,
        **extra,
    }


DNS_POLICIES: list[Wire] = [
    a_record("nas.example.com", "192.0.2.10"),
    {
        "type": "AAAA_RECORD",
        "domain": "nas.example.com",
        "enabled": True,
        "ipv6Address": "2001:db8::10",
        "ttlSeconds": 300,
    },
    {
        "type": "CNAME_RECORD",
        "domain": "files.example.com",
        "enabled": False,
        "targetDomain": "nas.example.com",
        "ttlSeconds": 604800,
    },
    {
        "type": "MX_RECORD",
        "domain": "example.com",
        "enabled": True,
        "mailServerDomain": "mail.example.com",
        "priority": 10,
    },
    {
        "type": "SRV_RECORD",
        "domain": "example.com",
        "enabled": True,
        "service": "_ldap",
        "protocol": "_tcp",
        "serverDomain": "ldap.example.com",
        "port": 389,
        "priority": 10,
        "weight": 5,
    },
    {
        "type": "TXT_RECORD",
        "domain": "example.com",
        "enabled": True,
        "text": "v=spf1 -all",
    },
    {
        "type": "FORWARD_DOMAIN",
        "domain": "corp.example.com",
        "enabled": True,
        "ipAddress": "2001:db8::53",
    },
]
"""A DNS policy of each type, as a create sends it."""

_PORT = {"state": "UP", "connector": "RJ45", "maxSpeedMbps": 1000, "speedMbps": 1000}
DEVICES: list[Wire] = [
    {
        "macAddress": "00:00:5e:00:53:01",
        "ipAddress": "192.0.2.2",
        "name": "Gateway",
        "model": "UCG Max",
        "supported": True,
        "state": "ONLINE",
        "firmwareVersion": "4.1.13",
        "firmwareUpdatable": False,
        "configurationId": "c17054dfe80d1168",
        "adoptedAt": "2026-01-02T03:04:05Z",
        "features": {},
        "interfaces": {},
    },
    {
        "macAddress": "00:00:5e:00:53:02",
        "ipAddress": "192.0.2.3",
        "name": "Switch",
        "model": "USW Pro Max 24",
        "supported": True,
        "state": "ONLINE",
        "firmwareVersion": "7.4.1",
        "firmwareUpdatable": True,
        "configurationId": "31e15e7b0921d4ae",
        "adoptedAt": "2026-01-02T03:04:05Z",
        "provisionedAt": "2026-01-02T03:05:00Z",
        "features": {"switching": {"lags": []}},
        "interfaces": {
            "ports": [
                {"idx": 1, **_PORT},
                {
                    "idx": 2,
                    **_PORT,
                    "poe": {
                        "enabled": True,
                        "standard": "802.3at",
                        "state": "UP",
                        "type": 2,
                    },
                },
            ]
        },
    },
    {
        "macAddress": "00:00:5e:00:53:03",
        "ipAddress": "192.0.2.4",
        "name": "Hall",
        "model": "U7 Pro",
        "supported": True,
        "state": "OFFLINE",
        "firmwareUpdatable": False,
        "configurationId": "5c4b1e2d0f3a6978",
        "features": {"accessPoint": {}},
        "interfaces": {
            "radios": [
                {
                    "wlanStandard": "802.11be",
                    "frequencyGHz": 2.4,
                    "channelWidthMHz": 20,
                    "channel": 6,
                    "txPowerMode": "AUTO",
                },
                {
                    "wlanStandard": "802.11be",
                    "frequencyGHz": 6,
                    "channelWidthMHz": 320,
                    "txPowerMode": "HIGH",
                },
            ]
        },
    },
]
"""A gateway, a switch, and an access point, as a get shows them."""

TRAFFIC_MATCHING_LISTS: list[Wire] = [
    {
        "type": "PORTS",
        "name": "web",
        "items": [
            {"type": "PORT_NUMBER", "value": 443},
            {"type": "PORT_NUMBER_RANGE", "start": 8000, "stop": 8080},
        ],
    },
    {
        "type": "IPV4_ADDRESSES",
        "name": "servers",
        "items": [
            {"type": "IP_ADDRESS", "value": "192.0.2.5"},
            {"type": "IP_ADDRESS_RANGE", "start": "192.0.2.10", "stop": "192.0.2.20"},
            {"type": "SUBNET", "value": "198.51.100.0/24"},
        ],
    },
    {
        "type": "IPV6_ADDRESSES",
        "name": "servers6",
        "items": [
            {"type": "IP_ADDRESS", "value": "2001:db8::5"},
            {"type": "SUBNET", "value": "2001:db8:1::/64"},
        ],
    },
]
"""A traffic matching list of each type, as a create sends it."""

ACL_RULES: list[Wire] = [
    {
        "type": "IPV4",
        "name": "guests to servers",
        "description": "No guest reaches a server",
        "action": "BLOCK",
        "enabled": True,
        "protocolFilter": ["TCP"],
        "sourceFilter": {
            "type": "NETWORKS",
            "networkIds": ["00000000-0000-4000-8000-0000000000c1"],
        },
        "destinationFilter": {
            "type": "IP_ADDRESSES_OR_SUBNETS",
            "ipAddressesOrSubnets": ["192.0.2.5", "198.51.100.0/24"],
            "portFilter": [22, 443],
        },
        "enforcingDeviceFilter": {
            "type": "DEVICES",
            "deviceIds": ["00000000-0000-4000-8000-0000000000d1"],
        },
    },
    {"type": "IPV4", "name": "allow all", "action": "ALLOW", "enabled": False},
    {
        "type": "MAC",
        "name": "camera",
        "action": "BLOCK",
        "enabled": True,
        "networkIdFilter": "00000000-0000-4000-8000-0000000000c1",
        "sourceFilter": {
            "type": "MAC_ADDRESSES",
            "macAddresses": ["aa:bb:cc:00:00:00"],
            "prefixLength": 24,
        },
    },
]
"""ACL rules of both types, as a create sends them."""

INTERNAL_ZONE_ID = "00000000-0000-4000-8000-0000000000e1"
EXTERNAL_ZONE_ID = "00000000-0000-4000-8000-0000000000e2"

FIREWALL_ZONES: list[Wire] = [
    {
        "id": INTERNAL_ZONE_ID,
        "name": "Internal",
        "networkIds": ["00000000-0000-4000-8000-0000000000c1"],
        "metadata": {"origin": "SYSTEM_DEFINED", "configurable": True},
    },
    {
        "id": EXTERNAL_ZONE_ID,
        "name": "External",
        "networkIds": [],
        "metadata": {"origin": "SYSTEM_DEFINED", "configurable": False},
    },
    {"name": "cameras", "networkIds": []},
]
"""A configurable and an unconfigurable system-defined zone, as a get shows
them, and a custom zone, as a create sends it."""

FIREWALL_POLICIES: list[Wire] = [
    {
        "name": "no telnet out",
        "enabled": True,
        "action": {"type": "BLOCK"},
        "source": {
            "zoneId": INTERNAL_ZONE_ID,
            "trafficFilter": {
                "type": "NETWORK",
                "networkFilter": {
                    "networkIds": ["00000000-0000-4000-8000-0000000000c1"],
                    "matchOpposite": False,
                },
            },
        },
        "destination": {
            "zoneId": EXTERNAL_ZONE_ID,
            "trafficFilter": {
                "type": "PORT",
                "portFilter": {
                    "type": "PORTS",
                    "items": [{"type": "PORT_NUMBER", "value": 23}],
                    "matchOpposite": False,
                },
            },
        },
        "ipProtocolScope": {
            "ipVersion": "IPV4",
            "protocolFilter": {
                "type": "NAMED_PROTOCOL",
                "protocol": {"name": "TCP"},
                "matchOpposite": False,
            },
        },
        "connectionStateFilter": ["ESTABLISHED", "NEW"],
        "loggingEnabled": False,
        "schedule": {
            "mode": "EVERY_WEEK",
            "repeatOnDays": ["FRIDAY", "MONDAY"],
            "timeFilter": {"startTime": "08:00", "stopTime": "17:00"},
        },
    },
    {
        "name": "addresses and ports",
        "enabled": True,
        "action": {"type": "REJECT"},
        "source": {"zoneId": INTERNAL_ZONE_ID},
        "destination": {
            "zoneId": EXTERNAL_ZONE_ID,
            "trafficFilter": {
                "type": "IP_ADDRESS",
                "ipAddressFilter": {
                    "type": "IP_ADDRESSES",
                    "items": [
                        {"type": "IP_ADDRESS", "value": "192.0.2.5"},
                        {
                            "type": "IP_ADDRESS_RANGE",
                            "start": "192.0.2.10",
                            "stop": "192.0.2.20",
                        },
                        {"type": "SUBNET", "value": "198.51.100.0/24"},
                    ],
                    "matchOpposite": False,
                },
                "portFilter": {
                    "type": "PORTS",
                    "items": [
                        {"type": "PORT_NUMBER", "value": 443},
                        {"type": "PORT_NUMBER_RANGE", "start": 8000, "stop": 8080},
                    ],
                    "matchOpposite": False,
                },
            },
        },
        "ipProtocolScope": {
            "ipVersion": "IPV4",
            "protocolFilter": {
                "type": "NAMED_PROTOCOL",
                "protocol": {"name": "TCP"},
                "matchOpposite": False,
            },
        },
        "loggingEnabled": True,
    },
    {
        "name": "regions every day",
        "description": "Both IP versions, to regions the console reorders.",
        "enabled": False,
        "action": {"type": "ALLOW", "allowReturnTraffic": False},
        "source": {"zoneId": INTERNAL_ZONE_ID},
        "destination": {
            "zoneId": EXTERNAL_ZONE_ID,
            "trafficFilter": {
                "type": "REGION",
                "regionFilter": {"regions": ["FI", "SE"]},
            },
        },
        "ipProtocolScope": {
            "ipVersion": "IPV4_AND_IPV6",
            "protocolFilter": {
                "type": "NAMED_PROTOCOL",
                "protocol": {"name": "UDP"},
                "matchOpposite": False,
            },
        },
        "loggingEnabled": False,
        "schedule": {
            "mode": "EVERY_DAY",
            "timeFilter": {"startTime": "22:00", "stopTime": "23:30"},
        },
    },
    {
        "name": "echo once",
        "enabled": True,
        "action": {"type": "BLOCK"},
        "source": {"zoneId": INTERNAL_ZONE_ID},
        "destination": {"zoneId": EXTERNAL_ZONE_ID},
        "ipProtocolScope": {
            "ipVersion": "IPV4",
            "protocolFilter": {
                "type": "NAMED_PROTOCOL",
                "protocol": {"name": "ICMP", "typenameFilter": "ECHO_REQUEST"},
                "matchOpposite": False,
            },
        },
        "connectionStateFilter": ["NEW"],
        "ipsecFilter": "MATCH_NOT_ENCRYPTED",
        "loggingEnabled": False,
        "schedule": {
            "mode": "ONE_TIME_ONLY",
            "date": "2030-01-01",
            "timeFilter": {"startTime": "08:00", "stopTime": "17:00"},
        },
    },
    {
        "name": "not gre from a device",
        "enabled": True,
        "action": {"type": "BLOCK"},
        "source": {
            "zoneId": INTERNAL_ZONE_ID,
            "trafficFilter": {
                "type": "MAC_ADDRESS",
                "macAddressFilter": {"macAddresses": ["aa:bb:cc:00:11:22"]},
            },
        },
        "destination": {
            "zoneId": EXTERNAL_ZONE_ID,
            "trafficFilter": {
                "type": "DOMAIN",
                "domainFilter": {"type": "DOMAINS", "domains": ["example.com"]},
            },
        },
        "ipProtocolScope": {
            "ipVersion": "IPV4",
            "protocolFilter": {
                "type": "PROTOCOL_NUMBER",
                "protocolNumber": 47,
                "matchOpposite": True,
            },
        },
        "loggingEnabled": False,
        "schedule": {
            "mode": "CUSTOM",
            "startDate": "2030-01-01",
            "stopDate": "2030-02-01",
            "repeatOnDays": ["SATURDAY", "SUNDAY"],
        },
    },
]
"""A policy of each action, protocol, kind of traffic filter, and schedule
the test server takes, as a create sends it, with sets in the order ucli
writes them."""

DERIVED_FIREWALL_POLICY: Wire = {
    "enabled": True,
    "action": {"type": "ALLOW", "allowReturnTraffic": False},
    "source": {"zoneId": INTERNAL_ZONE_ID},
    "destination": {"zoneId": EXTERNAL_ZONE_ID},
    "ipProtocolScope": {"ipVersion": "IPV4_AND_IPV6"},
    "loggingEnabled": False,
    "index": 2147483646,
    "metadata": {"origin": "DERIVED"},
}
"""A policy the console derives, which has no name
(spec/known-differences.toml: unnamed-derived-policy), as a get shows it."""


DEVICE_STATISTICS: Wire = {
    "uptimeSec": 15517,
    "lastHeartbeatAt": "2026-01-02T04:05:06Z",
    "nextHeartbeatAt": "2026-01-02T04:05:20Z",
    "loadAverage1Min": 0.12,
    "loadAverage5Min": 0.08,
    "loadAverage15Min": 0.05,
    "cpuUtilizationPct": 2.0,
    "memoryUtilizationPct": 50.0,
    "uplink": {"txRateBps": 1200, "rxRateBps": 3400},
    "interfaces": {
        "radios": [
            {"frequencyGHz": 2.4, "txRetriesPct": 1.5},
            {"frequencyGHz": 5},
        ]
    },
}
"""The latest statistics of every adopted device, as the console shows them."""

_GUEST_SINCE = "2026-01-02T03:00:00Z"

CLIENTS: list[Wire] = [
    {
        "type": "WIRED",
        "name": "lobby-pc",
        "connectedAt": _GUEST_SINCE,
        "ipAddress": "192.0.2.50",
        "macAddress": "00:00:5e:00:53:50",
        "uplinkDeviceId": "00000000-0000-4000-8000-0000000000d1",
        "access": {
            "type": "GUEST",
            "authorized": True,
            "authorization": {
                "authorizationMethod": "VOUCHER",
                "authorizedAt": _GUEST_SINCE,
                "expiresAt": "2026-01-02T11:00:00Z",
                "voucherId": "00000000-0000-4000-8000-0000000000e3",
                "usage": {
                    "bytes": 1000,
                    "durationSec": 60,
                    "rxBytes": 600,
                    "txBytes": 400,
                },
            },
        },
    },
    {
        "type": "WIRELESS",
        "name": "visitor-phone",
        "connectedAt": _GUEST_SINCE,
        "ipAddress": "192.0.2.51",
        "macAddress": "00:00:5e:00:53:51",
        "uplinkDeviceId": "00000000-0000-4000-8000-0000000000d2",
        "access": {"type": "GUEST", "authorized": False},
    },
    {
        "type": "WIRELESS",
        "name": "laptop",
        "ipAddress": "2001:db8::52",
        "macAddress": "00:00:5e:00:53:52",
        "uplinkDeviceId": "00000000-0000-4000-8000-0000000000d2",
        "access": {"type": "DEFAULT"},
    },
    {
        "type": "VPN",
        "name": "road-warrior",
        "ipAddress": "192.0.2.200",
        "access": {"type": "DEFAULT"},
    },
    {"type": "TELEPORT", "name": "teleport-1", "access": {"type": "DEFAULT"}},
]
"""A client of each type, and guests authorized and not, as a get shows
them; the test server has no clients, so these follow the specification."""

COUNTRIES: list[Wire] = [
    {"code": "FI", "name": "Finland"},
    {"code": "SE", "name": "Sweden"},
]
"""Countries, as the console lists them."""

DPI_APPLICATIONS: list[Wire] = [{"id": 3, "name": "ICQ"}, {"id": 5, "name": "DingTalk"}]
"""DPI applications, as the console lists them."""

DPI_CATEGORIES: list[Wire] = [
    {"id": 0, "name": "Instant messengers"},
    {"id": 15, "name": "Web instant messengers"},
]
"""DPI categories, as the console lists them."""

PENDING_DEVICES: list[Wire] = [
    {
        "macAddress": "00:00:5e:00:53:21",
        "ipAddress": "192.0.2.21",
        "model": "U7 Pro",
        "state": "PENDING_ADOPTION",
        "supported": True,
        "firmwareVersion": "8.0.12",
        "firmwareUpdatable": True,
        "features": ["accessPoint"],
        "adoptionTargetSiteIds": [str(SITE_ID)],
    },
    {
        "macAddress": "00:00:5e:00:53:22",
        "ipAddress": "192.0.2.22",
        "model": "USW Flex Mini",
        "state": "PENDING_ADOPTION",
        "supported": False,
        "firmwareUpdatable": False,
        "features": ["switching"],
        "adoptionTargetSiteIds": [],
    },
]
"""Devices pending adoption, as the console lists them."""

SWITCH_IDS = (
    "00000000-0000-4000-8000-0000000000d1",
    "00000000-0000-4000-8000-0000000000d2",
)
"""The switches the switching samples name, by their device IDs."""

_USER_DEFINED = {"origin": "USER_DEFINED"}

LISTED: dict[str, list[Wire]] = {
    "device-tags": [
        {
            "name": "lobby",
            "deviceIds": ["00000000-0000-4000-8000-0000000000d1"],
            "metadata": {"origin": "USER_DEFINED"},
        }
    ],
    "radius/profiles": [
        {
            "name": "Default",
            "metadata": {"origin": "SYSTEM_DEFINED", "configurable": True},
        },
        {"name": "UID", "metadata": {"origin": "DERIVED"}},
    ],
    "vpn/servers": [
        {
            "type": "WIREGUARD",
            "name": "home",
            "enabled": True,
            "metadata": {"origin": "USER_DEFINED"},
        }
    ],
    "vpn/site-to-site-tunnels": [
        {"type": "IPSEC", "name": "office", "metadata": {"origin": "USER_DEFINED"}},
        {
            "type": "WIREGUARD",
            "name": "branch",
            "metadata": {"origin": "DERIVED", "source": "SDWAN"},
        },
    ],
    "wans": [{"name": "Internet 1"}],
    "switching/lags": [
        {
            "type": "LOCAL",
            "members": [{"deviceId": SWITCH_IDS[0], "portIdxs": [1, 2]}],
            "metadata": _USER_DEFINED,
        },
        {
            "type": "MULTI_CHASSIS",
            "mcLagDomainId": "00000000-0000-4000-8000-0000000000e1",
            "members": [
                {"deviceId": SWITCH_IDS[0], "portIdxs": [3]},
                {"deviceId": SWITCH_IDS[1], "portIdxs": [3]},
            ],
            "metadata": _USER_DEFINED,
        },
        {
            "type": "SWITCH_STACK",
            "switchStackId": "00000000-0000-4000-8000-0000000000e2",
            "members": [
                {"unitId": 1, "unitMacAddress": "00:00:5e:00:53:31", "portIdxs": [5]},
                {"unitId": 2, "unitMacAddress": "00:00:5e:00:53:32", "portIdxs": [5]},
            ],
            "metadata": _USER_DEFINED,
        },
    ],
    "switching/mc-lag-domains": [
        {
            "name": "core",
            "lags": [
                {
                    "id": "00000000-0000-4000-8000-0000000000f1",
                    "members": [{"deviceId": SWITCH_IDS[0], "portIdxs": [3]}],
                    "metadata": _USER_DEFINED,
                }
            ],
            "peers": [
                {"deviceId": SWITCH_IDS[0], "linkPortIdxs": [25], "role": "TOP"},
                {"deviceId": SWITCH_IDS[1], "linkPortIdxs": [25], "role": "BOTTOM"},
            ],
            "metadata": _USER_DEFINED,
        }
    ],
    "switching/switch-stacks": [
        {
            "name": "rack",
            "lags": [],
            "units": [
                {
                    "id": 1,
                    "macAddress": "00:00:5e:00:53:31",
                    "order": 1,
                    "role": "ACTIVE_CONTROLLER",
                },
                {"id": 2, "macAddress": "00:00:5e:00:53:32"},
            ],
            "metadata": _USER_DEFINED,
        }
    ],
}
"""What each read-only list of a site holds, by its path under the site, as
the console lists it but for its ID; those with a get show the same."""


class _Items:
    """One resource's items, by site, as the console holds them. A created
    item gets an ID from ``numbered``, and ``made``; an update leaves them,
    and an index; and a list shows what ``shown`` makes of each, with a
    total of only what a filter matches unless ``total_counts_filter`` is
    false."""

    def __init__(
        self,
        sites: list[Wire],
        numbered: Callable[[], str],
        *,
        made: Wire,
        shown: Callable[[Wire], Wire] = dict,
        total_counts_filter: bool = True,
    ) -> None:
        self.by_site: dict[str, dict[str, Wire]] = {
            str(entry["id"]): {} for entry in sites
        }
        self.numbered = numbered
        self.made = made
        self.shown = shown
        self.total_counts_filter = total_counts_filter

    def add(self, wire: Wire, site_id: str) -> str:
        """Store ``wire`` as the console would after creating it; its ID,
        the one it gives or a new one."""
        item_id = str(wire["id"]) if "id" in wire else self.numbered()
        self.by_site[site_id][item_id] = {"id": item_id, **self.made, **wire}
        return item_id

    def routes(self, path: str, *, writable: bool) -> list[tuple[str, str, Handler]]:
        item = path + "/([^/]+)"
        read = [(path, "GET", self.listed), (item, "GET", self.got)]
        if not writable:
            return read
        return [
            *read,
            (path, "POST", self.created),
            (item, "PUT", self.updated),
            (item, "DELETE", self.deleted),
        ]

    def listed(self, request: httpx.Request, site_id: str) -> httpx.Response:
        items = self.by_site.get(site_id)
        if items is None:
            return _missing()
        return _page(
            request,
            [self.shown(wire) for wire in items.values()],
            total_counts_filter=self.total_counts_filter,
        )

    def created(self, request: httpx.Request, site_id: str) -> httpx.Response:
        if site_id not in self.by_site:
            return _missing()
        item_id = self.add(json.loads(request.content), site_id)
        return _json(self.by_site[site_id][item_id], status=201)

    def got(self, _: httpx.Request, site_id: str, item_id: str) -> httpx.Response:
        found = self.by_site.get(site_id, {}).get(item_id)
        return _missing() if found is None else _json(found)

    def updated(
        self, request: httpx.Request, site_id: str, item_id: str
    ) -> httpx.Response:
        items = self.by_site.get(site_id, {})
        current = items.get(item_id)
        if current is None:
            return _missing()
        kept = {
            name: current[name]
            for name in ("id", "index", *self.made)
            if name in current
        }
        items[item_id] = {**kept, **json.loads(request.content)}
        return _json(items[item_id])

    def deleted(self, _: httpx.Request, site_id: str, item_id: str) -> httpx.Response:
        if self.by_site.get(site_id, {}).pop(item_id, None) is None:
            return _missing()
        return httpx.Response(200)


class _Ordered(_Items):
    """Items that apply in an order, as ACL rules do: each has its
    ``index``, a new one goes last, a write's own index is ignored, and the
    order is read, and replaced, whole at ``ordering``."""

    def add(self, wire: Wire, site_id: str) -> str:
        item_id = super().add(wire, site_id)
        self._renumber(site_id)
        return item_id

    def routes(self, path: str, *, writable: bool) -> list[tuple[str, str, Handler]]:
        ordering = path + "/ordering"
        return [
            (ordering, "GET", self.ordering),
            (ordering, "PUT", self.reordered),
            *super().routes(path, writable=writable),
        ]

    def updated(
        self, request: httpx.Request, site_id: str, item_id: str
    ) -> httpx.Response:
        response = super().updated(request, site_id, item_id)
        self._renumber(site_id)
        return (
            _json(self.by_site[site_id][item_id]) if response.is_success else response
        )

    def deleted(self, _: httpx.Request, site_id: str, item_id: str) -> httpx.Response:
        response = super().deleted(_, site_id, item_id)
        self._renumber(site_id)
        return response

    def ordering(self, request: httpx.Request, site_id: str) -> httpx.Response:
        if site_id not in self.by_site:
            return _missing()
        return _json({"orderedAclRuleIds": list(self.by_site[site_id])})

    def reordered(self, request: httpx.Request, site_id: str) -> httpx.Response:
        items = self.by_site.get(site_id)
        if items is None:
            return _missing()
        ordered = json.loads(request.content)["orderedAclRuleIds"]
        refusal = _misordered(
            ordered, items, code="api.acl-rule", one="ACL rule", many="ACL rules"
        )
        if refusal is not None:
            return refusal
        self.by_site[site_id] = {item_id: items[item_id] for item_id in ordered}
        self._renumber(site_id)
        return self.ordering(request, site_id)

    def _renumber(self, site_id: str) -> None:
        for index, wire in enumerate(self.by_site.get(site_id, {}).values()):
            wire["index"] = index


class _PairOrdered(_Ordered):
    """Items that apply in an order of each pair of zones, as firewall
    policies do: a user-defined one's ``index`` is from 10000 before the
    system-defined ones and from 40000 after them, a new one goes last
    before them, and a pair's order is read, and replaced, whole at
    ``ordering``."""

    def add(self, wire: Wire, site_id: str) -> str:
        if "index" in wire:
            return super().add(wire, site_id)
        before = [
            int(str(item["index"]))
            for item in self._of(site_id, _pair_of(wire))
            if int(str(item["index"])) < _AFTER
        ]
        index = max(before, default=_BEFORE - 1) + 1
        return super().add({**wire, "index": index}, site_id)

    def ordering(self, request: httpx.Request, site_id: str) -> httpx.Response:
        if site_id not in self.by_site:
            return _missing()
        found = self._of(site_id, _requested_pair(request))
        ids = {
            "beforeSystemDefined": [
                item["id"] for item in found if int(str(item["index"])) < _AFTER
            ],
            "afterSystemDefined": [
                item["id"] for item in found if int(str(item["index"])) >= _AFTER
            ],
        }
        return _json({"orderedFirewallPolicyIds": ids})

    def reordered(self, request: httpx.Request, site_id: str) -> httpx.Response:
        if site_id not in self.by_site:
            return _missing()
        pair = _requested_pair(request)
        found = {str(item["id"]): item for item in self._of(site_id, pair)}
        ordered = json.loads(request.content)["orderedFirewallPolicyIds"]
        before, after = ordered["beforeSystemDefined"], ordered["afterSystemDefined"]
        refusal = _misordered(
            [*before, *after],
            found,
            code="api.firewall.policy",
            one="firewall policy",
            many="firewall policies",
        )
        if refusal is not None:
            return refusal
        for start, part in ((_BEFORE, before), (_AFTER, after)):
            for offset, item_id in enumerate(part):
                found[item_id]["index"] = start + offset
        return self.ordering(request, site_id)

    def _renumber(self, site_id: str) -> None:
        """Nothing: a policy keeps its index until a reorder."""

    def _of(self, site_id: str, pair: tuple[str, str]) -> list[Wire]:
        """The user-defined items of ``pair``, in their order."""
        found = [
            item
            for item in self.by_site[site_id].values()
            if _pair_of(item) == pair
            and _lookup(item, "metadata.origin") == "USER_DEFINED"
        ]
        return sorted(found, key=lambda item: int(str(item["index"])))


_BEFORE = 10000
_AFTER = 40000


def _requested_pair(request: httpx.Request) -> tuple[str, str]:
    return (
        request.url.params["sourceFirewallZoneId"],
        request.url.params["destinationFirewallZoneId"],
    )


def _pair_of(policy: Wire) -> tuple[str, str]:
    return (
        str(_lookup(policy, "source.zoneId")),
        str(_lookup(policy, "destination.zoneId")),
    )


def _misordered(
    ordered: list[str], items: Mapping[str, Wire], *, code: str, one: str, many: str
) -> httpx.Response | None:
    """The test server's refusal of ``ordered`` as an order of ``items``,
    each ``one`` of ``many``, with codes under ``code``; None if it takes
    it."""
    for position, item_id in enumerate(ordered):
        if item_id not in items:
            return _error(
                400,
                "api.request.invalid-reference",
                f"{one} with id={item_id} does not exist",
            )
        if item_id in ordered[:position]:
            return _error(
                400,
                f"{code}.ordering.duplicate-{_slug(one)}-id",
                f"Duplicate {one} id={item_id}",
            )
    if len(ordered) != len(items):
        return _error(
            400,
            f"{code}.ordering.not-all-{_slug(many)}-specified",
            f"Not all {many} specified",
        )
    return None


def _slug(noun: str) -> str:
    return noun.lower().replace(" ", "-")


class FakeApi:
    """One console with the given sites, each with its networks and DNS
    policies."""

    def __init__(self, sites: list[Wire] | None = None) -> None:
        self.sites = sites if sites is not None else [site("Default", "default")]
        self.created = 0
        user_defined: Wire = {"metadata": {"origin": "USER_DEFINED"}}
        self._networks = _Items(
            self.sites,
            self._numbered,
            made={**user_defined, "default": False},
            shown=_overview,
        )
        self._dns_policies = _Items(self.sites, self._numbered, made=user_defined)
        # spec/known-differences.toml: unfiltered-total-count.
        self._traffic_matching_lists = _Items(
            self.sites, self._numbered, made={}, total_counts_filter=False
        )
        self._devices = _Items(
            self.sites, self._numbered, made={}, shown=_device_overview
        )
        self._clients = _Items(
            self.sites, self._numbered, made={}, shown=_client_overview
        )
        self._acl_rules = _Ordered(self.sites, self._numbered, made=user_defined)
        # spec/known-differences.toml: unfiltered-total-count.
        self._firewall_zones = _Items(
            self.sites, self._numbered, made=user_defined, total_counts_filter=False
        )
        self._firewall_policies = _PairOrdered(
            self.sites, self._numbered, made=user_defined
        )
        self._listed = {
            path: _Items(self.sites, self._numbered, made={}) for path in LISTED
        }
        self.networks = self._networks.by_site
        """Each site's networks, by ID, in their wire form."""
        self.dns_policies = self._dns_policies.by_site
        """Each site's DNS policies, by ID, in their wire form."""
        self.references: dict[str, Wire] = {}
        self.pending_devices = [dict(wire) for wire in PENDING_DEVICES]
        """The devices pending adoption, which an adoption takes from."""
        self.requests: list[httpx.Request] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def add_network(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Store ``wire`` as the console would after creating it; its ID."""
        return self._networks.add(wire, str(site_id))

    def add_dns_policy(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Store ``wire`` as the console would after creating it; its ID."""
        return self._dns_policies.add(wire, str(site_id))

    def add_traffic_matching_list(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Store ``wire`` as the console would after creating it; its ID."""
        return self._traffic_matching_lists.add(wire, str(site_id))

    def add_acl_rule(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Store ``wire`` as the console would after creating it, last in
        the order; its ID."""
        return self._acl_rules.add(wire, str(site_id))

    def add_firewall_zone(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Store ``wire`` as the console would after creating it; its ID."""
        return self._firewall_zones.add(wire, str(site_id))

    def add_firewall_policy(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Store ``wire`` as the console would after creating it; its ID."""
        return self._firewall_policies.add(wire, str(site_id))

    def add_listed(self, path: str, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Store ``wire`` in the read-only list at ``path`` under the site,
        such as ``wans``; its ID."""
        return self._listed[path].add(wire, str(site_id))

    def add_client(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Connect the client ``wire`` describes, as a get shows it; its ID."""
        return self._clients.add(wire, str(site_id))

    def add_device(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Adopt the device ``wire`` describes, as a get shows it; its ID."""
        return self._devices.add(wire, str(site_id))

    def _numbered(self) -> str:
        # Numbered, not random, so what a command shows stays the same.
        self.created += 1
        return str(UUID(int=ITEM_IDS + self.created))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("X-API-KEY") != API_KEY:
            # UniFi OS's own refusal, not the API's error body
            # (spec/known-differences.toml: authentication-error-body).
            return _json(
                {"error": {"code": 401, "message": "Unauthorized"}}, status=401
            )
        path = request.url.path.removeprefix(PREFIX)
        for pattern, method, handler in self._routes():
            match = re.fullmatch(pattern, path)
            if match and request.method == method:
                return handler(request, *match.groups())
        return _error(
            404, "api.resource-not-found", "Requested resource does not exist"
        )

    def _routes(self) -> list[tuple[str, str, Handler]]:
        return [
            ("info", "GET", lambda _: _json({"applicationVersion": "11.1.61"})),
            ("sites", "GET", lambda request: _page(request, self.sites)),
            (
                "pending-devices",
                "GET",
                lambda request: _page(request, self.pending_devices),
            ),
            (r"sites/([^/]+)/devices", "POST", self._adopted),
            (r"sites/([^/]+)/devices/([^/]+)", "DELETE", self._devices.deleted),
            (r"sites/([^/]+)/devices/([^/]+)/actions", "POST", self._device_action),
            *(
                (
                    path,
                    "GET",
                    lambda request, every=every: _page(
                        request, every, total_counts_filter=False
                    ),
                )
                for path, every in (
                    ("countries", COUNTRIES),
                    ("dpi/applications", DPI_APPLICATIONS),
                    ("dpi/categories", DPI_CATEGORIES),
                )
            ),
            *(
                route
                for path, listed in self._listed.items()
                for route in listed.routes(rf"sites/([^/]+)/{path}", writable=False)
            ),
            (r"sites/([^/]+)/networks/([^/]+)/references", "GET", self._references),
            *self._networks.routes(r"sites/([^/]+)/networks", writable=True),
            *self._dns_policies.routes(r"sites/([^/]+)/dns/policies", writable=True),
            *self._devices.routes(r"sites/([^/]+)/devices", writable=False),
            (
                r"sites/([^/]+)/devices/([^/]+)/statistics/latest",
                "GET",
                self._statistics,
            ),
            *self._clients.routes(r"sites/([^/]+)/clients", writable=False),
            (r"sites/([^/]+)/clients/([^/]+)/actions", "POST", self._client_action),
            (
                r"sites/([^/]+)/devices/([^/]+)/interfaces/ports/([^/]+)/actions",
                "POST",
                self._port_action,
            ),
            *self._traffic_matching_lists.routes(
                r"sites/([^/]+)/traffic-matching-lists", writable=True
            ),
            *self._acl_rules.routes(r"sites/([^/]+)/acl-rules", writable=True),
            *self._firewall_zones.routes(
                r"sites/([^/]+)/firewall/zones", writable=True
            ),
            *self._firewall_policies.routes(
                r"sites/([^/]+)/firewall/policies", writable=True
            ),
            (
                r"sites/([^/]+)/firewall/policies/([^/]+)",
                "PATCH",
                self._policy_patched,
            ),
        ]

    def _adopted(self, request: httpx.Request, site_id: str) -> httpx.Response:
        # The test server's answers, each checked against it: an adopted
        # device keeps its ID, here numbered, and is named by its model; its
        # MAC address is taken in either case.
        if site_id not in self._devices.by_site:
            return _missing()
        mac_address = json.loads(request.content)["macAddress"]
        found = [
            d for d in self.pending_devices if d["macAddress"] == mac_address.lower()
        ]
        if not found:
            return _error(
                400,
                "api.device.adoption.unknown-device",
                f"Unknown device with MAC address {mac_address}",
            )
        [pending] = found
        self.pending_devices.remove(pending)
        device_id = self._devices.add(
            {
                "macAddress": pending["macAddress"],
                "ipAddress": pending["ipAddress"],
                "name": pending["model"],
                "model": pending["model"],
                "supported": pending["supported"],
                "state": "ADOPTING",
                "firmwareUpdatable": pending["firmwareUpdatable"],
                "configurationId": "0000000000000000",
                "adoptedAt": "2026-01-02T04:05:06Z",
                "features": {},
                "interfaces": {},
            },
            site_id,
        )
        return _json(self._devices.by_site[site_id][device_id])

    def _device_action(
        self, request: httpx.Request, site_id: str, device_id: str
    ) -> httpx.Response:
        if device_id not in self._devices.by_site.get(site_id, {}):
            return _missing()
        if json.loads(request.content) != {"action": "RESTART"}:
            return _error(400, "api.request.unknown-type-id", "Invalid $.action value")
        return httpx.Response(200)

    def _statistics(
        self, _: httpx.Request, site_id: str, device_id: str
    ) -> httpx.Response:
        adopted = device_id in self._devices.by_site.get(site_id, {})
        return _json(DEVICE_STATISTICS) if adopted else _missing()

    def _port_action(self, request: httpx.Request, *where: str) -> httpx.Response:
        # The test server's refusals, each checked against it.
        site_id, device_id, port_idx = where
        device = self._devices.by_site.get(site_id, {}).get(device_id)
        if device is None:
            return _missing()
        if json.loads(request.content) != {"action": "POWER_CYCLE"}:
            return _error(400, "api.request.unknown-type-id", "Invalid $.action value")
        interfaces = device["interfaces"]
        assert isinstance(interfaces, dict)
        ports = interfaces.get("ports")
        if not ports:
            return _error(404, "api.device.has-no-ports", "Device does not have ports")
        port = next((port for port in ports if str(port["idx"]) == port_idx), None)
        if port is None:
            return _error(
                404,
                "api.device.port.not-exists",
                f"Port with idx={port_idx} does not exist",
            )
        if "poe" not in port:
            return _error(
                422, "api.device.port.poe-not-supported", "Port does not support PoE"
            )
        return httpx.Response(200)

    def _policy_patched(
        self, request: httpx.Request, site_id: str, policy_id: str
    ) -> httpx.Response:
        # The test server's refusals, each checked against it.
        policies = self._firewall_policies.by_site.get(site_id, {})
        policy = policies.get(policy_id)
        if policy is None:
            return _missing()
        if policy["metadata"] == {"origin": "DERIVED"}:
            return _error(
                400,
                "api.firewall.policy.operation.derived-firewall-policy-patch-forbidden",
                "Modifications of derived firewall policy is not allowed",
            )
        patch = json.loads(request.content)
        unknown = set(patch) - {"loggingEnabled", "reportFlowEnabled"}
        if unknown:
            return _error(
                400,
                "api.request.unknown-property",
                f"Unknown request body property '$.{min(unknown)}'",
            )
        policies[policy_id] = {**policy, **patch}
        return _json(policies[policy_id])

    def _client_action(
        self, request: httpx.Request, site_id: str, client_id: str
    ) -> httpx.Response:
        client = self._clients.by_site.get(site_id, {}).get(client_id)
        if client is None:
            return _missing()
        access = client["access"]
        assert isinstance(access, dict)
        limits = json.loads(request.content)
        action = limits.pop("action")
        # How long decides when it expires; the time is fixed, so what a
        # command shows stays the same.
        limits.pop("timeLimitMinutes", None)
        held = access.get("authorization") if access.get("authorized") else None
        match action, access["type"], held:
            case "AUTHORIZE_GUEST_ACCESS", "GUEST", _:
                granted = {
                    "authorizationMethod": "API",
                    "authorizedAt": _GUEST_SINCE,
                    "expiresAt": "2026-01-02T04:00:00Z",
                    **limits,
                }
                client["access"] = {
                    "type": "GUEST",
                    "authorized": True,
                    "authorization": granted,
                }
                answer = {"grantedAuthorization": granted}
            case "UNAUTHORIZE_GUEST_ACCESS", "GUEST", dict():
                client["access"] = {"type": "GUEST", "authorized": False}
                answer = {}
            case _:
                # The test server has no clients to show how it refuses.
                return _error(501, "fake.unknown", "The fake does not know.")
        if held is not None:
            answer["revokedAuthorization"] = held
        return _json({"action": action, **answer})

    def _references(
        self, _: httpx.Request, site_id: str, network_id: str
    ) -> httpx.Response:
        if network_id not in self.networks.get(site_id, {}):
            return _missing()
        return _json(self.references.get(network_id, {"referenceResources": []}))


def _overview(wire: Wire) -> Wire:
    """A network as a list shows it: no DHCP guarding or IP configuration."""
    shown = ("id", "management", "name", "enabled", "vlanId", "metadata", "default")
    return {
        name: value
        for name, value in wire.items()
        if name in {*shown, "zoneId", "deviceId"}
    }


def _device_overview(wire: Wire) -> Wire:
    """A device as a list shows it: what it has, by name."""
    shown = {name: value for name, value in wire.items() if name not in _DETAILS}
    features = wire["features"]
    interfaces = wire["interfaces"]
    assert isinstance(features, dict)
    assert isinstance(interfaces, dict)
    return {**shown, "features": list(features), "interfaces": list(interfaces)}


def _client_overview(wire: Wire) -> Wire:
    """A client as a list shows it: a guest's access without its
    authorization."""
    access = wire["access"]
    assert isinstance(access, dict)
    return {**wire, "access": {k: v for k, v in access.items() if k != "authorization"}}


# What a device's details hold that its overview does not.
_DETAILS = {"configurationId", "adoptedAt", "provisionedAt", "uplink"}


def _page(
    request: httpx.Request, items: list[Wire], *, total_counts_filter: bool = True
) -> httpx.Response:
    every = len(items)
    text = request.url.params.get("filter")
    if text is not None:
        items = [item for item in items if _matches(parse(text), item)]
    offset = int(request.url.params.get("offset", "0"))
    limit = int(request.url.params.get("limit", "25"))
    data = items[offset : offset + limit]
    return _json(
        {
            "offset": offset,
            "limit": limit,
            "count": len(data),
            "totalCount": len(items) if total_counts_filter else every,
            "data": data,
        }
    )


def _matches(expression: Expression, item: Mapping[str, object]) -> bool:
    match expression:
        case Combination(operator="and", expressions=parts):
            return all(_matches(part, item) for part in parts)
        case Combination(expressions=parts):
            return any(_matches(part, item) for part in parts)
        case Negation(expression=inner):
            return not _matches(inner, item)
        case Comparison(property=name, function=function, arguments=arguments):
            return _compare(_lookup(item, name), function, arguments)


def _lookup(item: Mapping[str, object], name: str) -> object:
    value: object = item
    for part in name.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def _compare(value: object, function: str, arguments: tuple[object, ...]) -> bool:
    wanted = [
        str(argument) if isinstance(argument, UUID) else argument
        for argument in arguments
    ]
    match function, value:
        case "eq", _:
            return value == wanted[0]
        case "in", _:
            return value in wanted
        case "like", str():
            return fnmatchcase(value, str(wanted[0]))
        case "contains", list():
            return wanted[0] in value
        case "ge", int():
            return isinstance(wanted[0], int) and value >= wanted[0]
        case _:
            # Only what the tests filter by: a new one is added here first.
            raise NotImplementedError(function)


def _json(body: object, *, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body)


def _error(status: int, code: str, message: str) -> httpx.Response:
    return _json(error_body(status, code, message), status=status)


def _missing() -> httpx.Response:
    return _error(404, "api.resource-not-found", "Requested resource does not exist")
