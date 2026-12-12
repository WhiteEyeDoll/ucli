"""How a person gives a change at the terminal: a file or standard input,
the editor, and their confirmation before it is sent. What a file holds, and
how it is read, is the application's (``ucli.application.documents``)."""

import difflib
from collections.abc import Callable
from pathlib import Path

import typer

from ucli.application.documents import document_of
from ucli.cli.invocation import Invocation
from ucli.errors import InputError, UcliError
from ucli.models import WriteModel

STANDARD_INPUT = "-"

_NOTE = "# ucli: "


def read_file(invocation: Invocation, path: str) -> str:
    """The text of the file ``path``, or of standard input for ``-``."""
    if path == STANDARD_INPUT:
        return invocation.runtime.terminal.read_input()
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise InputError(f"Cannot read {path} ({type(error).__name__}).") from None


def edited[W: WriteModel](
    invocation: Invocation, text: str, read: Callable[[dict[str, object]], W]
) -> W:
    """What the user makes of ``text`` in the editor, as ``read`` parses it.

    A mistake reopens the editor with the problem at the top; an emptied or
    unchanged file cancels.
    """
    original = document_of(text)
    while True:
        text = invocation.runtime.terminal.edit(text)
        try:
            document = document_of(text)
            if document is None or document == original:
                raise UcliError("Nothing was changed.", code="cancelled")
            return read(document)
        except InputError as error:
            text = _noted(text, error.message)


def _noted(text: str, problem: str) -> str:
    """``text`` with ``problem`` at its top, in place of an earlier one."""
    kept = [line for line in text.splitlines() if not line.startswith(_NOTE)]
    notes = [f"{_NOTE}{line}" for line in problem.splitlines()]
    return "\n".join([*notes, *kept]) + "\n"


def difference(before: str, after: str) -> str:
    """What changes from the text ``before`` to ``after``, as a diff."""
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile="now",
            tofile="after",
        )
    )


def require_confirmation(invocation: Invocation, *, no_confirm: bool) -> None:
    """Refuse a change, before anything is sent, that nobody is there to
    confirm, unless ``--no-confirm`` says not to ask."""
    if not no_confirm and not invocation.runtime.terminal.interactive():
        raise InputError(
            "Nobody is at a terminal to confirm the change; give --no-confirm to "
            "make it without asking.",
            code="confirmation_required",
        )


def confirm(invocation: Invocation, shown: str, *, no_confirm: bool) -> None:
    """Show ``shown``, what a change will do, and go on only if the user
    applies it, or ``--no-confirm`` says not to ask."""
    if _asking(invocation, shown, no_confirm=no_confirm) and not (
        invocation.runtime.terminal.confirm("Apply")
    ):
        raise UcliError("Nothing was changed.", code="cancelled")


def confirm_by_typing(
    invocation: Invocation, shown: str, *, asked: str, expected: str, no_confirm: bool
) -> None:
    """Show ``shown``, what a change that cannot be undone will do, and go
    on only if the user, ``asked``, types ``expected``, such as the item's
    name, or ``--no-confirm`` says not to ask."""
    if _asking(invocation, shown, no_confirm=no_confirm) and (
        invocation.runtime.terminal.prompt(asked) != expected
    ):
        raise UcliError("That did not match; nothing was changed.", code="cancelled")


def _asking(invocation: Invocation, shown: str, *, no_confirm: bool) -> bool:
    """Show ``shown``; whether the user is still to be asked: not under
    ``--no-confirm``, and never when nobody is there."""
    typer.echo(shown, err=True, nl=not shown.endswith("\n"))
    require_confirmation(invocation, no_confirm=no_confirm)
    return not no_confirm
