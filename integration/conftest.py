"""The live suite: the library and the CLI against the disposable test server
``integration.server up`` started, never a real console.

It is not part of ``uv run pytest``, whose ``testpaths`` leave it out; run it
with ``uv run pytest integration``. The socket guard stays on: the server
answers on 127.0.0.1, and the suite refuses any other address. Every network,
traffic matching list, ACL rule, firewall zone, and firewall policy it
creates, and every DNS policy's domain, is named ``ucli-live-TAG-...``, with a
tag new for each run, and whatever a run leaves is deleted when it ends.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import keyring.backends.fail
import keyring.core
import pytest

from integration.server import (
    HOST,
    ServerError,
    ServerState,
    load_state,
    state_directory,
)
from ucli.client import Client
from ucli.errors import ApiError, UcliError
from ucli.filters import Expression, field
from ucli.resources.editable import Editable
from ucli.resources.firewall_zones import FirewallZones
from ucli.resources.networks import Networks
from ucli.transport import Trust

PREFIX = "ucli-live"


@pytest.fixture(scope="session")
def server() -> ServerState:
    """The running test server, as ``up`` left it."""
    try:
        state = load_state(state_directory())
    except ServerError as error:
        pytest.fail(str(error))
    if httpx.URL(state.url).host != HOST:
        pytest.fail(f"The live suite runs against {HOST} only, not {state.url}.")
    return state


@pytest.fixture(scope="session")
def tag() -> str:
    """This run's own part of every name it creates."""
    return uuid.uuid4().hex[:6]


@pytest.fixture
def name(tag: str) -> Callable[[str], str]:
    """A name for something this run creates: ``ucli-live-TAG-WHAT``."""
    return lambda what: f"{PREFIX}-{tag}-{what}"


@pytest.fixture(autouse=True)
def private_configuration(tmp_path: Path) -> Iterator[Path]:
    """Keep the developer's configuration, keyring, and ``UCLI_*`` settings
    out of every test, as the main suite does."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
        patch.setattr(keyring.core, "_keyring_backend", keyring.backends.fail.Keyring())
        for variable in [
            variable for variable in os.environ if variable.startswith("UCLI_")
        ]:
            patch.delenv(variable)
        yield tmp_path / "xdg" / "ucli"


def client_of(server: ServerState) -> Client:
    """A client of the test server, trusting its certificate."""
    return Client(
        server.url,
        api_key=server.api_key,
        tls=Trust(certificate=server.certificate),
    )


@pytest.fixture
async def client(server: ServerState) -> AsyncIterator[Client]:
    async with client_of(server) as session:
        yield session


@pytest.fixture
def networks(client: Client, server: ServerState) -> Networks:
    """The networks of the test server's default site."""
    return client.networks(UUID(server.site_id))


@pytest.fixture
async def zones(client: Client, server: ServerState) -> FirewallZones:
    """The firewall zones of the test server's default site, once they can
    be listed: for a moment after a test deletes a gateway network, they
    cannot (spec/known-differences.toml, deleted-network-in-zone)."""
    zones = client.firewall_zones(UUID(server.site_id))
    for _ in range(50):
        try:
            await zones.list(limit=1)
        except ApiError as error:
            if error.api_code != "api.firewall.zone.network-does-not-exist":
                raise
            await asyncio.sleep(0.1)
        else:
            return zones
    pytest.fail("The firewall zones could not be listed within 5 s.")


@pytest.fixture
async def internal_zone(zones: FirewallZones) -> UUID:
    """The ID of the site's Internal zone, where a gateway network goes by
    default."""
    [zone] = await zones.list(
        where=field("name").eq("Internal")
        & field("metadata.origin").eq("SYSTEM_DEFINED")
    )
    return zone.id


@pytest.fixture(scope="session", autouse=True)
def leave_nothing(server: ServerState, tag: str) -> Iterator[None]:
    """Delete what this run created, whatever its tests left, and fail if
    anything stays."""
    yield
    left = asyncio.run(clean(server, tag))
    if left:
        pytest.fail(f"The run left {', '.join(left)} on the test server.")


async def clean(server: ServerState, tag: str) -> list[str]:
    """Delete what the run ``tag`` created; what could not be deleted.

    Each item is deleted on its own, so one refusal leaves the rest to go,
    and the whole is tried again a few times: the server refuses some
    requests for a moment after another change, such as listing zones after
    a network is deleted (spec/known-differences.toml,
    deleted-network-in-zone).
    """
    left: list[str] = []
    async with client_of(server) as session:
        site_id = UUID(server.site_id)
        created = field("name").like(f"{PREFIX}-{tag}-*")
        # Policies before the zones they refer to, and zones before
        # networks: a zone's networks go back to Internal.
        resources = [
            (session.firewall_policies(site_id), created),
            (session.firewall_zones(site_id), created),
            (session.networks(site_id), created),
            (
                session.dns_policies(site_id),
                field("domain").like(f"{PREFIX}-{tag}-*"),
            ),
            (session.traffic_matching_lists(site_id), created),
            (session.acl_rules(site_id), created),
        ]
        for _ in range(5):
            left = [
                gone
                for resource, made in resources
                for gone in await _delete_each(resource, made)
            ]
            if not left:
                break
            await asyncio.sleep(2)
    return left


async def _delete_each(
    resource: Editable[Any, Any, Any], made: Expression
) -> list[str]:
    """Delete each item of ``resource`` that ``made`` matches; what could
    not be listed or deleted."""
    try:
        items = await resource.list(where=made)
    except UcliError as error:
        return [f"an unlisted {type(resource).__name__} ({error.code})"]
    left = []
    for item in items:
        try:
            await resource.delete(item.id)
        except UcliError as error:
            left.append(f"{type(resource).__name__} {item.id} ({error.code})")
    return left
