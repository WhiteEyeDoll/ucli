"""ucli's local files: private, atomic, and refused when others can change them."""

import os
from pathlib import Path

import pytest

from ucli.application.files import (
    OPEN_TO_OTHERS,
    config_directory,
    parse_yaml,
    read_text,
    remove,
    write_private,
)
from ucli.errors import ConfigurationError


def test_the_directory_follows_xdg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config_directory() == tmp_path / "ucli"


@pytest.mark.parametrize("xdg", ["", "relative/path"])
def test_without_an_absolute_xdg_the_directory_is_under_home(
    xdg: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("XDG_CONFIG_HOME", xdg)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert config_directory() == tmp_path / ".config" / "ucli"


def test_without_a_home_the_directory_cannot_be_chosen(
    monkeypatch: pytest.MonkeyPatch,
):
    def homeless() -> Path:
        raise RuntimeError

    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setattr(Path, "home", homeless)
    with pytest.raises(ConfigurationError, match="XDG_CONFIG_HOME"):
        config_directory()


def test_a_written_file_is_private_and_its_directory_too(tmp_path: Path):
    path = tmp_path / "new" / "config.yaml"
    write_private(path, "a: 1\n")
    assert path.read_text() == "a: 1\n"
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert [entry.name for entry in path.parent.iterdir()] == ["config.yaml"]


def test_a_failed_write_leaves_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = tmp_path / "config.yaml"
    write_private(path, "old\n")

    def failing(self: Path, target: Path) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", failing)
    with pytest.raises(ConfigurationError, match="Cannot write"):
        write_private(path, "new\n")
    assert path.read_text() == "old\n"
    assert [entry.name for entry in tmp_path.iterdir()] == ["config.yaml"]


def test_a_missing_file_reads_as_none(tmp_path: Path):
    assert read_text(tmp_path / "missing.yaml") is None


@pytest.mark.parametrize(
    ("mode", "mode_bits", "refused"),
    [
        (0o644, OPEN_TO_OTHERS, "read or changed"),
        (0o620, 0o022, "changed"),
        (0o644, 0o022, None),
    ],
)
def test_a_file_others_may_use_is_refused(
    tmp_path: Path, mode: int, mode_bits: int, refused: str | None
):
    path = tmp_path / "file.yaml"
    path.write_text("a: 1\n")
    path.chmod(mode)
    if refused is None:
        assert read_text(path, mode_bits=mode_bits) == "a: 1\n"
        return
    with pytest.raises(ConfigurationError, match=refused) as raised:
        read_text(path, mode_bits=mode_bits)
    assert raised.value.code == "unsafe_file"


def test_a_directory_others_may_change_is_refused(tmp_path: Path):
    tmp_path.chmod(0o777)
    with pytest.raises(ConfigurationError) as raised:
        read_text(tmp_path / "config.yaml")
    assert raised.value.code == "unsafe_file"


def test_a_file_of_another_user_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = tmp_path / "config.yaml"
    path.write_text("a: 1\n")
    monkeypatch.setattr(os, "getuid", lambda: path.stat().st_uid + 1)
    if path.stat().st_uid == 0:
        pytest.skip("root owns everything as far as the check goes")
    with pytest.raises(ConfigurationError, match="another user"):
        read_text(path)


def test_an_unreadable_file_is_refused(tmp_path: Path):
    path = tmp_path / "config.yaml"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigurationError, match="Cannot read"):
        read_text(path)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("a: 1\na: 2\n", "duplicate key"),
        ("a: [1\n", "line 2"),
        ("a: *undefined\n", "undefined alias"),
    ],
)
def test_yaml_that_cannot_be_read_says_where(text: str, message: str):
    with pytest.raises(ValueError, match=message):
        parse_yaml(text)


def test_removing_a_missing_file_is_fine(tmp_path: Path):
    remove(tmp_path / "missing")


def test_a_file_that_cannot_be_removed_is_refused(tmp_path: Path):
    (tmp_path / "directory").mkdir()
    with pytest.raises(ConfigurationError, match="Cannot remove"):
        remove(tmp_path / "directory")
