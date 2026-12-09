"""Saving profiles, keeping their API keys, and choosing the connection a
command uses: a saved profile or the environment."""

from pathlib import Path

import pytest
from keyring.backends import SecretService
from keyring.backends.chainer import ChainerBackend
from pydantic import SecretStr

from tests.support.fake_api import API_KEY, URL
from tests.support.keyring import MemoryKeyring
from ucli.errors import ConfigurationError
from ucli.profiles.config import Config, SavedProfile, load_config, save_config
from ucli.profiles.credentials import KEYRING_SERVICE, system_keyring
from ucli.profiles.saved import Connection, NewProfile, Profiles
from ucli.transport import DEFAULT_TIMEOUT, Trust

PEM = "-----BEGIN CERTIFICATE-----\nnot checked here\n-----END CERTIFICATE-----\n"


@pytest.fixture
def secrets() -> MemoryKeyring:
    return MemoryKeyring()


@pytest.fixture
def profiles(private_configuration: Path, secrets: MemoryKeyring) -> Profiles:
    return Profiles(private_configuration, keyring=secrets)


def new(**changes: object) -> NewProfile:
    return NewProfile.model_validate(
        {"url": URL, "api_key": SecretStr(API_KEY), **changes}
    )


def set_credentials_to_file(profiles: Profiles) -> None:
    save_config(profiles.directory, Config(credentials="file"))


def test_a_profile_is_saved_without_its_key(profiles: Profiles, secrets: MemoryKeyring):
    profiles.add("home", new(site="default", timeout=10))
    text = (profiles.directory / "config.yaml").read_text()
    assert text == (
        f"default: home\nprofiles:\n  home:\n    url: {URL}\n    site: default\n"
        "    timeout: 10.0\n"
    )
    assert secrets.secrets == {(KEYRING_SERVICE, "home"): API_KEY}


def test_only_the_first_profile_becomes_the_default(profiles: Profiles):
    profiles.add("home", new())
    profiles.add("lab", new())
    assert profiles.config().default == "home"
    profiles.set_default("lab")
    assert profiles.config().default == "lab"


def test_an_accepted_certificate_is_kept_beside_the_configuration(
    profiles: Profiles,
):
    profiles.add("home", new(certificate=PEM))
    assert profiles.get("home").certificate == "certificates/home.pem"
    connection = profiles.connection("home", {})
    assert connection.tls == Trust(certificate=PEM)


def test_a_profile_is_connected_as_saved(profiles: Profiles):
    profiles.add("home", new(site="default", timeout=10))
    assert profiles.connection(None, {}) == Connection(
        profile="home",
        url=URL,
        api_key=SecretStr(API_KEY),
        tls="verify",
        timeout=10,
        site="default",
    )


def test_a_profile_without_a_timeout_gets_the_default(profiles: Profiles):
    profiles.add("home", new())
    assert profiles.connection(None, {}).timeout == DEFAULT_TIMEOUT


@pytest.mark.parametrize("name", ["", "-leading", "has space", "a/b", "x" * 65])
def test_a_name_that_could_not_name_a_file_is_refused_before_any_write(
    profiles: Profiles, secrets: MemoryKeyring, name: str
):
    with pytest.raises(ConfigurationError) as raised:
        profiles.add(name, new(certificate=PEM))
    assert raised.value.code == "invalid_name"
    assert not profiles.directory.exists()
    assert secrets.secrets == {}


def test_a_name_is_saved_once(profiles: Profiles):
    profiles.add("home", new())
    with pytest.raises(ConfigurationError) as raised:
        profiles.add("home", new())
    assert raised.value.code == "profile_exists"


def test_removing_a_profile_forgets_its_key_and_certificate(
    profiles: Profiles, secrets: MemoryKeyring
):
    profiles.add("home", new(certificate=PEM))
    profiles.add("lab", new())
    profiles.remove("home")
    config = profiles.config()
    assert list(config.profiles) == ["lab"]
    assert config.default is None
    assert secrets.secrets == {(KEYRING_SERVICE, "lab"): API_KEY}
    assert not (profiles.directory / "certificates" / "home.pem").exists()


def test_removing_keeps_a_certificate_the_user_named(profiles: Profiles):
    own = profiles.directory / "mine.pem"
    profiles.directory.mkdir(parents=True)
    own.write_text(PEM)
    save_config(
        profiles.directory,
        Config(profiles={"home": SavedProfile(url=URL, certificate=str(own))}),
    )
    profiles.remove("home")
    assert own.exists()


