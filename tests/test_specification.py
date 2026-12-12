"""ucli's models and filter declarations against the API's specification.

A model may be stricter in type than spec/openapi.json, but not differ in a
field's wire name, in which fields are required, in a closed set of values,
or in a union's discriminator values, unless spec/known-differences.toml says
so (docs/design/client.md#models-and-the-specification).
"""

import importlib
import inspect
import json
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path
from types import UnionType
from typing import Annotated, Literal, TypeAliasType, Union, get_args, get_origin

import pytest
from pydantic import BaseModel
from pydantic.fields import FieldInfo

from tests.support.imports import ucli_modules
from ucli.client import ApplicationInfo
from ucli.filters import Filterable
from ucli.models import Entry, Item, Metadata, Payload, Settings, WriteModel
from ucli.resources import (
    acl_rules,
    clients,
    countries,
    device_tags,
    devices,
    dns_policies,
    dpi,
    firewall_policies,
    firewall_zones,
    networks,
    radius_profiles,
    switching,
    traffic_matching_lists,
    vpn,
    wans,
)
from ucli.resources.editable import EditableDetails
from ucli.resources.sites import SITE_FILTERS, Site
from ucli.transport import Page

SPEC_DIRECTORY = Path(__file__).parents[1] / "spec"
SPEC = json.loads((SPEC_DIRECTORY / "openapi.json").read_text(encoding="utf-8"))
SCHEMAS: dict[str, dict] = SPEC["components"]["schemas"]
KNOWN = tomllib.loads(
    (SPEC_DIRECTORY / "known-differences.toml").read_text(encoding="utf-8")
)

# Unions by a discriminator, and models with one, each against the schema that
# maps its values.
UNIONS: list[tuple[TypeAliasType | type[BaseModel], str]] = [
    (networks.NetworkSummary, "Network overview"),
    (networks.Network, "Network details"),
    (networks.NetworkWrite, "Create or update Network"),
    (networks.SwitchDhcpConfiguration, "Switch Managed IPv4 DHCP Configuration"),
    (networks.GatewayDhcpConfiguration, "Gateway Managed IPv4 DHCP Configuration"),
    (networks.NatOutboundConfiguration, "WAN NAT Outbound Configuration"),
    (networks.IpAddressSelector, "IP address selector"),
    (networks.Ipv6Configuration, "Network IPv6 Configuration"),
    (dns_policies.DnsPolicy, "DNS policy"),
    (dns_policies.DnsPolicyWrite, "Create or update DNS policy"),
    (traffic_matching_lists.TrafficMatchingList, "Traffic matching list"),
    (
        traffic_matching_lists.TrafficMatchingListWrite,
        "Create or update traffic matching list",
    ),
    (traffic_matching_lists.PortMatching, "Port matching"),
    (traffic_matching_lists.Ipv4Matching, "IPv4 matching"),
    (traffic_matching_lists.Ipv6Matching, "IPv6 matching"),
    (acl_rules.AclRule, "ACL ruleObject"),
    (acl_rules.AclRuleWrite, "ACL rule update"),
    (acl_rules.IpEndpoint, "IP ACL rule endpoint"),
    (firewall_policies.PolicyAction, "Firewall policy action"),
    (firewall_policies.Ipv4NamedProtocol, "Firewall policy IPv4 named protocol"),
    (firewall_policies.Ipv6NamedProtocol, "Firewall policy IPv6 named protocol"),
    (
        firewall_policies.DualStackProtocol,
        "Firewall policy IPv4 and IPv6 named protocol",
    ),
    (firewall_policies.Ipv4ProtocolFilter, "Firewall policy IPv4 protocol"),
    (firewall_policies.Ipv6ProtocolFilter, "Firewall policy IPv6 protocol"),
    (
        firewall_policies.DualStackProtocolFilter,
        "Firewall policy IPv4 and IPv6 protocol",
    ),
    (firewall_policies.TcpUdp, "Firewall policy IPv4 protocol preset"),
    (firewall_policies.TcpUdp, "Firewall policy IPv6 protocol preset"),
    (firewall_policies.TcpUdp, "Firewall policy IPv4 and IPv6 protocol preset"),
    (firewall_policies.IpProtocolScope, "Firewall policy IP protocol scope"),
    (firewall_policies.PortFilter, "Firewall policy port filter"),
    (firewall_policies.AddressFilter, "Firewall policy IP address filter"),
    (firewall_policies.IpMatching, "IP matching"),
    (firewall_policies.DomainsFilter, "Firewall policy domain filter"),
    (
        firewall_policies.SourceTrafficFilter,
        "Firewall policy source traffic filter",
    ),
    (
        firewall_policies.DestinationTrafficFilter,
        "Firewall policy destination traffic filter",
    ),
    (firewall_policies.Schedule, "Firewall schedule"),
    (vpn.VpnServer, "VPN server overview"),
    (vpn.TunnelMetadata, "Site-to-site VPN tunnel metadata"),
    (switching.Lag, "LAG details"),
    (devices.PortPowerCycle, "Port action request"),
    (devices.DeviceRestart, "Device action request"),
    (clients.Client, "Client overview"),
    (clients.Client, "Client details"),
    (clients.LocalAccess, "Local client access details"),
    (clients.ClientAction, "Client action request"),
    (clients.ClientActionResult, "Client action response"),
]

