"""The file ``create`` opens the editor on: a write model's fields as YAML,
the required ones to fill in, the optional ones commented out, each with its
description above it and what it takes beside it, read from the model's JSON
schema."""

import textwrap
from collections.abc import Iterator, Mapping
from typing import Any

from pydantic import BaseModel

# A JSON schema, as pydantic builds it.
type Schema = Mapping[str, Any]

_FORMATS = {"ipv4": "IPv4 address", "ipv6": "IPv6 address", "uuid": "ID"}
_WIDTH = 79


def template(model: type[BaseModel]) -> str:
    """A YAML file to fill in for ``model``."""
    schema = model.model_json_schema(by_alias=True)
    definitions = schema.get("$defs", {})
    lines = []
    description = schema.get("description")
    if isinstance(description, str):
        lines.extend(f"# {line.strip()}" for line in description.splitlines())
    lines.append("# Fill in the fields; remove the # before an optional one to set it.")
    lines.extend(_fields(schema, definitions, indent=""))
    return "\n".join(lines) + "\n"


def _fields(schema: Schema, definitions: Schema, *, indent: str) -> Iterator[str]:
    properties = schema.get("properties", {})
    required = set(schema.get("required", ()))
    # A constant first: the management type that chose this template.
    ordered = sorted(
        properties.items(),
        key=lambda item: "const" not in _resolved(item[1], definitions),
    )
    for name, given in ordered:
        yield from _description(given, indent=indent)
        field = _resolved(given, definitions)
        const = field.get("const")
        if const is not None:
            yield f"{indent}{name}: {const}"
        elif name in required and "properties" in field:
            yield f"{indent}{name}:"
            yield from _fields(field, definitions, indent=indent + "  ")
        elif name in required:
            yield f"{indent}{name}:  # {_kind(field, definitions)}"
        else:
            yield f"{indent}# {name}:  # optional: {_kind(field, definitions)}"


def _description(schema: Schema, *, indent: str) -> Iterator[str]:
    """A field's description, from its docstring, as comment lines; at the
    top, after a blank line, to set the fields apart."""
    description = schema.get("description")
    if isinstance(description, str):
        if not indent:
            yield ""
        for line in textwrap.wrap(description, width=_WIDTH - len(indent) - 2):
            yield f"{indent}# {line}"


def _resolved(schema: Schema, definitions: Schema) -> Schema:
    """``schema`` with a reference followed, and an optional value's ``null``
    left out."""
    reference = schema.get("$ref")
    if isinstance(reference, str):
        return _resolved(definitions[reference.rpartition("/")[2]], definitions)
    options = schema.get("anyOf")
    if isinstance(options, list):
        present = [option for option in options if option.get("type") != "null"]
        if len(present) == 1:
            return _resolved(present[0], definitions)
    return schema


def _kind(schema: Schema, definitions: Schema) -> str:
    """What a value of ``schema`` is, in a few words."""
    schema = _resolved(schema, definitions)
    match schema:
        case {"enum": list(values)}:
            return "one of " + ", ".join(str(value) for value in values)
        case {"discriminator": {"propertyName": str(key), "mapping": dict(shapes)}}:
            return f"an object whose {key} is one of {', '.join(shapes)}"
        case {"oneOf": list(options)} | {"anyOf": list(options)}:
            return " or ".join(
                _kind(option, definitions)
                for option in options
                if option.get("type") != "null"
            )
        case {"type": "array", "items": items}:
            return f"a list of: {_kind(items, definitions)}"
        case {"type": "object", "title": title}:
            return str(title)
        case {"type": "integer"}:
            return _bounded("an integer", schema)
        case {"type": "boolean"}:
            return "true or false"
        case {"type": "string", "format": str(form)} if form in _FORMATS:
            return f"an {_FORMATS[form]}" if form != "uuid" else "an ID"
        case {"type": "string", "const": const}:
            return f"'{const}'"
        case _:
            return "text"


def _bounded(kind: str, schema: Schema) -> str:
    low, high = schema.get("minimum"), schema.get("maximum")
    if low is not None and high is not None:
        return f"{kind} from {low} to {high}"
    if low is not None:
        return f"{kind} from {low}"
    return kind
