"""Firewall policies against the test server: policies of many shapes
created, changed, and deleted; filtering by zone; the order of a zone pair,
and moving a policy in it; a patch of a policy's logging; and the derived
policies nobody may change."""

import json
from collections.abc import Callable
from uuid import UUID

import pytest

from integration.server import ServerState
from tests.support.editing import updated_and_deleted
from tests.support.fake_api import (
    EXTERNAL_ZONE_ID,
    FIREWALL_POLICIES,
    INTERNAL_ZONE_ID,
)
from ucli.client import Client
from ucli.errors import ApiError, UnwritableError
from ucli.filters import field
from ucli.resources.firewall_policies import (
    FirewallPolicies,
    FirewallPolicyPatch,
    FirewallPolicyWrite,
)
from ucli.resources.firewall_zones import FirewallZones
from ucli.resources.networks import Networks
from ucli.resources.ordering import Placement


@pytest.fixture
def policies(client: Client, server: ServerState) -> FirewallPolicies:
    """The firewall policies of the test server's default site."""
    return client.firewall_policies(UUID(server.site_id))


@pytest.fixture
async def zone_ids(zones: FirewallZones) -> dict[str, UUID]:
    """The IDs of the site's zones, by name."""
    return {zone.name: zone.id for zone in await zones.list()}


@pytest.fixture
async def on_server(
    networks: Networks, zone_ids: dict[str, UUID], name: Callable[[str], str]
) -> Callable[[dict[str, object]], FirewallPolicyWrite]:
    """A sample policy, named for this run, with the server's zones and
    default network in place of the fake's."""
    [default] = [network for network in await networks.list() if network.default]
    replaced = {
        INTERNAL_ZONE_ID: str(zone_ids["Internal"]),
        EXTERNAL_ZONE_ID: str(zone_ids["External"]),
        "00000000-0000-4000-8000-0000000000c1": str(default.id),
    }

    def made(wire: dict[str, object]) -> FirewallPolicyWrite:
        text = json.dumps({**wire, "name": name(str(wire["name"]).replace(" ", "-"))})
        for fake, real in replaced.items():
            text = text.replace(fake, real)
        return FirewallPolicyWrite.model_validate_json(text)

    return made


@pytest.mark.parametrize("wire", FIREWALL_POLICIES, ids=lambda wire: str(wire["name"]))
async def test_a_policy_of_each_shape_is_created_changed_and_deleted(
    policies: FirewallPolicies,
    on_server: Callable[[dict[str, object]], FirewallPolicyWrite],
    wire: dict[str, object],
):
    wanted = on_server(wire)

    created = await policies.create(wanted)
    assert created.as_write() == wanted
    assert created.unknown_fields() == ()
    assert created.metadata.origin == "USER_DEFINED"
    assert (await policies.get(created.id)) == created
    assert (await policies.find(wanted.name)).id == created.id

    changed = wanted.model_copy(update={"enabled": not wanted.enabled})
    await updated_and_deleted(policies, created.id, changed)


async def test_policies_are_filtered_by_their_zones(
    policies: FirewallPolicies, zone_ids: dict[str, UUID]
):
    # A new site has derived policies from External to Gateway.
    external, gateway = zone_ids["External"], zone_ids["Gateway"]

    found = await policies.list(
        where=field("source.zoneId").eq(external)
        & field("destination.zoneId").eq(gateway)
    )

    assert found
    assert {
        (policy.source.zone_id, policy.destination.zone_id) for policy in found
    } == {(external, gateway)}


async def test_a_derived_policy_is_neither_updated_nor_deleted(
    policies: FirewallPolicies,
):
    [derived, *_] = await policies.list(where=field("metadata.origin").eq("DERIVED"))

    with pytest.raises(UnwritableError, match="is derived from other settings"):
        derived.as_write()
    with pytest.raises(ApiError) as deleting:
        await policies.delete(derived.id)
    with pytest.raises(ApiError) as patching:
        await policies.patch(derived.id, FirewallPolicyPatch(logging_enabled=True))

    assert (deleting.value.status, patching.value.status) == (400, 400)
    assert deleting.value.api_code == (
        "api.firewall.policy.operation.derived-firewall-policy-deletion-forbidden"
    )
    assert patching.value.api_code == (
        "api.firewall.policy.operation.derived-firewall-policy-patch-forbidden"
    )


async def test_a_new_policy_goes_last_before_the_system_defined_ones_and_moves(
    policies: FirewallPolicies,
    on_server: Callable[[dict[str, object]], FirewallPolicyWrite],
):
    made = [
        (await policies.create(on_server(wire))).id for wire in FIREWALL_POLICIES[:3]
    ]
    pair = (await policies.get(made[0])).zone_pair()
    order = policies.order(pair)

    now = await order.ordering()
    assert now.before_system_defined[-3:] == tuple(made)

    moved = now.placed(made[0], Placement(side="after", other="SYSTEM_DEFINED"))
    assert await order.reorder(moved) == moved
    assert (await policies.get(made[0])).index >= 40000
    assert (await order.ordering()).after_system_defined[0] == made[0]


async def test_a_patch_changes_only_a_policys_logging(
    policies: FirewallPolicies,
    on_server: Callable[[dict[str, object]], FirewallPolicyWrite],
):
    created = await policies.create(on_server(FIREWALL_POLICIES[0]))
    logged = not created.logging_enabled

    patched = await policies.patch(
        created.id, FirewallPolicyPatch(logging_enabled=logged)
    )
    with pytest.raises(ApiError) as flows:
        await policies.patch(created.id, FirewallPolicyPatch(report_flow_enabled=True))
    await policies.delete(created.id)

    assert patched.logging_enabled is logged
    assert patched.as_write() == created.as_write().model_copy(
        update={"logging_enabled": logged}
    )
    # spec/known-differences.toml: report-flow-unknown.
    assert flows.value.api_code == "api.request.unknown-property"
