"""``ucli acl-rules``: what a site's switches let through, or block.

The commands every resource has come from ``ucli.cli.resources``; what is an
ACL rule's own is here: its columns, its types, and ``move``, which changes
the order the rules apply in.
"""

import asyncio
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Annotated
from uuid import UUID

import typer
from pydantic import TypeAdapter

from ucli.application import changes
from ucli.application.console import Console
from ucli.cli.completion import completing
from ucli.cli.editing import confirm, difference, require_confirmation
from ucli.cli.invocation import Invocation, current
from ucli.cli.output import counted, text
from ucli.cli.resources import (
    YES_OPTION,
    EditableKind,
    Listed,
    add_editing,
    add_reading,
    listed,
    show_list,
)
from ucli.errors import InputError
from ucli.resources.acl_rules import (
    KEPT_BY_CONSOLE,
    AclRule,
    AclRules,
    AclRuleWrite,
    AddressEndpoint,
    IpEndpoint,
    Ipv4AclRuleWrite,
    MacAclRuleWrite,
    MacEndpoint,
    NetworkEndpoint,
    Placement,
    PortEndpoint,
    Side,
    placed,
)


def matched(end: IpEndpoint | MacEndpoint | None) -> str:
    """What one end of a rule matches, in a few words."""
    match end:
        case None:
            return "any"
        case AddressEndpoint(ip_addresses_or_subnets=addresses, port_filter=ports):
            return _with_ports(", ".join(map(str, addresses)), ports)
        case NetworkEndpoint(network_ids=networks, port_filter=ports):
            return _with_ports(counted(len(networks), "network"), ports)
        case PortEndpoint(port_filter=ports):
            return _with_ports("any", ports)
        case MacEndpoint(mac_addresses=addresses, prefix_length=None):
            return ", ".join(addresses)
        case MacEndpoint(mac_addresses=addresses, prefix_length=length):
            return ", ".join(f"{address}/{length}" for address in addresses)


def _with_ports(where: str, ports: Sequence[int] | None) -> str:
    return where if ports is None else f"{where} port {','.join(map(str, ports))}"


class _AclRules(EditableKind[AclRule, AclRule, AclRuleWrite]):
    noun = "ACL rule"
    article = "an"
    plural = "ACL rules"
    reference = "name"
    filter_example = "action.eq('BLOCK')"
    columns = (
        "INDEX",
        "NAME",
        "TYPE",
        "ACTION",
        "ENABLED",
        "SOURCE",
        "DESTINATION",
        "ID",
    )
    write = TypeAdapter(AclRuleWrite)
    kept = KEPT_BY_CONSOLE
    shape = "type"
    templates = MappingProxyType({"IPV4": Ipv4AclRuleWrite, "MAC": MacAclRuleWrite})

    async def opened(self, console: Console) -> AclRules:
        return await console.acl_rules()

    def name(self, item: AclRule) -> str:
        return item.name

    def identified(self, item: AclRule) -> str:
        return f"'{item.name}' ({item.action}, index {item.index}, {item.id})"

    def row(self, item: AclRule, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            str(item.index),
            item.name,
            item.type,
            item.action,
            text(item.enabled),
            matched(item.source_filter),
            matched(item.destination_filter),
            str(item.id),
        )


ACL_RULES = _AclRules()

app = typer.Typer(
    help="What a site's switches let through, or block, in the order the rules "
    "apply in.",
    no_args_is_help=True,
)
add_reading(app, ACL_RULES)
add_editing(app, ACL_RULES)


def _other_option(side: str) -> typer.models.OptionInfo:
    return typer.Option(
        f"--{side}",
        metavar="acl-rule",
        help=f"Move it just {side} this ACL rule, by name or ID.",
        autocompletion=completing(ACL_RULES.names),
    )


@app.command(
    "move",
    help="Move an ACL rule just before or after another, which changes the order "
    "the rules apply in.",
)
def move(
    context: typer.Context,
    reference: Annotated[str, ACL_RULES.argument()],
    *,
    before: Annotated[str | None, _other_option("before")] = None,
    after: Annotated[str | None, _other_option("after")] = None,
    yes: Annotated[bool, YES_OPTION] = False,
) -> None:
    invocation = current(context)
    match before, after:
        case str(other), None:
            _move(invocation, reference, side="before", other=other, yes=yes)
        case None, str(other):
            _move(invocation, reference, side="after", other=other, yes=yes)
        case _:
            raise InputError("Give either --before or --after.")


def _move(
    invocation: Invocation,
    reference: str,
    *,
    side: Side,
    other: str,
    yes: bool,
) -> None:
    require_confirmation(invocation, yes=yes)

    async def moved() -> Listed[AclRule] | None:
        async with invocation.console() as console:
            rules = await console.acl_rules()
            moving = await rules.resolve(reference)
            placement = Placement(side=side, other=await rules.resolve(other))
            named = {rule.id: rule.name for rule in await rules.list()}

            def confirmed(now: tuple[UUID, ...], then: tuple[UUID, ...]) -> None:
                shown = difference(_order(now, named), _order(then, named))
                confirm(invocation, shown, yes=yes)

            changed = await changes.reorder(
                rules,
                changed=lambda order: placed(order, moving, placement),
                confirm=confirmed,
            )
            if changed is None:
                return None
            now = await rules.list()
            return await listed(invocation, ACL_RULES, now, console=console)

    shown = asyncio.run(moved())
    if shown is None:
        typer.echo("The ACL rule already is there; nothing was sent.", err=True)
        return
    show_list(invocation, shown)


def _order(order: Sequence[UUID], named: Mapping[UUID, str]) -> str:
    """``order`` as lines of each rule's name and ID, first first."""
    return "".join(f"{named.get(rule_id, '')} ({rule_id})\n" for rule_id in order)
