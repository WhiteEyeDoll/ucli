"""Shell completion of names: profiles from the configuration alone; sites
and a site's resources from a console that answers within a second, and
nothing otherwise, so a slow or unreachable console never stalls the shell."""

import asyncio
from collections.abc import Awaitable, Callable, Iterable

import typer

from ucli.application.console import Console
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


type Completion = Callable[[typer.Context, str], list[str]]


def completing(names: Callable[[Console], Awaitable[list[str]]]) -> Completion:
    """Complete from what ``names`` reads of the console the command works
    on: those that start with what was typed."""

    def complete(context: typer.Context, incomplete: str) -> list[str]:
        return _starting(_asked(context, names), incomplete)

    return complete


async def _site_names(console: Console) -> list[str]:
    return [site.name for site in await console.client.sites.list()]


complete_sites = completing(_site_names)
"""The names of the sites."""


def _runtime(context: typer.Context) -> Runtime:
    """The runtime a test passed in, or the system's: the root command's
    callback, which sets up the invocation, does not run for completion."""
    given = context.find_root().obj
    return given if isinstance(given, Runtime) else Runtime.system()


def _asked(
    context: typer.Context, names: Callable[[Console], Awaitable[list[str]]]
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
        async with asyncio.timeout(ANSWER_WITHIN), invocation.console() as console:
            return await names(console)

    try:
        return asyncio.run(read())
    except Exception:  # noqa: BLE001 - completion offers nothing rather than fail the shell
        return []


def _starting(names: Iterable[str], incomplete: str) -> list[str]:
    return [name for name in names if name.startswith(incomplete)]
