"""The CLI run against the fake console, a scripted terminal, and an
in-memory keyring, through Typer's test runner."""

from collections.abc import Callable

import pytest
from pydantic import SecretStr
from typer.testing import CliRunner, Result

from tests.support.fake_api import API_KEY, URL, FakeApi
from tests.support.keyring import MemoryKeyring
from tests.support.terminal import ScriptedTerminal
from tests.support.tls import CONSOLE_CERTIFICATE
from ucli.application.profiles import NewProfile
from ucli.cli.main import app
from ucli.cli.runtime import Runtime
from ucli.transport import PresentedCertificate

type Ucli = Callable[..., Result]


class Certificates:
    """Stands in for reading a console's certificate: presents
    ``presented``, and records the addresses asked."""

    def __init__(self) -> None:
        self.presented = PresentedCertificate(pem=CONSOLE_CERTIFICATE, verified=False)
        self.asked: list[str] = []

    async def __call__(self, url: str, *, timeout: float) -> PresentedCertificate:  # noqa: ASYNC109 - the reader's signature
        self.asked.append(url)
        return self.presented


@pytest.fixture
def terminal() -> ScriptedTerminal:
    return ScriptedTerminal()


@pytest.fixture
def secrets() -> MemoryKeyring:
    return MemoryKeyring()


@pytest.fixture
def certificates() -> Certificates:
    return Certificates()


@pytest.fixture
def environment() -> dict[str, str]:
    """The environment the CLI sees; empty unless a test sets a variable."""
    return {}


@pytest.fixture
def runtime(
    terminal: ScriptedTerminal,
    secrets: MemoryKeyring,
    api: FakeApi,
    certificates: Certificates,
    environment: dict[str, str],
) -> Runtime:
    return Runtime(
        terminal=terminal,
        environment=environment,
        keyring=lambda: secrets,
        http=api.transport(),
        certificates=certificates,
    )


@pytest.fixture
def ucli(runtime: Runtime) -> Ucli:
    """Run ``ucli`` with the given arguments in ``runtime``."""

    def invoke(*arguments: str) -> Result:
        return CliRunner().invoke(app, list(arguments), obj=runtime, prog_name="ucli")

    return invoke


@pytest.fixture
def home(runtime: Runtime) -> None:
    """A saved profile, ``home``, of the fake console, the default."""
    runtime.profiles().add(
        "home", NewProfile(url=URL, api_key=SecretStr(API_KEY), site="default")
    )
