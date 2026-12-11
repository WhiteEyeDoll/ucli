"""DNS policies against the test server: each type created, changed, and
deleted, and what the server refuses that the models cannot."""

import json
from collections.abc import Callable
from uuid import UUID

import pytest
from pydantic import TypeAdapter

from integration.server import ServerState
from tests.support.fake_api import DNS_POLICIES, a_record
from ucli.client import Client
from ucli.errors import ApiError, NotFoundError
from ucli.filters import field
from ucli.resources.dns_policies import DnsPolicies, DnsPolicyWrite

WRITE = TypeAdapter(DnsPolicyWrite)


@pytest.fixture
def policies(client: Client, server: ServerState) -> DnsPolicies:
    """The DNS policies of the test server's default site."""
    return client.dns_policies(UUID(server.site_id))


@pytest.mark.parametrize("wire", DNS_POLICIES, ids=lambda wire: str(wire["type"]))
async def test_a_policy_of_each_type_is_created_changed_and_deleted(
    policies: DnsPolicies, name: Callable[[str], str], wire: dict[str, object]
):
    domain = f"{name(str(wire['type']).lower())}.example.com"
    wanted = WRITE.validate_json(json.dumps({**wire, "domain": domain}))

    created = await policies.create(wanted)
    assert created.as_write() == wanted
    assert created.unknown_fields() == ()
    assert (await policies.get(created.id)) == created
    assert (await policies.find(domain)).id == created.id
    [listed] = await policies.list(where=field("domain").eq(domain))
    assert listed == created

    changed = wanted.model_copy(update={"enabled": not wanted.enabled})
    assert (await policies.update(created.id, changed)).as_write() == changed

    await policies.delete(created.id)
    with pytest.raises(NotFoundError):
        await policies.get(created.id)


async def test_a_policy_exactly_like_another_is_refused(
    policies: DnsPolicies, name: Callable[[str], str]
):
    record = WRITE.validate_json(
        json.dumps(a_record(f"{name('twice')}.example.com", "192.0.2.10"))
    )
    await policies.create(record)
    with pytest.raises(ApiError) as raised:
        await policies.create(record)
    assert raised.value.api_code == "api.dns.policy.validation.record-already-exists"
