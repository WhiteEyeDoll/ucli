"""Golden files of what a command shows its user, kept by syrupy.

A snapshot is not a freeze: it makes every visible change show up in review.
Rerun with ``pytest --snapshot-update`` to rewrite the files and delete the
ones no test uses any more, then read the diff and say in the commit message
why the output changed. A run without it fails on a changed, missing, or
unused snapshot.
"""

from syrupy.extensions.single_file import SingleFileSnapshotExtension, WriteMode
from typer.testing import Result


class TextSnapshot(SingleFileSnapshotExtension):
    """One snapshot per file, as UTF-8 text, such as a command's output."""

    _write_mode = WriteMode.TEXT
    file_extension = "txt"


def render_result(result: Result) -> str:
    """The exit code, stdout, and stderr of one invocation as snapshot text.

    Trailing spaces are dropped, and empty streams leave no blank line, so the
    files pass ``git diff --check``; Rich pads table cells and help panels
    with spaces a user never sees.
    """
    sections = [
        f"exit code: {result.exit_code}",
        "--- stdout ---",
        *(line.rstrip() for line in result.stdout.rstrip("\n").splitlines()),
        "--- stderr ---",
        *(line.rstrip() for line in result.stderr.rstrip("\n").splitlines()),
    ]
    return "\n".join(sections) + "\n"
