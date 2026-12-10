"""``ucli profile``: saving consoles as profiles, and checking them."""

import asyncio
from collections.abc import Sequence
from functools import partial
from typing import Annotated

import typer
from pydantic import SecretStr

from ucli.application import connecting
from ucli.application.documents import document
from ucli.application.profiles import ProfileDetails, Profiles
from ucli.cli.commands.sites import sites_table
from ucli.cli.invocation import Invocation, current
from ucli.cli.output import Fields, Table, show, text
from ucli.errors import InputError
from ucli.resources.sites import Site
from ucli.transport import PresentedCertificate

app = typer.Typer(
    help="Save consoles as profiles, and check them.", no_args_is_help=True
)

NameArgument = Annotated[str, typer.Argument(help="The profile's name, such as home.")]


@app.command("add")
def add(  # noqa: PLR0913 - one parameter per option
    context: typer.Context,
    name: NameArgument,
    *,
    url: Annotated[
        str | None,
        typer.Option(help="The console's address, such as https://192.0.2.1."),
    ] = None,
    api_key_stdin: Annotated[
        bool, typer.Option(help="Read the API key from standard input.")
    ] = False,
    fingerprint_option: Annotated[
        str | None,
        typer.Option(
            "--fingerprint",
            metavar="SHA256",
            help="Trust the console's certificate if, and only if, its SHA-256 "
            "fingerprint is this.",
        ),
    ] = None,
    site: Annotated[
        str | None, typer.Option(help="The site commands use, by name or ID.")
    ] = None,
    timeout: Annotated[
        float | None,
        typer.Option(min=0.1, help="Seconds to wait for the console."),
    ] = None,
) -> None:
    """Save a console as a profile: its address, API key, certificate, and
    default site."""
    invocation = current(context)
    profiles = invocation.runtime.profiles()
    profiles.check_new(name)
    request = connecting.ProfileRequest(
        url=url or _url(invocation),
        api_key=_api_key(invocation, from_stdin=api_key_stdin),
        fingerprint=fingerprint_option,
        site=site,
        timeout=timeout,
    )
    new = asyncio.run(
        connecting.connected(
            request,
            certificates=invocation.runtime.certificates,
            http=invocation.runtime.http,
            trust=partial(_trusted, invocation),
            choose_site=partial(_choose_site, invocation),
        )
    )
    profiles.add(name, new)
    _show_one(invocation, profiles, name)


@app.command("list")
def list_(context: typer.Context) -> None:
    """List the saved profiles."""
    invocation = current(context)
    profiles = invocation.runtime.profiles()
    data, table = _shown(profiles, tuple(profiles.config().profiles))
    show(invocation.output, data, table)


@app.command("show")
def show_(
    context: typer.Context,
    name: Annotated[
        str | None,
        typer.Argument(help="The profile's name; the one commands use by default."),
    ] = None,
) -> None:
    """Show a saved profile."""
    invocation = current(context)
    profiles = invocation.runtime.profiles()
    chosen = profiles.chosen(name or invocation.profile, invocation.runtime.environment)
    _show_one(invocation, profiles, chosen)


@app.command("remove")
def remove(context: typer.Context, name: NameArgument) -> None:
    """Forget a profile, its API key, and its certificate."""
    current(context).runtime.profiles().remove(name)
    typer.echo(f"Removed the profile '{name}'.", err=True)


@app.command("default")
def default(context: typer.Context, name: NameArgument) -> None:
    """Make a profile the one commands use when none is chosen."""
    current(context).runtime.profiles().set_default(name)
    typer.echo(f"Commands now use the profile '{name}' by default.", err=True)


@app.command("check")
def check(
    context: typer.Context,
    name: Annotated[
        str | None,
        typer.Argument(help="The profile's name; the one commands use by default."),
    ] = None,
) -> None:
    """Connect, and show the Network application's version and the sites the
    API key can see."""
    invocation = current(context)
    connection = invocation.runtime.profiles().connection(
        name or invocation.profile, invocation.runtime.environment
    )
    checked = asyncio.run(connecting.check(connection, http=invocation.runtime.http))
    data = {
        "profile": connection.profile,
        "url": connection.url,
        "applicationVersion": checked.application_version,
        "sites": [document(site) for site in checked.sites],
    }
    summary = Fields(
        rows=(
            ("profile", text(connection.profile)),
            ("url", connection.url),
            ("application version", checked.application_version),
        )
    )
    show(invocation.output, data, summary, sites_table(checked.sites))


def _url(invocation: Invocation) -> str:
    invocation.require_terminal("give --url.")
    return invocation.runtime.terminal.prompt(
        "Console address, such as https://192.0.2.1"
    )


def _api_key(invocation: Invocation, *, from_stdin: bool) -> SecretStr:
    terminal = invocation.runtime.terminal
    if from_stdin:
        key = terminal.read_input().rstrip("\r\n")
    else:
        invocation.require_terminal("give the API key with --api-key-stdin.")
        key = terminal.prompt("API key", hidden=True)
    if not key:
        raise InputError("The API key is empty.")
    return SecretStr(key)


def _trusted(invocation: Invocation, presented: PresentedCertificate) -> bool:
    """Whether the user trusts a certificate the system does not, once shown
    its fingerprint."""
    invocation.require_terminal(
        "give the certificate's fingerprint with --fingerprint."
    )
    typer.echo(
        "The console's certificate is not one the system trusts, as is usual "
        f"for a console.\nIts SHA-256 fingerprint is {presented.fingerprint}.",
        err=True,
    )
    return invocation.runtime.terminal.confirm("Trust this certificate")


def _choose_site(invocation: Invocation, sites: Sequence[Site]) -> Site | None:
    """The site the user chooses as the default; none, for ``default``, when
    nobody is there to choose."""
    terminal = invocation.runtime.terminal
    if not terminal.interactive():
        return None
    for number, site in enumerate(sites, start=1):
        typer.echo(f"{number}. {site.name} ({site.internal_reference})", err=True)
    while True:
        answer = terminal.prompt(f"Default site [1-{len(sites)}]")
        if answer.isdigit() and 1 <= int(answer) <= len(sites):
            return sites[int(answer) - 1]
        typer.echo(f"Choose a number from 1 to {len(sites)}.", err=True)


def _show_one(invocation: Invocation, profiles: Profiles, name: str) -> None:
    details = profiles.details(name)
    rows = tuple(
        (label, text(getattr(details, label))) for label in ProfileDetails.model_fields
    )
    show(invocation.output, document(details), Fields(rows=rows))


def _shown(profiles: Profiles, names: tuple[str, ...]) -> tuple[object, Table]:
    """Profiles as JSON or YAML show them, and as a table."""
    views = [profiles.details(name) for name in names]
    table = Table(
        columns=("NAME", "DEFAULT", "URL", "SITE"),
        rows=tuple(
            (view.name, "*" if view.default else "", view.url, text(view.site))
            for view in views
        ),
    )
    return [document(view) for view in views], table
