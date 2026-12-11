"""What a command prints: a table for people, or JSON or YAML for scripts.

Tables are chosen columns, laid out the same at a terminal and in a pipe,
and are not a contract. JSON and YAML hold the API's own shapes, under its
wire names, as a file holds them (``ucli.application.documents``), and are.
"""

import json
from collections.abc import Iterator, Mapping, Sequence

import typer

from ucli.application.config import OutputFormat
from ucli.application.files import dump_yaml
from ucli.models import Record

_GAP = "  "


class Table(Record):
    """Rows under column headings."""

    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


class Fields(Record):
    """One thing's fields, a label and a value to a line."""

    rows: tuple[tuple[str, str], ...]


type View = Table | Fields


def show(output: OutputFormat, data: object, *views: View) -> None:
    """Print ``data`` as JSON or YAML, or ``views`` as a table, one after
    another."""
    match output:
        case "json":
            typer.echo(json.dumps(data, indent=2, ensure_ascii=False))
        case "yaml":
            typer.echo(dump_yaml(data), nl=False)
        case "table":
            typer.echo("\n\n".join(render(view) for view in views))


def text(value: object) -> str:
    """A value as a table cell shows it."""
    match value:
        case None:
            return ""
        case bool():
            return "true" if value else "false"
        case list() | tuple():
            return ", ".join(text(item) for item in value)
        case _:
            return str(value)


def counted(number: int, noun: str) -> str:
    """How many of ``noun`` there are, in words, such as ``2 networks``."""
    return f"{number} {noun}{'' if number == 1 else 's'}"


def flatten(data: object) -> Fields:
    """Every field of ``data``, a document, as a dotted path to its value."""
    return Fields(rows=tuple(_paths(data, "")))


def _paths(value: object, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, Mapping):
        if not value and path:
            # Present, but holding nothing, such as an access point's feature.
            yield path, ""
        for key, item in value.items():
            yield from _paths(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, Sequence) and not isinstance(value, str):
        if any(isinstance(item, Mapping) for item in value):
            for index, item in enumerate(value):
                yield from _paths(item, f"{path}[{index}]")
        else:
            yield path, text(value)
    else:
        yield path, text(value)


def render(view: View) -> str:
    """``view`` as lines of aligned text."""
    match view:
        case Table(columns=columns, rows=rows):
            return _aligned([columns, *rows])
        case Fields(rows=rows):
            return _aligned(rows)


def _aligned(rows: Sequence[Sequence[str]]) -> str:
    if not rows:
        return ""
    widths = [max(len(row[index]) for row in rows) for index in range(len(rows[0]))]
    return "\n".join(
        _GAP.join(
            cell.ljust(width) for cell, width in zip(row, widths, strict=True)
        ).rstrip()
        for row in rows
    )
