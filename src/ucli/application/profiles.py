"""The profiles saved in a configuration directory, and the connection a
command uses: a saved profile, or the ``UCLI_*`` environment variables
standing in for one."""

from collections.abc import Mapping
from pathlib import Path

import httpx
from pydantic import PositiveFloat, SecretStr, ValidationError

from ucli.application.config import (
    PROFILE_NAME_RULE,
    Config,
    ProfileName,
    SavedProfile,
    load_config,
    save_config,
)
from ucli.application.credentials import ApiKeys, Keyring
from ucli.application.files import read_text, remove, write_private
from ucli.client import Client
from ucli.errors import ConfigurationError
from ucli.models import Record
from ucli.transport import DEFAULT_TIMEOUT, Tls, Trust, fingerprint

CERTIFICATES = "certificates"
"""The directory, in the configuration directory, of accepted certificates."""

ENVIRONMENT_PROFILE = "UCLI_PROFILE"
ENVIRONMENT_URL = "UCLI_URL"
ENVIRONMENT_API_KEY = "UCLI_API_KEY"
ENVIRONMENT_SITE = "UCLI_SITE"
ENVIRONMENT_CERTIFICATE = "UCLI_CERTIFICATE"


class NewProfile(Record):
    """What saving a profile needs: ``certificate`` is the PEM certificate
    the user accepted, if any."""

    url: str
    api_key: SecretStr
    site: str | None = None
    certificate: str | None = None
    timeout: PositiveFloat | None = None


class ProfileDetails(Record):
    """A saved profile as a front end shows it: ``fingerprint`` is the
    accepted certificate's SHA-256 fingerprint."""

    name: str
    default: bool
    url: str
    site: str | None
    certificate: str | None
    fingerprint: str | None
    timeout: float | None


class Connection(Record):
    """How a command reaches its console: the saved ``profile``, or None
    when the environment stands in for one, and the default ``site``."""

    profile: ProfileName | None
    url: str
    api_key: SecretStr
    tls: Tls
    timeout: PositiveFloat
    site: str | None

    def client(self, *, http: httpx.AsyncBaseTransport | None = None) -> Client:
        """A client of the console; ``http`` replaces the network, for tests."""
        return Client(
            self.url,
            api_key=self.api_key,
            tls=self.tls,
            timeout=self.timeout,
            http=http,
        )


