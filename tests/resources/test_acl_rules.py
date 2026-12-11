"""ACL rules: their models by type, what a write refuses, and their order:
reading and replacing it, and where a moved rule goes."""

import json
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from tests.support.fake_api import ACL_RULES, SITE_ID, FakeApi, Wire
from ucli.client import Client
from ucli.errors import ApiError, InputError
from ucli.resources.acl_rules import (
    AclRules,
    AclRuleWrite,
    Placement,
    Side,
    placed,
)

WRITE = TypeAdapter(AclRuleWrite)

A, B, C, D = (UUID(int=number) for number in range(1, 5))


@pytest.fixture
def rules(client: Client) -> AclRules:
    return client.acl_rules(SITE_ID)


@pytest.mark.parametrize("wire", ACL_RULES, ids=lambda wire: str(wire["name"]))
async def test_each_type_reads_and_writes_back_unchanged(
    rules: AclRules, api: FakeApi, wire: Wire
) -> None:
    rule_id = UUID(api.add_acl_rule(wire))

    [listed] = await rules.list()
    rule = await rules.get(rule_id)
    after = await rules.update(rule_id, rule.as_write())

    assert listed == rule == after
    assert rule.unknown_fields() == ()
    # The write leaves out the rule's index, which only a reorder changes.
    assert json.loads(api.requests[-1].content) == wire


async def test_a_derived_rule_reads(rules: AclRules, api: FakeApi) -> None:
    wire = {**ACL_RULES[1], "metadata": {"origin": "DERIVED"}}

    rule = await rules.get(UUID(api.add_acl_rule(wire)))

    assert rule.metadata.origin == "DERIVED"


@pytest.mark.parametrize(
    "changed",
    [
        {
            "sourceFilter": {
                "type": "IP_ADDRESSES_OR_SUBNETS",
                "ipAddressesOrSubnets": ["198.51.100.7/24"],
            }
        },
        {
            "sourceFilter": {
                "type": "IP_ADDRESSES_OR_SUBNETS",
                "ipAddressesOrSubnets": ["2001:db8::1"],
            }
        },
        {"sourceFilter": {"type": "PORTS", "portFilter": []}},
        {"destinationFilter": {"type": "PORTS", "portFilter": [0]}},
        {"protocolFilter": []},
        {"protocolFilter": ["ICMP"]},
        {"index": 0},
    ],
    ids=[
        "host-bits",
        "ipv6",
        "no-ports",
        "port-zero",
        "no-protocols",
        "unknown-protocol",
        "index",
    ],
)
def test_an_ipv4_write_refuses_what_the_api_would(changed: Wire) -> None:
    wire = {**ACL_RULES[1], **changed}

    with pytest.raises(ValidationError):
        WRITE.validate_json(json.dumps(wire))


@pytest.mark.parametrize(
    "source",
    [
        {"type": "MAC_ADDRESSES", "macAddresses": ["aa-bb-cc-00-11-22"]},
        {"type": "MAC_ADDRESSES", "macAddresses": ["aabbcc001122"]},
        {"type": "MAC_ADDRESSES", "macAddresses": []},
        {
            "type": "MAC_ADDRESSES",
            "macAddresses": ["aa:bb:cc:00:11:22"],
            "prefixLength": 49,
        },
    ],
    ids=["dashes", "bare", "none", "long-prefix"],
)
def test_a_mac_write_refuses_what_the_api_would(source: Wire) -> None:
    wire = {**ACL_RULES[2], "sourceFilter": source}

    with pytest.raises(ValidationError):
        WRITE.validate_json(json.dumps(wire))


async def test_the_order_is_read_and_replaced_whole(
    rules: AclRules, api: FakeApi
) -> None:
    ids = [UUID(api.add_acl_rule(wire)) for wire in ACL_RULES]

    before = await rules.ordering()
    after = await rules.reorder(ids[::-1])

    assert before == tuple(ids)
    assert after == tuple(ids[::-1])
    assert [rule.id for rule in await rules.list()] == ids[::-1]
    assert [rule.index for rule in await rules.list()] == [0, 1, 2]


async def test_an_order_without_every_rule_is_refused(
    rules: AclRules, api: FakeApi
) -> None:
    ids = [UUID(api.add_acl_rule(wire)) for wire in ACL_RULES]

    with pytest.raises(ApiError, match="Not all ACL rules specified"):
        await rules.reorder(ids[:1])


@pytest.mark.parametrize(
    ("moving", "side", "other", "expected"),
    [
        (D, "before", A, (D, A, B, C)),
        (D, "after", A, (A, D, B, C)),
        (A, "after", D, (B, C, D, A)),
        (A, "before", D, (B, C, A, D)),
        (B, "after", A, (A, B, C, D)),
    ],
)
def test_a_moved_rule_goes_beside_the_other(
    moving: UUID, side: Side, other: UUID, expected: tuple[UUID, ...]
) -> None:
    placement = Placement(side=side, other=other)

    assert placed((A, B, C, D), moving, placement) == expected


@pytest.mark.parametrize(
    ("moving", "other", "message"),
    [
        (A, A, "cannot be moved before or after itself"),
        (D, A, f"The ACL rule {D} has no place in the order"),
        (A, D, f"The ACL rule {D} has no place in the order"),
    ],
)
def test_a_move_the_order_cannot_hold_is_refused(
    moving: UUID, other: UUID, message: str
) -> None:
    with pytest.raises(InputError, match=message):
        placed((A, B, C), moving, Placement(side="before", other=other))
