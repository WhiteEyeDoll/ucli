"""``ucli networks``: a site's networks.

Each command follows *parse options, resolve what they refer to, act,
render*. A change is confirmed before it is sent, and refused before
anything is sent when nobody is there to confirm it and ``--yes`` did not.
"""

import asyncio
from collections.abc import Sequence
from typing import Annotated

import typer
from pydantic import TypeAdapter

from ucli.application import changes
from ucli.application.documents import (
    as_yaml,
    document,
    document_of,
    parsed,
    with_settings,
)
from ucli.cli.completion import complete_networks
from ucli.cli.editing import (
    confirm,
    difference,
    edited,
    read_file,
    require_confirmation,
)
from ucli.cli.invocation import Invocation, current
from ucli.cli.output import Table, flatten, render, show, text
from ucli.cli.templates import template
from ucli.errors import InputError, UcliError
from ucli.filters import parse
from ucli.resources.networks import (
    KEPT_BY_CONSOLE,
    GatewayNetworkWrite,
    Network,
    NetworkReferences,
    NetworkSummary,
    NetworkWrite,
    SwitchNetworkWrite,
    UnmanagedNetworkWrite,
)

app = typer.Typer(help="A site's networks.", no_args_is_help=True)

_WRITE = TypeAdapter(NetworkWrite)
_TEMPLATES = {
    "GATEWAY": GatewayNetworkWrite,
    "SWITCH": SwitchNetworkWrite,
    "UNMANAGED": UnmanagedNetworkWrite,
}

NetworkArgument = Annotated[
    str,
    typer.Argument(help="The network's name or ID.", autocompletion=complete_networks),
]
YesOption = Annotated[
    bool, typer.Option("--yes", "-y", help="Confirm the change in advance.")
]
FileOption = Annotated[
    str | None,
    typer.Option(
        "--file",
        "-f",
        metavar="FILE",
        help="Read the network from FILE, in YAML or JSON; - for standard input.",
    ),
]


@app.command("list")
def list_(
    context: typer.Context,
    *,
    filter_text: Annotated[
        str | None,
        typer.Option(
            "--filter",
            metavar="EXPR",
            help="Only the networks this filter matches, such as "
            "\"name.like('iot*')\".",
        ),
    ] = None,
    limit: Annotated[
        int | None, typer.Option(min=1, help="At most this many networks.")
    ] = None,
) -> None:
    """List a site's networks."""
    invocation = current(context)
    where = None if filter_text is None else parse(filter_text)

    async def listed() -> tuple[NetworkSummary, ...]:
        async with invocation.console() as console:
            networks = await console.networks()
            return await networks.list(where=where, limit=limit)

    summaries = asyncio.run(listed())
    table = Table(
        columns=("NAME", "MANAGEMENT", "VLAN", "ENABLED", "DEFAULT", "ID"),
        rows=tuple(
            (
                summary.name,
                summary.management,
                str(summary.vlan_id),
                text(summary.enabled),
                "*" if summary.default else "",
                str(summary.id),
            )
            for summary in summaries
        ),
    )
    show(invocation.output, [document(summary) for summary in summaries], table)


@app.command("get")
def get(context: typer.Context, network: NetworkArgument) -> None:
    """Show a network in full."""
    invocation = current(context)

    async def got() -> Network:
        async with invocation.console() as console:
            networks = await console.networks()
            return await networks.get(await networks.resolve(network))

    _show_network(invocation, asyncio.run(got()))


@app.command("references")
def references(context: typer.Context, network: NetworkArgument) -> None:
    """Show what refers to a network, such as WiFi broadcasts and clients."""
    invocation = current(context)

    async def found() -> NetworkReferences:
        async with invocation.console() as console:
            networks = await console.networks()
            return await networks.references(await networks.resolve(network))

    shown = asyncio.run(found())
    show(invocation.output, document(shown), _references_table(shown))


@app.command("create")
def create(
    context: typer.Context, *, file: FileOption = None, yes: YesOption = False
) -> None:
    """Create a network from a file, or in the editor from a template."""
    invocation = current(context)
    require_confirmation(invocation, yes=yes)
    if file is None:
        invocation.require_terminal("give the network with -f FILE.")
        network = _drafted(invocation)
    else:
        network = _read(_document(read_file(invocation, file)))

    def confirmed(write: NetworkWrite) -> None:
        confirm(invocation, as_yaml(write), yes=yes)

    async def created() -> Network:
        async with invocation.console() as console:
            return await changes.create(
                await console.networks(), network, confirm=confirmed
            )

    _show_network(invocation, asyncio.run(created()))


