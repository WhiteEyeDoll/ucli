"""Tables and documents, and the templates ``create`` fills in."""

from typing import Annotated, Literal

import pytest
from pydantic import Field

from ucli.cli.output import Fields, Table, flatten, render, text
from ucli.cli.templates import template
from ucli.models import Settings, WriteModel


@pytest.mark.parametrize(
    ("value", "shown"),
    [(None, ""), (True, "true"), (False, "false"), ([1, "a"], "1, a"), (3, "3")],
)
def test_a_cell_shows_values_as_files_write_them(value: object, shown: str):
    assert text(value) == shown


def test_a_document_flattens_to_dotted_paths():
    shown = flatten(
        {
            "name": "iot",
            "dhcp": {"servers": ["192.0.2.1", "192.0.2.2"]},
            "ranges": [{"start": 1}, {"start": 2}],
            "features": {"accessPoint": {}},
        }
    )
    assert shown.rows == (
        ("name", "iot"),
        ("dhcp.servers", "192.0.2.1, 192.0.2.2"),
        ("ranges[0].start", "1"),
        ("ranges[1].start", "2"),
        ("features.accessPoint", ""),
    )
    assert flatten({}).rows == ()


def test_tables_align_their_columns():
    table = Table(columns=("A", "LONGER"), rows=(("long value", "x"),))
    assert render(table) == "A           LONGER\nlong value  x"
    assert render(Fields(rows=())) == ""


class Inner(Settings):
    """A part."""

    count: int = Field(ge=1)
    """How many."""


class Square(Settings):
    shape: Literal["SQUARE"]


class Circle(Settings):
    shape: Literal["CIRCLE"]


class Sample(WriteModel):
    """A sample
    over two lines."""

    kind: Literal["ONE"] = "ONE"
    choice: Literal["A", "B"]
    """Which one."""
    count: Annotated[int, Field(ge=0)]
    plain: int
    address: str | None = None
    """Where the sample is kept, which a description long enough to need two
    lines says."""
    inner: Inner
    parts: tuple[Inner, ...] | None = None
    flag: bool | None = None
    either: int | str | None = None
    figure: Annotated[Square | Circle, Field(discriminator="shape")] | None = None


def test_a_template_lists_required_fields_and_comments_out_the_rest():
    # A description wraps at 79 columns, and sets a top-level field apart.
    assert template(Sample) == (
        "# A sample\n"
        "# over two lines.\n"
        "# Fill in the fields; remove the # before an optional one to set it.\n"
        "kind: ONE\n"
        "\n"
        "# Which one.\n"
        "choice:  # one of A, B\n"
        "count:  # an integer from 0\n"
        "plain:  # an integer\n"
        "\n"
        "# Where the sample is kept, which a description long enough to need two"
        " lines\n"
        "# says.\n"
        "# address:  # optional: text\n"
        "inner:\n"
        "  # How many.\n"
        "  count:  # an integer from 1\n"
        "# parts:  # optional: a list of: Inner\n"
        "# flag:  # optional: true or false\n"
        "# either:  # optional: an integer or text\n"
        "# figure:  # optional: an object whose shape is one of CIRCLE, SQUARE\n"
    )