# Every other model, against its schema.
MODELS: list[tuple[type[BaseModel], str]] = [
    (ApplicationInfo, "Application info"),
    (Site, "Site overview"),
    (Page[Site], "Site overview page"),
    (Page[networks.NetworkSummary], "Network overview page"),
    (Page[dns_policies.DnsPolicy], "IntegrationDnsPolicyPageDto"),
    (
        Page[traffic_matching_lists.TrafficMatchingList],
        "Traffic matching lists page",
    ),
    (Page[acl_rules.AclRule], "IntegrationAclRulePageDto"),
    (acl_rules.DeviceFilter, "IntegrationAclRuleDevicesFilterDto"),
    (acl_rules.MacEndpoint, "IntegrationMacAclRuleMacAddressEndpointFilterDto"),
    (acl_rules.AclRuleOrdering, "ACL rule ordering"),
    (acl_rules.AclRuleOrderingWrite, "ACL rule ordering"),
    (firewall_zones.FirewallZone, "Firewall zone"),
    (firewall_zones.FirewallZoneWrite, "Create or update firewall zone"),
    (Page[firewall_zones.FirewallZone], "Firewall zones page"),
    (firewall_policies.FirewallPolicy, "Firewall policy"),
    (firewall_policies.FirewallPolicyWrite, "Create or update firewall policy"),
    (Page[firewall_policies.FirewallPolicy], "Firewall policy page"),
    (
        firewall_policies.FirewallPolicyOrdering,
        "IntegrationFirewallPolicyOrderingDto",
    ),
    (
        firewall_policies.FirewallPolicyOrderingWrite,
        "IntegrationFirewallPolicyOrderingDto",
    ),
    (firewall_policies.PolicyOrder, "Ordered firewall policy IDs"),
    (firewall_policies.PolicySource, "Firewall policy source"),
    (firewall_policies.PolicyDestination, "Firewall policy destination"),
    (firewall_policies.NetworkFilter, "Firewall policy network filter"),
    (firewall_policies.RegionFilter, "Firewall policy region filter"),
    (firewall_policies.ApplicationFilter, "Firewall policy application filter"),
    (
        firewall_policies.ApplicationCategoryFilter,
        "Firewall policy application category filter",
    ),
    (
        firewall_policies.Ipv6IidFilter,
        "Firewall policy IPv6 interface identifier filter",
    ),
    (firewall_policies.MacAddressesFilter, "Firewall policy MAC address filter"),
    (firewall_policies.VpnServerFilter, "Firewall policy VPN server filter"),
    (
        firewall_policies.SiteToSiteVpnTunnelFilter,
        "Firewall policy site-to-site VPN tunnel filter",
    ),
    (firewall_policies.ScheduleTime, "Firewall schedule time"),
    (devices.DeviceSummary, "Adopted device overview"),
    (Page[devices.DeviceSummary], "Adopted device overview page"),
    (devices.Device, "Adopted device details"),
    (devices.DeviceFeatures, "Device features"),
    (devices.SwitchingFeature, "Switching feature overview"),
    (devices.Lag, "IntegrationLocalLagLocalDto"),
    (devices.AccessPointFeature, "Access point feature overview"),
    (devices.DeviceInterfaces, "Device physical interfaces"),
    (devices.Port, "Port overview"),
    (devices.PortPoe, "Port PoE overview"),
    (devices.Radio, "Wireless radio overview"),
    (devices.DeviceUplink, "Device uplink interface overview"),
    (devices.DeviceStatistics, "Latest statistics for a device"),
    (devices.UplinkStatistics, "Latest statistics for a device uplink interface"),
    (devices.InterfaceStatistics, "Latest statistics for device interfaces"),
    (devices.RadioStatistics, "Latest statistics for wireless radio"),
    (Metadata, "System defined entity metadata"),
    (Metadata, "User defined entity metadata"),
    (Metadata, "Orchestrated entity metadata"),
    (Metadata, "Derived entity metadata"),
    (countries.Country, "Country Definition"),
    (Page[countries.Country], "Country definition page"),
    (dpi.DpiApplication, "DPI application"),
    (Page[dpi.DpiApplication], "DPI application page"),
    (dpi.DpiCategory, "DPI category"),
    (Page[dpi.DpiCategory], "DPI category page"),
    (device_tags.DeviceTag, "Device tag"),
    (Page[device_tags.DeviceTag], "IntegrationDeviceTagPageDto"),
    (radius_profiles.RadiusProfile, "Radius Profile Overview"),
    (Page[radius_profiles.RadiusProfile], "Radius Profile Overview Page"),
    (vpn.SiteToSiteVpnTunnel, "Site-to-site VPN tunnel overview"),
    (Page[vpn.VpnServer], "IntegrationVpnServerOverviewPageDto"),
    (
        Page[vpn.SiteToSiteVpnTunnel],
        "IntegrationSiteToSiteVpnTunnelOverviewPageDto",
    ),
    (wans.Wan, "WAN overview"),
    (Page[wans.Wan], "WAN overview page"),
    (devices.PendingDevice, "Device pending adoption"),
    (Page[devices.PendingDevice], "Device pending adoption page"),
    (Page[switching.Lag], "IntegrationLagPageDto"),
    (Page[clients.Client], "Client overview page"),
    (firewall_policies.FirewallPolicyPatch, "Patch firewall policy"),
    (devices.DeviceAdoption, "IntegrationDeviceAdoptionRequestDto"),
    (clients.GuestAuthorization, "Guest authorization details"),
    (clients.GuestUsage, "Guest authorization usage details"),
    (switching.LagMember, "IntegrationLagMemberDto"),
    (switching.StackLagMember, "IntegrationSwitchStackLagMemberDto"),
    (switching.McLagDomain, "IntegrationMcLagDomainDto"),
    (Page[switching.McLagDomain], "IntegrationMcLagDomainDtoPageDto"),
    (switching.McLagDomainLag, "IntegrationMcLagLocalDto"),
    (switching.McLagPeer, "IntegrationMcLagPeerDto"),
    (switching.SwitchStack, "IntegrationSwitchStackDto"),
    (Page[switching.SwitchStack], "IntegrationSwitchStackDtoPageDto"),
    (switching.StackedLag, "IntegrationSwitchStackLagLocalDto"),
    (switching.SwitchStackUnit, "IntegrationSwitchStackUnitDto"),
    (networks.DhcpGuarding, "Network DHCP Guarding"),
    (networks.AddressRange, "IP address range"),
    (networks.PxeConfiguration, "PXE Configuration"),
    (networks.GatewayIpv4Configuration, "Gateway Managed IPv4 Configuration"),
    (networks.SwitchIpv4Configuration, "Switch Managed IPv4 Configuration"),
    (networks.Ipv6ClientAddressAssignment, "IPv6 Client Address Assignment"),
    (networks.Ipv6DhcpConfiguration, "DHCP Configuration for IPv6 Network"),
    (networks.Ipv6SuffixRange, "IntegrationIpv6AddressSuffixRangeSelectorDto"),
    (networks.RouterAdvertisement, "Router advertisement Configuration"),
    (networks.NetworkReferences, "Network references"),
    (networks.NetworkReferenceResource, "Network reference resource"),
    (networks.NetworkReference, "Network reference detail"),
]

