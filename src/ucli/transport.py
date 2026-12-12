"""One asynchronous HTTP session to one console's integration API.

The transport owns HTTP: the base URL, the ``X-API-KEY`` header, TLS,
timeouts, the one retry of a read, parsing responses into models, turning
error responses into ``ApiError``, and reading a list endpoint's pages. It
knows no resource: a resource hands it a path and the type to parse.
"""

import asyncio
import hashlib
import ssl
from collections.abc import Hashable, Mapping
from contextlib import suppress
from typing import Literal

import httpx
from pydantic import SecretStr, TypeAdapter, ValidationError

from ucli.errors import (
    ApiError,
    AuthenticationError,
    NotFoundError,
    ResponseError,
    TransportError,
    UcliError,
)
from ucli.models import Entry, Payload, Record, WriteModel, problems

API_PATH = "/proxy/network/integration/v1/"
PAGE_SIZE = 200
"""The most items the API returns in one page."""
DEFAULT_TIMEOUT = 30.0
"""Seconds to wait for a connection, and for each read or write on it."""

type Method = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
type Parameters = Mapping[str, str | int]

# What failed before a request could leave this machine.
_NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
# Shown problems when a response cannot be read; the rest are counted.
_SHOWN_PROBLEMS = 5


class Trust(Record):
    """Accept only ``certificate``, a PEM certificate the user has accepted,
    usually the console's own self-signed one, or what it signed. The host
    name is not checked: a console's self-signed certificate names
    ``unifi.local`` or similar rather than the address it is reached at."""

    certificate: str


type Tls = Literal["verify", "insecure"] | Trust
"""How to check the console's certificate: ``"verify"`` against the system's
trusted certificates and the host name; ``Trust(certificate)``; or
``"insecure"``, no check at all, only for a disposable test server on the
same machine (docs/design/client.md#tls)."""


def tls_context(tls: Tls) -> ssl.SSLContext:
    """The TLS context that checks a console's certificate as ``tls`` says."""
    match tls:
        case "verify":
            return ssl.create_default_context()
        case "insecure":
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            return context
        case Trust(certificate=certificate):
            # Not create_default_context: given empty data, it would trust
            # the system's certificates instead, without the host name check.
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            try:
                context.load_verify_locations(cadata=certificate)
            except ssl.SSLError, ValueError:
                raise UcliError(
                    "The trusted certificate is not a PEM certificate.",
                    code="invalid_certificate",
                ) from None
            context.check_hostname = False
            # The accepted certificate is the trust anchor even when it is
            # not a CA's, and a self-signed one need not meet the stricter
            # rules Python applies by default to a CA's certificate.
            context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
            context.verify_flags &= ~ssl.VERIFY_X509_STRICT
            return context


class PresentedCertificate(Record):
    """The certificate a console presented, and whether the system's trusted
    certificates and the host name verify it."""

    pem: str
    verified: bool

    @property
    def fingerprint(self) -> str:
        """Its SHA-256 fingerprint, as ``AB:CD:...``."""
        return fingerprint(self.pem)


def fingerprint(pem: str) -> str:
    """The SHA-256 fingerprint of the PEM certificate ``pem``, as ``AB:CD:...``."""
    try:
        der = ssl.PEM_cert_to_DER_cert(pem)
    except ValueError:
        raise UcliError(
            "The trusted certificate is not a PEM certificate.",
            code="invalid_certificate",
        ) from None
    return hashlib.sha256(der).digest().hex(":").upper()


async def presented_certificate(
    url: str,
    *,
    # The console's timeout, as a Client takes it, for each handshake.
    timeout: float = DEFAULT_TIMEOUT,  # noqa: ASYNC109
) -> PresentedCertificate:
    """The certificate the console at ``url`` presents, for its user to
    accept: verified as ``"verify"`` would, or read without any check when
    that fails. Nothing is sent but the TLS handshake."""
    address = httpx.URL(_base_url(url))
    host, port = address.host, address.port or 443
    try:
        der = await _handshake(host, port, tls_context("verify"), timeout=timeout)
    except ssl.SSLCertVerificationError:
        der = await _handshake(host, port, tls_context("insecure"), timeout=timeout)
        verified = False
    else:
        verified = True
    return PresentedCertificate(pem=ssl.DER_cert_to_PEM_cert(der), verified=verified)


