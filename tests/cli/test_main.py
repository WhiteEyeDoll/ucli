"""The root command: its help and ``--version``, which need nothing else."""

from importlib.metadata import PackageNotFoundError, version

import pytest
from typer.testing import CliRunner

from tests.support.process import run_python
from tests.support.snapshots import render_result
from ucli.cli.main import app
from ucli.cli.release import describe


def invoke(*arguments: str):
    return CliRunner().invoke(app, list(arguments), prog_name="ucli")


def test_version_answers_from_package_metadata():
    result = invoke("--version")
    assert result.exit_code == 0, result.output
    assert result.stdout == f"{describe(version('ucli'))}\n"
    assert result.stderr == ""


def test_version_of_an_uninstalled_source_tree_says_it_is_unknown(monkeypatch):
    def uninstalled(name: str) -> str:
        raise PackageNotFoundError(name)

    monkeypatch.setattr("ucli.cli.main.installed_version", uninstalled)
    result = invoke("--version")
    assert result.exit_code == 0, result.output
    assert result.stdout == "ucli (version unknown)\n"


@pytest.mark.parametrize(
    "arguments", [(), ("--help",), ("-h",)], ids=["bare", "help", "short-help"]
)
def test_help_output(snapshot, arguments):
    assert render_result(invoke(*arguments)) == snapshot


def test_python_m_runs_the_cli():
    result = run_python("-m", "ucli", "--version", timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{describe(version('ucli'))}\n"
