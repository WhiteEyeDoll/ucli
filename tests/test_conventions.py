"""What ruff cannot check of the conventions on models
(docs/conventions.md#pydantic): every model subclasses a shared base, and
only the bases configure pydantic."""

import ast
import importlib
import inspect
from pathlib import Path

from pydantic import BaseModel

import ucli
from tests.support.imports import ucli_modules
from ucli.models import Payload, Record, WriteModel

PACKAGE = Path(ucli.__file__).parent
BASES = (Record, Payload, WriteModel)


def test_every_model_subclasses_a_shared_base() -> None:
    models = [
        member
        for module in map(importlib.import_module, ucli_modules())
        for _, member in inspect.getmembers(module, inspect.isclass)
        if member.__module__ == module.__name__ and issubclass(member, BaseModel)
    ]

    assert models
    assert [model for model in models if not issubclass(model, BASES)] == []


def _configuration(path: Path) -> list[str]:
    """Where ``path`` names pydantic's configuration or its escape hatch."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        match node:
            case (
                ast.Name(id=name)
                | ast.Attribute(attr=name)
                | ast.keyword(arg=name)
                | ast.alias(name=name)
            ):
                if name in {"ConfigDict", "model_config", "arbitrary_types_allowed"}:
                    found.append(f"{path.relative_to(PACKAGE)}:{node.lineno}: {name}")
    return found


def test_only_the_shared_bases_configure_pydantic() -> None:
    found = [
        place
        for path in sorted(PACKAGE.rglob("*.py"))
        if path != PACKAGE / "models.py"
        for place in _configuration(path)
    ]

    assert found == []


def test_the_bases_allow_no_escape_hatch() -> None:
    assert [
        base for base in BASES if base.model_config.get("arbitrary_types_allowed")
    ] == []
