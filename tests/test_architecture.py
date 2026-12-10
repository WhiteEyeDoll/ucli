"""Which of ucli's packages may import which, read from the package's source.

The rules hold for imports inside functions too, which a fresh import never
runs.
"""

from pathlib import Path

import ucli
from tests.support.imports import dynamic_imports, imports_in, reaching, within

# The packages a person uses ucli through. Every other package and top-level
# module of ucli is library code, which a front end builds on and which never
# imports one; a new front end, such as a TUI, is listed here.
FRONT_ENDS = ("ucli.cli",)
# What starts a front end: ``python -m ucli`` runs the CLI.
LAUNCHERS = ("ucli.__main__",)
# What only a front end draws or parses a command line with.
TERMINAL_LIBRARIES = ("typer", "click", "rich")
# What opens a console: only the application layer, which every front end
# reaches consoles through, uses it.
OPENING = ("ucli.client",)

# The package's source, and the import root its modules resolve from.
PACKAGE = Path(ucli.__file__).parent
ROOT = PACKAGE.parent


def _library_imports():
    return [
        entry
        for entry in imports_in(PACKAGE, base=ROOT)
        if not within(entry.importer, (*FRONT_ENDS, *LAUNCHERS))
    ]


def test_no_library_module_imports_a_front_end():
    assert reaching(_library_imports(), FRONT_ENDS) == []


def test_no_library_module_imports_a_terminal_library():
    assert reaching(_library_imports(), TERMINAL_LIBRARIES) == []


def test_no_front_end_opens_a_console_itself():
    front_end_imports = [
        entry
        for entry in imports_in(PACKAGE, base=ROOT)
        if within(entry.importer, FRONT_ENDS)
    ]

    assert reaching(front_end_imports, OPENING) == []


def test_no_module_imports_a_module_by_a_computed_name():
    # A computed name hides an import from every boundary check above.
    assert dynamic_imports(PACKAGE, base=ROOT) == []
