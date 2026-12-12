"""``ucli lags``, ``ucli mc-lag-domains``, and ``ucli switch-stacks``: how a
site's switches aggregate links and act together, read only.

A row names the switches by their device names, which ``lookup`` reads.
"""

from collections.abc import Iterable, Mapping
from uuid import UUID

import typer

from ucli.application.console import Console
from ucli.cli.resources import ReadableKind, add_reading
from ucli.resources.devices import DeviceId
from ucli.resources.switching import (
    Lag,
    LagMember,
    Lags,
    McLagDomain,
    McLagDomains,
    StackLagMember,
    SwitchStack,
    SwitchStacks,
)


async def _device_names(console: Console) -> Mapping[UUID, str]:
    return {device.id: device.name for device in await (await console.devices()).list()}


def _device(device_id: DeviceId, named: Mapping[UUID, str]) -> str:
    return named.get(device_id, str(device_id))


def _members(
    members: Iterable[LagMember | StackLagMember], named: Mapping[UUID, str]
) -> str:
    parts = []
    for member in members:
        ports = ",".join(str(port) for port in member.port_idxs)
        match member:
            case LagMember(device_id=device_id):
                parts.append(f"{_device(device_id, named)}: {ports}")
            case StackLagMember(unit_id=unit_id):
                parts.append(f"unit {unit_id}: {ports}")
    return "; ".join(parts)


class _Lags(ReadableKind[Lag, Lag]):
    noun = "LAG"
    plural = "LAGs"
    reference = None
    filter_example = "type.eq('LOCAL')"
    columns = ("TYPE", "MEMBERS", "ID")

    async def opened(self, console: Console) -> Lags:
        return await console.lags()

    def name(self, item: Lag) -> str:
        return str(item.id)

    def row(self, item: Lag, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (item.type, _members(item.members, named), str(item.id))

    async def lookup(self, console: Console) -> Mapping[UUID, str]:
        return await _device_names(console)


class _McLagDomains(ReadableKind[McLagDomain, McLagDomain]):
    noun = "MC-LAG domain"
    article = "an"
    plural = "MC-LAG domains"
    reference = "name"
    filter_example = "name.like('core*')"
    columns = ("NAME", "PEERS", "LAGS", "ID")

    async def opened(self, console: Console) -> McLagDomains:
        return await console.mc_lag_domains()

    def name(self, item: McLagDomain) -> str:
        return item.name

    def row(self, item: McLagDomain, named: Mapping[UUID, str]) -> tuple[str, ...]:
        peers = ", ".join(_device(peer.device_id, named) for peer in item.peers)
        return (item.name, peers, str(len(item.lags)), str(item.id))

    async def lookup(self, console: Console) -> Mapping[UUID, str]:
        return await _device_names(console)


class _SwitchStacks(ReadableKind[SwitchStack, SwitchStack]):
    noun = "switch stack"
    plural = "switch stacks"
    reference = "name"
    filter_example = "name.like('rack*')"
    columns = ("NAME", "UNITS", "LAGS", "ID")

    async def opened(self, console: Console) -> SwitchStacks:
        return await console.switch_stacks()

    def name(self, item: SwitchStack) -> str:
        return item.name

    def row(self, item: SwitchStack, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (item.name, str(len(item.units)), str(len(item.lags)), str(item.id))


lags = typer.Typer(
    help="A site's link aggregation groups (LAGs), by their IDs.", no_args_is_help=True
)
add_reading(lags, _Lags())

mc_lag_domains = typer.Typer(
    help="A site's MC-LAG domains: switches paired so a LAG can span both.",
    no_args_is_help=True,
)
add_reading(mc_lag_domains, _McLagDomains())

switch_stacks = typer.Typer(
    help="A site's switch stacks: switches that act as one.", no_args_is_help=True
)
add_reading(switch_stacks, _SwitchStacks())
