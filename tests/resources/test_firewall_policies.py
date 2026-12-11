"""Firewall policies: reading and writing one back, the values the console
holds as sets, filtering by zone, and the derived policies no update may
change."""

import json
from uuid import UUID

import pytest

from tests.support.editing import written_back
from tests.support.fake_api import (
    DERIVED_FIREWALL_POLICY,
    EXTERNAL_ZONE_ID,
    FIREWALL_POLICIES,
    INTERNAL_ZONE_ID,
    SITE_ID,
    FakeApi,
    Wire,
)
from ucli.client import Client
from ucli.errors import UnwritableError
from ucli.filters import field
from ucli.resources.firewall_policies import FirewallPolicies, FirewallPolicyWrite


@pytest.fixture
def policies(client: Client) -> FirewallPolicies:
    return client.firewall_policies(SITE_ID)


@pytest.mark.parametrize("wire", FIREWALL_POLICIES, ids=lambda wire: str(wire["name"]))
async def test_a_policy_of_each_shape_reads_and_writes_back_unchanged(
    policies: FirewallPolicies, api: FakeApi, wire: Wire
) -> None:
    policy_id = UUID(api.add_firewall_policy(wire))

    await written_back(policies, policy_id)

    assert json.loads(api.requests[-1].content) == wire


async def test_sets_compare_in_any_order_and_are_written_sorted(
    policies: FirewallPolicies, api: FakeApi
) -> None:
    wire = FIREWALL_POLICIES[0]
    assert isinstance(wire["schedule"], dict)
    schedule = {**wire["schedule"], "repeatOnDays": ["MONDAY", "FRIDAY"]}
    reordered = {
        **wire,
        "connectionStateFilter": ["NEW", "ESTABLISHED"],
        "schedule": schedule,
    }
    first = await policies.get(UUID(api.add_firewall_policy(wire)))
    second = await policies.get(UUID(api.add_firewall_policy(reordered)))

    assert first.as_write() == second.as_write()
    assert second.as_write().to_wire() == wire


async def test_policies_are_filtered_by_zone(
    policies: FirewallPolicies, api: FakeApi
) -> None:
    api.add_firewall_policy(FIREWALL_POLICIES[0])
    api.add_firewall_policy(DERIVED_FIREWALL_POLICY)
    reversed_zones = {
        **FIREWALL_POLICIES[0],
        "source": {"zoneId": EXTERNAL_ZONE_ID},
        "destination": {"zoneId": INTERNAL_ZONE_ID},
    }
    inbound_id = UUID(api.add_firewall_policy(reversed_zones))

    found = await policies.list(where=field("source.zoneId").eq(UUID(EXTERNAL_ZONE_ID)))

    assert [policy.id for policy in found] == [inbound_id]


async def test_a_derived_policy_is_not_updated(
    policies: FirewallPolicies, api: FakeApi
) -> None:
    policy_id = UUID(api.add_firewall_policy(DERIVED_FIREWALL_POLICY))
    policy = await policies.get(policy_id)
    assert policy.name is None

    with pytest.raises(UnwritableError, match="is derived from other") as raised:
        policy.as_write()
    with pytest.raises(UnwritableError, match="is derived from other"):
        await policies.update(
            policy_id,
            FirewallPolicyWrite.model_validate_json(json.dumps(FIREWALL_POLICIES[0])),
        )

    assert raised.value.code == "not_configurable"
    assert all(request.method == "GET" for request in api.requests)
