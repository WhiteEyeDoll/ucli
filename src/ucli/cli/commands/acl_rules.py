"""``ucli acl-rules``: what a site's switches let through, or block.

The commands every resource has come from ``ucli.cli.resources``; what is an
ACL rule's own is here: its columns, its types, and ``move``, which changes
the order the rules apply in.
"""

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from uuid import UUID

import typer
from pydantic import TypeAdapter

from ucli.application.console import Console
from ucli.cli.output import counted, text
from ucli.cli.resources import OrderedKind, add_editing, add_moving, add_reading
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
    PortEndpoint,
)
from ucli.resources.ordering import Placement, placed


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


class _AclRules(OrderedKind[AclRule, AclRule, AclRuleWrite, tuple[UUID, ...], UUID]):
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

    async def order_of(self, console: Console, moving: UUID) -> AclRules:
        return await console.acl_rules()

    async def sharing(self, console: Console, moving: UUID) -> tuple[AclRule, ...]:
        return await (await console.acl_rules()).list()

    async def place(self, console: Console, reference: str) -> UUID:
        return await (await console.acl_rules()).resolve(reference)

    def moved(
        self, order: tuple[UUID, ...], moving: UUID, placement: Placement[UUID]
    ) -> tuple[UUID, ...]:
        return placed(order, moving, placement, noun=self.noun)

    def places(self, order: tuple[UUID, ...]) -> tuple[UUID, ...]:
        return order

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
add_moving(app, ACL_RULES)
