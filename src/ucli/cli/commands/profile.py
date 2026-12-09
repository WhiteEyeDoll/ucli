"""``ucli profile``: saving consoles as profiles, and checking them."""

import asyncio
from typing import Annotated

import typer
from pydantic import SecretStr

from ucli.cli.commands.sites import sites_table
from ucli.cli.invocation import Invocation, current
from ucli.cli.output import Fields, Table, document, show, text
from ucli.errors import InputError, UcliError
from ucli.models import Record
from ucli.profiles.saved import Connection, NewProfile, Profiles
from ucli.resources.sites import Site
from ucli.transport import (
    DEFAULT_TIMEOUT,
    PresentedCertificate,
    Tls,
    Trust,
    fingerprint,
)

app = typer.Typer(
    help="Save consoles as profiles, and check them.", no_args_is_help=True
)

NameArgument = Annotated[str, typer.Argument(help="The profile's name, such as home.")]


class ProfileView(Record):
    """A saved profile as ``list``, ``show``, and ``add`` print it."""

    name: str
    default: bool
    url: str
    site: str | None
    certificate: str | None
    fingerprint: str | None
    timeout: float | None


class _Answers(Record):
    """What ``profile add`` was given or asked for, before it connects."""

    url: str
    api_key: SecretStr
    fingerprint: str | None
    site: str | None
    timeout: float | None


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
    answers = _Answers(
        url=url or _url(invocation),
        api_key=_api_key(invocation, from_stdin=api_key_stdin),
        fingerprint=fingerprint_option,
        site=site,
        timeout=timeout,
    )
    profiles.add(name, asyncio.run(_connect(invocation, answers)))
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
    version, sites = asyncio.run(_check(invocation, connection))
    data = {
        "profile": connection.profile,
        "url": connection.url,
        "applicationVersion": version,
        "sites": [document(site) for site in sites],
    }
    summary = Fields(
        rows=(
            ("profile", text(connection.profile)),
            ("url", connection.url),
            ("application version", version),
        )
    )
    show(invocation.output, data, summary, sites_table(sites))


async def _check(
    invocation: Invocation, connection: Connection
) -> tuple[str, tuple[Site, ...]]:
    async with invocation.client(connection) as client:
        info = await client.info()
        return info.application_version, await client.sites.list()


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


async def _connect(invocation: Invocation, answers: _Answers) -> NewProfile:
    """The profile ``answers`` make, once the console's certificate is
    accepted and the API key reads its sites."""
    timeout = answers.timeout or DEFAULT_TIMEOUT
    presented = await invocation.runtime.certificates(answers.url, timeout=timeout)
    await asyncio.to_thread(_accept, invocation, presented, answers.fingerprint)
    tls: Tls = "verify" if presented.verified else Trust(certificate=presented.pem)
    connection = Connection(
        profile=None,
        url=answers.url,
        api_key=answers.api_key,
        tls=tls,
        timeout=timeout,
        site=None,
    )
    async with invocation.client(connection) as client:
        sites = await client.sites.list()
        if answers.site is not None:
            site = (await client.sites.find(answers.site)).internal_reference
        else:
            site = await asyncio.to_thread(_choose_site, invocation, sites)
    return NewProfile(
        url=answers.url,
        api_key=answers.api_key,
        site=site,
        certificate=None if presented.verified else presented.pem,
        timeout=answers.timeout,
    )


def _accept(
    invocation: Invocation, presented: PresentedCertificate, expected: str | None
) -> None:
    """Refuse a certificate the user does not accept: one whose fingerprint
    is not ``expected``, or, without it, one they do not trust when asked.
    One the system's certificates verify needs neither."""
    if expected is not None:
        if _normal(expected) != _normal(presented.fingerprint):
            raise InputError(
                "The console's certificate has another fingerprint than "
                f"--fingerprint gives: {presented.fingerprint}.",
                code="fingerprint_mismatch",
            )
        return
    if presented.verified:
        return
    invocation.require_terminal(
        "give the certificate's fingerprint with --fingerprint."
    )
    terminal = invocation.runtime.terminal
    typer.echo(
        "The console's certificate is not one the system trusts, as is usual "
        f"for a console.\nIts SHA-256 fingerprint is {presented.fingerprint}.",
        err=True,
    )
    if not terminal.confirm("Trust this certificate"):
        raise UcliError("The certificate was not trusted.", code="cancelled")


def _normal(fingerprint_text: str) -> str:
    return fingerprint_text.replace(":", "").strip().upper()


def _choose_site(invocation: Invocation, sites: tuple[Site, ...]) -> str | None:
    """The site the user chooses as the default; the only one there is; or
    none, for ``default``, when nobody is there to choose."""
    if len(sites) == 1:
        return sites[0].internal_reference
    terminal = invocation.runtime.terminal
    if not sites or not terminal.interactive():
        return None
    for number, site in enumerate(sites, start=1):
        typer.echo(f"{number}. {site.name} ({site.internal_reference})", err=True)
    while True:
        answer = terminal.prompt(f"Default site [1-{len(sites)}]")
        if answer.isdigit() and 1 <= int(answer) <= len(sites):
            return sites[int(answer) - 1].internal_reference
        typer.echo(f"Choose a number from 1 to {len(sites)}.", err=True)


def _show_one(invocation: Invocation, profiles: Profiles, name: str) -> None:
    view = _view(profiles, name)
    rows = tuple(
        (label, text(getattr(view, label))) for label in ProfileView.model_fields
    )
    show(invocation.output, document(view), Fields(rows=rows))


def _view(profiles: Profiles, name: str) -> ProfileView:
    profile = profiles.get(name)
    certificate = profiles.certificate(profile)
    return ProfileView(
        name=name,
        default=profiles.config().default == name,
        url=profile.url,
        site=profile.site,
        certificate=profile.certificate,
        fingerprint=None if certificate is None else fingerprint(certificate),
        timeout=profile.timeout,
    )


def _shown(profiles: Profiles, names: tuple[str, ...]) -> tuple[object, Table]:
    """Profiles as JSON or YAML show them, and as a table."""
    views = [_view(profiles, name) for name in names]
    table = Table(
        columns=("NAME", "DEFAULT", "URL", "SITE"),
        rows=tuple(
            (view.name, "*" if view.default else "", view.url, text(view.site))
            for view in views
        ),
    )
    return [document(view) for view in views], table
