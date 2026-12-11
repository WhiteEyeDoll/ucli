"""The transport: addresses, headers, TLS, errors, retries, and pages."""

import json
import ssl
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from typing import Literal

import httpx
import pytest
from pydantic import SecretStr, TypeAdapter

from tests.support.fake_api import API_KEY, URL, error_body
from tests.support.tls import CONSOLE_CERTIFICATE
from ucli.errors import (
    ApiError,
    AuthenticationError,
    NotFoundError,
    ResponseError,
    TransportError,
    UcliError,
)
from ucli.models import Item, WriteModel
from ucli.transport import Page, Transport, Trust, tls_context

type Handler = Callable[[httpx.Request], httpx.Response]


class Numbered(Item):
    vlan_id: int


class ItemWrite(WriteModel):
    vlan_id: int
    name: str | None = None


ITEM = TypeAdapter(Numbered)
ITEMS = TypeAdapter(Page[Numbered])


def item(number: int) -> dict[str, object]:
    return {"id": f"00000000-0000-4000-8000-{number:012d}", "vlanId": number}


def answer(body: object = None, status: int = 200) -> Handler:
    return lambda _: httpx.Response(status, json=body)


class Server:
    """Raises ``errors`` in turn, then answers with ``then``, and records
    every request it is sent."""

    def __init__(self, then: Handler, *errors: Exception) -> None:
        self.then = then
        self.errors = list(errors)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.errors:
            raise self.errors.pop(0)
        return self.then(request)


@asynccontextmanager
async def transport(handler: Handler, url: str = URL) -> AsyncGenerator[Transport]:
    session = Transport(
        url, api_key=SecretStr(API_KEY), http=httpx.MockTransport(handler)
    )
    try:
        yield session
    finally:
        await session.aclose()


async def test_a_request_goes_to_the_integration_api_with_the_key() -> None:
    server = Server(answer(item(7)))

    async with transport(server) as session:
        found = await session.get("sites/x", ITEM)

    assert (str(found.id), found.vlan_id) == (item(7)["id"], 7)
    [request] = server.requests
    assert str(request.url) == f"{URL}/proxy/network/integration/v1/sites/x"
    assert request.headers["X-API-KEY"] == API_KEY
    assert request.headers["Accept"] == "application/json"


async def test_a_change_sends_its_body_on_the_wire() -> None:
    server = Server(answer(item(5), 201))

    async with transport(server) as session:
        created = await session.send(
            "POST", "items", body=ItemWrite(vlan_id=5), parsed=ITEM
        )

    assert created.vlan_id == 5
    [request] = server.requests
    assert request.method == "POST"
    assert json.loads(request.content) == {"vlanId": 5}


async def test_delete_sends_its_parameters() -> None:
    server = Server(lambda _: httpx.Response(200))

    async with transport(server) as session:
        await session.delete("items/1", params={"force": "true"})

    [request] = server.requests
    assert request.method == "DELETE"
    assert request.url.params["force"] == "true"


@pytest.mark.parametrize(
    "url",
    ["http://192.0.2.1", "192.0.2.1", "https://", "https://[::1", "ftp://console"],
)
def test_an_address_that_is_not_https_is_refused(url: str) -> None:
    with pytest.raises(UcliError) as raised:
        Transport(url, api_key=SecretStr(API_KEY))

    assert raised.value.code == "invalid_url"


@pytest.mark.parametrize(
    ("url", "base"),
    [
        ("https://192.0.2.1", "https://192.0.2.1/proxy/network/integration/v1/"),
        (
            "https://192.0.2.1:11443/",
            "https://192.0.2.1:11443/proxy/network/integration/v1/",
        ),
    ],
)
async def test_the_base_address_follows_the_consoles(url: str, base: str) -> None:
    server = Server(answer(item(1)))

    async with transport(server, url) as session:
        await session.get("info", ITEM)

    assert str(server.requests[0].url) == base + "info"


@pytest.mark.parametrize("key", ["", "kéy", "key\nX-Other: 1", "key\x00"])
def test_a_key_no_header_can_carry_is_refused_without_repeating_it(key: str) -> None:
    with pytest.raises(UcliError) as raised:
        Transport(URL, api_key=SecretStr(key))

    assert raised.value.code == "invalid_api_key"
    if key:
        assert key not in str(raised.value)