# Each list endpoint's filter declaration, by its operation.
FILTERS: list[tuple[Filterable, str]] = [
    (SITE_FILTERS, "getSiteOverviewPage"),
    (networks.NETWORK_FILTERS, "getNetworksOverviewPage"),
    (dns_policies.DNS_POLICY_FILTERS, "getDnsPolicyPage"),
    (devices.DEVICE_FILTERS, "getAdoptedDeviceOverviewPage"),
    (
        traffic_matching_lists.TRAFFIC_MATCHING_LIST_FILTERS,
        "getTrafficMatchingLists",
    ),
    (acl_rules.ACL_RULE_FILTERS, "getAclRulePage"),
    (firewall_zones.FIREWALL_ZONE_FILTERS, "getFirewallZones"),
    (firewall_policies.FIREWALL_POLICY_FILTERS, "getFirewallPolicies"),
    (countries.COUNTRY_FILTERS, "getCountries"),
    (dpi.DPI_FILTERS, "getDpiApplications"),
    (dpi.DPI_FILTERS, "getDpiApplicationCategories"),
    (device_tags.DEVICE_TAG_FILTERS, "getDeviceTagPage"),
    (radius_profiles.RADIUS_PROFILE_FILTERS, "getRadiusProfileOverviewPage"),
    (vpn.VPN_SERVER_FILTERS, "getVpnServerPage"),
    (vpn.SITE_TO_SITE_VPN_TUNNEL_FILTERS, "getSiteToSiteVpnTunnelPage"),
    (wans.WAN_FILTERS, "getWansOverviewPage"),
    (devices.PENDING_DEVICE_FILTERS, "getPendingDevicePage"),
    (clients.CLIENT_FILTERS, "getConnectedClientOverviewPage"),
    (switching.LAG_FILTERS, "getLagPage"),
    (switching.MC_LAG_DOMAIN_FILTERS, "getMcLagDomainPage"),
    (switching.SWITCH_STACK_FILTERS, "getSwitchStackPage"),
]


