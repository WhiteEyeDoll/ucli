"""``ucli dns-policies``: a site's DNS policies.

The commands every resource has come from ``ucli.cli.resources``; what is a
DNS policy's own is here: its columns and its types. A policy is named by its
domain, which several may share.
"""

from collections.abc import Mapping
from types import MappingProxyType
from uuid import UUID

import typer
from pydantic import TypeAdapter

from ucli.application.console import Console
from ucli.cli.output import text
from ucli.cli.resources import EditableKind, add_editing, add_reading
from ucli.resources.dns_policies import (
    KEPT_BY_CONSOLE,
    AaaaRecord,
    AaaaRecordWrite,
    ARecord,
    ARecordWrite,
    CnameRecord,
    CnameRecordWrite,
    DnsPolicies,
    DnsPolicy,
    DnsPolicyWrite,
    ForwardDomain,
    ForwardDomainWrite,
    MxRecord,
    MxRecordWrite,
    SrvRecord,
    SrvRecordWrite,
    TxtRecord,
    TxtRecordWrite,
)


def answer(policy: DnsPolicy) -> str:
    """What the policy answers with, or forwards to, in a few words."""
    match policy:
        case ARecord(ipv4_address=address) | AaaaRecord(ipv6_address=address):
            return str(address)
        case CnameRecord(target_domain=target):
            return target
        case MxRecord(mail_server_domain=server, priority=priority):
            return f"{server} (priority {priority})"
        case SrvRecord():
            return (
                f"{policy.service}.{policy.protocol} {policy.server_domain}:"
                f"{policy.port} (priority {policy.priority}, weight {policy.weight})"
            )
        case TxtRecord(text=written):
            return written
        case ForwardDomain(ip_address=server):
            return f"forwarded to {server}"


class _DnsPolicies(EditableKind[DnsPolicy, DnsPolicy, DnsPolicyWrite]):
    noun = "DNS policy"
    plural = "DNS policies"
    reference = "domain"
    filter_example = "domain.like('*example.com')"
    columns = ("DOMAIN", "TYPE", "ANSWER", "ENABLED", "ID")
    write = TypeAdapter(DnsPolicyWrite)
    kept = KEPT_BY_CONSOLE
    shape = "type"
    templates = MappingProxyType(
        {
            "A_RECORD": ARecordWrite,
            "AAAA_RECORD": AaaaRecordWrite,
            "CNAME_RECORD": CnameRecordWrite,
            "MX_RECORD": MxRecordWrite,
            "SRV_RECORD": SrvRecordWrite,
            "TXT_RECORD": TxtRecordWrite,
            "FORWARD_DOMAIN": ForwardDomainWrite,
        }
    )

    async def opened(self, console: Console) -> DnsPolicies:
        return await console.dns_policies()

    def name(self, item: DnsPolicy) -> str:
        return item.domain

    def identified(self, item: DnsPolicy) -> str:
        return f"'{item.domain}' ({item.type}, {answer(item)}, {item.id})"

    def row(self, item: DnsPolicy, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (item.domain, item.type, answer(item), text(item.enabled), str(item.id))


DNS_POLICIES = _DnsPolicies()

app = typer.Typer(help="A site's DNS policies.", no_args_is_help=True)
add_reading(app, DNS_POLICIES)
add_editing(app, DNS_POLICIES)
