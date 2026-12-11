"""Sites: listing them, finding one by name, and resolving a name or ID."""

from uuid import UUID

import pytest

from tests.support.fake_api import FakeApi, site
from ucli.client import Client
from ucli.errors import AmbiguousNameError, FilterError, NotFoundError
from ucli.filters import field
from ucli.resources.sites import Site

OFFICE_ID = UUID("00000000-0000-4000-8000-0000000000b2")


@pytest.fixture
def api() -> FakeApi:
    return FakeApi([site("Default", "default"), site("Office", "office", OFFICE_ID)])


async def test_sites_are_listed(client: Client) -> None:
    sites = await client.sites.list()

    assert [(entry.name, entry.internal_reference) for entry in sites] == [
        ("Default", "default"),
        ("Office", "office"),
    ]


async def test_a_filter_is_sent_in_the_apis_syntax(
    client: Client, api: FakeApi
) -> None:
    sites = await client.sites.list(where=field("name").eq("Office"))

    assert [entry.id for entry in sites] == [OFFICE_ID]
    assert api.requests[-1].url.params["filter"] == "name.eq('Office')"


async def test_a_filter_the_endpoint_does_not_allow_is_refused_unsent(
    client: Client, api: FakeApi
) -> None:
    with pytest.raises(FilterError, match="'name' cannot be filtered with 'like'"):
        await client.sites.list(where=field("name").like("Off*"))

    assert api.requests == []


@pytest.mark.parametrize("name", ["Office", "office"])
async def test_a_site_is_found_by_name_or_internal_reference(
    client: Client, name: str
) -> None:
    assert await client.sites.find(name) == Site(
        id=OFFICE_ID, internal_reference="office", name="Office"
    )


async def test_a_site_no_name_matches_is_not_found(client: Client) -> None:
    with pytest.raises(NotFoundError) as raised:
        await client.sites.find("Warehouse")

    assert raised.value.message == "No site is named 'Warehouse'."


async def test_a_name_more_than_one_site_has_is_ambiguous(
    client: Client, api: FakeApi
) -> None:
    api.sites[1] = site("default", "office", OFFICE_ID)

    with pytest.raises(AmbiguousNameError) as raised:
        await client.sites.find("default")

    assert raised.value.ids == (str(api.sites[0]["id"]), str(OFFICE_ID))
    assert raised.value.message.startswith(
        "More than one site is named 'default'; give one's ID"
    )


async def test_an_id_resolves_to_itself_unsent(client: Client, api: FakeApi) -> None:
    assert await client.sites.resolve(str(OFFICE_ID)) == OFFICE_ID
    assert api.requests == []


async def test_a_name_resolves_to_the_id_of_what_it_names(client: Client) -> None:
    assert await client.sites.resolve("office") == OFFICE_ID
