"""Every module imports as the first import of a process, so no import cycle
depends on which module a library user happens to import first."""

from tests.support.imports import ucli_modules
from tests.support.process import run_python

# Forgets every ucli module before each import, so each one starts the chain.
_IMPORT_EACH_FIRST = """
import importlib, sys
failed = []
for name in sys.argv[1:]:
    for loaded in [m for m in sys.modules if m.split(".")[0] == "ucli"]:
        del sys.modules[loaded]
    try:
        importlib.import_module(name)
    except Exception as error:
        failed.append(f"{name}: {type(error).__name__}")
print("\\n".join(failed))
"""


def test_every_module_imports_first_in_a_fresh_process():
    modules = ucli_modules()
    # Modules of nested packages are found too.
    assert "ucli.cli.main" in modules
    result = run_python("-c", _IMPORT_EACH_FIRST, *modules, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""
