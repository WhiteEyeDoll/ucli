"""Connecting to a console: the profile a new one is saved as, once its
certificate is accepted and its API key reads its sites; and checking a
saved one.

What only a front end can do, asking whether to trust a certificate or which
site to use, reaches these as callbacks, which run in a worker thread.
"""

import asyncio
from collections.abc import Callable, Sequence
from typing import Protocol

import httpx
from pydantic import PositiveFloat, SecretStr

from ucli.application.profiles import Connection, NewProfile
from ucli.errors import InputError, UcliError
from ucli.models import Record
from ucli.resources.sites import Site
from ucli.transport import DEFAULT_TIMEOUT, PresentedCertificate, Tls, Trust


class CertificateReader(Protocol):
    """``ucli.transport.presented_certificate``, or a test's stand-in."""

    async def __call__(
        self,
        url: str,
        *,
        timeout: float,  # noqa: ASYNC109 - presented_certificate's
    ) -> PresentedCertificate: ...


class ProfileRequest(Record):
    """What a new profile is given before it connects: ``fingerprint`` is
    the SHA-256 fingerprint of the certificate to accept without asking, and
    ``site`` the default site, by name or ID."""

    url: str
    api_key: SecretStr
    fingerprint: str | None = None
    site: str | None = None
    timeout: PositiveFloat | None = None


class Checked(Record):
    """What a console says when a profile is checked."""

    application_version: str
    sites: tuple[Site, ...]


async def connected(
    request: ProfileRequest,
    *,
    certificates: CertificateReader,
    http: httpx.AsyncBaseTransport | None,
    trust: Callable[[PresentedCertificate], bool],
    choose_site: Callable[[Sequence[Site]], Site | None],
) -> NewProfile:
    """The profile ``request`` makes, once the console's certificate is
    accepted and the API key reads its sites.

    A certificate the system verifies needs no acceptance; another is
    accepted when its fingerprint is the request's, or, without one, when
    ``trust`` trusts it. The default site is the request's, else the only
    one, else the one ``choose_site`` chooses among several; None leaves
    ``default`` to be used.
    """
    timeout = request.timeout or DEFAULT_TIMEOUT
    presented = await certificates(request.url, timeout=timeout)
    await _accept(presented, request.fingerprint, trust)
    tls: Tls = "verify" if presented.verified else Trust(certificate=presented.pem)
    connection = Connection(
        profile=None,
        url=request.url,
        api_key=request.api_key,
        tls=tls,
        timeout=timeout,
        site=None,
    )
    async with connection.client(http=http) as client:
        sites = await client.sites.list()
        if request.site is not None:
            site: Site | None = await client.sites.find(request.site)
        elif len(sites) <= 1:
            site = next(iter(sites), None)
        else:
            site = await asyncio.to_thread(choose_site, sites)
    return NewProfile(
        url=request.url,
        api_key=request.api_key,
        site=None if site is None else site.internal_reference,
        certificate=None if presented.verified else presented.pem,
        timeout=request.timeout,
    )


async def _accept(
    presented: PresentedCertificate,
    expected: str | None,
    trust: Callable[[PresentedCertificate], bool],
) -> None:
    if expected is not None:
        if _normal(expected) != _normal(presented.fingerprint):
            raise InputError(
                "The console's certificate has another fingerprint than the "
                f"one given: {presented.fingerprint}.",
                code="fingerprint_mismatch",
            )
        return
    if presented.verified:
        return
    if not await asyncio.to_thread(trust, presented):
        raise UcliError("The certificate was not trusted.", code="cancelled")


def _normal(fingerprint: str) -> str:
    return fingerprint.replace(":", "").strip().upper()


async def check(
    connection: Connection, *, http: httpx.AsyncBaseTransport | None
) -> Checked:
    """What the console of ``connection`` says: its Network application's
    version, and the sites its API key can see."""
    async with connection.client(http=http) as client:
        info = await client.info()
        return Checked(
            application_version=info.application_version,
            sites=await client.sites.list(),
        )
