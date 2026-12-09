"""How a failed command ends: its error, shown safely, and its exit status.

| Status | Meaning |
| ------ | ------- |
| 0 | Done |
| 1 | The console or the connection failed, or the user cancelled |
| 2 | The command, its options, its input, or the configuration is wrong |
| 130 | Interrupted |
"""

from typing import Final

import typer

# Typer's own copy of Click, which it ships as a private module since 0.26;
# the cap on Typer in pyproject.toml covers it.
from typer._click.core import Context
from typer.core import TyperGroup

from ucli.cli.invocation import Invocation
from ucli.cli.output import show
from ucli.errors import (
    AmbiguousNameError,
    ConfigurationError,
    FilterError,
    InputError,
    UcliError,
)

FAILED: Final = 1
WRONG: Final = 2
INTERRUPTED: Final = 130

# What the user gave, rather than the console, is wrong.
_WRONG = (AmbiguousNameError, ConfigurationError, FilterError, InputError)
# The library refuses these as UcliError itself, when building a client from
# what a profile or the environment says.
_WRONG_CODES = frozenset({"invalid_url", "invalid_api_key", "invalid_certificate"})


def exit_status(error: UcliError) -> int:
    """The exit status a command that failed with ``error`` ends with."""
    if isinstance(error, _WRONG) or error.code in _WRONG_CODES:
        return WRONG
    return FAILED


def report(context: Context, error: UcliError) -> None:
    """Show ``error``: on standard error for a table, else as a document on
    standard output, so a script reads one stream."""
    invocation = context.find_object(Invocation)
    output = "table" if invocation is None else invocation.output
    if output == "table":
        typer.echo(f"error[{error.code}]: {error.message}", err=True)
    else:
        show(output, {"error": {"code": error.code, "message": error.message}})


class UcliGroup(TyperGroup):
    """The root command, which turns ucli's errors and an interruption into
    a message and an exit status, never a traceback."""

    def invoke(self, ctx: Context) -> object:
        try:
            return super().invoke(ctx)
        except UcliError as error:
            report(ctx, error)
            raise typer.Exit(exit_status(error)) from None
        except KeyboardInterrupt:
            typer.echo("Interrupted.", err=True)
            raise typer.Exit(INTERRUPTED) from None
