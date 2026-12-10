"""Reading and writing ucli's local files safely.

Every file is written privately and atomically, and a file or directory
another user owns, or that others can change, is refused, the way SSH treats
a private key: a configuration someone else can change could send the API
key to their console.
"""

import os
import tempfile
from contextlib import suppress
from pathlib import Path

import yaml
from yaml.constructor import ConstructorError
from yaml.resolver import BaseResolver

from ucli.errors import ConfigurationError

DIRECTORY_NAME = "ucli"

CHANGEABLE_BY_OTHERS = 0o022
"""Mode bits that let others change a file."""
OPEN_TO_OTHERS = 0o077
"""Mode bits that let others use a file at all."""


def config_directory() -> Path:
    """``$XDG_CONFIG_HOME/ucli`` when that is absolute, else ``~/.config/ucli``."""
    xdg = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if xdg.is_absolute():
        return xdg / DIRECTORY_NAME
    try:
        return Path.home() / ".config" / DIRECTORY_NAME
    except RuntimeError:
        raise ConfigurationError(
            "The home directory cannot be determined; set XDG_CONFIG_HOME."
        ) from None


def refuse_exposed(path: Path, *, mode_bits: int = CHANGEABLE_BY_OTHERS) -> None:
    """Refuse ``path`` when another user than its user or root owns it, or
    its mode has any of ``mode_bits``; a missing path is fine."""
    try:
        status = path.stat()
    except FileNotFoundError:
        return
    except OSError:
        raise ConfigurationError(f"Cannot check who may use {path}.") from None
    if status.st_uid not in {os.getuid(), 0}:
        raise ConfigurationError(
            f"{path} belongs to another user; ucli uses only your own files.",
            code="unsafe_file",
        )
    if status.st_mode & mode_bits:
        others = "read or changed" if mode_bits & 0o044 else "changed"
        mode = "600" if mode_bits == OPEN_TO_OTHERS else "go-w"
        raise ConfigurationError(
            f"{path} can be {others} by other users; run 'chmod {mode}' on it, "
            "then try again.",
            code="unsafe_file",
        )


def read_text(path: Path, *, mode_bits: int = CHANGEABLE_BY_OTHERS) -> str | None:
    """The text of the private file at ``path``; None when there is none.

    Its directory and the file itself are refused first when they are
    exposed as ``refuse_exposed`` says.
    """
    refuse_exposed(path.parent)
    refuse_exposed(path, mode_bits=mode_bits)
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError, UnicodeError:
        raise ConfigurationError(f"Cannot read {path}.") from None


class _UniqueKeyLoader(yaml.SafeLoader):
    """YAML's safe loader, refusing a key given twice instead of keeping the
    last, which would hide a mistake."""


def _unique_mapping(loader: yaml.SafeLoader, node: yaml.MappingNode, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ConstructorError(None, None, "duplicate key", key_node.start_mark)
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def parse_yaml(text: str) -> object:
    """The document ``text`` holds, read with YAML's safe loader; a key given
    twice is refused.

    Raises ``ValueError`` without the document's content, which may be
    private, for anything that is not one YAML document.
    """
    try:
        return yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - a SafeLoader that also refuses duplicate keys
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark
        where = "" if mark is None else f" at line {mark.line + 1}"
        raise ValueError(f"Not valid YAML{where}: {error.problem}.") from None
    except yaml.YAMLError, RecursionError:
        raise ValueError("Not valid YAML.") from None


def dump_yaml(document: object) -> str:
    """``document`` as YAML, in the order it was built."""
    return yaml.safe_dump(document, allow_unicode=True, sort_keys=False)


def write_private(path: Path, text: str) -> None:
    """Replace ``path`` with ``text``, readable by its user alone.

    The new content is written beside it and renamed over it, so a reader
    never sees half a file and a failure leaves the old one; the directory is
    created private when missing. A symlink is replaced, not followed.
    """
    temporary: Path | None = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix=".ucli-", dir=path.parent)
        temporary = Path(name)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
        temporary = None
    except OSError:
        raise ConfigurationError(f"Cannot write {path}.") from None
    finally:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink()


def remove(path: Path) -> None:
    """Delete the file at ``path``, if there is one."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        raise ConfigurationError(f"Cannot remove {path}.") from None
