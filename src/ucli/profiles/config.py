"""The configuration file, ``config.yaml``, and the profiles it saves.

```yaml
default: home
profiles:
  home:
    url: https://192.0.2.1
    site: default
    certificate: certificates/home.pem
    timeout: 10
```

A relative ``certificate`` is relative to the configuration directory. The
file is rewritten whole when a profile is saved, so comments in it are lost.
"""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, PositiveFloat, ValidationError

from ucli.errors import ConfigurationError
from ucli.models import ReadOnlyMap, Record, empty_map
from ucli.profiles.files import dump_yaml, parse_yaml, read_text, write_private

CONFIG_FILENAME = "config.yaml"

type ProfileName = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
"""A profile's name: 1 to 64 letters, digits, dots, hyphens, and
underscores, starting with a letter or a digit."""
PROFILE_NAME_RULE = (
    "A profile's name is 1 to 64 letters, digits, dots, hyphens, and "
    "underscores, starting with a letter or a digit."
)

type CredentialStore = Literal["keyring", "file"]
"""Where API keys are kept: the system keyring, or ``credentials.yaml``
beside the configuration, for a machine without a keyring."""

type OutputFormat = Literal["table", "json", "yaml"]
"""How a front end shows results, unless told otherwise."""


class SavedProfile(Record):
    """One console as ``config.yaml`` saves it; its API key is kept apart."""

    url: str
    site: str | None = None
    certificate: str | None = None
    """The certificate the user accepted for the console, as a path; without
    one, the console's certificate is verified against the system's."""
    timeout: PositiveFloat | None = None


class Config(Record):
    """The whole of ``config.yaml``."""

    default: ProfileName | None = None
    credentials: CredentialStore = "keyring"
    output: OutputFormat | None = None
    profiles: ReadOnlyMap[ProfileName, SavedProfile] = Field(default_factory=empty_map)


def config_path(directory: Path) -> Path:
    """Where the configuration file of ``directory`` is."""
    return directory / CONFIG_FILENAME


def load_config(directory: Path) -> Config:
    """The configuration saved in ``directory``; an empty one when it has none."""
    path = config_path(directory)
    text = read_text(path)
    if text is None:
        return Config()
    try:
        # Through JSON, so the strict models read a YAML list or string as
        # they read the API's: YAML has no tuples, paths, or addresses.
        return Config.model_validate_json(json.dumps(parse_yaml(text) or {}))
    except (ValueError, TypeError) as error:
        raise ConfigurationError(f"{path} is not valid: {_problem(error)}") from None


def save_config(directory: Path, config: Config) -> None:
    """Replace the configuration saved in ``directory`` with ``config``."""
    document = config.model_dump(mode="json", exclude_defaults=True)
    write_private(config_path(directory), dump_yaml(document))


def _problem(error: ValueError | TypeError) -> str:
    """What is wrong in a configuration file, without the values it holds."""
    if not isinstance(error, ValidationError):
        return str(error)
    problems = [
        f"{'.'.join(str(part) for part in problem['loc']) or 'the file'}: "
        f"{problem['msg']}"
        for problem in error.errors(include_input=False, include_url=False)
    ]
    return "; ".join(problems) + "."
