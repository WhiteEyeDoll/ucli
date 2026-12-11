"""The library against the test server: what its models, filters, and
errors assume of the API, checked where only a real server can show it."""

import asyncio
import random
import ssl
from collections.abc import Callable
from ipaddress import IPv4Address
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr, TypeAdapter

from integration.conftest import client_of
from integration.server import ServerState
from ucli.client import Client
from ucli.errors import (
    ApiError,
    AuthenticationError,
    NotFoundError,
    TransportError,
    UnwritableError,
)
from ucli.filters import field
from ucli.resources.devices import DeviceSummary
from ucli.resources.networks import (
    AddressRange,
    DhcpGuarding,
    DhcpServer,
    GatewayDhcpServer,
    GatewayIpv4Configuration,
    GatewayNetwork,
    GatewayNetworkWrite,
    Networks,
    NetworkSummary,
    NetworkWrite,
    SwitchIpv4Configuration,
    SwitchNetworkWrite,
    UnmanagedNetworkWrite,
)
from ucli.transport import Page, Transport, Trust, presented_certificate

SUMMARIES = TypeAdapter(Page[NetworkSummary])


def vlan() -> int:
    """A VLAN no other run is likely to use at the same time."""
    return random.randint(2000, 3999)  # noqa: S311 - not a secret


async def test_the_version_is_the_one_set_up(client: Client, server: ServerState):
    info = await client.info()
    assert info.application_version == server.application_version
    assert info.unknown_fields() == ()


async def test_sites_read_and_are_found_by_reference_or_name(
    client: Client, server: ServerState
):
    sites = await client.sites.list()
    assert [site.unknown_fields() for site in sites] == [()] * len(sites)
    by_reference = await client.sites.find("default")
    assert str(by_reference.id) == server.site_id
    assert (await client.sites.find(by_reference.name)).id == by_reference.id


async def test_the_system_network_reads_and_writes_back_as_a_gateway_network(
    networks: Networks,
):
    """The site's own Default network, read in full: its metadata's
    ``configurable`` is a known difference."""
    summaries = await networks.list()
    default = next(summary for summary in summaries if summary.default)
    assert [summary.unknown_fields() for summary in summaries] == [()] * len(summaries)
    details = await networks.get(default.id)
    assert isinstance(details, GatewayNetwork)
    assert details.metadata.origin == "SYSTEM_DEFINED"
    assert details.unknown_fields() == ()
    assert (await networks.update(default.id, details.as_write())) == details


def written(
    management: str, name: str, server: ServerState, *, zone_id: UUID
) -> NetworkWrite:
    """A network of each management type, on a VLAN and a subnet of its own;
    the switch is the server's, which routes, and a gateway network is in
    the zone ``zone_id`` (spec/known-differences.toml,
    gateway-network-zone-required)."""
    vlan_id = vlan()
    host = IPv4Address(f"10.{vlan_id // 256}.{vlan_id % 256}.1")
    addresses = AddressRange(start=host + 9, stop=host + 199)
    match management:
        case "GATEWAY":
            return GatewayNetworkWrite(
                name=name, enabled=True, vlan_id=vlan_id, zone_id=zone_id,
                cellular_backup_enabled=False, internet_access_enabled=True,
                isolation_enabled=False, mdns_forwarding_enabled=False,
                ipv4_configuration=GatewayIpv4Configuration(
                    auto_scale_enabled=False, host_ip_address=host, prefix_length=24,
                    dhcp_configuration=GatewayDhcpServer(
                        mode="SERVER", ip_address_range=addresses,
                        lease_time_seconds=86400,
                        ping_conflict_detection_enabled=True,
                    ),
                ),
            )  # fmt: skip
        case "SWITCH":
            return SwitchNetworkWrite(
                name=name, enabled=True, vlan_id=vlan_id,
                cellular_backup_enabled=False, isolation_enabled=False,
                device_id=UUID(server.switch_id),
                ipv4_configuration=SwitchIpv4Configuration(
                    auto_scale_enabled=False, host_ip_address=host, prefix_length=24,
                    dhcp_configuration=DhcpServer(
                        mode="SERVER", ip_address_range=addresses,
                        lease_time_seconds=86400,
                    ),
                ),
            )  # fmt: skip
        case _:
            return UnmanagedNetworkWrite(
                name=name,
                enabled=True,
                vlan_id=vlan_id,
                dhcp_guarding=DhcpGuarding(
                    trusted_dhcp_server_ip_addresses=(IPv4Address("192.0.2.1"),)
                ),
            )


