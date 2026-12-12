"""Clients: what is connected to a site now, such as computers and phones,
wired or wireless, and VPN and Teleport connections.

A list shows each client's overview and a get its details, a union by
``type`` either way; they differ only in a guest's access, whose details
hold its authorization. A client's name cannot be filtered, so a client is
found by its MAC address, which VPN and Teleport clients do not have.

A guest is authorized, or unauthorized, by an action, a ``ClientAction``,
whose result says what authorization it granted or revoked.
"""

from ipaddress import IPv4Address, IPv6Address
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, TypeAdapter

from ucli.filters import (
    EQUALITY,
    ORDER,
    PRESENCE,
    SAME,
    Expression,
    Filterable,
    FilterProperty,
    field,
)
from ucli.models import Item, Payload, WriteModel
from ucli.resources.devices import DeviceId, MacAddress
from ucli.resources.listing import BY_ID, Detailed, Endpoint
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type ClientId = UUID


class GuestUsage(Payload):
    """What a guest has used of its authorization."""

    bytes: int
    duration_sec: int
    rx_bytes: int
    tx_bytes: int


class GuestAuthorization(Payload):
    """A guest's authorization: how and when it was given, until when, and
    with what limits."""

    authorization_method: Literal["VOUCHER", "API", "OTHER"]
    authorized_at: AwareDatetime
    expires_at: AwareDatetime
    data_usage_limit_mbytes: int | None = Field(
        default=None, alias="dataUsageLimitMBytes"
    )
    rx_rate_limit_kbps: int | None = None
    tx_rate_limit_kbps: int | None = None
    usage: GuestUsage | None = None
    voucher_id: UUID | None = None
    """The hotspot voucher the guest signed in with."""


class DefaultAccess(Payload):
    """The access of a client that needs no authorization of its own."""

    type: Literal["DEFAULT"]


class GuestAccess(Payload):
    """A guest's access, and whether it is authorized; a get also shows the
    authorization."""

    type: Literal["GUEST"]
    authorized: bool
    authorization: GuestAuthorization | None = None


type LocalAccess = Annotated[DefaultAccess | GuestAccess, Field(discriminator="type")]
"""The access of a wired or wireless client, which may be a guest."""


class _Client(Item):
    id: ClientId
    name: str
    connected_at: AwareDatetime | None = None
    ip_address: IPv4Address | IPv6Address | None = None


class _LocalClient(_Client):
    mac_address: MacAddress
    uplink_device_id: DeviceId
    """The device the client is connected through."""
    access: LocalAccess


class WiredClient(_LocalClient):
    """A client connected by wire."""

    type: Literal["WIRED"]


class WirelessClient(_LocalClient):
    """A client connected by WiFi."""

    type: Literal["WIRELESS"]


class VpnClient(_Client):
    """A VPN connection."""

    type: Literal["VPN"]
    access: DefaultAccess


class TeleportClient(_Client):
    """A Teleport connection; the specification omits the type of its
    details (spec/known-differences.toml: teleport-client-details-type)."""

    type: Literal["TELEPORT"]
    access: DefaultAccess


type Client = Annotated[
    WiredClient | WirelessClient | VpnClient | TeleportClient,
    Field(discriminator="type"),
]


class AuthorizeGuestAccess(WriteModel):
    """Authorize a guest, replacing any authorization it has, with new limits,
    and reset its traffic counters."""

    action: Literal["AUTHORIZE_GUEST_ACCESS"]
    time_limit_minutes: int | None = Field(default=None, ge=1, le=1_000_000)
    """How long, in minutes, the guest is authorized; the site's default
    limit when absent."""
    data_usage_limit_mbytes: int | None = Field(
        default=None, ge=1, le=1_048_576, alias="dataUsageLimitMBytes"
    )
    """The data usage limit, in megabytes."""
    rx_rate_limit_kbps: int | None = Field(default=None, ge=2, le=100_000)
    """The download rate limit, in kilobits per second."""
    tx_rate_limit_kbps: int | None = Field(default=None, ge=2, le=100_000)
    """The upload rate limit, in kilobits per second."""


class UnauthorizeGuestAccess(WriteModel):
    """Unauthorize a guest and disconnect it."""

    action: Literal["UNAUTHORIZE_GUEST_ACCESS"]


type ClientAction = Annotated[
    AuthorizeGuestAccess | UnauthorizeGuestAccess, Field(discriminator="action")
]


class GuestAuthorized(Payload):
    """What authorizing a guest granted, and what it revoked, if the guest
    was authorized already."""

    action: Literal["AUTHORIZE_GUEST_ACCESS"]
    granted_authorization: GuestAuthorization
    revoked_authorization: GuestAuthorization | None = None


class GuestUnauthorized(Payload):
    """What unauthorizing a guest revoked."""

    action: Literal["UNAUTHORIZE_GUEST_ACCESS"]
    revoked_authorization: GuestAuthorization


type ClientActionResult = Annotated[
    GuestAuthorized | GuestUnauthorized, Field(discriminator="action")
]

CLIENT_FILTERS = Filterable(
    properties=(
        BY_ID,
        FilterProperty(name="type", type="STRING", functions=EQUALITY),
        FilterProperty(name="macAddress", type="STRING", functions=PRESENCE | EQUALITY),
        FilterProperty(name="ipAddress", type="STRING", functions=PRESENCE | EQUALITY),
        FilterProperty(
            name="connectedAt", type="TIMESTAMP", functions=PRESENCE | SAME | ORDER
        ),
        FilterProperty(name="access.type", type="STRING", functions=EQUALITY),
        FilterProperty(
            name="access.authorized", type="BOOLEAN", functions=PRESENCE | SAME
        ),
    )
)

_CLIENT = TypeAdapter(Client)
_RESULT = TypeAdapter(ClientActionResult)


class Clients(Detailed[Client, Client]):
    """The clients connected to the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/clients", filters=CLIENT_FILTERS, noun="client"
            ),
            page=TypeAdapter(Page[Client]),
            details=_CLIENT,
        )

    async def act(
        self, client_id: ClientId, /, *, action: ClientAction
    ) -> ClientActionResult:
        """Have the client ``client_id`` take ``action``, such as authorize
        it as a guest; what the action did."""
        return await self._transport.send(
            "POST",
            f"{self._item(client_id)}/actions",
            body=action,
            parsed=_RESULT,
        )

    def _named(self, name: str) -> Expression:
        # The API cannot filter clients by name; a MAC address names one, in
        # the lower case the console keeps (mac-address-filter-case).
        return field("macAddress").eq(name.lower())
