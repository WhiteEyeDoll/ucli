"""The console a command works on: which site it uses, and resolving that
site once, only when a command needs it."""

from uuid import UUID

import pytest

from tests.support.fake_api import SITE_ID, FakeApi, connection, site
from ucli.application.console import opened

OFFICE_ID = UUID("00000000-0000-4000-8000-0000000000b2")


@pytest.fixture
def api() -> FakeApi:
    return FakeApi([site("Default", "default"), site("Office", "office", OFFICE_ID)])


@pytest.mark.parametrize(
    ("given", "saved", "expected"),
    [
        ("office", "default", OFFICE_ID),
        (None, "office", OFFICE_ID),
        (None, None, SITE_ID),
        (str(OFFICE_ID), None, OFFICE_ID),
    ],
    ids=["given", "the-connections", "default", "by-id"],
)
async def test_the_site_is_the_given_else_the_connections_else_default(
    api: FakeApi, given: str | None, saved: str | None, expected: UUID
) -> None:
    async with opened(
        connection(site=saved), site=given, http=api.transport()
    ) as console:
        assert await console.site_id() == expected


async def test_the_site_is_resolved_once_and_only_when_needed(api: FakeApi) -> None:
    async with opened(
        connection(site=None), site=None, http=api.transport()
    ) as console:
        assert api.requests == []
        await console.networks()
        await console.networks()

    assert len(api.requests) == 1