@pytest.mark.parametrize("management", ["GATEWAY", "SWITCH", "UNMANAGED"])
async def test_a_network_is_created_changed_and_deleted(
    networks: Networks,
    name: Callable[[str], str],
    server: ServerState,
    management: str,
    internal_zone: UUID,
):
    wanted = written(
        management, name(management.lower()), server, zone_id=internal_zone
    )
    created = await networks.create(wanted)
    assert created.management == management
    assert created.as_write() == wanted
    assert created.unknown_fields() == ()
    assert (await networks.get(created.id)) == created
    assert (await networks.find(wanted.name)).id == created.id
    found = await networks.list(where=field("name").like(f"{wanted.name}*"))
    assert [network.id for network in found] == [created.id]

    changed = wanted.model_copy(update={"enabled": False, "vlan_id": vlan()})
    updated = await networks.update(created.id, changed)
    assert updated.as_write() == changed
    assert (await networks.get(created.id)).as_write() == changed
    assert (await networks.references(created.id)).reference_resources == ()

    await networks.delete(created.id)
    with pytest.raises(NotFoundError):
        await networks.get(created.id)


async def test_a_routing_switch_brings_a_network_no_write_can_hold(
    networks: Networks,
    name: Callable[[str], str],
    server: ServerState,
    internal_zone: UUID,
):
    """The console's own Inter-VLAN routing network, on VLAN 4040: a known
    difference, inter-vlan-routing-network."""
    await networks.create(
        written("SWITCH", name("routing"), server, zone_id=internal_zone)
    )
    for _ in range(30):
        summaries = await networks.list(where=field("vlanId").eq(4040))
        if summaries:
            break
        await asyncio.sleep(1)
    assert [summary.management for summary in summaries] == ["GATEWAY"]
    routing = await networks.get(summaries[0].id)
    assert routing.unknown_fields() == ()
    with pytest.raises(UnwritableError) as raised:
        routing.as_write()
    assert raised.value.fields == ("vlanId",)


@pytest.mark.parametrize(
    ("resource", "page", "filter_text"),
    [
        ("networks", SUMMARIES, "enabled.like('x')"),
        ("devices", TypeAdapter(Page[DeviceSummary]), "features.contains(1)"),
    ],
    ids=["function", "set-value-type"],
)
async def test_the_server_checks_filters_itself(
    server: ServerState,
    resource: str,
    page: TypeAdapter[Page[NetworkSummary]] | TypeAdapter[Page[DeviceSummary]],
    filter_text: str,
):
    """What ``list`` refuses before sending, the server refuses too."""
    transport = Transport(
        server.url, api_key=server.api_key, tls=Trust(certificate=server.certificate)
    )
    try:
        with pytest.raises(ApiError) as raised:
            await transport.pages(
                f"sites/{server.site_id}/{resource}", page, filter_text=filter_text
            )
    finally:
        await transport.aclose()
    assert raised.value.status == 400
    assert raised.value.api_code == "api.request.invalid-filter"


async def test_a_switch_network_needs_its_switch(
    networks: Networks, name: Callable[[str], str]
):
    switch = SwitchNetworkWrite(
        name=name("switch"),
        enabled=True,
        vlan_id=vlan(),
        cellular_backup_enabled=False,
        isolation_enabled=False,
        device_id=uuid4(),
        ipv4_configuration=SwitchIpv4Configuration(
            auto_scale_enabled=False,
            host_ip_address=IPv4Address("192.0.2.1"),
            prefix_length=24,
        ),
    )
    with pytest.raises(ApiError) as raised:
        await networks.create(switch)
    assert (raised.value.status, raised.value.api_code) == (
        400,
        "api.request.invalid-reference",
    )


async def test_the_system_network_cannot_be_deleted(networks: Networks):
    default = next(summary for summary in await networks.list() if summary.default)
    with pytest.raises(ApiError) as raised:
        await networks.delete(default.id)
    assert raised.value.api_code == (
        "api.network.operation.system-defined-network-delete-forbidden"
    )


async def test_an_unknown_network_is_not_found(networks: Networks):
    with pytest.raises(NotFoundError):
        await networks.get(UUID(int=0))


async def test_a_wrong_key_is_refused(server: ServerState):
    wrong = server.model_copy(update={"api_key": SecretStr("not-the-key")})
    async with client_of(wrong) as client:
        with pytest.raises(AuthenticationError) as raised:
            await client.info()
    # UniFi OS refuses it with its own body, not the API's
    # (spec/known-differences.toml: authentication-error-body).
    assert raised.value.status == 401
    assert raised.value.api_code is None


async def test_the_servers_own_certificate_is_not_trusted_by_default(
    server: ServerState,
):
    async with Client(server.url, api_key=server.api_key) as client:
        with pytest.raises(TransportError) as raised:
            await client.info()
    assert raised.value.code == "certificate_not_trusted"


async def test_the_certificate_presented_is_the_servers(server: ServerState):
    presented = await presented_certificate(server.url, timeout=10)
    assert not presented.verified
    assert ssl.PEM_cert_to_DER_cert(presented.pem) == ssl.PEM_cert_to_DER_cert(
        server.certificate
    )
