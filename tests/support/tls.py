"""A console's TLS on the loopback interface: a self-signed certificate made
with the ``openssl`` command, and a server presenting it that answers every
HTTP request with one JSON document."""

import asyncio
import json
import ssl
import subprocess
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from ucli.models import Record

CONSOLE_CERTIFICATE = """\
-----BEGIN CERTIFICATE-----
MIIBYzCCAQigAwIBAgIUXZS+WZQK339pULKzUqTDYOIn/jQwCgYIKoZIzj0EAwIw
FjEUMBIGA1UEAwwLdW5pZmkubG9jYWwwIBcNMjYxMjA5MTczOTI1WhgPMjEyNjEx
MTUxNzM5MjVaMBYxFDASBgNVBAMMC3VuaWZpLmxvY2FsMFkwEwYHKoZIzj0CAQYI
KoZIzj0DAQcDQgAEz6EHTJFd1b2P5rklBTexBDYvliWU544417LLkkQMd/6nZh8Y
bvNzDJMf9T1NjdKlXYutFy2AJ2lfzmDkril4daMyMDAwHQYDVR0OBBYEFA12kk/U
cWlqKYSeqOJcbhlEcYvOMA8GA1UdEwEB/wQFMAMBAf8wCgYIKoZIzj0EAwIDSQAw
RgIhAMBnEwLgfC2h8TGKO3JaLx18cpw3tf3rCgXFTgrGszxNAiEA22oSN7AQ+FHy
oNqiyPP9Y7d1zJX1EwKMb5GqNKsU3J0=
-----END CERTIFICATE-----
"""
"""A console's self-signed certificate for ``unifi.local``, made once with
``openssl req -x509`` and valid until 2126, so its fingerprint stays the
same; its key was thrown away."""


class Certificate(Record):
    """A self-signed certificate for ``unifi.local``, as a console has, and
    its key, as PEM files."""

    certificate: Path
    key: Path

    @property
    def pem(self) -> str:
        return self.certificate.read_text(encoding="ascii")


def self_signed(directory: Path) -> Certificate:
    """A new certificate in ``directory``, valid for a day."""
    made = Certificate(certificate=directory / "cert.pem", key=directory / "key.pem")
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=unifi.local",
            "-keyout",
            str(made.key),
            "-out",
            str(made.certificate),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    return made


@asynccontextmanager
async def serving(certificate: Certificate, body: object) -> AsyncGenerator[str]:
    """Serve ``body`` as JSON over TLS on 127.0.0.1; yields the server's
    ``https://`` address."""
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certificate.certificate, certificate.key)
    content = json.dumps(body).encode()

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            await reader.readuntil(b"\r\n\r\n")
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Connection: close\r\n"
                + f"Content-Length: {len(content)}\r\n\r\n".encode()
                + content
            )
            await writer.drain()
        except asyncio.IncompleteReadError, ConnectionError, ssl.SSLError:
            pass  # a client that only shakes hands, or refuses the certificate
        finally:
            writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0, ssl=context)
    port = server.sockets[0].getsockname()[1]
    async with server:
        yield f"https://127.0.0.1:{port}"
