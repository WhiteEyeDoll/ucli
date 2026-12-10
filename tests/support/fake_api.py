"""An in-memory fake of the integration API's sites and networks, served
through ``httpx.MockTransport``, for tests of the client and its resources.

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
NETWORK_IDS = UUID("00000000-0000-4000-8000-000000000100").int
"""Networks the fake creates are numbered from here: ...0101, ...0102."""

type Wire = dict[str, object]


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


class FakeApi:
    """One console with the given sites, each with its networks."""

    def __init__(self, sites: list[Wire] | None = None) -> None:
        self.sites = sites if sites is not None else [site("Default", "default")]
        self.networks: dict[str, dict[str, Wire]] = {
            str(entry["id"]): {} for entry in self.sites
        }
        self.references: dict[str, Wire] = {}
        self.requests: list[httpx.Request] = []
        self.created = 0

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def add_network(self, wire: Wire, site_id: UUID = SITE_ID) -> str:
        """Store ``wire`` as the console would after creating it; its ID."""
        # Numbered, not random, so what a command shows stays the same.
        self.created += 1
        network_id = str(UUID(int=NETWORK_IDS + self.created))
        self.networks[str(site_id)][network_id] = {
            "id": network_id,
            "metadata": {"origin": "USER_DEFINED"},
            "default": False,
            **wire,
        }
        return network_id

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

    def _routes(self) -> list[tuple[str, str, Callable[..., httpx.Response]]]:
        network = r"sites/([^/]+)/networks/([^/]+)"
        return [
            ("info", "GET", lambda _: _json({"applicationVersion": "11.1.61"})),
            ("sites", "GET", lambda request: _page(request, self.sites)),
            (r"sites/([^/]+)/networks", "GET", self._list_networks),
            (r"sites/([^/]+)/networks", "POST", self._create),
            (network, "GET", self._get),
            (network, "PUT", self._update),
            (network, "DELETE", self._delete),
            (network + "/references", "GET", self._references),
        ]

    def _site(self, site_id: str) -> dict[str, Wire] | None:
        return self.networks.get(site_id)

    def _list_networks(self, request: httpx.Request, site_id: str) -> httpx.Response:
        networks = self._site(site_id)
        if networks is None:
            return _missing()
        overview = [_overview(wire) for wire in networks.values()]
        return _page(request, overview)

    def _create(self, request: httpx.Request, site_id: str) -> httpx.Response:
        networks = self._site(site_id)
        if networks is None:
            return _missing()
        network_id = self.add_network(json.loads(request.content), UUID(site_id))
        return _json(networks[network_id], status=201)

    def _get(self, _: httpx.Request, site_id: str, network_id: str) -> httpx.Response:
        found = (self._site(site_id) or {}).get(network_id)
        return _missing() if found is None else _json(found)

    def _update(
        self, request: httpx.Request, site_id: str, network_id: str
    ) -> httpx.Response:
        networks = self._site(site_id) or {}
        current = networks.get(network_id)
        if current is None:
            return _missing()
        kept = {name: current[name] for name in ("id", "metadata", "default")}
        networks[network_id] = {**kept, **json.loads(request.content)}
        return _json(networks[network_id])

    def _delete(
        self, _: httpx.Request, site_id: str, network_id: str
    ) -> httpx.Response:
        networks = self._site(site_id) or {}
        if networks.pop(network_id, None) is None:
            return _missing()
        return httpx.Response(200)

    def _references(
        self, _: httpx.Request, site_id: str, network_id: str
    ) -> httpx.Response:
        if network_id not in (self._site(site_id) or {}):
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


def _page(request: httpx.Request, items: list[Wire]) -> httpx.Response:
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
            "totalCount": len(items),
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
