"""The live suite: the library and the CLI against the disposable test server
``integration.server up`` started, never a real console.

It is not part of ``uv run pytest``, whose ``testpaths`` leave it out; run it
with ``uv run pytest integration``. The socket guard stays on: the server
answers on 127.0.0.1, and the suite refuses any other address. Every network,
traffic matching list, ACL rule, and firewall zone it creates, and every DNS
policy's domain, is named ``ucli-live-TAG-...``, with a tag new for each run,
and whatever a run leaves is deleted when it ends.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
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
from ucli.errors import ApiError
from ucli.filters import field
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
    """Delete what this run created, whatever its tests left."""
    yield

    async def clean() -> None:
        async with client_of(server) as session:
            site_id = UUID(server.site_id)
            # Zones first: their networks go back to Internal.
            zones = session.firewall_zones(site_id)
            for zone in await zones.list(where=field("name").like(f"{PREFIX}-{tag}-*")):
                await zones.delete(zone.id)
            networks = session.networks(site_id)
            for network in await networks.list(
                where=field("name").like(f"{PREFIX}-{tag}-*")
            ):
                await networks.delete(network.id)
            policies = session.dns_policies(site_id)
            for policy in await policies.list(
                where=field("domain").like(f"{PREFIX}-{tag}-*")
            ):
                await policies.delete(policy.id)
            lists = session.traffic_matching_lists(site_id)
            for matching in await lists.list(
                where=field("name").like(f"{PREFIX}-{tag}-*")
            ):
                await lists.delete(matching.id)
            rules = session.acl_rules(site_id)
            for rule in await rules.list(where=field("name").like(f"{PREFIX}-{tag}-*")):
                await rules.delete(rule.id)

    asyncio.run(clean())