@app.command("edit")
def edit(
    context: typer.Context,
    network: NetworkArgument,
    *,
    file: FileOption = None,
    settings: Annotated[
        list[str] | None,
        typer.Option(
            "--set",
            metavar="FIELD=VALUE",
            help="Set one field, such as vlanId=30; repeat for more.",
        ),
    ] = None,
    yes: YesOption = False,
) -> None:
    """Change a network in the editor, from a file, or field by field."""
    invocation = current(context)
    if file is not None and settings:
        raise InputError("Give either -f or --set, not both.")
    require_confirmation(invocation, yes=yes)
    if file is None and not settings:
        invocation.require_terminal("give the change with -f FILE or --set.")
    given = None if file is None else _document(read_file(invocation, file))

    def made(now: NetworkWrite) -> NetworkWrite:
        return _changed(invocation, now, given=given, settings=settings or ())

    def confirmed(now: NetworkWrite, after: NetworkWrite) -> None:
        confirm(invocation, difference(now, after), yes=yes)

    async def changed() -> Network | None:
        async with invocation.console() as console:
            networks = await console.networks()
            return await changes.change(
                networks,
                await networks.resolve(network),
                changed=made,
                confirm=confirmed,
            )

    result = asyncio.run(changed())
    if result is None:
        typer.echo("The network already is as given; nothing was sent.", err=True)
        return
    _show_network(invocation, result)


@app.command("delete")
def delete(
    context: typer.Context, network: NetworkArgument, *, yes: YesOption = False
) -> None:
    """Delete a network, once its name is typed to confirm it."""
    invocation = current(context)
    require_confirmation(invocation, yes=yes)

    async def deleted() -> Network:
        async with invocation.console() as console:
            networks = await console.networks()
            network_id = await networks.resolve(network)
            referring = await networks.references(network_id)

            def confirmed(shown: Network) -> None:
                _confirm_deletion(invocation, shown, referring, yes=yes)

            return await changes.delete(networks, network_id, confirm=confirmed)

    gone = asyncio.run(deleted())
    typer.echo(f"Deleted the network '{gone.name}'.", err=True)


def _read(document: dict[str, object]) -> NetworkWrite:
    return parsed(document, _WRITE, ignored=KEPT_BY_CONSOLE)


def _document(text_read: str) -> dict[str, object]:
    found = document_of(text_read)
    if found is None:
        raise InputError("The file is empty.")
    return found


def _drafted(invocation: Invocation) -> NetworkWrite:
    """A network the user writes in the editor, from the template of the
    management type they choose."""
    choices = tuple(_TEMPLATES)
    answer = invocation.runtime.terminal.prompt(
        f"Management type ({', '.join(choices)})"
    ).upper()
    if answer not in _TEMPLATES:
        raise InputError(f"The management type is one of {', '.join(choices)}.")
    return edited(invocation, template(_TEMPLATES[answer]), _read)


def _changed(
    invocation: Invocation,
    now: NetworkWrite,
    *,
    given: dict[str, object] | None,
    settings: Sequence[str],
) -> NetworkWrite:
    """The network as a file, ``--set``, or the editor changes ``now``."""
    if given is not None:
        return _read(given)
    if settings:
        return _read(with_settings(now.to_wire(), settings))
    return edited(invocation, as_yaml(now), _read)


def _confirm_deletion(
    invocation: Invocation,
    network: Network,
    referring: NetworkReferences,
    *,
    yes: bool,
) -> None:
    """Show what will be deleted and what refers to it, and go on only when
    the user types the network's name, or ``--yes`` confirmed it."""
    typer.echo(
        f"The network '{network.name}' ({network.id}) will be deleted.", err=True
    )
    if referring.reference_resources:
        typer.echo("These refer to it:", err=True)
        typer.echo(render(_references_table(referring)), err=True)
    if yes:
        return
    answer = invocation.runtime.terminal.prompt("Type the network's name to delete it")
    if answer != network.name:
        raise UcliError(
            "The name did not match; nothing was deleted.", code="cancelled"
        )


def _references_table(found: NetworkReferences) -> Table:
    return Table(
        columns=("TYPE", "COUNT", "IDS"),
        rows=tuple(
            (
                resource.resource_type,
                str(resource.reference_count),
                text(
                    [
                        str(reference.reference_id)
                        for reference in resource.references or ()
                    ]
                ),
            )
            for resource in found.reference_resources
        ),
    )


def _show_network(invocation: Invocation, network: Network) -> None:
    shown = document(network)
    show(invocation.output, shown, flatten(shown))