async def _handshake(
    host: str,
    port: int,
    context: ssl.SSLContext,
    *,
    timeout: float,  # noqa: ASYNC109 - presented_certificate's
) -> bytes:
    """The certificate the server at ``host`` presents in a handshake under
    ``context``, as DER."""
    try:
        async with asyncio.timeout(timeout):
            _, writer = await asyncio.open_connection(
                host, port, ssl=context, server_hostname=host
            )
    except ssl.SSLCertVerificationError:
        raise
    except TimeoutError:
        raise TransportError(
            "The console did not answer in time (TimeoutError).",
            sent=False,
            code="timed_out",
        ) from None
    except OSError as error:
        raise TransportError(
            f"Could not reach the console ({type(error).__name__}).", sent=False
        ) from None
    try:
        return writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
    finally:
        writer.close()
        with suppress(OSError):
            await writer.wait_closed()


class Page[T](Payload):
    """One page of a list endpoint."""

    offset: int
    limit: int
    count: int
    total_count: int
    data: tuple[T, ...]


class _ErrorBody(Payload):
    """The parts of the API's error body an error may repeat."""

    code: str | None = None
    message: str | None = None
    request_id: str | None = None


_ERROR_BODY = TypeAdapter(_ErrorBody)


class Transport:
    """An HTTP session to the integration API of the console at ``url``,
    such as ``https://192.0.2.1``, authenticated with ``api_key``.

    ``http`` replaces the network, for tests: an ``httpx.MockTransport``
    answers requests itself. Close the session with ``aclose``.
    """

    def __init__(
        self,
        url: str,
        *,
        api_key: SecretStr,
        tls: Tls = "verify",
        timeout: float = DEFAULT_TIMEOUT,
        http: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=_base_url(url),
            headers={
                "X-API-KEY": _header_value(api_key),
                "Accept": "application/json",
                "User-Agent": "ucli",
            },
            verify=tls_context(tls),
            timeout=timeout,
            transport=http,
        )

    async def aclose(self) -> None:
        """Close the session and its connections."""
        await self._client.aclose()

    async def get[T](
        self, path: str, parsed: TypeAdapter[T], *, params: Parameters | None = None
    ) -> T:
        """The resource at ``path``, parsed as ``parsed``."""
        response = await self._request("GET", path, params=params)
        return _parse(parsed, response.content)

    async def send[T](
        self,
        method: Literal["POST", "PUT", "PATCH"],
        path: str,
        *,
        body: WriteModel,
        parsed: TypeAdapter[T],
        params: Parameters | None = None,
    ) -> T:
        """Send ``body`` to ``path``, once, and parse what the console
        answers as ``parsed``."""
        response = await self._request(method, path, params=params, body=body)
        return _parse(parsed, response.content)

    async def perform(self, path: str, *, body: WriteModel) -> None:
        """Post the action ``body`` to ``path``, once; the console answers
        with nothing to read."""
        await self._request("POST", path, body=body)

    async def delete(self, path: str, *, params: Parameters | None = None) -> None:
        """Delete the resource at ``path``, once."""
        await self._request("DELETE", path, params=params)

    async def pages[T: Entry](
        self,
        path: str,
        page: TypeAdapter[Page[T]],
        *,
        filter_text: str | None = None,
        limit: int | None = None,
        total_counts_filter: bool = True,
    ) -> tuple[T, ...]:
        """Every item of the list at ``path``, or its first ``limit``, that
        ``filter_text``, in the API's syntax, matches.

        Pages are read one after another, so an item added or removed
        meanwhile can shift the rest: one may be missed or read twice.
        Duplicates are dropped by their key, and a list that changed while it was
        read is refused rather than returned incomplete.

        An endpoint whose total counts every item, not only those a filter
        matches, is ``total_counts_filter=False``: filtered, its list ends at
        the first page shorter than asked for, and a change while it is read
        cannot be told.
        """
        items: dict[Hashable, T] = {}
        params: dict[str, str | int] = (
            {} if filter_text is None else {"filter": filter_text}
        )
        counted = total_counts_filter or filter_text is None
        total: int | None = None
        offset = 0
        while limit is None or len(items) < limit:
            size = PAGE_SIZE if limit is None else min(PAGE_SIZE, limit - len(items))
            current = await self.get(
                path, page, params={**params, "offset": offset, "limit": size}
            )
            for item in current.data:
                items.setdefault(item.key(), item)
            offset += len(current.data)
            if not counted:
                if len(current.data) < size:
                    break
                continue
            if total is not None and current.total_count != total:
                raise _list_changed()
            total = current.total_count
            if not current.data or offset >= total:
                break
        if total is not None and len(items) < (
            total if limit is None else min(limit, total)
        ):
            raise _list_changed()
        return tuple(items.values())

    async def _request(
        self,
        method: Method,
        path: str,
        *,
        params: Parameters | None = None,
        body: WriteModel | None = None,
    ) -> httpx.Response:
        # A read changes nothing, so it is tried again once after a
        # connection failure; a change is sent once.
        retries = 1 if method == "GET" else 0
        while True:
            try:
                response = await self._client.request(
                    method,
                    path,
                    params=params,
                    json=None if body is None else body.to_wire(),
                )
            except httpx.TransportError as error:
                if retries:
                    retries -= 1
                    continue
                raise _transport_error(error, change=method != "GET") from None
            if not response.is_success:
                raise _api_error(response)
            return response


