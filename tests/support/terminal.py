"""A scripted person at a terminal, typed as what the CLI's runtime uses."""

from collections.abc import Callable

from ucli.cli.runtime import Terminal

type Edit = str | Callable[[str], str]


class ScriptedTerminal(Terminal):
    """Answers prompts, confirmations, and the editor from scripts, in order,
    and records what was asked; with ``interactive`` false, nobody is there.

    An edit is the file's new text, or a function of the text it was given.
    """

    def __init__(
        self,
        *,
        interactive: bool = True,
        answers: list[str] | None = None,
        confirmations: list[bool] | None = None,
        edits: list[Edit] | None = None,
        stdin: str = "",
    ) -> None:
        self.is_interactive = interactive
        self.answers = answers or []
        self.confirmations = confirmations or []
        self.edits = edits or []
        self.stdin = stdin
        self.asked: list[str] = []
        self.edited: list[str] = []

    def interactive(self) -> bool:
        return self.is_interactive

    def prompt(self, text: str, *, hidden: bool = False) -> str:
        self._check()
        self.asked.append(f"{text} (hidden)" if hidden else text)
        return self.answers.pop(0)

    def confirm(self, text: str) -> bool:
        self._check()
        self.asked.append(text)
        return self.confirmations.pop(0)

    def edit(self, text: str) -> str:
        self._check()
        self.edited.append(text)
        change = self.edits.pop(0)
        return change if isinstance(change, str) else change(text)

    def read_input(self) -> str:
        return self.stdin

    def _check(self) -> None:
        if not self.is_interactive:
            raise AssertionError("The CLI asked with nobody at the terminal.")
