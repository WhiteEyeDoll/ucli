"""The ``ucli`` command and its global options."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as installed_version
from typing import Annotated

import typer

from ucli.cli.release import describe


def _show_version(value: bool) -> None:
    if not value:
        return
    try:
        shown = describe(installed_version("ucli"))
    except PackageNotFoundError:
        # Run from a source tree that was never installed.
        shown = "ucli (version unknown)"
    typer.echo(shown)
    raise typer.Exit


app = typer.Typer(
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
    pretty_exceptions_enable=False,
)


@app.callback()
def main(
    *,
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_show_version,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Manage a UniFi Network application through its API."""
