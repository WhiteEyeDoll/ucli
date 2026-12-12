"""``ucli clients``: what is connected to a site now, read, and a guest
authorized or unauthorized, confirmed.

``list`` and ``get`` come from ``ucli.cli.resources``; what is a client's
own is here: its columns, that a MAC address names one, and the guest
actions, whose results are shown as the console answers them.
"""

import asyncio
from collections.abc import Callable, Mapping
from typing import Annotated
from uuid import UUID

import typer
from pydantic import ValidationError

from ucli.application import changes
from ucli.application.console import Console
from ucli.application.documents import document
from ucli.cli.editing import confirm, require_confirmation
from ucli.cli.invocation import Invocation, current
from ucli.cli.output import flatten, show, text
from ucli.cli.resources import YES_OPTION, ReadableKind, add_reading
from ucli.errors import InputError
from ucli.models import problems
from ucli.resources.clients import (
    AuthorizeGuestAccess,
    Client,
    ClientAction,
    ClientActionResult,
    Clients,
    DefaultAccess,
    GuestAccess,
    TeleportClient,
    UnauthorizeGuestAccess,
    VpnClient,
)


class _Clients(ReadableKind[Client, Client]):
    noun = "client"
    plural = "clients"
    reference = "MAC address"
    filter_example = "access.type.eq('GUEST')"
    columns = ("NAME", "TYPE", "ACCESS", "IP ADDRESS", "MAC ADDRESS", "ID")

    async def opened(self, console: Console) -> Clients:
        return await console.clients()

    def name(self, item: Client) -> str:
        return _mac_address(item) or str(item.id)

    def row(self, item: Client, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            item.name,
            item.type,
            _access(item.access),
            text(item.ip_address),
            text(_mac_address(item)),
            str(item.id),
        )


def _mac_address(client: Client) -> str | None:
    match client:
        case VpnClient() | TeleportClient():
            return None
        case _:
            return client.mac_address


def _access(access: DefaultAccess | GuestAccess) -> str:
    match access:
        case GuestAccess(authorized=True):
            return "GUEST (authorized)"
        case _:
            return access.type


CLIENTS = _Clients()

app = typer.Typer(help="The clients connected to a site.", no_args_is_help=True)
add_reading(app, CLIENTS)


@app.command("authorize-guest")
def authorize_guest(  # noqa: PLR0913 - one parameter per option
    context: typer.Context,
    client: Annotated[str, CLIENTS.argument()],
    *,
    time_limit_minutes: Annotated[
        int | None,
        typer.Option(
            help="How long the guest is authorized, in minutes; by default, as "
            "long as the site's settings say."
        ),
    ] = None,
    data_usage_limit_mbytes: Annotated[
        int | None, typer.Option(help="The data usage limit, in megabytes.")
    ] = None,
    rx_rate_limit_kbps: Annotated[
        int | None,
        typer.Option(help="The download rate limit, in kilobits per second."),
    ] = None,
    tx_rate_limit_kbps: Annotated[
        int | None,
        typer.Option(help="The upload rate limit, in kilobits per second."),
    ] = None,
    yes: Annotated[bool, YES_OPTION] = False,
) -> None:
    """Authorize a guest, replacing any authorization it has, and reset its
    traffic counters."""
    try:
        action = AuthorizeGuestAccess(
            action="AUTHORIZE_GUEST_ACCESS",
            time_limit_minutes=time_limit_minutes,
            data_usage_limit_mbytes=data_usage_limit_mbytes,
            rx_rate_limit_kbps=rx_rate_limit_kbps,
            tx_rate_limit_kbps=tx_rate_limit_kbps,
        )
    except ValidationError as error:
        shown = problems(error, whole="the limits", explained=True, most=4)
        raise InputError("\n".join(shown)) from None
    _act(
        current(context),
        client,
        action,
        warning=lambda shown: (
            f"The client '{shown.name}' will be authorized as a "
            "guest, replacing any authorization it has."
        ),
        yes=yes,
    )


@app.command("unauthorize-guest")
def unauthorize_guest(
    context: typer.Context,
    client: Annotated[str, CLIENTS.argument()],
    *,
    yes: Annotated[bool, YES_OPTION] = False,
) -> None:
    """Unauthorize a guest, and disconnect it."""
    _act(
        current(context),
        client,
        UnauthorizeGuestAccess(action="UNAUTHORIZE_GUEST_ACCESS"),
        warning=lambda shown: (
            f"The client '{shown.name}' will lose its guest "
            "authorization and be disconnected."
        ),
        yes=yes,
    )


def _act(
    invocation: Invocation,
    reference: str,
    action: ClientAction,
    *,
    warning: Callable[[Client], str],
    yes: bool,
) -> None:
    """Have the client ``reference`` names take ``action``, once confirmed
    after ``warning`` says what it does to the client; show what it did."""
    require_confirmation(invocation, yes=yes)

    async def acted() -> ClientActionResult:
        async with invocation.console() as console:
            clients = await console.clients()
            client_id = await clients.resolve(reference)
            return await changes.act(
                clients,
                client_id,
                lambda _: clients.act(client_id, action=action),
                confirm=lambda shown: confirm(invocation, warning(shown), yes=yes),
            )

    result = asyncio.run(acted())
    show(invocation.output, document(result), flatten(document(result)))
