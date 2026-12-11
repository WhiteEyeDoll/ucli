"""DNS policies: their models by type, and what is a DNS policy's own; what
every editable resource does is tested with networks."""

import json
from ipaddress import IPv4Address, IPv6Address
from uuid import UUID

import pytest
from pydantic import ValidationError

from tests.support.fake_api import DNS_POLICIES, SITE_ID, FakeApi, Wire, a_record
from ucli.client import Client
from ucli.errors import AmbiguousNameError
from ucli.filters import field
from ucli.resources.dns_policies import (
    ARecordWrite,
    CnameRecordWrite,
    DnsPolicies,
    ForwardDomain,
    ForwardDomainWrite,
)


@pytest.fixture
def policies(client: Client) -> DnsPolicies:
    return client.dns_policies(SITE_ID)


@pytest.mark.parametrize("wire", DNS_POLICIES, ids=lambda wire: str(wire["type"]))
async def test_each_type_reads_and_writes_back_unchanged(
    policies: DnsPolicies, api: FakeApi, wire: Wire
) -> None:
    policy_id = UUID(api.add_dns_policy(wire))

    [listed] = await policies.list()
    policy = await policies.get(policy_id)
    after = await policies.update(policy_id, policy.as_write())

    assert listed == policy == after
    assert policy.unknown_fields() == ()
    assert json.loads(api.requests[-1].content) == wire


async def test_a_forwarded_domain_takes_either_kind_of_address(
    policies: DnsPolicies, api: FakeApi
) -> None:
    forwarded = await policies.create(
        ForwardDomainWrite(
            domain="corp.example.com",
            enabled=True,
            ip_address=IPv4Address("192.0.2.53"),
        )
    )

    assert isinstance(forwarded, ForwardDomain)
    assert forwarded.ip_address == IPv4Address("192.0.2.53")
    stored = await policies.get(UUID(api.add_dns_policy(DNS_POLICIES[-1])))
    assert isinstance(stored, ForwardDomain)
    assert stored.ip_address == IPv6Address("2001:db8::53")


async def test_an_update_may_change_the_type(
    policies: DnsPolicies, api: FakeApi
) -> None:
    policy_id = UUID(api.add_dns_policy(a_record("nas.example.com", "192.0.2.10")))

    changed = await policies.update(
        policy_id,
        CnameRecordWrite(
            domain="nas.example.com",
            enabled=True,
            target_domain="files.example.com",
            ttl_seconds=60,
        ),
    )

    assert changed.type == "CNAME_RECORD"


async def test_a_policy_is_found_by_its_domain(
    policies: DnsPolicies, api: FakeApi
) -> None:
    policy_id = api.add_dns_policy(a_record("nas.example.com", "192.0.2.10"))
    api.add_dns_policy(a_record("printer.example.com", "192.0.2.11"))

    found = await policies.find("nas.example.com")

    assert str(found.id) == policy_id
    assert api.requests[-1].url.params["filter"] == "domain.eq('nas.example.com')"


async def test_a_domain_several_policies_share_is_ambiguous(
    policies: DnsPolicies, api: FakeApi
) -> None:
    api.add_dns_policy(a_record("nas.example.com", "192.0.2.10"))
    api.add_dns_policy(a_record("nas.example.com", "192.0.2.11"))

    with pytest.raises(AmbiguousNameError, match="More than one DNS policy"):
        await policies.resolve("nas.example.com")


async def test_a_list_is_filtered_by_type(policies: DnsPolicies, api: FakeApi) -> None:
    for wire in DNS_POLICIES:
        api.add_dns_policy(wire)

    found = await policies.list(where=field("type").eq("MX_RECORD"))

    assert [policy.type for policy in found] == ["MX_RECORD"]


@pytest.mark.parametrize(
    ("model", "changes"),
    [
        (ARecordWrite, {"ttl_seconds": 86_401}),
        (ARecordWrite, {"domain": ""}),
        (ARecordWrite, {"domain": "x" * 128}),
        (ARecordWrite, {"ipv4_address": "nas"}),
        (CnameRecordWrite, {"ttl_seconds": 604_801}),
    ],
)
def test_a_write_model_refuses_what_the_api_would(
    model: type[ARecordWrite | CnameRecordWrite], changes: dict[str, object]
) -> None:
    # Through JSON, as a file is read: strict models take an address only
    # as the text that holds it.
    fields: dict[str, object] = {
        "domain": "nas.example.com",
        "enabled": True,
        "ipv4_address": "192.0.2.10",
        "target_domain": "files.example.com",
        "ttl_seconds": 300,
    }
    allowed = {
        name: value for name, value in fields.items() if name in model.model_fields
    }
    model.model_validate_json(json.dumps(allowed))

    with pytest.raises(ValidationError):
        model.model_validate_json(json.dumps({**allowed, **changes}))
