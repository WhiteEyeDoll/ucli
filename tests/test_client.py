"""The client: its session, and what it hands out."""

import pytest
from pydantic import SecretStr

from tests.support.fake_api import SITE_ID, URL, FakeApi
from ucli.client import ApplicationInfo, Client
from ucli.errors import AuthenticationError


async def test_info_reports_the_applications_version(client: Client) -> None:
    assert await client.info() == ApplicationInfo(application_version="11.1.61")


async def test_handing_out_a_resource_sends_nothing(
    client: Client, api: FakeApi
) -> None:
    client.networks(SITE_ID)

    assert api.requests == []


async def test_a_wrong_key_is_refused_by_the_console(api: FakeApi) -> None:
    async with Client(URL, api_key=SecretStr("wrong"), http=api.transport()) as client:
        with pytest.raises(AuthenticationError):
            await client.info()


async def test_leaving_the_block_closes_the_session(api: FakeApi) -> None:
    async with Client(URL, api_key=SecretStr("key"), http=api.transport()) as client:
        pass

    with pytest.raises(RuntimeError, match="closed"):
        await client.info()