@pytest.mark.parametrize(
    ("status", "kind", "code", "summary"),
    [
        (401, AuthenticationError, "authentication_failed", "refused the API key"),
        (400, ApiError, "request_refused", "refused the request with 400"),
        (500, ApiError, "request_refused", "refused the request with 500"),
    ],
)
async def test_an_error_response_carries_the_apis_own_error(
    status: int, kind: type[ApiError], code: str, summary: str
) -> None:
    body = error_body(status, "api.some.error", "Something went wrong")

    async with transport(answer(body, status)) as session:
        with pytest.raises(kind) as raised:
            await session.get("info", ITEM)

    error = raised.value
    assert type(error) is kind
    assert error.code == code
    assert error.message == (
        f"The console {summary}: Something went wrong (api.some.error)."
    )
    assert (error.status, error.api_code, error.api_message, error.request_id) == (
        status,
        "api.some.error",
        "Something went wrong",
        body["requestId"],
    )


async def test_not_found_is_its_own_error() -> None:
    body = error_body(
        404, "api.resource-not-found", "Requested resource does not exist"
    )

    async with transport(answer(body, 404)) as session:
        with pytest.raises(NotFoundError) as raised:
            await session.get("sites/x/networks/y", ITEM)

    assert raised.value.message == (
        "The console has no such resource: Requested resource does not exist "
        "(api.resource-not-found)."
    )


@pytest.mark.parametrize("content", [b"<html>Bad gateway</html>", b"", b'{"code": 5}'])
async def test_an_error_body_ucli_cannot_read_still_gives_the_status(
    content: bytes,
) -> None:
    async with transport(lambda _: httpx.Response(502, content=content)) as session:
        with pytest.raises(ApiError) as raised:
            await session.get("info", ITEM)

    assert raised.value.message == "The console refused the request with 502."
    assert raised.value.api_code is None


@pytest.mark.parametrize(
    ("adapter", "content", "problems"),
    [
        (ITEM, b"not json", "the response (json_invalid)"),
        (
            ITEM,
            b'{"id": "secret-value", "vlanId": "7"}',
            "id (uuid_parsing), vlanId (int_type)",
        ),
        (
            ITEMS,
            b'{"offset": 0, "limit": 1, "count": 1, "totalCount": 1, "data": [{}]}',
            "data[0].id (missing), data[0].vlanId (missing)",
        ),
    ],
)
async def test_a_response_ucli_cannot_read_names_the_fields_not_values(
    adapter: TypeAdapter[Numbered] | TypeAdapter[Page[Numbered]],
    content: bytes,
    problems: str,
) -> None:
    async with transport(lambda _: httpx.Response(200, content=content)) as session:
        with pytest.raises(ResponseError) as raised:
            await session.get("items", adapter)

    assert raised.value.message == (
        f"The console's response could not be read: {problems}."
    )
    assert "secret-value" not in raised.value.message
    assert raised.value.__suppress_context__


async def test_a_long_list_of_problems_is_cut_short() -> None:
    body = {"offset": 0, "limit": 3, "count": 3, "totalCount": 3, "data": [{}] * 3}

    async with transport(answer(body)) as session:
        with pytest.raises(ResponseError) as raised:
            await session.get("items", ITEMS)

    assert raised.value.message.endswith("data[2].id (missing), and 1 more.")


async def test_a_read_is_tried_again_once_after_a_connection_failure() -> None:
    server = Server(answer(item(3)), httpx.ReadError("reset"))

    async with transport(server) as session:
        assert (await session.get("items/3", ITEM)).vlan_id == 3

    assert len(server.requests) == 2


