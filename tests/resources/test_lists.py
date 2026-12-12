"""The lists that have no get, from the console's countries to a site's
WANs: each reads what the console lists, and finds by its filters."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest

from tests.support.fake_api import LISTED, SITE_ID, FakeApi
from ucli.client import Client
from ucli.errors import FilterError
from ucli.filters import field
from ucli.resources.listing import Listing
from ucli.resources.vpn import DerivedTunnelMetadata, UserDefinedTunnelMetadata

# Each list holds its own kind of entry.
type Opened = Callable[[Client], Listing[Any]]

CONSOLE_LISTS: list[tuple[str, Opened, list[object]]] = [
    ("countries", lambda client: client.countries, ["FI", "SE"]),
    ("dpi applications", lambda client: client.dpi_applications, [3, 5]),
    ("dpi categories", lambda client: client.dpi_categories, [0, 15]),
]

SITE_LISTS: list[tuple[str, Opened]] = [
    ("device-tags", lambda client: client.device_tags(SITE_ID)),
    ("radius/profiles", lambda client: client.radius_profiles(SITE_ID)),
    ("vpn/servers", lambda client: client.vpn_servers(SITE_ID)),
    (
        "vpn/site-to-site-tunnels",
        lambda client: client.site_to_site_vpn_tunnels(SITE_ID),
    ),
    ("wans", lambda client: client.wans(SITE_ID)),
]


@pytest.mark.parametrize(
    ("opened", "keys"),
    [(opened, keys) for _, opened, keys in CONSOLE_LISTS],
    ids=[name for name, _, _ in CONSOLE_LISTS],
)
async def test_a_console_list_reads_every_entry_by_its_key(
    client: Client, opened: Opened, keys: list[object]
) -> None:
    entries = await opened(client).list()

    assert [entry.key() for entry in entries] == keys
    assert all(entry.unknown_fields() == () for entry in entries)


@pytest.mark.parametrize(
    ("path", "opened"), SITE_LISTS, ids=[path for path, _ in SITE_LISTS]
)
async def test_a_site_list_reads_what_the_console_lists(
    client: Client, api: FakeApi, path: str, opened: Opened
) -> None:
    ids = [UUID(api.add_listed(path, wire)) for wire in LISTED[path]]

    entries = await opened(client).list()

    assert [entry.key() for entry in entries] == ids
    assert all(entry.unknown_fields() == () for entry in entries)


async def test_a_country_is_found_though_the_total_counts_every_one(
    client: Client,
) -> None:
    # spec/known-differences.toml: unfiltered-total-count.
    [finland] = await client.countries.list(where=field("name").like("Fin*"))

    assert finland.code == "FI"


async def test_a_tunnels_metadata_says_what_derived_it(
    client: Client, api: FakeApi
) -> None:
    for wire in LISTED["vpn/site-to-site-tunnels"]:
        api.add_listed("vpn/site-to-site-tunnels", wire)

    office, branch = await client.site_to_site_vpn_tunnels(SITE_ID).list()

    assert isinstance(office.metadata, UserDefinedTunnelMetadata)
    assert branch.metadata == DerivedTunnelMetadata(origin="DERIVED", source="SDWAN")


async def test_the_wans_cannot_be_filtered(client: Client, api: FakeApi) -> None:
    with pytest.raises(FilterError, match="This list cannot be filtered"):
        await client.wans(SITE_ID).list(where=field("name").eq("Internet 1"))

    assert api.requests == []
