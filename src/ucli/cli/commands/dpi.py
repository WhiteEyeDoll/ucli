"""``ucli dpi-applications`` and ``ucli dpi-categories``: what the console's
deep packet inspection recognises, which a firewall policy's traffic filters
name by their IDs."""

from collections.abc import Mapping
from uuid import UUID

import typer

from ucli.application.console import Console
from ucli.cli.resources import ListingKind, add_listing
from ucli.resources.dpi import (
    DpiApplication,
    DpiApplications,
    DpiCategories,
    DpiCategory,
)


class _DpiApplications(ListingKind[DpiApplication]):
    noun = "DPI application"
    plural = "DPI applications"
    owner = "the console's"
    filter_example = "name.like('Zoom*')"
    columns = ("ID", "NAME")

    async def opened(self, console: Console) -> DpiApplications:
        return console.client.dpi_applications

    def row(self, item: DpiApplication, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (str(item.id), item.name)


class _DpiCategories(ListingKind[DpiCategory]):
    noun = "DPI category"
    plural = "DPI categories"
    owner = "the console's"
    filter_example = "name.like('*messengers')"
    columns = ("ID", "NAME")

    async def opened(self, console: Console) -> DpiCategories:
        return console.client.dpi_categories

    def row(self, item: DpiCategory, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (str(item.id), item.name)


applications = typer.Typer(
    help="The applications the console's deep packet inspection recognises.",
    no_args_is_help=True,
)
add_listing(applications, _DpiApplications())

categories = typer.Typer(
    help="The categories of the applications the console recognises.",
    no_args_is_help=True,
)
add_listing(categories, _DpiCategories())
