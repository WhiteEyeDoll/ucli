"""DNS policies: the records a site's gateway answers itself, and the domains
it forwards to another DNS server.

A policy is one of seven types, each with its own fields; a union by ``type``,
as in the API reference. Unlike a network, a policy is listed in full, so a
list and a get return the same model. An update replaces the whole policy,
its type included. A policy has no name but its domain, which several may
share, such as an A and an MX record.
"""

from ipaddress import IPv4Address, IPv6Address
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from ucli.filters import (
    EQUALITY,
    LIKE,
    ORDER,
    Expression,
    Filterable,
    FilterProperty,
    field,
)
from ucli.models import Metadata, Settings, WriteModel
from ucli.resources.editable import (
    Editable,
    EditableDetails,
    kept_by_console,
    unchanged,
)
from ucli.resources.listing import Endpoint
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type DnsPolicyId = UUID

type DomainName = Annotated[str, Field(min_length=1, max_length=127)]
type Unsigned16 = Annotated[int, Field(ge=0, le=65_535)]

_TTL = Field(ge=0, le=86_400)
_CNAME_TTL = Field(ge=0, le=604_800)


# A policy's settings, by type: what its details and its write model share.


class _Common(Settings):
    domain: DomainName
    """The domain name the policy is for, such as nas.example.com."""
    enabled: bool
    """Whether the policy is enabled."""


class _A(_Common):
    ipv4_address: IPv4Address
    """The IPv4 address the domain name resolves to."""
    ttl_seconds: int = _TTL
    """How long a client may keep the answer, in seconds."""


class _Aaaa(_Common):
    ipv6_address: IPv6Address
    """The IPv6 address the domain name resolves to."""
    ttl_seconds: int = _TTL
    """How long a client may keep the answer, in seconds."""


class _Cname(_Common):
    target_domain: DomainName
    """The domain name this one is an alias of."""
    ttl_seconds: int = _CNAME_TTL
    """How long a client may keep the answer, in seconds."""


class _Mx(_Common):
    mail_server_domain: DomainName
    """The domain name of the server that takes the domain's mail."""
    priority: Unsigned16
    """The mail server's priority; a lower number is preferred."""


class _Srv(_Common):
    service: str
    """The service the record is for, with its underscore, such as _ldap."""
    protocol: str
    """The protocol the service uses, with its underscore, such as _tcp."""
    server_domain: DomainName
    """The domain name of the server that runs the service."""
    port: Unsigned16
    """The port the service listens on."""
    priority: Unsigned16
    """The server's priority; a lower number is preferred."""
    weight: Unsigned16
    """The server's weight among those of the same priority."""


class _Txt(_Common):
    text: str = Field(min_length=1, max_length=1024)
    """The record's text: up to four strings of 255 characters, each in
    double quotes if it holds a comma."""


class _Forward(_Common):
    ip_address: IPv4Address | IPv6Address
    """The DNS server that queries for the domain are forwarded to."""


# What a create or an update sends.


class ARecordWrite(_A, WriteModel):
    """An A record: a domain name's IPv4 address."""

    type: Literal["A_RECORD"] = "A_RECORD"


class AaaaRecordWrite(_Aaaa, WriteModel):
    """An AAAA record: a domain name's IPv6 address."""

    type: Literal["AAAA_RECORD"] = "AAAA_RECORD"


class CnameRecordWrite(_Cname, WriteModel):
    """A CNAME record: a domain name that is an alias of another."""

    type: Literal["CNAME_RECORD"] = "CNAME_RECORD"


class MxRecordWrite(_Mx, WriteModel):
    """An MX record: a server that takes a domain's mail."""

    type: Literal["MX_RECORD"] = "MX_RECORD"


class SrvRecordWrite(_Srv, WriteModel):
    """An SRV record: a server that runs a service for a domain."""

    type: Literal["SRV_RECORD"] = "SRV_RECORD"


class TxtRecordWrite(_Txt, WriteModel):
    """A TXT record: text about a domain name."""

    type: Literal["TXT_RECORD"] = "TXT_RECORD"


class ForwardDomainWrite(_Forward, WriteModel):
    """A domain whose queries another DNS server answers."""

    type: Literal["FORWARD_DOMAIN"] = "FORWARD_DOMAIN"


