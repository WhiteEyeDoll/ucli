"""Networks: their models by management type, and every operation."""

import json
from ipaddress import IPv4Address
from uuid import UUID

import pytest
from pydantic import ValidationError

from tests.support.fake_api import SITE_ID, FakeApi, Wire, unmanaged
from ucli.client import Client
from ucli.errors import FilterError, NotFoundError, UnwritableError
from ucli.filters import field
from ucli.resources.networks import (
    DhcpGuarding,
    DhcpServer,
    GatewayDhcpServer,
    GatewayNetwork,
    GatewayNetworkSummary,
    Networks,
    StaticNatOutbound,
    SwitchNetwork,
    SwitchNetworkSummary,
    UnmanagedNetwork,
    UnmanagedNetworkSummary,
    UnmanagedNetworkWrite,
)

DEVICE_ID = "00000000-0000-4000-8000-0000000000d1"
WAN_ID = "00000000-0000-4000-8000-0000000000e1"

GATEWAY: Wire = {
    "management": "GATEWAY",
    "name": "Office",
    "enabled": True,
    "vlanId": 10,
    "cellularBackupEnabled": False,
    "internetAccessEnabled": True,
    "isolationEnabled": False,
    "mdnsForwardingEnabled": True,
    "dhcpGuarding": {"trustedDhcpServerIpAddresses": ["192.0.2.1", "", ""]},
    "ipv4Configuration": {
        "autoScaleEnabled": False,
        "hostIpAddress": "192.0.2.1",
        "prefixLength": 24,
        "additionalHostIpSubnets": ["198.51.100.1/24"],
        "dhcpConfiguration": {
            "mode": "SERVER",
            "ipAddressRange": {"start": "192.0.2.10", "stop": "192.0.2.200"},
            "leaseTimeSeconds": 86400,
            "pingConflictDetectionEnabled": True,
            "dnsServerIpAddressesOverride": ["192.0.2.53"],
            "ntpServerIpAddresses": ["192.0.2.123"],
            "timeOffsetSeconds": -3600,
            "pxeConfiguration": {"serverIpAddress": "192.0.2.5", "filename": "boot"},
        },
        "natOutboundIpAddressConfiguration": [
            {
                "type": "STATIC",
                "wanInterfaceId": WAN_ID,
                "ipAddressSelectors": [
                    {"type": "IP_ADDRESS", "value": "203.0.113.5"},
                    {
                        "type": "IP_ADDRESS_RANGE",
                        "start": "203.0.113.10",
                        "stop": "203.0.113.20",
                    },
                ],
            },
            {"type": "AUTO", "wanInterfaceId": WAN_ID, "ipAddressSelectionMode": "ALL"},
        ],
    },
    "ipv6Configuration": {
        "interfaceType": "STATIC",
        "hostIpAddress": "2001:db8::1",
        "prefixLength": 64,
        "clientAddressAssignment": {
            "slaacEnabled": True,
            "dhcpConfiguration": {
                "ipAddressSuffixRange": {"start": "::2", "stop": "::7d1"},
                "leaseTimeSeconds": 86400,
            },
        },
        "routerAdvertisement": {"priority": "HIGH"},
    },
}

SWITCH: Wire = {
    "management": "SWITCH",
    "name": "Lab",
    "enabled": True,
    "vlanId": 20,
    "cellularBackupEnabled": False,
    "isolationEnabled": True,
    "deviceId": DEVICE_ID,
    "ipv4Configuration": {
        "autoScaleEnabled": False,
        "hostIpAddress": "198.51.100.1",
        "prefixLength": 24,
        "dhcpConfiguration": {
            "mode": "RELAY",
            "dhcpServerIpAddresses": ["198.51.100.53"],
        },
    },
}

