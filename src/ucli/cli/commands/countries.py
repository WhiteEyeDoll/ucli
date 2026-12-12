"""``ucli countries``: the countries the console knows, whose codes a
firewall policy's regions are."""

from collections.abc import Mapping
from uuid import UUID

import typer

from ucli.application.console import Console
from ucli.cli.resources import ListingKind, add_listing
from ucli.resources.countries import Countries, Country


class _Countries(ListingKind[Country]):
    noun = "country"
    plural = "countries"
    owner = "the console's"
    filter_example = "name.like('Fin*')"
    columns = ("CODE", "NAME")

    async def opened(self, console: Console) -> Countries:
        return console.client.countries

    def row(self, item: Country, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (item.code, item.name)


app = typer.Typer(
    help="The countries the console knows, whose codes a firewall policy's "
    "regions are.",
    no_args_is_help=True,
)
add_listing(app, _Countries())
