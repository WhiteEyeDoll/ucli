"""Where profiles' API keys are kept: the system keyring, or
``credentials.yaml`` beside the configuration, readable by its user alone.

The configuration's ``credentials`` setting chooses; the keyring is the
default. Only a keyring that keeps secrets encrypted counts: where there is
none, such as in a container, saving to the keyring is refused rather than
falling back to a plain file nobody chose.
"""

import json
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

import keyring
from keyring.backend import KeyringBackend
from keyring.backends import SecretService, kwallet, libsecret, macOS
from keyring.backends.chainer import ChainerBackend
from pydantic import Field, SecretStr

from ucli.application.config import CredentialStore, ProfileName
from ucli.application.files import (
    OPEN_TO_OTHERS,
    dump_yaml,
    parse_yaml,
    read_text,
    write_private,
)
from ucli.errors import ConfigurationError
from ucli.models import ReadOnlyMap, Record, empty_map

KEYRING_SERVICE = "ucli"
CREDENTIALS_FILENAME = "credentials.yaml"

# The keyring backends that keep secrets encrypted. Only these exact classes
# count: the fail and null backends, and keyrings.alt's plain files, do not.
_SECURE_BACKENDS: frozenset[type[KeyringBackend]] = frozenset(
    {
        macOS.Keyring,
        SecretService.Keyring,
        libsecret.Keyring,
        kwallet.DBusKeyring,
        kwallet.DBusKeyringKWallet4,
    }
)

_NO_KEYRING = (
    "No system keyring is available here. To keep API keys in a file "
    "readable by you alone instead, add 'credentials: file' to the "
    "configuration file."
)


class Keyring(Protocol):
    """The part of a keyring backend ucli uses."""

    def get_password(self, service: str, username: str) -> str | None: ...

    def set_password(self, service: str, username: str, password: str) -> None: ...

    def delete_password(self, service: str, username: str) -> None: ...


def system_keyring() -> Keyring | None:
    """The system's keyring, or None when it has none that keeps secrets
    encrypted."""
    try:
        backend = keyring.get_keyring()
    except Exception:  # noqa: BLE001 - discovering backends fails in ways that depend on the system; none means no keyring
        return None
    members = backend.backends if isinstance(backend, ChainerBackend) else [backend]
    if members and all(type(member) in _SECURE_BACKENDS for member in members):
        return backend
    return None


class _CredentialsFile(Record):
    api_keys: ReadOnlyMap[ProfileName, SecretStr] = Field(default_factory=empty_map)


class ApiKeys:
    """The API keys saved in the configuration directory ``directory``, in
    ``store``; ``keyring`` is the system keyring, None where there is none."""

    def __init__(
        self, directory: Path, *, store: CredentialStore, keyring: Keyring | None
    ) -> None:
        self._path = directory / CREDENTIALS_FILENAME
        self._store = store
        self._keyring = keyring

    def get(self, profile: ProfileName) -> SecretStr:
        """The API key saved for ``profile``."""
        if self._store == "file":
            key = self._read().get(profile)
        else:
            key = self._from_keyring(profile)
        if key is None:
            raise ConfigurationError(
                f"No API key is saved for the profile '{profile}'; remove the "
                "profile and add it again.",
                code="api_key_missing",
            )
        return key

    def save(self, profile: ProfileName, key: SecretStr) -> None:
        """Keep ``key`` as the API key of ``profile``."""
        if self._store == "file":
            self._write({**self._read(), profile: key})
            return
        backend = self._backend()
        try:
            backend.set_password(KEYRING_SERVICE, profile, key.get_secret_value())
        except Exception:  # noqa: BLE001 - a backend's error may hold the secret; none reaches output
            raise ConfigurationError(
                "Saving the API key in the system keyring failed.",
                code="keyring_failed",
            ) from None

    def remove(self, profile: ProfileName) -> None:
        """Forget the API key of ``profile``, wherever it is kept; best effort
        in the keyring, which may hold none."""
        keys = self._read()
        if profile in keys:
            self._write({name: key for name, key in keys.items() if name != profile})
        if self._keyring is not None:
            # Nothing saved there, or a backend error that may quote the entry.
            with suppress(Exception):
                self._keyring.delete_password(KEYRING_SERVICE, profile)

    def _backend(self) -> Keyring:
        if self._keyring is None:
            raise ConfigurationError(_NO_KEYRING, code="keyring_unavailable")
        return self._keyring

    def _from_keyring(self, profile: ProfileName) -> SecretStr | None:
        backend = self._backend()
        try:
            key = backend.get_password(KEYRING_SERVICE, profile)
        except Exception:  # noqa: BLE001 - a backend's error may hold the secret; none reaches output
            raise ConfigurationError(
                "Reading the API key from the system keyring failed; it may be locked.",
                code="keyring_failed",
            ) from None
        return None if key is None else SecretStr(key)

    def _read(self) -> Mapping[str, SecretStr]:
        text = read_text(self._path, mode_bits=OPEN_TO_OTHERS)
        if text is None:
            return MappingProxyType({})
        try:
            document = json.dumps(parse_yaml(text) or {})
            return _CredentialsFile.model_validate_json(document).api_keys
        except ValueError, TypeError:
            # The file holds secrets: say nothing of what is in it.
            raise ConfigurationError(f"{self._path} is not valid.") from None

    def _write(self, keys: Mapping[str, SecretStr]) -> None:
        document = {
            "api_keys": {name: key.get_secret_value() for name, key in keys.items()}
        }
        write_private(self._path, dump_yaml(document))
