"""One run of the CLI: its runtime and global options, and what commands
share: the connection, the site, and running the library's coroutines."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import UUID

import typer

from ucli.cli.runtime import Runtime
from ucli.client import Client
from ucli.errors import ConfigurationError, InputError
from ucli.profiles.config import OutputFormat
from ucli.profiles.saved import Connection
from ucli.resources.networks import Networks
from ucli.resources.sites import SiteId

DEFAULT_SITE = "default"
"""The site every console has, used when nothing names another."""


class Invocation:
    """The runtime and the global options of one run: the ``profile`` and
    ``site`` chosen for it, and the ``output`` format, None for the
    configuration's or a table."""

    def __init__(
        self,
        runtime: Runtime,
        *,
        profile: str | None,
        site: str | None,
        output: OutputFormat | None,
    ) -> None:
        self.runtime = runtime
        self.profile = profile
        self.site = site
        self._output = output

    @property
    def output(self) -> OutputFormat:
        """The output format: the option's, else the configuration's, else a
        table, which a configuration too broken to read falls back to."""
        if self._output is None:
            try:
                self._output = self.runtime.profiles().config().output or "table"
            except ConfigurationError:
                return "table"
        return self._output

    def connection(self) -> Connection:
        """How to reach the console the command works on."""
        return self.runtime.profiles().connection(
            self.profile, self.runtime.environment
        )

    def client(self, connection: Connection) -> Client:
        """A client of ``connection``'s console."""
        return connection.client(http=self.runtime.http)

    async def site_id(self, client: Client, connection: Connection) -> SiteId:
        """The site ``--site`` names, by ID or name, else the connection's,
        else ``default``."""
        reference = self.site or connection.site or DEFAULT_SITE
        identified = as_id(reference)
        if identified is not None:
            return identified
        return (await client.sites.find(reference)).id

    @asynccontextmanager
    async def networks(self) -> AsyncGenerator[Networks]:
        """The networks of the site the command works on, over a client
        that closes on leaving."""
        connection = self.connection()
        async with self.client(connection) as client:
            yield client.networks(await self.site_id(client, connection))

    def require_terminal(self, instead: str) -> None:
        """Refuse to go on without someone to answer; ``instead`` says what
        to give in place of the answers."""
        if not self.runtime.terminal.interactive():
            raise InputError(f"Nobody is at a terminal to answer; {instead}")


def current(context: typer.Context) -> Invocation:
    """The invocation the root command set up for ``context``."""
    invocation = context.find_object(Invocation)
    if invocation is None:
        raise RuntimeError("The root command sets up the invocation first.")
    return invocation


def as_id(reference: str) -> UUID | None:
    """The ID ``reference`` is, when it is one; a name otherwise."""
    try:
        return UUID(reference)
    except ValueError:
        return None