class Profiles:
    """The profiles saved in the configuration directory ``directory``;
    ``keyring`` is the system keyring, None where there is none."""

    def __init__(self, directory: Path, *, keyring: Keyring | None) -> None:
        self.directory = directory
        self._keyring = keyring

    def config(self) -> Config:
        """The configuration file's content."""
        return load_config(self.directory)

    def get(self, name: str) -> SavedProfile:
        """The profile saved as ``name``."""
        profile = self.config().profiles.get(name)
        if profile is None:
            raise ConfigurationError(
                f"No profile is named '{name}'.", code="profile_not_found"
            )
        return profile

    def check_new(self, name: str) -> None:
        """Refuse ``name`` for a new profile: a name that is taken, or that
        could not name the profile's files."""
        config = self.config()
        if name in config.profiles:
            raise ConfigurationError(
                f"A profile is already named '{name}'; remove it first.",
                code="profile_exists",
            )
        _updated(config, default=name, profiles=config.profiles)

    def chosen(self, name: str | None, environment: Mapping[str, str]) -> str:
        """The saved profile a command uses: ``name``, else ``UCLI_PROFILE``,
        else the default, else the only one saved."""
        return name or environment.get(ENVIRONMENT_PROFILE) or _default(self.config())

    def certificate(self, profile: SavedProfile) -> str | None:
        """The PEM certificate ``profile``'s user accepted, if any."""
        if profile.certificate is None:
            return None
        return _certificate(self.directory / profile.certificate)

    def details(self, name: str) -> ProfileDetails:
        """The profile saved as ``name``, as a front end shows it."""
        profile = self.get(name)
        certificate = self.certificate(profile)
        return ProfileDetails(
            name=name,
            default=self.config().default == name,
            url=profile.url,
            site=profile.site,
            certificate=profile.certificate,
            fingerprint=None if certificate is None else fingerprint(certificate),
            timeout=profile.timeout,
        )

    def add(self, name: str, profile: NewProfile) -> None:
        """Save ``profile`` as ``name``, its API key apart; the first profile
        saved becomes the default."""
        config = self.config()
        self.check_new(name)
        certificate = None if profile.certificate is None else _certificate_path(name)
        saved = SavedProfile(
            url=profile.url,
            site=profile.site,
            certificate=certificate,
            timeout=profile.timeout,
        )
        # Checked before anything is written, since the name names files too.
        updated = _updated(
            config,
            default=config.default or name,
            profiles={**config.profiles, name: saved},
        )
        if certificate is not None and profile.certificate is not None:
            write_private(self.directory / certificate, profile.certificate)
        self._api_keys(config).save(name, profile.api_key)
        save_config(self.directory, updated)

    def remove(self, name: str) -> None:
        """Forget the profile ``name``, its API key, and its certificate."""
        config = self.config()
        profile = self.get(name)
        remaining = {
            key: value for key, value in config.profiles.items() if key != name
        }
        default = None if config.default == name else config.default
        save_config(
            self.directory, _updated(config, default=default, profiles=remaining)
        )
        self._api_keys(config).remove(name)
        # A certificate given by hand is the user's own file, not ucli's.
        if profile.certificate == _certificate_path(name):
            remove(self.directory / profile.certificate)

    def set_default(self, name: str) -> None:
        """Make ``name`` the profile commands use when none is chosen."""
        config = self.config()
        self.get(name)
        save_config(
            self.directory,
            _updated(config, default=name, profiles=config.profiles),
        )

    def connection(
        self, name: str | None, environment: Mapping[str, str]
    ) -> Connection:
        """How to reach the console of the profile ``name``; without one, of
        ``UCLI_PROFILE``, of the ``UCLI_*`` variables that stand in for a
        profile, of the default profile, or of the only one saved."""
        chosen = name or environment.get(ENVIRONMENT_PROFILE)
        site = environment.get(ENVIRONMENT_SITE)
        if ENVIRONMENT_URL in environment:
            if chosen is not None:
                raise ConfigurationError(
                    f"Both a profile and {ENVIRONMENT_URL} are given; choose one."
                )
            return _from_environment(environment, site=site)
        stray = [
            variable
            for variable in (ENVIRONMENT_API_KEY, ENVIRONMENT_CERTIFICATE)
            if variable in environment
        ]
        if stray:
            raise ConfigurationError(
                f"{' and '.join(stray)} stand in for a profile only with "
                f"{ENVIRONMENT_URL}."
            )
        chosen = self.chosen(name, environment)
        profile = self.get(chosen)
        certificate = self.certificate(profile)
        return Connection(
            profile=chosen,
            url=profile.url,
            api_key=self._api_keys(self.config()).get(chosen),
            tls="verify" if certificate is None else Trust(certificate=certificate),
            timeout=profile.timeout or DEFAULT_TIMEOUT,
            site=site or profile.site,
        )

    def _api_keys(self, config: Config) -> ApiKeys:
        return ApiKeys(self.directory, store=config.credentials, keyring=self._keyring)


def _updated(
    config: Config, *, default: str | None, profiles: Mapping[str, SavedProfile]
) -> Config:
    """``config`` with ``default`` and ``profiles`` in place of its own."""
    try:
        return Config(
            default=default,
            credentials=config.credentials,
            output=config.output,
            profiles=profiles,
        )
    except ValidationError:
        raise ConfigurationError(PROFILE_NAME_RULE, code="invalid_name") from None


def _certificate_path(name: str) -> str:
    """Where, in the configuration directory, the profile ``name`` keeps the
    certificate its user accepted."""
    return f"{CERTIFICATES}/{name}.pem"


def _default(config: Config) -> str:
    if config.default is not None:
        return config.default
    if len(config.profiles) == 1:
        return next(iter(config.profiles))
    if not config.profiles:
        raise ConfigurationError(
            f"No profile is saved; add one, or set {ENVIRONMENT_URL} and "
            f"{ENVIRONMENT_API_KEY}.",
            code="no_profile",
        )
    raise ConfigurationError(
        "Several profiles are saved and none is the default; choose one.",
        code="no_profile",
    )


def _from_environment(
    environment: Mapping[str, str], *, site: str | None
) -> Connection:
    key = environment.get(ENVIRONMENT_API_KEY)
    if key is None:
        raise ConfigurationError(
            f"{ENVIRONMENT_URL} needs {ENVIRONMENT_API_KEY} beside it.",
            code="api_key_missing",
        )
    certificate = environment.get(ENVIRONMENT_CERTIFICATE)
    return Connection(
        profile=None,
        url=environment[ENVIRONMENT_URL],
        api_key=SecretStr(key),
        tls="verify"
        if certificate is None
        else Trust(certificate=_certificate(Path(certificate))),
        timeout=DEFAULT_TIMEOUT,
        site=site,
    )


def _certificate(path: Path) -> str:
    text = read_text(path)
    if text is None:
        raise ConfigurationError(f"The certificate file {path} is missing.")
    return text
