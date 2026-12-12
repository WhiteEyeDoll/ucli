"""Switching: a site's link aggregation groups (LAGs), the multi-chassis LAG
domains that pair switches, and the switch stacks that act as one switch.

Each is listed in full, so a list and a get return the same model. A LAG is
local to one switch, multi-chassis across an MC-LAG domain's two peers, or
across a switch stack's units, a union by ``type``; it has no name.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from ucli.errors import InputError
from ucli.filters import EQUALITY, MEMBERSHIP, PRESENCE, Filterable, FilterProperty
from ucli.models import Item, Metadata, Payload
from ucli.resources.devices import DeviceId, MacAddress
from ucli.resources.listing import BY_ID, BY_NAME, BY_ORIGIN, Detailed, Endpoint
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type LagId = UUID
type McLagDomainId = UUID
type SwitchStackId = UUID


class LagMember(Payload):
    """A switch's ports in a LAG."""

    device_id: DeviceId
    port_idxs: tuple[int, ...]


class StackLagMember(Payload):
    """A stack unit's ports in a LAG."""

    unit_id: int
    unit_mac_address: MacAddress
    port_idxs: tuple[int, ...]


class _Lag(Item):
    id: LagId
    metadata: Metadata


class LocalLag(_Lag):
    """A LAG of one switch's ports."""

    type: Literal["LOCAL"]
    members: tuple[LagMember, ...]


class MultiChassisLag(_Lag):
    """A LAG across the two peers of an MC-LAG domain."""

    type: Literal["MULTI_CHASSIS"]
    mc_lag_domain_id: McLagDomainId
    members: tuple[LagMember, ...]


class SwitchStackLag(_Lag):
    """A LAG across the units of a switch stack."""

    type: Literal["SWITCH_STACK"]
    switch_stack_id: SwitchStackId
    members: tuple[StackLagMember, ...]


type Lag = Annotated[
    LocalLag | MultiChassisLag | SwitchStackLag, Field(discriminator="type")
]


class McLagDomainLag(Payload):
    """A LAG of an MC-LAG domain, as the domain shows it."""

    id: LagId
    members: tuple[LagMember, ...]
    metadata: Metadata


class McLagPeer(Payload):
    """One of the two switches an MC-LAG domain pairs."""

    device_id: DeviceId
    link_port_idxs: tuple[int, ...] = Field(min_length=1)
    """The ports that link the switch to its peer."""
    role: Literal["TOP", "BOTTOM"]


class McLagDomain(Item):
    """Two switches paired, so a LAG can span both."""

    id: McLagDomainId
    name: str
    lags: tuple[McLagDomainLag, ...]
    peers: tuple[McLagPeer, ...]
    metadata: Metadata


class StackedLag(Payload):
    """A LAG of a switch stack, as the stack shows it."""

    id: LagId
    members: tuple[StackLagMember, ...] = Field(min_length=1)
    metadata: Metadata


class SwitchStackUnit(Payload):
    """One switch of a stack."""

    id: int
    mac_address: MacAddress
    order: int | None = None
    role: Literal["ACTIVE_CONTROLLER", "BACKUP_CONTROLLER", "MEMBER"] | None = None


class SwitchStack(Item):
    """Switches stacked to act as one."""

    id: SwitchStackId
    name: str
    device_id: DeviceId | None = None
    """The ID of the device that stands for the stack."""
    lags: tuple[StackedLag, ...]
    units: tuple[SwitchStackUnit, ...] = Field(min_length=2)
    metadata: Metadata


LAG_FILTERS = Filterable(
    properties=(
        BY_ID,
        FilterProperty(name="type", type="STRING", functions=EQUALITY),
        FilterProperty(
            name="switchStackId", type="UUID", functions=EQUALITY | PRESENCE
        ),
        FilterProperty(
            name="mcLagDomainId", type="UUID", functions=EQUALITY | PRESENCE
        ),
        FilterProperty(name="members.deviceId", type="SET(UUID)", functions=MEMBERSHIP),
        FilterProperty(
            name="members.portIdxs", type="SET(INTEGER)", functions=MEMBERSHIP
        ),
        BY_ORIGIN,
    )
)

MC_LAG_DOMAIN_FILTERS = Filterable(
    properties=(
        BY_ID,
        BY_NAME,
        FilterProperty(name="peers.deviceId", type="SET(UUID)", functions=MEMBERSHIP),
        BY_ORIGIN,
    )
)

SWITCH_STACK_FILTERS = Filterable(
    properties=(
        BY_ID,
        BY_NAME,
        FilterProperty(name="units.id", type="SET(INTEGER)", functions=MEMBERSHIP),
        FilterProperty(
            name="units.macAddress", type="SET(STRING)", functions=MEMBERSHIP
        ),
        BY_ORIGIN,
    )
)

_LAG = TypeAdapter(Lag)


class Lags(Detailed[Lag, Lag]):
    """The LAGs of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/switching/lags", filters=LAG_FILTERS, noun="LAG"
            ),
            page=TypeAdapter(Page[Lag]),
            details=_LAG,
        )

    async def find(self, name: str) -> Lag:
        """Refused: a LAG has no name, only an ID."""
        raise InputError(f"A LAG has no name: give its ID, not '{name}'.")


class McLagDomains(Detailed[McLagDomain, McLagDomain]):
    """The MC-LAG domains of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/switching/mc-lag-domains",
                filters=MC_LAG_DOMAIN_FILTERS,
                noun="MC-LAG domain",
            ),
            page=TypeAdapter(Page[McLagDomain]),
            details=TypeAdapter(McLagDomain),
        )


class SwitchStacks(Detailed[SwitchStack, SwitchStack]):
    """The switch stacks of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/switching/switch-stacks",
                filters=SWITCH_STACK_FILTERS,
                noun="switch stack",
            ),
            page=TypeAdapter(Page[SwitchStack]),
            details=TypeAdapter(SwitchStack),
        )
