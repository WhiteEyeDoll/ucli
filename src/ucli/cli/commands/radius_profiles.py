"""``ucli radius-profiles``: the RADIUS servers a site authenticates
against."""

from collections.abc import Mapping
from uuid import UUID

import typer

from ucli.application.console import Console
from ucli.cli.resources import ListingKind, add_listing
from ucli.resources.radius_profiles import RadiusProfile, RadiusProfiles


class _RadiusProfiles(ListingKind[RadiusProfile]):
    noun = "RADIUS profile"
    plural = "RADIUS profiles"
    filter_example = "name.eq('Default')"
    columns = ("NAME", "ORIGIN", "ID")

    async def opened(self, console: Console) -> RadiusProfiles:
        return await console.radius_profiles()

    def row(self, item: RadiusProfile, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (item.name, item.metadata.origin, str(item.id))


app = typer.Typer(
    help="The RADIUS servers a site authenticates against.", no_args_is_help=True
)
add_listing(app, _RadiusProfiles())