# The network the console adds for a switch that routes: its VLAN ID is above
# what a write may hold (spec/known-differences.toml, inter-vlan-routing-network).
INTER_VLAN_ROUTING: Wire = {
    "management": "GATEWAY",
    "name": "Inter-VLAN routing",
    "enabled": True,
    "vlanId": 4040,
    "cellularBackupEnabled": True,
    "internetAccessEnabled": True,
    "isolationEnabled": False,
    "mdnsForwardingEnabled": False,
    "ipv4Configuration": {
        "autoScaleEnabled": False,
        "hostIpAddress": "10.255.253.1",
        "prefixLength": 24,
    },
}


@pytest.fixture
def networks(client: Client) -> Networks:
    return client.networks(SITE_ID)


async def test_a_list_holds_each_networks_overview_by_type(
    networks: Networks, api: FakeApi
) -> None:
    api.add_network(GATEWAY)
    api.add_network(SWITCH)
    api.add_network(unmanaged("IoT", 30))

    summaries = await networks.list()

    assert [type(summary) for summary in summaries] == [
        GatewayNetworkSummary,
        SwitchNetworkSummary,
        UnmanagedNetworkSummary,
    ]
    assert isinstance(summaries[1], SwitchNetworkSummary)
    assert str(summaries[1].device_id) == DEVICE_ID
    assert [summary.unknown_fields() for summary in summaries] == [(), (), ()]


async def test_a_list_is_filtered_by_the_console(
    networks: Networks, api: FakeApi
) -> None:
    api.add_network(unmanaged("iot-cameras", 30))
    api.add_network(unmanaged("guest", 40))

    found = await networks.list(
        where=field("name").like("iot*") & field("vlanId").ge(30)
    )

    assert [summary.name for summary in found] == ["iot-cameras"]
    assert (
        api.requests[-1].url.params["filter"] == "and(name.like('iot*'), vlanId.ge(30))"
    )


async def test_a_filter_networks_do_not_allow_is_refused(networks: Networks) -> None:
    with pytest.raises(FilterError, match="'enabled' cannot be filtered with 'like'"):
        await networks.list(where=field("enabled").like("t*"))


async def test_a_gateway_network_is_read_in_full(
    networks: Networks, api: FakeApi
) -> None:
    network_id = api.add_network(GATEWAY)

    network = await networks.get(UUID(network_id))

    assert isinstance(network, GatewayNetwork)
    assert network.unknown_fields() == ()
    dhcp = network.ipv4_configuration.dhcp_configuration
    assert isinstance(dhcp, GatewayDhcpServer)
    assert dhcp.ntp_server_ip_addresses == (IPv4Address("192.0.2.123"),)
    nat = network.ipv4_configuration.nat_outbound_ip_address_configuration
    assert nat is not None
    static = nat[0]
    assert isinstance(static, StaticNatOutbound)
    assert len(static.ip_address_selectors) == 2


async def test_trusted_dhcp_servers_drop_the_consoles_placeholders(
    networks: Networks, api: FakeApi
) -> None:
    # spec/known-differences.toml: trusted-dhcp-server-placeholders.
    network = await networks.get(UUID(api.add_network(GATEWAY)))

    assert network.dhcp_guarding == DhcpGuarding(
        trusted_dhcp_server_ip_addresses=(IPv4Address("192.0.2.1"),)
    )


async def test_an_empty_domain_name_reads_as_none(
    networks: Networks, api: FakeApi
) -> None:
    # spec/known-differences.toml: empty-domain-name.
    served = {
        "autoScaleEnabled": False,
        "hostIpAddress": "198.51.100.1",
        "prefixLength": 24,
        "dhcpConfiguration": {
            "mode": "SERVER",
            "ipAddressRange": {"start": "198.51.100.10", "stop": "198.51.100.200"},
            "leaseTimeSeconds": 86400,
            "domainName": "",
        },
    }
    network_id = api.add_network({**SWITCH, "ipv4Configuration": served})

    network = await networks.get(UUID(network_id))

    assert isinstance(network, SwitchNetwork)
    dhcp = network.ipv4_configuration.dhcp_configuration
    assert isinstance(dhcp, DhcpServer)
    assert dhcp.domain_name is None


