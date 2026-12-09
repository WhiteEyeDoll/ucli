"""TLS handshakes with a local server presenting a self-signed certificate,
as a console does: reading the certificate a console presents, and trusting
the one a user accepted."""

import socket
import ssl
import subprocess
from pathlib import Path

import pytest
from pydantic import SecretStr

from tests.support.fake_api import API_KEY
from tests.support.tls import Certificate, self_signed, serving
from ucli.client import Client
from ucli.errors import TransportError, UcliError
from ucli.transport import Trust, fingerprint, presented_certificate, tls_context

INFO = {"applicationVersion": "11.1.61"}


@pytest.fixture(scope="module")
def certificate(tmp_path_factory: pytest.TempPathFactory) -> Certificate:
    return self_signed(tmp_path_factory.mktemp("tls"))


def openssl_fingerprint(path: Path) -> str:
    shown = subprocess.run(
        ["openssl", "x509", "-noout", "-fingerprint", "-sha256", "-in", str(path)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return shown.strip().partition("=")[2]


async def test_an_unverified_certificate_is_read_for_its_user_to_accept(
    certificate: Certificate,
) -> None:
    async with serving(certificate, INFO) as url:
        presented = await presented_certificate(url, timeout=5)
    assert not presented.verified
    assert ssl.PEM_cert_to_DER_cert(presented.pem) == ssl.PEM_cert_to_DER_cert(
        certificate.pem
    )
    assert presented.fingerprint == openssl_fingerprint(certificate.certificate)


async def test_a_certificate_the_system_trusts_is_verified(
    certificate: Certificate, monkeypatch: pytest.MonkeyPatch
) -> None:
    def trusting(tls: object) -> ssl.SSLContext:
        return tls_context(Trust(certificate=certificate.pem))

    monkeypatch.setattr("ucli.transport.tls_context", trusting)
    async with serving(certificate, INFO) as url:
        presented = await presented_certificate(url, timeout=5)
    assert presented.verified


async def test_reading_a_certificate_from_no_server_fails_as_unsent() -> None:
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    with pytest.raises(TransportError) as raised:
        await presented_certificate(f"https://127.0.0.1:{port}", timeout=5)
    assert raised.value.code == "connection_failed"
    assert not raised.value.sent


async def test_reading_a_certificate_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    async def never(*args: object, **kwargs: object) -> object:
        raise TimeoutError

    monkeypatch.setattr("asyncio.open_connection", never)
    with pytest.raises(TransportError) as raised:
        await presented_certificate("https://192.0.2.1", timeout=5)
    assert raised.value.code == "timed_out"


async def test_an_accepted_certificate_is_trusted_whatever_the_host_name(
    certificate: Certificate,
) -> None:
    async with (
        serving(certificate, INFO) as url,
        Client(
            url,
            api_key=SecretStr(API_KEY),
            tls=Trust(certificate=certificate.pem),
            timeout=5,
        ) as client,
    ):
        info = await client.info()
    assert info.application_version == "11.1.61"


async def test_a_self_signed_certificate_is_not_trusted_by_default(
    certificate: Certificate,
) -> None:
    async with (
        serving(certificate, INFO) as url,
        Client(url, api_key=SecretStr(API_KEY), timeout=5) as client,
    ):
        with pytest.raises(TransportError) as raised:
            await client.info()
    assert raised.value.code == "certificate_not_trusted"


async def test_another_certificate_than_the_accepted_one_is_refused(
    certificate: Certificate, tmp_path: Path
) -> None:
    other = self_signed(tmp_path)
    async with (
        serving(certificate, INFO) as url,
        Client(
            url,
            api_key=SecretStr(API_KEY),
            tls=Trust(certificate=other.pem),
            timeout=5,
        ) as client,
    ):
        with pytest.raises(TransportError) as raised:
            await client.info()
    assert raised.value.code == "certificate_not_trusted"


def test_a_fingerprint_needs_a_certificate() -> None:
    with pytest.raises(UcliError) as raised:
        fingerprint("not a certificate")
    assert raised.value.code == "invalid_certificate"
