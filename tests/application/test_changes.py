"""Creating, changing, reordering, and acting, such as deleting, confirmed:
what each sends, what its callbacks see, and that a refusal leaves
everything unsent."""

from collections.abc import Awaitable, Callable
from uuid import UUID

import pytest

from tests.support.fake_api import ACL_RULES, SITE_ID, FakeApi, unmanaged
from ucli.application import changes
from ucli.client import Client
from ucli.errors import UcliError
from ucli.resources.networks import (
    Network,
    Networks,
    NetworkWrite,
    UnmanagedNetworkWrite,
)

IOT = UnmanagedNetworkWrite(name="iot", enabled=True, vlan_id=30)


def writes(api: FakeApi) -> list[str]:
    """The methods of the requests that changed something."""
    return [request.method for request in api.requests if request.method != "GET"]


def refuse(*_: object) -> None:
    raise UcliError("Nothing was changed.", code="cancelled")


@pytest.fixture
def networks(client: Client) -> Networks:
    return client.networks(SITE_ID)


@pytest.fixture
def iot(api: FakeApi) -> UUID:
    return UUID(api.add_network(unmanaged("iot", 30)))


async def test_a_create_is_sent_once_confirmed(
    networks: Networks, api: FakeApi
) -> None:
    shown: list[NetworkWrite] = []

    created = await changes.create(networks, IOT, confirm=shown.append)

    assert shown == [IOT]
    assert (created.name, created.vlan_id) == ("iot", 30)
    assert writes(api) == ["POST"]


async def test_a_change_starts_from_what_the_console_holds(
    networks: Networks, api: FakeApi, iot: UUID
) -> None:
    shown: list[tuple[NetworkWrite, NetworkWrite]] = []

    def moved(now: NetworkWrite) -> NetworkWrite:
        return now.model_copy(update={"vlan_id": 31})

    changed = await changes.change(
        networks, iot, changed=moved, confirm=lambda *both: shown.append(both)
    )

    assert [(now.vlan_id, after.vlan_id) for now, after in shown] == [(30, 31)]
    assert changed is not None
    assert changed.vlan_id == 31
    assert writes(api) == ["PUT"]


async def test_a_change_that_changes_nothing_asks_and_sends_nothing(
    networks: Networks, api: FakeApi, iot: UUID
) -> None:
    changed = await changes.change(
        networks, iot, changed=lambda now: now, confirm=refuse
    )

    assert changed is None
    assert writes(api) == []


async def test_an_action_shows_what_it_acts_on(
    networks: Networks, api: FakeApi, iot: UUID
) -> None:
    shown: list[str] = []

    async def delete(network: Network) -> str:
        await networks.delete(iot)
        return network.name

    deleted = await changes.act(
        lambda: networks.get(iot),
        delete,
        confirm=lambda network: shown.append(network.name),
    )

    assert shown == ["iot"] == [deleted]
    assert writes(api) == ["DELETE"]


def _create(networks: Networks, _: UUID) -> Awaitable[object]:
    return changes.create(networks, IOT, confirm=refuse)


def _change(networks: Networks, network_id: UUID) -> Awaitable[object]:
    def moved(now: NetworkWrite) -> NetworkWrite:
        return now.model_copy(update={"vlan_id": 31})

    return changes.change(networks, network_id, changed=moved, confirm=refuse)


def _act(networks: Networks, network_id: UUID) -> Awaitable[object]:
    return changes.act(
        lambda: networks.get(network_id),
        lambda _: networks.delete(network_id),
        confirm=refuse,
    )


@pytest.mark.parametrize("operation", [_create, _change, _act])
async def test_a_refusal_sends_nothing(
    networks: Networks,
    api: FakeApi,
    iot: UUID,
    operation: Callable[[Networks, UUID], Awaitable[object]],
) -> None:
    with pytest.raises(UcliError, match="Nothing was changed"):
        await operation(networks, iot)

    assert writes(api) == []


@pytest.fixture
def ordered(api: FakeApi) -> tuple[UUID, ...]:
    """ACL rules' IDs, in the order they apply."""
    return tuple(UUID(api.add_acl_rule(wire)) for wire in ACL_RULES)


async def test_a_reorder_starts_from_the_order_the_console_has(
    client: Client, api: FakeApi, ordered: tuple[UUID, ...]
) -> None:
    shown: list[tuple[tuple[UUID, ...], tuple[UUID, ...]]] = []

    def reversed_(now: tuple[UUID, ...]) -> tuple[UUID, ...]:
        return now[::-1]

    after = await changes.reorder(
        client.acl_rules(SITE_ID),
        changed=reversed_,
        confirm=lambda *both: shown.append(both),
    )

    assert shown == [(ordered, ordered[::-1])]
    assert after == ordered[::-1]
    assert writes(api) == ["PUT"]


async def test_a_reorder_that_changes_nothing_asks_and_sends_nothing(
    client: Client, api: FakeApi, ordered: tuple[UUID, ...]
) -> None:
    rules = client.acl_rules(SITE_ID)

    after = await changes.reorder(rules, changed=lambda now: now, confirm=refuse)

    assert after is None
    assert writes(api) == []


async def test_a_refused_reorder_sends_nothing(
    client: Client, api: FakeApi, ordered: tuple[UUID, ...]
) -> None:
    rules = client.acl_rules(SITE_ID)

    with pytest.raises(UcliError, match="Nothing was changed"):
        await changes.reorder(rules, changed=lambda now: now[::-1], confirm=refuse)

    assert await rules.ordering() == ordered
    assert writes(api) == []
