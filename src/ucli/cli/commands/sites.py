"""``ucli sites``: the console's sites."""

import asyncio
from collections.abc import Sequence

import typer

from ucli.application.documents import document
from ucli.cli.invocation import Invocation, current
from ucli.cli.output import Table, show
from ucli.resources.sites import Site

app = typer.Typer(help="The console's sites.", no_args_is_help=True)


@app.command("list")
def list_(context: typer.Context) -> None:
    """List the console's sites."""
    invocation = current(context)
    sites = asyncio.run(_sites(invocation))
    show(invocation.output, [document(site) for site in sites], sites_table(sites))


async def _sites(invocation: Invocation) -> tuple[Site, ...]:
    async with invocation.console() as console:
        return await console.client.sites.list()


def sites_table(sites: Sequence[Site]) -> Table:
    """Sites as ``sites list`` and ``profile check`` print them."""
    return Table(
        columns=("NAME", "REFERENCE", "ID"),
        rows=tuple(
            (site.name, site.internal_reference, str(site.id)) for site in sites
        ),
    )
