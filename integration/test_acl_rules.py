"""ACL rules against the test server: each type created, changed, and
deleted; the order they apply in, and moving one; and a rule the server
refuses though its parts are each valid."""

import json
from collections.abc import Callable
from uuid import UUID

import pytest
from pydantic import TypeAdapter

from integration.server import ServerState
from tests.support.fake_api import ACL_RULES
from ucli.client import Client
from ucli.errors import ApiError, NotFoundError
from ucli.filters import field
from ucli.resources.acl_rules import (
    AclRules,
    AclRuleWrite,
    Ipv4AclRuleWrite,
    Placement,
    PortEndpoint,
    placed,
)
from ucli.resources.networks import Networks

WRITE = TypeAdapter(AclRuleWrite)


@pytest.fixture
def rules(client: Client, server: ServerState) -> AclRules:
    """The ACL rules of the test server's default site."""
    return client.acl_rules(UUID(server.site_id))


@pytest.fixture
async def on_server(
    networks: Networks, name: Callable[[str], str]
) -> Callable[[dict[str, object]], AclRuleWrite]:
    """A sample rule, named for this run, that refers to the server's
    default network instead of the fake's, and that every switch enforces:
    the server refuses the emulated switch as an enforcer
    (api.acl-rule.validation.enforcer-does-not-support-acl)."""
    [default] = [network for network in await networks.list() if network.default]

    def made(wire: dict[str, object]) -> AclRuleWrite:
        kept = {
            key: value for key, value in wire.items() if key != "enforcingDeviceFilter"
        }
        text = json.dumps(
            {**kept, "name": name(str(wire["name"]).replace(" ", "-"))}
        ).replace("00000000-0000-4000-8000-0000000000c1", str(default.id))
        return WRITE.validate_json(text)

    return made


@pytest.mark.parametrize("wire", ACL_RULES, ids=lambda wire: str(wire["name"]))
async def test_a_rule_of_each_type_is_created_changed_and_deleted(
    rules: AclRules,
    on_server: Callable[[dict[str, object]], AclRuleWrite],
    wire: dict[str, object],
):
    wanted = on_server(wire)

    created = await rules.create(wanted)
    assert created.as_write() == wanted
    assert created.unknown_fields() == ()
    assert created.metadata.origin == "USER_DEFINED"
    assert (await rules.get(created.id)) == created
    assert (await rules.find(wanted.name)).id == created.id

    changed = wanted.model_copy(update={"enabled": not wanted.enabled})
    assert (await rules.update(created.id, changed)).as_write() == changed

    await rules.delete(created.id)
    with pytest.raises(NotFoundError):
        await rules.get(created.id)


async def test_a_new_rule_goes_last_and_a_moved_one_where_it_is_put(
    rules: AclRules,
    on_server: Callable[[dict[str, object]], AclRuleWrite],
    name: Callable[[str], str],
):
    made = [(await rules.create(on_server(wire))).id for wire in ACL_RULES]
    order = await rules.ordering()
    assert order[-3:] == tuple(made)

    moved = placed(order, made[2], Placement(side="before", other=made[0]))
    assert await rules.reorder(moved) == moved
    listed = await rules.list(where=field("name").like(f"{name('')}*"))
    assert [rule.id for rule in sorted(listed, key=lambda rule: rule.index)] == [
        made[2],
        made[0],
        made[1],
    ]


async def test_a_port_filter_needs_a_protocol_filter(
    rules: AclRules, name: Callable[[str], str]
):
    """spec/known-differences.toml: acl-port-filter-needs-protocol."""
    lone = Ipv4AclRuleWrite(
        name=name("ports"),
        action="BLOCK",
        enabled=True,
        destination_filter=PortEndpoint(type="PORTS", port_filter=(53,)),
    )

    with pytest.raises(ApiError) as raised:
        await rules.create(lone)
    assert raised.value.api_code == (
        "api.acl-rule.validation.port-filter-not-allowed-without-protocol-filter"
    )