def _parts(name: str) -> Iterator[tuple[str, dict]]:
    """``name``'s schema and every schema it extends, with what each adds."""
    schema = SCHEMAS[name]
    yield name, schema
    for part in schema.get("allOf", []):
        if "$ref" in part:
            yield from _parts(part["$ref"].rsplit("/", 1)[1])
        else:
            yield name, part


def _properties(name: str) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for _, part in _parts(name):
        found |= part.get("properties", {})
    return found


def _required(name: str) -> set[str]:
    return {field for _, part in _parts(name) for field in part.get("required", [])}


def _discriminators(name: str) -> set[str]:
    return {
        part["discriminator"]["propertyName"]
        for _, part in _parts(name)
        if "discriminator" in part
    }


def _known(kind: str, name: str) -> set[str]:
    """The fields known differences of ``kind`` name in ``name``'s schema or
    a schema it extends."""
    extended = {schema for schema, _ in _parts(name)}
    return {
        entry["field"]
        for entry in KNOWN.values()
        if entry["kind"] == kind and entry["schema"] in extended
    }


def _wire_fields(model: type[BaseModel]) -> dict[str, FieldInfo]:
    return {field.alias or name: field for name, field in model.model_fields.items()}


def _literals(annotation: object) -> set[object] | None:
    """The values a ``Literal``, perhaps optional, or a collection of one,
    allows; None if it is not one."""
    if isinstance(annotation, TypeAliasType):
        return _literals(annotation.__value__)
    if isinstance(get_origin(annotation), TypeAliasType):
        # A collection alias such as SetOf[Region]: its argument is the item.
        return _literals(get_args(annotation)[0])
    if get_origin(annotation) is Annotated:
        return _literals(get_args(annotation)[0])
    if get_origin(annotation) in {frozenset, tuple}:
        return _literals(get_args(annotation)[0])
    if get_origin(annotation) is Literal:
        return set(get_args(annotation))
    if get_origin(annotation) in {Union, UnionType}:
        found = [
            _literals(arm) for arm in get_args(annotation) if arm is not type(None)
        ]
        return found[0] if len(found) == 1 else None
    return None


def _members(
    union: TypeAliasType | type[BaseModel],
) -> tuple[type[BaseModel], ...]:
    """The models of ``union``; a model alone, for a union of one."""
    if not isinstance(union, TypeAliasType):
        return (union,)
    value = union.__value__
    assert get_origin(value) is Annotated
    return get_args(get_args(value)[0])


def _union_pairs() -> list[tuple[type[BaseModel], str]]:
    pairs = []
    for union, name in UNIONS:
        discriminator = SCHEMAS[name]["discriminator"]
        mapping = {
            value: ref.rsplit("/", 1)[1]
            for value, ref in discriminator["mapping"].items()
        }
        by_value = {}
        for member in _members(union):
            field = _wire_fields(member)[discriminator["propertyName"]]
            # One model may take many values, such as a protocol's name.
            for value in _literals(field.annotation) or {None}:
                by_value[value] = member
        assert set(by_value) == set(mapping), name
        pairs += [(by_value[value], schema) for value, schema in mapping.items()]
    return list(dict.fromkeys(pairs))