@pytest.mark.parametrize(
    ("error", "code", "sent", "message"),
    [
        (
            httpx.ConnectError("refused"),
            "connection_failed",
            False,
            "Could not reach the console (ConnectError).",
        ),
        (
            httpx.ReadTimeout("slow"),
            "timed_out",
            True,
            "The console did not answer in time (ReadTimeout).",
        ),
        (
            httpx.ConnectTimeout("slow"),
            "timed_out",
            False,
            "The console did not answer in time (ConnectTimeout).",
        ),
    ],
)
async def test_a_read_that_fails_twice_is_refused(
    error: httpx.TransportError, code: str, sent: bool, message: str
) -> None:
    server = Server(answer(item(1)), error, error)

    async with transport(server) as session:
        with pytest.raises(TransportError) as raised:
            await session.get("items", ITEM)

    assert len(server.requests) == 2
    assert (raised.value.code, raised.value.sent, raised.value.message) == (
        code,
        sent,
        message,
    )
    assert raised.value.__suppress_context__


@pytest.mark.parametrize(
    ("error", "sent", "message"),
    [
        (
            httpx.ReadTimeout("slow"),
            True,
            (
                "The connection to the console failed after the change was sent "
                "(ReadTimeout); it may have been made. Check with a get."
            ),
        ),
        (
            httpx.ConnectError("refused"),
            False,
            "Could not reach the console (ConnectError).",
        ),
    ],
)
@pytest.mark.parametrize("method", ["POST", "PUT"])
async def test_a_change_is_never_tried_again(
    method: Literal["POST", "PUT"],
    error: httpx.TransportError,
    sent: bool,
    message: str,
) -> None:
    server = Server(answer(item(1)), error)

    async with transport(server) as session:
        with pytest.raises(TransportError) as raised:
            await session.send(method, "items", body=ItemWrite(vlan_id=1), parsed=ITEM)

    assert len(server.requests) == 1
    assert (raised.value.sent, raised.value.message) == (sent, message)


async def test_a_delete_is_never_tried_again() -> None:
    server = Server(answer(), httpx.ReadError("reset"))

    async with transport(server) as session:
        with pytest.raises(TransportError) as raised:
            await session.delete("items/1")

    assert len(server.requests) == 1
    assert raised.value.sent


async def test_an_untrusted_certificate_has_its_own_code() -> None:
    error = httpx.ConnectError("handshake failed")
    error.__cause__ = ssl.SSLCertVerificationError("certificate verify failed")
    server = Server(answer(), error, error)

    async with transport(server) as session:
        with pytest.raises(TransportError) as raised:
            await session.get("info", ITEM)

    assert raised.value.code == "certificate_not_trusted"
    assert not raised.value.sent
    assert "handshake" not in raised.value.message


def page(
    request: httpx.Request, items: list[dict[str, object]], total: int | None = None
) -> httpx.Response:
    """The page of ``items`` ``request`` asks for, as a list endpoint
    answers; ``total`` overrides its ``totalCount``."""
    offset = int(request.url.params["offset"])
    limit = int(request.url.params["limit"])
    data = items[offset : offset + limit]
    body = {
        "offset": offset,
        "limit": limit,
        "count": len(data),
        "totalCount": len(items) if total is None else total,
        "data": data,
    }
    return httpx.Response(200, json=body)


def page_requests(server: Server) -> list[tuple[int, int]]:
    return [
        (int(request.url.params["offset"]), int(request.url.params["limit"]))
        for request in server.requests
    ]


async def test_pages_are_read_until_the_total() -> None:
    items = [item(n) for n in range(450)]
    server = Server(lambda request: page(request, items))

    async with transport(server) as session:
        read = await session.pages("items", ITEMS, filter_text="vlanId.ge(0)")

    assert [entry.vlan_id for entry in read] == list(range(450))
    assert page_requests(server) == [(0, 200), (200, 200), (400, 200)]
    assert {request.url.params["filter"] for request in server.requests} == {
        "vlanId.ge(0)"
    }


@pytest.mark.parametrize(
    ("limit", "requests", "count"),
    [
        (250, [(0, 200), (200, 50)], 250),
        (5, [(0, 5)], 5),
        (500, [(0, 200), (200, 200)], 300),
        (0, [], 0),
    ],
)
async def test_a_limit_stops_reading_early(
    limit: int, requests: list[tuple[int, int]], count: int
) -> None:
    items = [item(n) for n in range(300)]
    server = Server(lambda request: page(request, items))

    async with transport(server) as session:
        read = await session.pages("items", ITEMS, limit=limit)

    assert len(read) == count
    assert page_requests(server) == requests
    assert all("filter" not in request.url.params for request in server.requests)