def test_removing_a_profile_keeps_another_default(profiles: Profiles):
    profiles.add("home", new())
    profiles.add("lab", new())
    profiles.remove("lab")
    assert profiles.config().default == "home"


@pytest.mark.parametrize("operation", ["get", "remove", "set_default"])
def test_an_unknown_profile_is_refused(profiles: Profiles, operation: str):
    with pytest.raises(ConfigurationError) as raised:
        getattr(profiles, operation)("missing")
    assert raised.value.code == "profile_not_found"


def test_the_only_profile_is_used_without_a_default(profiles: Profiles):
    profiles.add("lab", new())
    save_config(profiles.directory, Config(profiles={"lab": SavedProfile(url=URL)}))
    assert profiles.connection(None, {}).profile == "lab"


def test_several_profiles_without_a_default_are_refused(profiles: Profiles):
    save_config(
        profiles.directory,
        Config(profiles={"a": SavedProfile(url=URL), "b": SavedProfile(url=URL)}),
    )
    with pytest.raises(ConfigurationError, match="none is the default") as raised:
        profiles.connection(None, {})
    assert raised.value.code == "no_profile"


def test_no_profile_and_no_environment_is_refused(profiles: Profiles):
    with pytest.raises(ConfigurationError, match="UCLI_URL") as raised:
        profiles.connection(None, {})
    assert raised.value.code == "no_profile"


def test_ucli_profile_chooses_one(profiles: Profiles):
    profiles.add("home", new())
    profiles.add("lab", new())
    assert profiles.connection(None, {"UCLI_PROFILE": "lab"}).profile == "lab"
    assert profiles.connection("home", {"UCLI_PROFILE": "lab"}).profile == "home"


def test_ucli_site_overrides_a_profiles_site(profiles: Profiles):
    profiles.add("home", new(site="default"))
    assert profiles.connection(None, {"UCLI_SITE": "lab"}).site == "lab"


def test_the_environment_stands_in_for_a_profile(profiles: Profiles, tmp_path: Path):
    certificate = tmp_path / "console.pem"
    certificate.write_text(PEM)
    environment = {
        "UCLI_URL": URL,
        "UCLI_API_KEY": API_KEY,
        "UCLI_SITE": "default",
        "UCLI_CERTIFICATE": str(certificate),
    }
    assert profiles.connection(None, environment) == Connection(
        profile=None,
        url=URL,
        api_key=SecretStr(API_KEY),
        tls=Trust(certificate=PEM),
        timeout=DEFAULT_TIMEOUT,
        site="default",
    )


def test_the_environment_verifies_without_a_certificate(profiles: Profiles):
    environment = {"UCLI_URL": URL, "UCLI_API_KEY": API_KEY}
    assert profiles.connection(None, environment).tls == "verify"


@pytest.mark.parametrize(
    ("name", "environment", "message"),
    [
        ("home", {"UCLI_URL": URL}, "choose one"),
        (None, {"UCLI_PROFILE": "home", "UCLI_URL": URL}, "choose one"),
        (None, {"UCLI_URL": URL}, "needs UCLI_API_KEY"),
        (None, {"UCLI_API_KEY": API_KEY}, "UCLI_API_KEY stand in"),
        (
            None,
            {
                "UCLI_URL": URL,
                "UCLI_API_KEY": API_KEY,
                "UCLI_CERTIFICATE": "/nonexistent.pem",
            },
            "is missing",
        ),
    ],
)
def test_an_environment_that_does_not_add_up_is_refused(
    profiles: Profiles, name: str | None, environment: dict[str, str], message: str
):
    with pytest.raises(ConfigurationError, match=message):
        profiles.connection(name, environment)


def test_a_connection_makes_a_client(profiles: Profiles):
    profiles.add("home", new())
    client = profiles.connection(None, {}).client()
    assert client.sites is not None


def test_a_connection_never_shows_its_key(profiles: Profiles):
    profiles.add("home", new())
    assert API_KEY not in repr(profiles.connection(None, {}))


