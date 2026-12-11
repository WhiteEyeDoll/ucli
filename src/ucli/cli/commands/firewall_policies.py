"""``ucli firewall-policies``: what a site's gateway allows or blocks between
firewall zones.

The commands every resource has come from ``ucli.cli.resources``; what is a
firewall policy's own is here: its columns, which name each zone, and the
order ``move`` changes, of the policies between the same two zones, in which
``system-defined`` names the place of the system-defined policies.
"""

from collections.abc import Mapping
from types import MappingProxyType
from uuid import UUID

import typer
from pydantic import TypeAdapter

from ucli.application.console import Console
from ucli.cli.output import text
from ucli.cli.resources import OrderedKind, add_editing, add_moving, add_reading
from ucli.filters import field
from ucli.resources.firewall_policies import (
    KEPT_BY_CONSOLE,
    FirewallPolicies,
    FirewallPolicy,
    FirewallPolicyWrite,
    PolicyOrder,
    Slot,
    ZonePairOrder,
)
from ucli.resources.ordering import Placement, Side

_SYSTEM_DEFINED = "system-defined"


class _FirewallPolicies(
    OrderedKind[FirewallPolicy, FirewallPolicy, FirewallPolicyWrite, PolicyOrder, Slot]
):
    noun = "firewall policy"
    plural = "firewall policies"
    reference = "name"
    filter_example = "metadata.origin.eq('USER_DEFINED')"
    columns = (
        "INDEX",
        "NAME",
        "SOURCE",
        "DESTINATION",
        "ACTION",
        "ENABLED",
        "ORIGIN",
        "ID",
    )
    write = TypeAdapter(FirewallPolicyWrite)
    kept = KEPT_BY_CONSOLE
    shape = "policy"
    templates = MappingProxyType({"POLICY": FirewallPolicyWrite})

    async def opened(self, console: Console) -> FirewallPolicies:
        return await console.firewall_policies()

    async def order_of(self, console: Console, moving: UUID) -> ZonePairOrder:
        policies = await console.firewall_policies()
        return policies.order((await policies.get(moving)).zone_pair())

    async def sharing(
        self, console: Console, moving: UUID
    ) -> tuple[FirewallPolicy, ...]:
        policies = await console.firewall_policies()
        pair = (await policies.get(moving)).zone_pair()
        found = await policies.list(
            where=field("source.zoneId").eq(pair.source)
            & field("destination.zoneId").eq(pair.destination)
        )
        return tuple(sorted(found, key=lambda policy: policy.index))

    async def place(self, console: Console, reference: str) -> Slot:
        if reference == _SYSTEM_DEFINED:
            return "SYSTEM_DEFINED"
        return await (await console.firewall_policies()).resolve(reference)

    def moved(
        self, order: PolicyOrder, moving: UUID, placement: Placement[Slot]
    ) -> PolicyOrder:
        return order.placed(moving, placement)

    def places(self, order: PolicyOrder) -> tuple[Slot, ...]:
        return order.slots()

    def place_help(self, side: Side) -> str:
        return (
            f"Move it just {side} this firewall policy, by name or ID; "
            f"{_SYSTEM_DEFINED}: just {side} the system-defined policies."
        )

    async def lookup(self, console: Console) -> Mapping[UUID, str]:
        zones = await (await console.firewall_zones()).list()
        return {zone.id: zone.name for zone in zones}

    def name(self, item: FirewallPolicy) -> str:
        return text(item.name)

    def identified(self, item: FirewallPolicy) -> str:
        action = item.action.type
        return f"'{text(item.name)}' ({action}, index {item.index}, {item.id})"

    def row(self, item: FirewallPolicy, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            str(item.index),
            text(item.name),
            named.get(item.source.zone_id, str(item.source.zone_id)),
            named.get(item.destination.zone_id, str(item.destination.zone_id)),
            item.action.type,
            text(item.enabled),
            item.metadata.origin,
            str(item.id),
        )


FIREWALL_POLICIES = _FirewallPolicies()

app = typer.Typer(
    help="What a site's gateway allows or blocks between firewall zones.",
    no_args_is_help=True,
)
add_reading(app, FIREWALL_POLICIES)
add_editing(app, FIREWALL_POLICIES)
add_moving(app, FIREWALL_POLICIES)
