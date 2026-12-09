"""The clean-install checker must use fresh environments and only local CLI probes."""

import subprocess
from pathlib import Path

import pytest

from scripts import check_install


@pytest.mark.parametrize(
    ("stdout", "stderr", "succeeds"),
    [
        ("ucli v1.2.3 (Mallard)\n", "", True),
        ("ucli v1.2.3\n", "", True),
        ("ucli v0.0.1 (Mallard)\n", "", False),
        ("ucli v1.2.3.dev0 (Mallard)\n", "", False),
        ("ucli v1.2.3 (Mallard)\n", "unexpected stderr", False),
    ],
)
def test_clean_install_checks_dependency_health_help_and_version(
    *,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stdout: str,
    stderr: str,
    succeeds: bool,
) -> None:
    work = tmp_path / "outside-checkout"
    work.mkdir()
    artifact = tmp_path / "ucli.whl"
    artifact.touch()
    monkeypatch.setenv("PYTHONPATH", "unwanted-checkout-imports")
    monkeypatch.setenv("PYTHONHOME", "unwanted-host-python")
    # The developer's own settings would change what the probes print.
    monkeypatch.setenv("UCLI_OUTPUT_FORMAT", "text")
    created: list[Path] = []
    commands: list[list[str]] = []

    def fake_create(builder, environment: Path) -> None:
        assert builder.with_pip
        created.append(environment)

    def fake_run(
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        check: bool,
        timeout: int,
        capture_output: bool = False,
        text: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        assert cwd == work
        assert "PYTHONPATH" not in env
        assert "PYTHONHOME" not in env
        assert not [name for name in env if name.startswith("UCLI_")]
        assert check
        assert timeout > 0
        commands.append(args)
        if args[1:] == ["--version"]:
            assert capture_output
            assert text
            return subprocess.CompletedProcess(args, 0, stdout, stderr)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(check_install.venv.EnvBuilder, "create", fake_create)
    monkeypatch.setattr(check_install.subprocess, "run", fake_run)
    if succeeds:
        check_install.check_install(artifact, work, "1.2.3")
    else:
        with pytest.raises(RuntimeError, match="Installed CLI"):
            check_install.check_install(artifact, work, "1.2.3")
    assert created == [work / "venv"]
    for command in commands[:2]:
        assert command[1:4] == ["-I", "-m", "pip"]
        assert "--isolated" in command
        assert "--no-input" in command
        assert command[command.index("--cache-dir") + 1] == str(work / "pip-cache")
    assert commands[0][-2:] == ["install", str(artifact)]
    assert commands[1][-1] == "check"
    assert commands[2][1:] == ["--help"]
    assert commands[3][1:] == ["--version"]
    assert all(Path(args[0]).is_relative_to(work / "venv") for args in commands)


def test_failed_package_install_stops_before_any_cli_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check_install.venv.EnvBuilder, "create", lambda *args: None)

    def failed_install(args: list[str], **kwargs):
        assert "install" in args
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(check_install.subprocess, "run", failed_install)
    with pytest.raises(subprocess.CalledProcessError):
        check_install.check_install(tmp_path / "ucli.whl", tmp_path, "0.1.0")


def test_each_artifact_is_checked_in_its_own_scratch_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wheel = tmp_path / "ucli.whl"
    source = tmp_path / "ucli.tar.gz"
    wheel.touch()
    source.touch()
    checked: list[tuple[Path, Path, str]] = []
    monkeypatch.setattr(
        check_install, "check_install", lambda *args: checked.append(args)
    )
    monkeypatch.chdir(tmp_path)
    check_install.main(["ucli.whl", str(source)])
    assert [artifact for artifact, _, _ in checked] == [wheel, source]
    first, second = (work for _, work, _ in checked)
    assert first != second
    assert not first.exists()
    assert not second.exists()
    expected = check_install.project_version(check_install.ROOT)
    assert {version for _, _, version in checked} == {expected}


def test_the_expected_version_is_the_project_version(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "4.5.6"\n')
    assert check_install.project_version(tmp_path) == "4.5.6"


def test_a_missing_artifact_is_refused_before_any_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        check_install, "check_install", lambda *args: pytest.fail("installed")
    )
    with pytest.raises(FileNotFoundError):
        check_install.main([str(tmp_path / "missing.whl")])