class TestFileCredentials:
    """``credentials: file`` keeps keys in ``credentials.yaml``."""

    def test_a_key_is_kept_in_a_private_file(
        self, profiles: Profiles, secrets: MemoryKeyring
    ):
        set_credentials_to_file(profiles)
        profiles.add("home", new())
        path = profiles.directory / "credentials.yaml"
        assert path.read_text() == f"api_keys:\n  home: {API_KEY}\n"
        assert path.stat().st_mode & 0o777 == 0o600
        assert secrets.secrets == {}
        assert profiles.connection(None, {}).api_key == SecretStr(API_KEY)

    def test_removing_a_profile_removes_its_key(self, profiles: Profiles):
        set_credentials_to_file(profiles)
        profiles.add("home", new())
        profiles.add("lab", new())
        profiles.remove("home")
        path = profiles.directory / "credentials.yaml"
        assert path.read_text() == f"api_keys:\n  lab: {API_KEY}\n"

    def test_a_file_others_can_read_is_refused(self, profiles: Profiles):
        set_credentials_to_file(profiles)
        profiles.add("home", new())
        (profiles.directory / "credentials.yaml").chmod(0o640)
        with pytest.raises(ConfigurationError) as raised:
            profiles.connection(None, {})
        assert raised.value.code == "unsafe_file"

    def test_a_broken_file_is_refused_without_its_content(self, profiles: Profiles):
        set_credentials_to_file(profiles)
        path = profiles.directory / "credentials.yaml"
        path.write_text(f"api_keys: [{API_KEY}\n")
        path.chmod(0o600)
        with pytest.raises(ConfigurationError) as raised:
            profiles.connection("home", {})
        assert API_KEY not in str(raised.value)


def assert_hidden(error: ConfigurationError) -> None:
    assert error.code == "keyring_failed"
    assert API_KEY not in str(error)
    assert error.__cause__ is None
    assert error.__suppress_context__


class TestKeyring:
    def test_a_missing_key_is_refused(self, profiles: Profiles, secrets: MemoryKeyring):
        profiles.add("home", new())
        secrets.secrets.clear()
        with pytest.raises(ConfigurationError) as raised:
            profiles.connection(None, {})
        assert raised.value.code == "api_key_missing"

    def test_without_a_keyring_saving_is_refused(self, private_configuration: Path):
        profiles = Profiles(private_configuration, keyring=None)
        with pytest.raises(ConfigurationError, match="credentials: file") as raised:
            profiles.add("home", new())
        assert raised.value.code == "keyring_unavailable"

    def test_a_failing_keyring_never_shows_its_error_on_saving(
        self, profiles: Profiles, secrets: MemoryKeyring
    ):
        secrets.failing = True
        with pytest.raises(ConfigurationError) as raised:
            profiles.add("home", new())
        assert_hidden(raised.value)

    def test_a_failing_keyring_never_shows_its_error_on_reading(
        self, profiles: Profiles, secrets: MemoryKeyring
    ):
        profiles.add("home", new())
        secrets.failing = True
        with pytest.raises(ConfigurationError) as raised:
            profiles.connection(None, {})
        assert_hidden(raised.value)

    def test_removing_survives_a_failing_keyring(
        self, profiles: Profiles, secrets: MemoryKeyring
    ):
        profiles.add("home", new())
        secrets.failing = True
        profiles.remove("home")
        assert profiles.config().profiles == {}

    def test_the_suites_keyring_is_not_one(self):
        assert system_keyring() is None

    def test_a_keyring_that_cannot_be_found_is_none(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        def broken() -> None:
            raise RuntimeError

        monkeypatch.setattr("keyring.get_keyring", broken)
        assert system_keyring() is None

    def test_an_encrypted_keyring_is_one(self, monkeypatch: pytest.MonkeyPatch):
        secure = SecretService.Keyring.__new__(SecretService.Keyring)
        chain = ChainerBackend.__new__(ChainerBackend)
        monkeypatch.setattr(ChainerBackend, "backends", [secure])
        monkeypatch.setattr("keyring.get_keyring", lambda: chain)
        assert system_keyring() is chain


class TestConfigFile:
    def test_an_empty_file_is_an_empty_configuration(self, profiles: Profiles):
        profiles.directory.mkdir(parents=True)
        (profiles.directory / "config.yaml").write_text("")
        assert load_config(profiles.directory) == Config()

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("unknown: 1\n", "unknown: Extra inputs are not permitted"),
            ("profiles:\n  home:\n    url: 1\n", "profiles.home.url"),
            ("profiles:\n  home:\n    url: x\n    timeout: 0\n", "greater than 0"),
            ("output: html\n", "output"),
            ("- a list\n", "the file"),
            ("when: 2026-01-01\n", "not JSON serializable"),
            ("a: [\n", "Not valid YAML"),
        ],
    )
    def test_a_wrong_file_says_what_is_wrong(
        self, profiles: Profiles, text: str, message: str
    ):
        profiles.directory.mkdir(parents=True)
        (profiles.directory / "config.yaml").write_text(text)
        with pytest.raises(ConfigurationError, match=message) as raised:
            profiles.config()
        assert raised.value.code == "invalid_configuration"
