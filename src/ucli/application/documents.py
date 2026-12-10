"""A resource as a file holds it, and as a person changes one.

A file holds the API's shape, under its wire names, in YAML or JSON, which is
YAML too, as JSON and YAML output print it, so what a front end prints can be
read back. Fields the console keeps itself, such as ``id``, are ignored when
a file is read for a write.
"""

import json
from collections.abc import Collection, Mapping, Sequence
from typing import Literal, get_args, get_origin

from pydantic import BaseModel, TypeAdapter, ValidationError

from ucli.application.files import dump_yaml, parse_yaml
from ucli.errors import InputError
from ucli.models import WriteModel, problems

_SHOWN = 10
"""The most problems shown of a file."""


def document(model: BaseModel) -> dict[str, object]:
    """``model`` as a file, JSON, and YAML hold it: wire names, absent fields
    left out, and a field with one possible value, such as a network's
    ``management``, first, since it decides the others."""
    wire = model.model_dump(mode="json", exclude_none=True)
    fixed = {
        field.alias or name
        for name, field in type(model).model_fields.items()
        if get_origin(field.annotation) is Literal
        and len(get_args(field.annotation)) == 1
    }
    return {key: wire[key] for key in wire if key in fixed} | {
        key: wire[key] for key in wire if key not in fixed
    }


def as_yaml(model: BaseModel) -> str:
    """``model`` as a YAML file holds it."""
    return dump_yaml(document(model))


def document_of(text: str) -> dict[str, object] | None:
    """The mapping ``text`` holds as YAML or JSON; None for an empty file."""
    try:
        found = parse_yaml(text)
    except ValueError as error:
        raise InputError(str(error)) from None
    if found is None:
        return None
    if not isinstance(found, dict):
        raise InputError("The file must hold a mapping of fields.")
    return found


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
            raise InputError(f"A change is FIELD=VALUE, not '{setting}'.")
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
