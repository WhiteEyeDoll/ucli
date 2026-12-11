"""``ucli networks``: a site's networks.

The commands every resource has come from ``ucli.cli.resources``; what is a
network's own is here: its columns, its management types, and what refers to
it, shown before it is deleted and by ``references``.
"""

import asyncio
from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated
from uuid import UUID

import typer
from pydantic import TypeAdapter

from ucli.application.console import Console
from ucli.application.documents import document
from ucli.cli.invocation import current
from ucli.cli.output import Table, render, show, text
from ucli.cli.resources import EditableKind, add_editing, add_reading
from ucli.resources.networks import (
    KEPT_BY_CONSOLE,
    GatewayNetworkWrite,
    Network,
    NetworkReferences,
    Networks,
    NetworkSummary,
    NetworkWrite,
    SwitchNetworkWrite,
    UnmanagedNetworkWrite,
)


class _Networks(EditableKind[NetworkSummary, Network, NetworkWrite]):
    noun = "network"
    plural = "networks"
    reference = "name"
    filter_example = "name.like('iot*')"
    columns = ("NAME", "MANAGEMENT", "VLAN", "ENABLED", "DEFAULT", "ID")
    write = TypeAdapter(NetworkWrite)
    kept = KEPT_BY_CONSOLE
    shape = "management type"
    templates = MappingProxyType(
        {
            "GATEWAY": GatewayNetworkWrite,
            "SWITCH": SwitchNetworkWrite,
            "UNMANAGED": UnmanagedNetworkWrite,
        }
    )

    async def opened(self, console: Console) -> Networks:
        return await console.networks()

    def name(self, item: NetworkSummary | Network) -> str:
        return item.name

    def identified(self, item: Network) -> str:
        return f"'{item.name}' ({item.id})"

    def row(self, item: NetworkSummary, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            item.name,
            item.management,
            str(item.vlan_id),
            text(item.enabled),
            "*" if item.default else "",
            str(item.id),
        )

    async def warning(self, console: Console, resource_id: UUID) -> str | None:
        referring = await (await console.networks()).references(resource_id)
        if not referring.reference_resources:
            return None
        return f"These refer to it:\n{render(_references_table(referring))}"


NETWORKS = _Networks()

app = typer.Typer(help="A site's networks.", no_args_is_help=True)
add_reading(app, NETWORKS)
add_editing(app, NETWORKS)


@app.command("references")
def references(
    context: typer.Context, network: Annotated[str, NETWORKS.argument()]
) -> None:
    """Show what refers to a network, such as WiFi broadcasts and clients."""
    invocation = current(context)

    async def found() -> NetworkReferences:
        async with invocation.console() as console:
            networks = await console.networks()
            return await networks.references(await networks.resolve(network))

    shown = asyncio.run(found())
    show(invocation.output, document(shown), _references_table(shown))


def _references_table(found: NetworkReferences) -> Table:
    return Table(
        columns=("TYPE", "COUNT", "IDS"),
        rows=tuple(
            (
                resource.resource_type,
                str(resource.reference_count),
                text(
                    [
                        str(reference.reference_id)
                        for reference in resource.references or ()
                    ]
                ),
            )
            for resource in found.reference_resources
        ),
    )
