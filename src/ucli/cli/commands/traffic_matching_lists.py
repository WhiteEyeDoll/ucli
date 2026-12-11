"""``ucli traffic-matching-lists``: a site's lists of ports and addresses.

The commands every resource has come from ``ucli.cli.resources``; what is a
traffic matching list's own is here: its columns and its types.
"""

from collections.abc import Mapping
from types import MappingProxyType
from uuid import UUID

import typer
from pydantic import TypeAdapter

from ucli.application.console import Console
from ucli.cli.resources import EditableKind, add_editing, add_reading
from ucli.resources.traffic_matching_lists import (
    KEPT_BY_CONSOLE,
    Ipv4ListWrite,
    Ipv4RangeMatch,
    Ipv6ListWrite,
    PortListWrite,
    PortRangeMatch,
    TrafficMatchingList,
    TrafficMatchingLists,
    TrafficMatchingListWrite,
)


def items(matching: TrafficMatchingList) -> str:
    """What the list holds, in a few words."""
    return ", ".join(
        f"{item.start}-{item.stop}"
        if isinstance(item, PortRangeMatch | Ipv4RangeMatch)
        else str(item.value)
        for item in matching.items
    )


class _TrafficMatchingLists(
    EditableKind[TrafficMatchingList, TrafficMatchingList, TrafficMatchingListWrite]
):
    noun = "traffic matching list"
    plural = "traffic matching lists"
    reference = "name"
    filter_example = "name.like('web*')"
    columns = ("NAME", "TYPE", "ITEMS", "ID")
    write = TypeAdapter(TrafficMatchingListWrite)
    kept = KEPT_BY_CONSOLE
    shape = "type"
    templates = MappingProxyType(
        {
            "PORTS": PortListWrite,
            "IPV4_ADDRESSES": Ipv4ListWrite,
            "IPV6_ADDRESSES": Ipv6ListWrite,
        }
    )

    async def opened(self, console: Console) -> TrafficMatchingLists:
        return await console.traffic_matching_lists()

    def name(self, item: TrafficMatchingList) -> str:
        return item.name

    def identified(self, item: TrafficMatchingList) -> str:
        return f"'{item.name}' ({item.id})"

    def row(
        self, item: TrafficMatchingList, named: Mapping[UUID, str]
    ) -> tuple[str, ...]:
        return (item.name, item.type, items(item), str(item.id))


TRAFFIC_MATCHING_LISTS = _TrafficMatchingLists()

app = typer.Typer(
    help="A site's lists of ports and addresses, which rules match traffic against.",
    no_args_is_help=True,
)
add_reading(app, TRAFFIC_MATCHING_LISTS)
add_editing(app, TRAFFIC_MATCHING_LISTS)