PAIRS = MODELS + _union_pairs()


def _label(pair: tuple[type[BaseModel], str]) -> str:
    return f"{pair[0].__name__}-{pair[1]}"


@pytest.mark.parametrize(("model", "schema"), PAIRS, ids=map(_label, PAIRS))
def test_a_model_has_its_schemas_fields(model: type[BaseModel], schema: str) -> None:
    # A deprecated property has no effect, such as an ACL rule's index in a
    # write, so a model leaves it out.
    documented = {
        name for name, spec in _properties(schema).items() if not spec.get("deprecated")
    }

    assert set(_wire_fields(model)) - _known("undocumented-field", schema) == documented


@pytest.mark.parametrize(("model", "schema"), PAIRS, ids=map(_label, PAIRS))
def test_a_model_requires_what_its_schema_requires(
    model: type[BaseModel], schema: str
) -> None:
    # A write model's discriminator defaults to the one value it can have,
    # a field the API leaves out is optional, and a field the specification
    # does not have is the model's to require.
    discriminators = _discriminators(schema)
    required = {
        name for name, field in _wire_fields(model).items() if field.is_required()
    } - _known("undocumented-field", schema)
    expected = _required(schema) - _known("missing-field", schema)
    assert required - discriminators == expected - discriminators


@pytest.mark.parametrize(("model", "schema"), PAIRS, ids=map(_label, PAIRS))
def test_a_closed_set_of_values_is_the_schemas(
    model: type[BaseModel], schema: str
) -> None:
    fields = _wire_fields(model)
    # A discriminator's values are its mapping's, which the union pairs
    # check: spec/known-differences.toml, named-protocol-lowercase-enum.
    discriminators = _discriminators(schema)
    for name, given in _properties(schema).items():
        spec = given.get("items", given) if given.get("type") == "array" else given
        if "enum" not in spec or spec["type"] == "number" or name in discriminators:
            continue
        values = set(spec["enum"])
        if spec["type"] == "integer":
            # spec/known-differences.toml: poe-type-as-strings.
            values = set(map(int, values))
        assert _literals(fields[name].annotation) == values, name


def test_radio_bands_are_the_schemas() -> None:
    # A literal cannot hold a decimal number, such as 2.4, so the model checks
    # the bands against a set of its own.
    for schema in ("Wireless radio overview", "Latest statistics for wireless radio"):
        frequency = _properties(schema)["frequencyGHz"]
        assert set(frequency["enum"]) == devices.RADIO_FREQUENCIES


def test_metadata_origins_are_the_schemas() -> None:
    # Each resource's metadata allows some of the origins; one model reads
    # every resource's.
    origins = {
        origin
        for name, schema in SCHEMAS.items()
        if name.endswith("entity metadata") and "discriminator" in schema
        for origin in schema["discriminator"]["mapping"]
    }

    assert _literals(Metadata.model_fields["origin"].annotation) == origins


def test_every_model_is_checked_against_the_specification() -> None:
    checked = {model for model, _ in PAIRS}
    models = {
        member
        for module in map(importlib.import_module, ucli_modules())
        for _, member in inspect.getmembers(module, inspect.isclass)
        if member.__module__ == module.__name__
        and issubclass(member, Payload | Settings)
        and member
        not in {Payload, Settings, WriteModel, Page, Entry, Item, EditableDetails}
        and not member.__name__.startswith("_")
    }

    assert models - checked == set()


def _filter_table(operation_id: str) -> set[tuple[str, str, frozenset[str]]]:
    [operation] = [
        operation
        for path in SPEC["paths"].values()
        for operation in path.values()
        if operation.get("operationId") == operation_id
    ]
    rows = re.findall(
        r"^\|`([^`]+)`\|`([^`]+)`\|(.*)\|$", operation["description"], re.MULTILINE
    )
    return {
        (name, kind, frozenset(re.findall(r"`([^`]+)`", functions)))
        for name, kind, functions in rows
    }


@pytest.mark.parametrize(("filters", "operation"), FILTERS, ids=[f for _, f in FILTERS])
def test_a_filter_declaration_is_its_endpoints_table(
    filters: Filterable, operation: str
) -> None:
    declared = {
        (entry.name, entry.type, frozenset(entry.functions))
        for entry in filters.properties
    }

    assert declared == _filter_table(operation)
