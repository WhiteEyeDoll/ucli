"""What a command reaches outside ucli: the person at the terminal, the
editor, standard input, the environment, the keyring, and the network.

``Runtime.system()`` is the real one; tests pass their own through Typer's
``obj``, so no command test needs a terminal, an editor, or a console.
"""

import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol

import httpx
import typer

from ucli.errors import UcliError
from ucli.profiles.credentials import Keyring, system_keyring
from ucli.profiles.files import config_directory
from ucli.profiles.saved import Profiles
from ucli.transport import PresentedCertificate, presented_certificate

DEFAULT_EDITOR = "vi"


class Terminal(Protocol):
    """The person running a command, if anyone is: prompts go to standard
    error, so standard output holds only what the command prints."""

    def interactive(self) -> bool:
        """Whether someone can answer a prompt or use the editor."""
        ...

    def prompt(self, text: str, *, hidden: bool = False) -> str:
        """Their answer to ``text``; ``hidden`` does not show it as typed."""
        ...

    def confirm(self, text: str) -> bool:
        """Whether they answer yes to ``text``; no unless they say yes."""
        ...

    def edit(self, text: str) -> str:
        """``text`` as they left it in their editor."""
        ...

    def read_input(self) -> str:
        """All of standard input."""
        ...


class CertificateReader(Protocol):
    """``presented_certificate``, or a test's stand-in for it."""

    async def __call__(
        self,
        url: str,
        *,
        timeout: float,  # noqa: ASYNC109 - presented_certificate's
    ) -> PresentedCertificate: ...


class SystemTerminal(Terminal):
    """The process's own standard streams, and the user's editor."""

    def interactive(self) -> bool:
        return sys.stdin.isatty() and sys.stderr.isatty()

    def prompt(self, text: str, *, hidden: bool = False) -> str:
        return typer.prompt(text, hide_input=hidden, err=True)

    def confirm(self, text: str) -> bool:
        return typer.confirm(text, default=False, err=True)

    def edit(self, text: str) -> str:
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or DEFAULT_EDITOR
        with tempfile.TemporaryDirectory(prefix="ucli-") as directory:
            path = Path(directory) / "ucli.yaml"
            path.write_text(text, encoding="utf-8")
            try:
                command = [*shlex.split(editor), str(path)]
                # The user's own editor, as VISUAL or EDITOR names it.
                finished = subprocess.run(command, check=False)  # noqa: S603
            except (OSError, ValueError) as error:
                raise UcliError(
                    f"Could not start the editor ({type(error).__name__}); set "
                    "VISUAL or EDITOR.",
                    code="editor_failed",
                ) from None
            if finished.returncode != 0:
                raise UcliError(
                    f"The editor exited with status {finished.returncode}; "
                    "nothing was changed.",
                    code="cancelled",
                )
            return path.read_text(encoding="utf-8")

    def read_input(self) -> str:
        return sys.stdin.read()


class Runtime:
    """What one run of the CLI reaches outside ucli.

    ``keyring`` finds the system keyring when a command first needs it;
    ``http`` replaces the network for the API, and ``certificates`` for
    reading a console's certificate.
    """

    def __init__(
        self,
        *,
        terminal: Terminal,
        environment: Mapping[str, str],
        keyring: Callable[[], Keyring | None] = system_keyring,
        http: httpx.AsyncBaseTransport | None = None,
        certificates: CertificateReader = presented_certificate,
    ) -> None:
        self.terminal = terminal
        self.environment = environment
        self.http = http
        self.certificates = certificates
        self._keyring = keyring

    @classmethod
    def system(cls) -> Runtime:
        """The real terminal, environment, keyring, and network."""
        return cls(terminal=SystemTerminal(), environment=os.environ)

    def profiles(self) -> Profiles:
        """The profiles saved in the configuration directory."""
        return Profiles(config_directory(), keyring=self._keyring())
