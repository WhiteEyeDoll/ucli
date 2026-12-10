"""One run of the CLI: its runtime and global options, and what commands
share: the connection, and the console they work on."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import typer

from ucli.application.config import OutputFormat
from ucli.application.console import Console, opened
from ucli.application.profiles import Connection
from ucli.cli.runtime import Runtime
from ucli.errors import ConfigurationError, InputError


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

    @asynccontextmanager
    async def console(self) -> AsyncGenerator[Console]:
        """The console the command works on, with ``--site``'s site, open
        until the block ends."""
        async with opened(
            self.connection(), site=self.site, http=self.runtime.http
        ) as console:
            yield console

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