def _base_url(url: str) -> str:
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        parsed = None
    if parsed is None or parsed.scheme != "https" or not parsed.host:
        raise UcliError(
            "The console's address must be an https:// URL, such as https://192.0.2.1.",
            code="invalid_url",
        )
    return str(parsed).rstrip("/") + API_PATH


def _header_value(api_key: SecretStr) -> str:
    key = api_key.get_secret_value()
    if not key or not key.isascii() or not key.isprintable():
        raise UcliError(
            "The API key is empty or holds a character no API key has.",
            code="invalid_api_key",
        )
    return key


def _transport_error(error: httpx.TransportError, *, change: bool) -> TransportError:
    kind = type(error).__name__
    sent = not isinstance(error, _NOT_SENT)
    if _certificate_refused(error):
        return TransportError(
            f"The console's certificate is not trusted ({kind}).",
            sent=False,
            code="certificate_not_trusted",
        )
    if change and sent:
        return TransportError(
            f"The connection to the console failed after the change was sent "
            f"({kind}); it may have been made. Check with a get.",
            sent=True,
        )
    if isinstance(error, httpx.TimeoutException):
        return TransportError(
            f"The console did not answer in time ({kind}).",
            sent=sent,
            code="timed_out",
        )
    return TransportError(f"Could not reach the console ({kind}).", sent=sent)


def _certificate_refused(error: BaseException) -> bool:
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, ssl.SSLCertVerificationError):
            return True
        cause = cause.__cause__ or cause.__context__
    return False


def _list_changed() -> ResponseError:
    return ResponseError(
        "The list changed while it was read; read it again.", code="list_changed"
    )


def _api_error(response: httpx.Response) -> UcliError:
    status = response.status_code
    try:
        body = _ERROR_BODY.validate_json(response.content, extra="allow")
    except ValidationError:
        body = _ErrorBody()
    detail = "" if body.message is None else f": {body.message}"
    if body.code is not None:
        detail += f" ({body.code})"
    if status == httpx.codes.NOT_FOUND:
        return NotFoundError(f"The console has no such resource{detail}.")
    if status == httpx.codes.UNAUTHORIZED:
        error, summary = AuthenticationError, "The console refused the API key"
    else:
        error, summary = ApiError, f"The console refused the request with {status}"
    return error(
        f"{summary}{detail}.",
        status=status,
        api_code=body.code,
        api_message=body.message,
        request_id=body.request_id,
    )


def _parse[T](parsed: TypeAdapter[T], content: bytes) -> T:
    try:
        return parsed.validate_json(content, extra="allow")
    except ValidationError as error:
        shown = ", ".join(
            problems(error, whole="the response", explained=False, most=_SHOWN_PROBLEMS)
        )
        # The validation error's text may quote the response.
        raise ResponseError(
            f"The console's response could not be read: {shown}."
        ) from None
