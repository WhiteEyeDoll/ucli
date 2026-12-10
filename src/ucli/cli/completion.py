"""Shell completion of names: profiles from the configuration alone; sites
and networks from a console that answers within a second, and nothing
otherwise, so a slow or unreachable console never stalls the shell."""

import asyncio
from collections.abc import Awaitable, Callable, Iterable

import typer

from ucli.cli.invocation import Invocation
from ucli.cli.runtime import Runtime
from ucli.errors import UcliError

ANSWER_WITHIN = 1.0
"""Seconds a console has to answer a completion."""


def complete_profiles(context: typer.Context, incomplete: str) -> list[str]:
    """The saved profiles' names that start with ``incomplete``."""
    try:
        names = _runtime(context).profiles().config().profiles
    except UcliError:
        return []
    return _starting(names, incomplete)


def complete_sites(context: typer.Context, incomplete: str) -> list[str]:
    """The names of the sites that start with ``incomplete``."""

    async def names(invocation: Invocation) -> list[str]:
        async with invocation.console() as console:
            return [site.name for site in await console.client.sites.list()]

    return _starting(_asked(context, names), incomplete)


def complete_networks(context: typer.Context, incomplete: str) -> list[str]:
    """The names of the site's networks that start with ``incomplete``."""

    async def names(invocation: Invocation) -> list[str]:
        async with invocation.console() as console:
            networks = await console.networks()
            return [network.name for network in await networks.list()]

    return _starting(_asked(context, names), incomplete)


def _runtime(context: typer.Context) -> Runtime:
    """The runtime a test passed in, or the system's: the root command's
    callback, which sets up the invocation, does not run for completion."""
    given = context.find_root().obj
    return given if isinstance(given, Runtime) else Runtime.system()


def _asked(
    context: typer.Context, names: Callable[[Invocation], Awaitable[list[str]]]
) -> list[str]:
    """What ``names`` reads from the console within a second, under the
    global options given so far; nothing if it fails or is slow."""
    options = context.find_root().params
    invocation = Invocation(
        _runtime(context),
        profile=options.get("profile"),
        site=options.get("site"),
        output="table",
    )

    async def read() -> list[str]:
        async with asyncio.timeout(ANSWER_WITHIN):
            return await names(invocation)

    try:
        return asyncio.run(read())
    except Exception:  # noqa: BLE001 - completion offers nothing rather than fail the shell
        return []


def _starting(names: Iterable[str], incomplete: str) -> list[str]:
    return [name for name in names if name.startswith(incomplete)]