async def test_an_empty_list_is_one_request() -> None:
    server = Server(lambda request: page(request, []))

    async with transport(server) as session:
        assert await session.pages("items", ITEMS) == ()

    assert len(server.requests) == 1


def shifting(items: list[dict[str, object]]) -> Handler:
    """A list endpoint where, after the first page, an item is added at the
    front and the last removed: the total stays, but the rest shift."""
    shifted = [item(9999), *items[:-1]]
    served = [shifted, items]
    return lambda request: page(request, served.pop() if len(served) > 1 else shifted)


async def test_an_item_read_twice_is_kept_once() -> None:
    async with transport(shifting([item(n) for n in range(300)])) as session:
        read = await session.pages("items", ITEMS, limit=250)

    assert [entry.vlan_id for entry in read] == list(range(250))


async def test_a_list_that_missed_an_item_is_refused() -> None:
    async with transport(shifting([item(n) for n in range(300)])) as session:
        with pytest.raises(ResponseError) as raised:
            await session.pages("items", ITEMS)

    assert raised.value.code == "list_changed"
    assert raised.value.message == "The list changed while it was read; read it again."


@pytest.mark.parametrize(
    ("totals", "count"),
    [([300, 301], 300), ([300, 299], 300), ([5, 5], 3)],
    ids=["grew", "shrank", "ended-early"],
)
async def test_a_list_whose_total_does_not_add_up_is_refused(
    totals: list[int], count: int
) -> None:
    items = [item(n) for n in range(count)]
    remaining = list(totals)
    server = Server(lambda request: page(request, items, remaining.pop(0)))

    async with transport(server) as session:
        with pytest.raises(ResponseError) as raised:
            await session.pages("items", ITEMS)

    assert raised.value.code == "list_changed"


@pytest.mark.parametrize(
    ("count", "requests"),
    [
        (450, [(0, 200), (200, 200), (400, 200)]),
        (400, [(0, 200), (200, 200), (400, 200)]),
    ],
    ids=["short-last-page", "empty-last-page"],
)
async def test_a_total_that_ignores_the_filter_is_not_trusted(
    count: int, requests: list[tuple[int, int]]
) -> None:
    # spec/known-differences.toml: unfiltered-total-count.
    items = [item(n) for n in range(count)]
    server = Server(lambda request: page(request, items, 1000))

    async with transport(server) as session:
        read = await session.pages(
            "items", ITEMS, filter_text="vlanId.ge(0)", total_counts_filter=False
        )

    assert len(read) == count
    assert page_requests(server) == requests


async def test_an_unfiltered_list_trusts_its_total_all_the_same() -> None:
    items = [item(n) for n in range(3)]
    server = Server(lambda request: page(request, items, 5))

    async with transport(server) as session:
        with pytest.raises(ResponseError):
            await session.pages("items", ITEMS, total_counts_filter=False)


@pytest.mark.parametrize(
    ("tls", "hostname", "mode"),
    [
        ("verify", True, ssl.CERT_REQUIRED),
        ("insecure", False, ssl.CERT_NONE),
        (Trust(certificate=CONSOLE_CERTIFICATE), False, ssl.CERT_REQUIRED),
    ],
    ids=["verify", "insecure", "trust"],
)
def test_tls_checks_what_the_mode_says(
    tls: Literal["verify", "insecure"] | Trust, hostname: bool, mode: ssl.VerifyMode
) -> None:
    context = tls_context(tls)

    assert (context.check_hostname, context.verify_mode) == (hostname, mode)


def test_a_trusted_certificate_is_the_only_trust_anchor() -> None:
    context = tls_context(Trust(certificate=CONSOLE_CERTIFICATE))

    assert len(context.get_ca_certs()) == 1
    assert context.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN
    assert not context.verify_flags & ssl.VERIFY_X509_STRICT


@pytest.mark.parametrize(
    "certificate",
    [
        "",
        "not a certificate",
        "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----",
    ],
)
def test_a_trusted_certificate_that_is_not_one_is_refused(certificate: str) -> None:
    with pytest.raises(UcliError) as raised:
        tls_context(Trust(certificate=certificate))

    assert raised.value.code == "invalid_certificate"
