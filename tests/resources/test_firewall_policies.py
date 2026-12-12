"""Firewall policies: reading and writing one back, the values the console
holds as sets, filtering by zone, patching only the logging, and the derived
policies no update or patch may change."""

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
from ucli.errors import ApiError, InputError, UnwritableError
from ucli.filters import field
from ucli.resources.firewall_policies import (
    FirewallPolicies,
    FirewallPolicyPatch,
    FirewallPolicyWrite,
    PolicyOrder,
    Slot,
    ZonePair,
)
from ucli.resources.ordering import Placement, Side

A, B, C, D = (UUID(int=number) for number in range(1, 5))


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


async def test_a_zone_pairs_order_is_read_and_replaced_whole(
    policies: FirewallPolicies, api: FakeApi
) -> None:
    # The samples are all from Internal to External; the derived policy is
    # in no order.
    ids = [UUID(api.add_firewall_policy(wire)) for wire in FIREWALL_POLICIES[:3]]
    api.add_firewall_policy(DERIVED_FIREWALL_POLICY)
    order = policies.order(
        ZonePair(source=UUID(INTERNAL_ZONE_ID), destination=UUID(EXTERNAL_ZONE_ID))
    )

    now = await order.ordering()
    after = await order.reorder(
        PolicyOrder(
            before_system_defined=(ids[2], ids[0]), after_system_defined=(ids[1],)
        )
    )

    assert now == PolicyOrder(before_system_defined=tuple(ids), after_system_defined=())
    assert after.before_system_defined == (ids[2], ids[0])
    assert after.after_system_defined == (ids[1],)
    assert [(await policies.get(policy_id)).index for policy_id in ids] == [
        10001,
        40000,
        10000,
    ]


async def test_an_order_without_every_policy_of_the_pair_is_refused(
    policies: FirewallPolicies, api: FakeApi
) -> None:
    ids = [UUID(api.add_firewall_policy(wire)) for wire in FIREWALL_POLICIES[:2]]
    policy = await policies.get(ids[0])

    with pytest.raises(ApiError, match="Not all firewall policies specified"):
        await policies.order(policy.zone_pair()).reorder(
            PolicyOrder(before_system_defined=(ids[0],), after_system_defined=())
        )


@pytest.mark.parametrize(
    ("side", "other", "expected"),
    [
        ("before", A, ((C, A, B), (D,))),
        ("after", "SYSTEM_DEFINED", ((A, B), (C, D))),
        ("before", "SYSTEM_DEFINED", ((A, B, C), (D,))),
        ("after", D, ((A, B), (D, C))),
    ],
)
def test_a_moved_policy_may_cross_the_system_defined_ones(
    side: Side,
    other: Slot,
    expected: tuple[tuple[UUID, ...], tuple[UUID, ...]],
) -> None:
    order = PolicyOrder(before_system_defined=(A, B, C), after_system_defined=(D,))

    moved = order.placed(C, Placement(side=side, other=other))

    assert (moved.before_system_defined, moved.after_system_defined) == expected


def test_a_policy_of_another_zone_pair_is_no_place_to_move_to() -> None:
    order = PolicyOrder(before_system_defined=(A,), after_system_defined=(B,))

    with pytest.raises(InputError, match=f"{C} is not a user-defined policy between"):
        order.placed(A, Placement(side="after", other=C))


async def test_a_patch_sends_only_what_it_sets(
    policies: FirewallPolicies, api: FakeApi
) -> None:
    policy_id = UUID(api.add_firewall_policy(FIREWALL_POLICIES[0]))
    before = await policies.get(policy_id)

    after = await policies.patch(
        policy_id, FirewallPolicyPatch(logging_enabled=not before.logging_enabled)
    )

    [sent] = [request for request in api.requests if request.method == "PATCH"]
    assert json.loads(sent.content) == {"loggingEnabled": not before.logging_enabled}
    assert after.logging_enabled is not before.logging_enabled
    assert (
        after.as_write().model_copy(update={"logging_enabled": before.logging_enabled})
        == before.as_write()
    )


async def test_the_console_refuses_to_patch_a_derived_policy(
    policies: FirewallPolicies, api: FakeApi
) -> None:
    policy_id = UUID(api.add_firewall_policy(DERIVED_FIREWALL_POLICY))

    with pytest.raises(ApiError, match="derived-firewall-policy-patch-forbidden"):
        await policies.patch(policy_id, FirewallPolicyPatch(logging_enabled=True))
