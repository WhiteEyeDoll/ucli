"""Regression checks for the suite's shared isolation guarantees."""

import socket
from pathlib import Path

import pytest
from pytest_socket import SocketConnectBlockedError

from tests.support.imports import Imported, dynamic_imports, imports_in, reaching
from tests.support.process import run_python


@pytest.mark.parametrize(
    ("family", "address"),
    [
        (socket.AF_INET, ("192.0.2.1", 443)),
        (socket.AF_INET6, ("2001:db8::1", 443)),
    ],
)
def test_external_connections_are_blocked_by_default(family, address):
    with socket.socket(family, socket.SOCK_STREAM) as connection:
        connection.settimeout(0.1)
        with (
            pytest.warns(
                UserWarning, match="A test tried to use socket.socket.connect"
            ),
            pytest.raises(SocketConnectBlockedError),
        ):
            connection.connect(address)


def test_loopback_connections_remain_available_for_transport_tests():
    with socket.socket() as listener, socket.socket() as client:
        listener.settimeout(1)
        client.settimeout(1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        client.connect(listener.getsockname())
        accepted, _ = listener.accept()
        with accepted:
            assert accepted.getpeername()[0] == "127.0.0.1"


def test_test_modules_do_not_import_other_test_modules():
    root = Path(__file__).parent
    offenders = [
        str(entry)
        for entry in imports_in(root, base=root.parent)
        if any(part.startswith("test_") for part in entry.module.split("."))
    ]
    assert not offenders, f"Move shared test code into support modules: {offenders}"


def test_snapshots_are_never_rewritten_in_ci():
    result = run_python(
        "-m",
        "pytest",
        "--snapshot-update",
        "--collect-only",
        "-p",
        "no:cacheprovider",
        __file__,
        environment={"CI": "true"},
        timeout=60,
    )
    assert result.returncode == pytest.ExitCode.USAGE_ERROR
    assert "--snapshot-update" in result.stderr


_SAMPLE = """\
import a.b
import a.c as d
from e import f
from . import g
from .h import i
from .. import j
import_module("k")
__import__("l")
loader.import_module("m")
"""


def test_the_import_scanner_reads_every_kind_of_import(tmp_path):
    package = tmp_path / "pkg/sub"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "mod.py").write_text(_SAMPLE)
    found = imports_in(tmp_path / "pkg", base=tmp_path)
    assert [(entry.module, entry.binds) for entry in found] == [
        ("a.b", "a"),
        ("a.c", "a.c"),
        ("e.f", "e.f"),
        ("pkg.sub.g", "pkg.sub.g"),
        ("pkg.sub.h.i", "pkg.sub.h.i"),
        ("pkg.j", "pkg.j"),
    ]
    assert {entry.importer for entry in found} == {"pkg.sub.mod"}
    assert str(found[0]) == f"{Path('pkg/sub/mod.py')}:1: a.b"
    assert reaching(found, ("a",)) == [str(found[0]), str(found[1])]
    assert dynamic_imports(tmp_path / "pkg", base=tmp_path) == [
        f"{Path('pkg/sub/mod.py')}:{line}" for line in (7, 8, 9)
    ]


def test_a_package_init_is_its_package():
    entry = Imported(path=Path("pkg/__init__.py"), line=1, module="x", binds="x")
    assert entry.importer == "pkg"
