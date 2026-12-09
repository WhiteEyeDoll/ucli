"""Suite-wide isolation from environment-dependent third-party globals, and
the fake console the library's tests share."""

import os
from collections.abc import AsyncIterator, Iterator

import pytest
import typer.rich_utils
from pydantic import SecretStr
from syrupy.assertion import SnapshotAssertion

from tests.support.fake_api import API_KEY, URL, FakeApi
from tests.support.snapshots import TextSnapshot
from ucli.client import Client


def pytest_configure(config: pytest.Config) -> None:
    # Rewriting makes every snapshot test pass; CI must compare instead.
    if config.option.update_snapshots and os.environ.get("CI"):
        raise pytest.UsageError("--snapshot-update rewrites snapshots; never in CI.")


@pytest.fixture
def snapshot(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """syrupy's snapshot, kept as one text file per assertion."""
    return snapshot.use_extension(TextSnapshot)


@pytest.fixture(autouse=True)
def deterministic_terminal() -> Iterator[None]:
    """Pin Typer's and Rich's terminal detection, so output never depends on
    the developer's terminal, CI, or the order tests import Typer in.

    Typer reads GITHUB_ACTIONS, FORCE_COLOR, and PY_COLORS once, at its first
    import, to decide whether help output is forced to a terminal; resetting
    that global here keeps every test's rendering the same. Rich's own
    terminal variables are cleared too; a test that wants a width sets
    COLUMNS through ``monkeypatch``.
    """
    with pytest.MonkeyPatch.context() as patch:
        for name in (
            "FORCE_COLOR",
            "GITHUB_ACTIONS",
            "PY_COLORS",
            "NO_COLOR",
            "TERMINAL_WIDTH",
            "TTY_COMPATIBLE",
            "TTY_INTERACTIVE",
            "COLUMNS",
            "LINES",
        ):
            patch.delenv(name, raising=False)
        patch.setattr(typer.rich_utils, "FORCE_TERMINAL", None)
        patch.setattr(typer.rich_utils, "MAX_WIDTH", None)
        yield


@pytest.fixture(autouse=True)
def no_ucli_variables() -> Iterator[None]:
    """Keep the developer's own UCLI_* settings out of every test."""
    with pytest.MonkeyPatch.context() as patch:
        for name in [name for name in os.environ if name.startswith("UCLI_")]:
            patch.delenv(name)
        yield


@pytest.fixture
def api() -> FakeApi:
    """A fake console with one site, ``Default``, and no networks."""
    return FakeApi()


@pytest.fixture
async def client(api: FakeApi) -> AsyncIterator[Client]:
    """A client of ``api``."""
    async with Client(URL, api_key=SecretStr(API_KEY), http=api.transport()) as session:
        yield session
