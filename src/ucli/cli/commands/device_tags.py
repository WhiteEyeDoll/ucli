"""``ucli device-tags``: named groups of a site's devices."""

from collections.abc import Mapping
from uuid import UUID

import typer

from ucli.application.console import Console
from ucli.cli.output import counted
from ucli.cli.resources import ListingKind, add_listing
from ucli.resources.device_tags import DeviceTag, DeviceTags


class _DeviceTags(ListingKind[DeviceTag]):
    noun = "device tag"
    plural = "device tags"
    filter_example = "name.like('lobby*')"
    columns = ("NAME", "DEVICES", "ORIGIN", "ID")

    async def opened(self, console: Console) -> DeviceTags:
        return await console.device_tags()

    def row(self, item: DeviceTag, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            item.name,
            counted(len(item.device_ids), "device"),
            item.metadata.origin,
            str(item.id),
        )


app = typer.Typer(help="Named groups of a site's devices.", no_args_is_help=True)
add_listing(app, _DeviceTags())