type DnsPolicyWrite = Annotated[
    ARecordWrite
    | AaaaRecordWrite
    | CnameRecordWrite
    | MxRecordWrite
    | SrvRecordWrite
    | TxtRecordWrite
    | ForwardDomainWrite,
    Field(discriminator="type"),
]


# What a list and a get return: a policy's settings, and what the console
# keeps itself.


class _Read(EditableDetails):
    id: DnsPolicyId
    metadata: Metadata


KEPT_BY_CONSOLE = kept_by_console(_Read)
"""What of a DNS policy a file read for a write may hold, and is ignored."""


class ARecord(_A, _Read):
    type: Literal["A_RECORD"]

    def as_write(self) -> ARecordWrite:
        """What an update would send to keep the policy as it is."""
        return unchanged(self, ARecordWrite)


class AaaaRecord(_Aaaa, _Read):
    type: Literal["AAAA_RECORD"]

    def as_write(self) -> AaaaRecordWrite:
        """What an update would send to keep the policy as it is."""
        return unchanged(self, AaaaRecordWrite)


class CnameRecord(_Cname, _Read):
    type: Literal["CNAME_RECORD"]

    def as_write(self) -> CnameRecordWrite:
        """What an update would send to keep the policy as it is."""
        return unchanged(self, CnameRecordWrite)


class MxRecord(_Mx, _Read):
    type: Literal["MX_RECORD"]

    def as_write(self) -> MxRecordWrite:
        """What an update would send to keep the policy as it is."""
        return unchanged(self, MxRecordWrite)


class SrvRecord(_Srv, _Read):
    type: Literal["SRV_RECORD"]

    def as_write(self) -> SrvRecordWrite:
        """What an update would send to keep the policy as it is."""
        return unchanged(self, SrvRecordWrite)


class TxtRecord(_Txt, _Read):
    type: Literal["TXT_RECORD"]

    def as_write(self) -> TxtRecordWrite:
        """What an update would send to keep the policy as it is."""
        return unchanged(self, TxtRecordWrite)


class ForwardDomain(_Forward, _Read):
    type: Literal["FORWARD_DOMAIN"]

    def as_write(self) -> ForwardDomainWrite:
        """What an update would send to keep the policy as it is."""
        return unchanged(self, ForwardDomainWrite)


type DnsPolicy = Annotated[
    ARecord
    | AaaaRecord
    | CnameRecord
    | MxRecord
    | SrvRecord
    | TxtRecord
    | ForwardDomain,
    Field(discriminator="type"),
]


DNS_POLICY_FILTERS = Filterable(
    properties=(
        FilterProperty(name="type", type="STRING", functions=EQUALITY),
        FilterProperty(name="id", type="UUID", functions=EQUALITY),
        FilterProperty(
            name="enabled", type="BOOLEAN", functions=frozenset({"eq", "ne"})
        ),
        FilterProperty(name="domain", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(name="ipv4Address", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(name="ipv6Address", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(name="targetDomain", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(
            name="mailServerDomain", type="STRING", functions=EQUALITY | LIKE
        ),
        FilterProperty(name="text", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(name="serverDomain", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(name="ipAddress", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(name="ttlSeconds", type="INTEGER", functions=EQUALITY | ORDER),
        FilterProperty(name="priority", type="INTEGER", functions=EQUALITY | ORDER),
        FilterProperty(name="service", type="STRING", functions=EQUALITY),
        FilterProperty(name="protocol", type="STRING", functions=EQUALITY),
        FilterProperty(name="port", type="INTEGER", functions=EQUALITY | ORDER),
        FilterProperty(name="weight", type="INTEGER", functions=EQUALITY | ORDER),
    )
)

_PAGE = TypeAdapter(Page[DnsPolicy])
_POLICY = TypeAdapter(DnsPolicy)


class DnsPolicies(Editable[DnsPolicy, DnsPolicy, DnsPolicyWrite]):
    """The DNS policies of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/dns/policies",
                filters=DNS_POLICY_FILTERS,
                noun="DNS policy",
            ),
            page=_PAGE,
            details=_POLICY,
        )

    def _named(self, name: str) -> Expression:
        return field("domain").eq(name)
