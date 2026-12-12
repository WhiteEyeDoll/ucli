"""The read-only lists, against the test server: each reads what the
server lists, with no unknown fields, and the filters it takes."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest

from integration.server import ServerState
from ucli.client import Client
from ucli.filters import Expression, field
from ucli.resources.listing import Listing

# Each list holds its own kind of entry.
type Opened = Callable[[Client, UUID], Listing[Any]]

LISTS: list[tuple[str, Opened]] = [
    ("countries", lambda client, _: client.countries),
    ("dpi applications", lambda client, _: client.dpi_applications),
    ("dpi categories", lambda client, _: client.dpi_categories),
    ("device tags", lambda client, site_id: client.device_tags(site_id)),
    ("radius profiles", lambda client, site_id: client.radius_profiles(site_id)),
    ("vpn servers", lambda client, site_id: client.vpn_servers(site_id)),
    (
        "site-to-site vpn tunnels",
        lambda client, site_id: client.site_to_site_vpn_tunnels(site_id),
    ),
    ("wans", lambda client, site_id: client.wans(site_id)),
    ("pending devices", lambda client, _: client.pending_devices),
    ("lags", lambda client, site_id: client.lags(site_id)),
    ("mc-lag domains", lambda client, site_id: client.mc_lag_domains(site_id)),
    ("switch stacks", lambda client, site_id: client.switch_stacks(site_id)),
]


@pytest.mark.parametrize("opened", [o for _, o in LISTS], ids=[n for n, _ in LISTS])
async def test_a_list_reads_what_the_server_lists(
    client: Client, server: ServerState, opened: Opened
):
    entries = await opened(client, UUID(server.site_id)).list()

    assert len({entry.key() for entry in entries}) == len(entries)
    assert all(entry.unknown_fields() == () for entry in entries)


async def test_the_console_lists_are_filtered_though_their_totals_are_not(
    client: Client,
):
    """spec/known-differences.toml: unfiltered-total-count."""
    countries = await client.countries.list(where=field("code").in_("FI", "SE"))
    [icq] = await client.dpi_applications.list(where=field("id").eq(3))
    messengers = await client.dpi_categories.list(
        where=field("name").like("*messengers")
    )

    assert [country.name for country in countries] == ["Finland", "Sweden"]
    assert icq.name == "ICQ"
    assert {category.name for category in messengers} >= {"Instant messengers"}


async def test_a_derived_radius_profile_escapes_a_filter_on_its_origin(
    client: Client, server: ServerState
):
    """spec/known-differences.toml: derived-radius-profile-origin-filter."""
    profiles = client.radius_profiles(UUID(server.site_id))
    [uid] = await profiles.list(where=field("name").eq("UID"))

    derived = await profiles.list(where=field("metadata.origin").eq("DERIVED"))
    others = await profiles.list(where=field("metadata.origin").ne("DERIVED"))

    assert uid.metadata.origin == "DERIVED"
    assert uid.id not in {profile.id for profile in (*derived, *others)}


SWITCH = UUID(int=1)

FILTERED: list[tuple[str, Opened, Expression]] = [
    (
        "pending devices",
        lambda client, _: client.pending_devices,
        field("features").contains("switching"),
    ),
    (
        "lags",
        lambda client, site_id: client.lags(site_id),
        field("type").eq("LOCAL") & field("members.portIdxs").contains(1),
    ),
    (
        "mc-lag domains",
        lambda client, site_id: client.mc_lag_domains(site_id),
        field("peers.deviceId").contains(SWITCH),
    ),
    (
        "switch stacks",
        lambda client, site_id: client.switch_stacks(site_id),
        field("units.macAddress").contains("00:00:5e:00:53:31"),
    ),
]


@pytest.mark.parametrize(
    ("opened", "where"),
    [(opened, where) for _, opened, where in FILTERED],
    ids=[name for name, _, _ in FILTERED],
)
async def test_the_server_takes_a_filter_on_what_a_list_holds(
    client: Client, server: ServerState, opened: Opened, where: Expression
):
    assert await opened(client, UUID(server.site_id)).list(where=where) == ()
