"""``ucli wans``: a site's internet connections."""

from collections.abc import Mapping
from uuid import UUID

import typer

from ucli.application.console import Console
from ucli.cli.resources import ListingKind, add_listing
from ucli.resources.wans import Wan, Wans


class _Wans(ListingKind[Wan]):
    noun = "WAN"
    plural = "WANs"
    filter_example = None
    columns = ("NAME", "ID")

    async def opened(self, console: Console) -> Wans:
        return await console.wans()

    def row(self, item: Wan, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (item.name, str(item.id))


app = typer.Typer(help="A site's internet connections.", no_args_is_help=True)
add_listing(app, _Wans())
