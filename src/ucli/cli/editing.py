"""Reading a resource as a person writes it: from a file, field by field
with ``--set``, or in the editor; and confirming a change before it is sent.

A file holds the API's shape, under its wire names, in YAML or JSON, which is
YAML too. Fields the console keeps itself, such as ``id``, are ignored, so
what ``get -o yaml`` prints can be read back.
"""

import difflib
import json
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path

import typer
from pydantic import TypeAdapter, ValidationError

from ucli.cli.invocation import Invocation
from ucli.cli.output import document
from ucli.errors import InputError, UcliError
from ucli.models import WriteModel, problems
from ucli.profiles.files import dump_yaml, parse_yaml

STANDARD_INPUT = "-"

_NOTE = "# ucli: "
_SHOWN = 10
"""The most problems shown of a file."""


def read_file(invocation: Invocation, path: str) -> str:
    """The text of the file ``path``, or of standard input for ``-``."""
    if path == STANDARD_INPUT:
        return invocation.runtime.terminal.read_input()
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise InputError(f"Cannot read {path} ({type(error).__name__}).") from None


def document_of(text: str) -> dict[str, object] | None:
    """The mapping ``text`` holds as YAML or JSON; None for an empty file."""
    try:
        parsed = parse_yaml(text)
    except ValueError as error:
        raise InputError(str(error)) from None
    if parsed is None:
        return None
    if not isinstance(parsed, dict):
        raise InputError("The file must hold a mapping of fields.")
    return parsed


def parsed[W: WriteModel](
    document: Mapping[str, object],
    model: TypeAdapter[W],
    *,
    ignored: Collection[str],
) -> W:
    """``document`` as ``model``, without the fields in ``ignored``, which
    the console keeps itself."""
    kept = {key: value for key, value in document.items() if key not in ignored}
    try:
        # Through JSON, as the API's own answers are read: YAML has no
        # addresses or IDs, only the strings that hold them.
        return model.validate_json(json.dumps(kept))
    except TypeError as error:
        raise InputError(f"The file holds a value JSON cannot: {error}.") from None
    except ValidationError as error:
        shown = problems(error, whole="the file", explained=True, most=_SHOWN)
        raise InputError("\n".join(shown)) from None


def with_settings(
    document: Mapping[str, object], settings: Sequence[str]
) -> dict[str, object]:
    """``document`` with each ``FIELD=VALUE`` of ``settings`` set; a dotted
    field reaches into a mapping, and a value is read as YAML, so ``30`` is a
    number and ``null`` removes the field."""
    changed = json.loads(json.dumps(document))
    for setting in settings:
        path, equals, text = setting.partition("=")
        if not equals or not path:
            raise InputError(f"--set takes FIELD=VALUE, not '{setting}'.")
        try:
            value = parse_yaml(text)
        except ValueError as error:
            raise InputError(f"The value of {path}: {error}") from None
        _set(changed, path.split("."), value)
    return changed


def _set(document: dict[str, object], path: list[str], value: object) -> None:
    *parents, last = path
    for part in parents:
        inner = document.setdefault(part, {})
        if not isinstance(inner, dict):
            raise InputError(f"{'.'.join(path)}: {part} is not a mapping.")
        document = inner
    if value is None:
        document.pop(last, None)
    else:
        document[last] = value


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


def as_yaml(model: WriteModel) -> str:
    """``model`` as a file holds it."""
    return dump_yaml(document(model))


def difference(before: WriteModel, after: WriteModel) -> str:
    """What changes from ``before`` to ``after``, as a diff of their YAML."""
    return "".join(
        difflib.unified_diff(
            as_yaml(before).splitlines(keepends=True),
            as_yaml(after).splitlines(keepends=True),
            fromfile="now",
            tofile="after",
        )
    )


def require_confirmation(invocation: Invocation, *, yes: bool) -> None:
    """Refuse a change, before anything is sent, that nobody is there to
    confirm and ``--yes`` did not confirm in advance."""
    if not yes and not invocation.runtime.terminal.interactive():
        raise InputError(
            "Nobody is at a terminal to confirm the change; give --yes to "
            "confirm it in advance.",
            code="confirmation_required",
        )


def confirm(invocation: Invocation, shown: str, *, yes: bool) -> None:
    """Show ``shown``, what a change will do, and go on only if the user
    applies it, or ``--yes`` did in advance."""
    typer.echo(shown, err=True, nl=not shown.endswith("\n"))
    if yes:
        return
    require_confirmation(invocation, yes=yes)
    if not invocation.runtime.terminal.confirm("Apply"):
        raise UcliError("Nothing was changed.", code="cancelled")
