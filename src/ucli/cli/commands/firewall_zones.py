"""``ucli firewall-zones``: the groups of a site's gateway networks that
firewall policies allow or block traffic between.

The commands every resource has come from ``ucli.cli.resources``; what is a
firewall zone's own is here: its columns.
"""

from collections.abc import Mapping
from types import MappingProxyType
from uuid import UUID

import typer
from pydantic import TypeAdapter

from ucli.application.console import Console
from ucli.cli.output import counted
from ucli.cli.resources import EditableKind, add_editing, add_reading
from ucli.resources.firewall_zones import (
    KEPT_BY_CONSOLE,
    FirewallZone,
    FirewallZones,
    FirewallZoneWrite,
)


class _FirewallZones(EditableKind[FirewallZone, FirewallZone, FirewallZoneWrite]):
    noun = "firewall zone"
    plural = "firewall zones"
    reference = "name"
    filter_example = "metadata.origin.eq('USER_DEFINED')"
    columns = ("NAME", "NETWORKS", "ORIGIN", "ID")
    write = TypeAdapter(FirewallZoneWrite)
    kept = KEPT_BY_CONSOLE
    shape = "zone"
    templates = MappingProxyType({"ZONE": FirewallZoneWrite})

    async def opened(self, console: Console) -> FirewallZones:
        return await console.firewall_zones()

    def name(self, item: FirewallZone) -> str:
        return item.name

    def identified(self, item: FirewallZone) -> str:
        return f"'{item.name}' ({counted(len(item.network_ids), 'network')}, {item.id})"

    def row(self, item: FirewallZone, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            item.name,
            counted(len(item.network_ids), "network"),
            item.metadata.origin,
            str(item.id),
        )


FIREWALL_ZONES = _FirewallZones()

app = typer.Typer(
    help="The groups of a site's gateway networks that firewall policies allow "
    "or block traffic between.",
    no_args_is_help=True,
)
add_reading(app, FIREWALL_ZONES)
add_editing(app, FIREWALL_ZONES)