async def test_a_network_the_console_made_on_a_vlan_above_4009_is_read(
    networks: Networks, api: FakeApi
) -> None:
    network_id = UUID(api.add_network(INTER_VLAN_ROUTING))

    assert [summary.vlan_id for summary in await networks.list()] == [4040]
    network = await networks.get(network_id)

    assert network.vlan_id == 4040
    with pytest.raises(UnwritableError) as raised:
        network.as_write()
    assert (raised.value.code, raised.value.fields) == (
        "unwritable_values",
        ("vlanId",),
    )
    assert "vlanId" in raised.value.message


@pytest.mark.parametrize(
    ("wire", "kind"),
    [
        (GATEWAY, GatewayNetwork),
        (SWITCH, SwitchNetwork),
        (unmanaged("IoT", 30), UnmanagedNetwork),
    ],
)
async def test_a_network_written_back_unchanged_stays_the_same(
    networks: Networks, api: FakeApi, wire: Wire, kind: type
) -> None:
    network_id = UUID(api.add_network(wire))
    before = await networks.get(network_id)

    after = await networks.update(network_id, before.as_write())

    assert isinstance(after, kind)
    assert after == before


async def test_a_network_is_created_with_only_what_the_caller_set(
    networks: Networks, api: FakeApi
) -> None:
    created = await networks.create(
        UnmanagedNetworkWrite(name="IoT", enabled=True, vlan_id=30)
    )

    assert isinstance(created, UnmanagedNetwork)
    assert (created.name, created.vlan_id, created.metadata.origin) == (
        "IoT",
        30,
        "USER_DEFINED",
    )
    assert json.loads(api.requests[-1].content) == unmanaged("IoT", 30)


async def test_an_update_of_a_network_with_unknown_fields_is_refused_unsent(
    networks: Networks, api: FakeApi
) -> None:
    network_id = UUID(api.add_network(unmanaged("IoT", 30, futureSetting=True)))

    with pytest.raises(UnwritableError) as raised:
        await networks.update(
            network_id, UnmanagedNetworkWrite(name="IoT", enabled=False, vlan_id=30)
        )

    assert raised.value.fields == ("futureSetting",)
    assert "futureSetting" in raised.value.message
    assert [request.method for request in api.requests] == ["GET"]


@pytest.mark.parametrize(("force", "params"), [(False, {}), (True, {"force": "true"})])
async def test_a_network_is_deleted(
    networks: Networks, api: FakeApi, force: bool, params: dict[str, str]
) -> None:
    network_id = UUID(api.add_network(unmanaged("IoT", 30)))

    await networks.delete(network_id, force=force)

    assert dict(api.requests[-1].url.params) == params
    with pytest.raises(NotFoundError):
        await networks.get(network_id)


async def test_a_network_is_found_by_name(networks: Networks, api: FakeApi) -> None:
    network_id = api.add_network(unmanaged("IoT", 30))
    api.add_network(unmanaged("Guest", 40))

    found = await networks.find("IoT")

    assert str(found.id) == network_id


async def test_references_are_read_by_resource_type(
    networks: Networks, api: FakeApi
) -> None:
    network_id = api.add_network(unmanaged("IoT", 30))
    api.references[network_id] = {
        "referenceResources": [
            {
                "resourceType": "WIFI",
                "referenceCount": 1,
                "references": [{"referenceId": WAN_ID}],
            },
            {"resourceType": "CLIENT", "referenceCount": 12},
        ]
    }

    references = await networks.references(UUID(network_id))

    assert [
        (group.resource_type, group.reference_count)
        for group in references.reference_resources
    ] == [
        ("WIFI", 1),
        ("CLIENT", 12),
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"vlan_id": 4010},
        {"vlan_id": 0},
        {"name": ""},
        {"colour": "red"},
        {"vlan_id": "30"},
    ],
)
def test_a_write_model_refuses_what_the_api_would(changes: dict[str, object]) -> None:
    fields: dict[str, object] = {
        "name": "IoT",
        "enabled": True,
        "vlan_id": 30,
        **changes,
    }

    with pytest.raises(ValidationError):
        UnmanagedNetworkWrite.model_validate(fields)
