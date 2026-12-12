"""Filter expressions in the API's own syntax, as one typed tree.

An expression is built in Python (``field("vlanId").ge(100)``, combined with
``&``, ``|``, and ``~``) or parsed from the API's text
(``parse("and(enabled.eq(true), vlanId.ge(100))")``), checked against what a
resource can be filtered by, and rendered back to text in one place, which
owns the quoting. The syntax is the API's: https://developer.ui.com/network/
v11.1.61/filtering.

A property that holds a set, such as a device's ``features``, is compared
with the set functions, which take its values as arguments:
``features.containsAny('switching', 'gateway')``. The reference also shows a
set literal in brackets, ``[1, 2]``, which the test server refuses as a
function's argument, so ucli does too.
"""

import re
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, NoReturn
from uuid import UUID

from ucli.errors import FilterError
from ucli.models import Record

type FilterValue = bool | int | Decimal | str | UUID | datetime | date
type FilterFunction = Literal[
    "isNull",
    "isNotNull",
    "eq",
    "ne",
    "gt",
    "ge",
    "lt",
    "le",
    "like",
    "in",
    "notIn",
    "isEmpty",
    "contains",
    "containsAny",
    "containsAll",
    "containsExactly",
]
type ValueType = Literal["STRING", "INTEGER", "DECIMAL", "TIMESTAMP", "BOOLEAN", "UUID"]
type SetType = Literal["SET(STRING)", "SET(INTEGER)", "SET(DECIMAL)", "SET(UUID)"]
type PropertyType = ValueType | SetType

# The functions an endpoint's table most often allows together, for writing
# its declaration; a row the groups do not fit lists its functions itself.
SAME: frozenset[FilterFunction] = frozenset({"eq", "ne"})
"""Equal to a value, or not, as a boolean can be."""
EQUALITY: frozenset[FilterFunction] = frozenset({"eq", "ne", "in", "notIn"})
"""Equal to, or one of, given values."""
ORDER: frozenset[FilterFunction] = frozenset({"gt", "ge", "lt", "le"})
"""Greater or less than a value."""
PRESENCE: frozenset[FilterFunction] = frozenset({"isNull", "isNotNull"})
"""Absent or present."""
LIKE: frozenset[FilterFunction] = frozenset({"like"})
"""Matching a pattern."""
MEMBERSHIP: frozenset[FilterFunction] = frozenset(
    {"contains", "containsAny", "containsAll", "containsExactly"}
)
"""A set holding a value, any or all of some values, or exactly them."""
EMPTINESS: frozenset[FilterFunction] = frozenset({"isEmpty"})
"""A set holding nothing."""

# How many arguments each function takes: (fewest, most), None for no limit.
_ARITY: dict[FilterFunction, tuple[int, int | None]] = {
    "isNull": (0, 0),
    "isNotNull": (0, 0),
    "eq": (1, 1),
    "ne": (1, 1),
    "gt": (1, 1),
    "ge": (1, 1),
    "lt": (1, 1),
    "le": (1, 1),
    "like": (1, 1),
    "in": (1, None),
    "notIn": (1, None),
    "isEmpty": (0, 0),
    "contains": (1, 1),
    "containsAny": (1, None),
    "containsAll": (1, None),
    "containsExactly": (1, None),
}


class _Expression(Record):
    """What every expression can be combined with: ``&``, ``|``, and ``~``."""

    def __and__(self: Expression, other: Expression) -> Combination:
        return _combine("and", self, other)

    def __or__(self: Expression, other: Expression) -> Combination:
        return _combine("or", self, other)

    def __invert__(self: Expression) -> Negation:
        return Negation(expression=self)


class Comparison(_Expression):
    """A function applied to one property, such as ``name.like('iot*')``."""

    kind: Literal["comparison"] = "comparison"
    property: str
    function: FilterFunction
    arguments: tuple[FilterValue, ...] = ()


class Combination(_Expression):
    """``and(...)`` or ``or(...)`` of two or more expressions."""

    kind: Literal["combination"] = "combination"
    operator: Literal["and", "or"]
    expressions: tuple[Expression, ...]


class Negation(_Expression):
    """``not(...)`` of one expression."""

    kind: Literal["negation"] = "negation"
    expression: Expression


type Expression = Comparison | Combination | Negation


def _combine(operator: Literal["and", "or"], *parts: Expression) -> Combination:
    flat: list[Expression] = []
    for part in parts:
        if isinstance(part, Combination) and part.operator == operator:
            flat.extend(part.expressions)
        else:
            flat.append(part)
    return Combination(operator=operator, expressions=tuple(flat))


class Field:
    """A property to compare, such as ``field("vlanId")``; its methods build
    comparisons named after the API's functions."""

    def __init__(self, name: str) -> None:
        self.name = name

    def _compare(self, function: FilterFunction, *arguments: FilterValue) -> Comparison:
        return Comparison(property=self.name, function=function, arguments=arguments)

    def eq(self, value: FilterValue) -> Comparison:
        return self._compare("eq", value)

    def ne(self, value: FilterValue) -> Comparison:
        return self._compare("ne", value)

    def gt(self, value: FilterValue) -> Comparison:
        return self._compare("gt", value)

    def ge(self, value: FilterValue) -> Comparison:
        return self._compare("ge", value)

    def lt(self, value: FilterValue) -> Comparison:
        return self._compare("lt", value)

    def le(self, value: FilterValue) -> Comparison:
        return self._compare("le", value)

    def like(self, pattern: str) -> Comparison:
        """Matches ``pattern``, where ``*`` stands for any text, ``.`` for
        any one character, and ``\\`` before either for itself."""
        return self._compare("like", pattern)

    def in_(self, *values: FilterValue) -> Comparison:
        return self._compare("in", *values)

    def not_in(self, *values: FilterValue) -> Comparison:
        return self._compare("notIn", *values)

    def is_null(self) -> Comparison:
        return self._compare("isNull")

    def is_not_null(self) -> Comparison:
        return self._compare("isNotNull")

    def is_empty(self) -> Comparison:
        return self._compare("isEmpty")

    def contains(self, value: FilterValue) -> Comparison:
        return self._compare("contains", value)

    def contains_any(self, *values: FilterValue) -> Comparison:
        return self._compare("containsAny", *values)

    def contains_all(self, *values: FilterValue) -> Comparison:
        return self._compare("containsAll", *values)

    def contains_exactly(self, *values: FilterValue) -> Comparison:
        return self._compare("containsExactly", *values)


def field(name: str) -> Field:
    """The property ``name``, by its wire name, such as ``vlanId`` or
    ``metadata.origin``."""
    return Field(name)


# Rendering


def render(expression: Expression) -> str:
    """``expression`` in the API's syntax, for the ``filter`` parameter."""
    match expression:
        case Comparison(property=name, function=function, arguments=arguments):
            return f"{name}.{function}({', '.join(map(_render_value, arguments))})"
        case Combination(operator=operator, expressions=parts):
            return f"{operator}({', '.join(map(render, parts))})"
        case Negation(expression=inner):
            return f"not({render(inner)})"


def _render_value(value: FilterValue) -> str:
    match value:
        case bool():
            return "true" if value else "false"
        case str():
            return "'" + value.replace("'", "''") + "'"
        case datetime():
            return value.isoformat().replace("+00:00", "Z")
        case _:
            # int, Decimal, UUID, and date write themselves; the check before
            # rendering refuses what the syntax cannot hold.
            return str(value)


# Checking against a resource


class FilterProperty(Record):
    """A property a resource can be filtered by, and the functions it takes."""

    name: str
    type: PropertyType
    functions: frozenset[FilterFunction]


class Filterable(Record):
    """What one list endpoint can be filtered by: its table of filterable
    properties in the API reference, one ``FilterProperty`` per row."""

    properties: tuple[FilterProperty, ...]

    def check(self, expression: Expression) -> None:
        """Refuse ``expression`` unless every comparison in it names a
        property this endpoint filters by, with a function it allows, and
        arguments of the property's type."""
        match expression:
            case Comparison():
                self._check_comparison(expression)
            case Combination(expressions=parts):
                for part in parts:
                    self.check(part)
            case Negation(expression=inner):
                self.check(inner)

    def _check_comparison(self, comparison: Comparison) -> None:
        known = {entry.name: entry for entry in self.properties}
        if not known:
            raise FilterError("This list cannot be filtered.")
        entry = known.get(comparison.property)
        if entry is None:
            raise FilterError(
                f"Cannot filter by '{comparison.property}'; "
                f"filter by one of: {', '.join(sorted(known))}."
            )
        if comparison.function not in entry.functions:
            raise FilterError(
                f"'{comparison.property}' cannot be filtered with "
                f"'{comparison.function}'; use one of: "
                f"{', '.join(sorted(entry.functions))}."
            )
        fewest, most = _ARITY[comparison.function]
        count = len(comparison.arguments)
        if count < fewest or (most is not None and count > most):
            raise FilterError(
                f"'{comparison.function}' takes {_arity_text(fewest, most)}, "
                f"not {count}."
            )
        # A set's functions take values of what it holds.
        kind = _held(entry.type)
        for argument in comparison.arguments:
            if not _fits(argument, kind):
                raise FilterError(
                    f"'{comparison.property}' is {_type_text(entry.type)}; "
                    f"a {_value_kind(argument)} does not fit it."
                )


def _arity_text(fewest: int, most: int | None) -> str:
    if most is None:
        return f"at least {fewest} argument{'s' * (fewest != 1)}"
    # Every function with a limit takes exactly that many.
    return "no arguments" if most == 0 else f"{most} argument{'s' * (most != 1)}"


def _held(kind: PropertyType) -> ValueType:
    match kind:
        case "SET(STRING)":
            return "STRING"
        case "SET(INTEGER)":
            return "INTEGER"
        case "SET(DECIMAL)":
            return "DECIMAL"
        case "SET(UUID)":
            return "UUID"
        case _:
            return kind


def _type_text(kind: PropertyType) -> str:
    held = _held(kind)
    return held.lower() if held == kind else f"a set of {held.lower()}"


def _fits(value: FilterValue, kind: ValueType) -> bool:
    match kind:
        case "BOOLEAN":
            return isinstance(value, bool)
        case "STRING":
            return isinstance(value, str)
        case "UUID":
            return isinstance(value, UUID)
        case "INTEGER":
            # The syntax has no sign: an integer starts with a digit.
            return isinstance(value, int) and not isinstance(value, bool) and value >= 0
        case "DECIMAL":
            return (
                isinstance(value, (int, Decimal))
                and not isinstance(value, bool)
                and value >= 0
            )
        case "TIMESTAMP":
            return isinstance(value, date) and (
                not isinstance(value, datetime) or value.tzinfo is not None
            )


def _value_kind(value: FilterValue) -> str:
    match value:
        case bool():
            return "boolean"
        case int() if value < 0:
            return "negative number"
        case int() | Decimal():
            return "number"
        case str():
            return "string"
        case UUID():
            return "UUID"
        case datetime() if value.tzinfo is None:
            return "time without a time zone"
        case _:
            return "date"


# Parsing


_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
# A quoted string, where a doubled quote stands for one.
_QUOTED = re.compile(r"'((?:[^']|'')*)'")
_BARE = re.compile(r"[^\s,()'\[\]]+")
_UUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
_INTEGER = re.compile(r"[0-9]+")
_DECIMAL = re.compile(r"[0-9]+\.[0-9]+")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def parse(text: str) -> Expression:
    """The expression ``text`` writes in the API's syntax.

    A mistake is refused with a ``FilterError`` whose ``position`` is the
    offset where it was found.
    """
    parser = _Parser(text)
    expression = parser.expression()
    parser.skip_space()
    if parser.position != len(text):
        parser.fail("Expected the end of the filter")
    return expression


class _Parser:
    """A recursive-descent parser over one filter's text."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.position = 0

    def fail(self, message: str) -> NoReturn:
        raise FilterError(
            f"{message} at position {self.position + 1}.", position=self.position
        )

    def skip_space(self) -> None:
        while self.position < len(self.text) and self.text[self.position].isspace():
            self.position += 1

    def expect(self, character: str) -> None:
        self.skip_space()
        if not self.text.startswith(character, self.position):
            self.fail(f"Expected '{character}'")
        self.position += 1

    def peek(self, character: str) -> bool:
        self.skip_space()
        return self.text.startswith(character, self.position)

    def expression(self) -> Expression:
        self.skip_space()
        match = _NAME.match(self.text, self.position)
        if match is None:
            self.fail("Expected a property or and, or, not")
        start = self.position
        self.position = match.end()
        name = match.group()
        if name in {"and", "or"}:
            parts = self.listed(self.expression)
            if len(parts) < 2:  # noqa: PLR2004 - a combination joins two or more.
                self.position = start
                self.fail(f"'{name}' needs two or more expressions")
            operator = "and" if name == "and" else "or"
            return Combination(operator=operator, expressions=tuple(parts))
        if name == "not":
            self.expect("(")
            inner = self.expression()
            self.expect(")")
            return Negation(expression=inner)
        prop, _, written = name.rpartition(".")
        function = _function(written)
        if not prop or function is None:
            self.position = start
            self.fail(
                f"Expected property.function(...), such as name.eq('x'), not '{name}'"
            )
        return Comparison(
            property=prop,
            function=function,
            arguments=tuple(self.listed(self.value, allow_empty=True)),
        )

    def listed[T](self, item: Callable[[], T], *, allow_empty: bool = False) -> list[T]:
        self.expect("(")
        items: list[T] = []
        if allow_empty and self.peek(")"):
            self.position += 1
            return items
        items.append(item())
        while self.peek(","):
            self.position += 1
            items.append(item())
        self.expect(")")
        return items

    def value(self) -> FilterValue:
        self.skip_space()
        if self.peek("'"):
            return self.quoted()
        if self.peek("["):
            self.fail(
                "A set is given as arguments, as in containsAny('a', 'b'), "
                "not in brackets"
            )
        match = _BARE.match(self.text, self.position)
        if match is None:
            self.fail("Expected a value")
        literal = _literal(match.group())
        if literal is None:
            self.fail(f"'{match.group()}' is not a value; quote a string, as in 'text'")
        self.position = match.end()
        return literal

    def quoted(self) -> str:
        match = _QUOTED.match(self.text, self.position)
        if match is None:
            self.fail("A string is not closed")
        self.position = match.end()
        return match.group(1).replace("''", "'")


def _function(name: str) -> FilterFunction | None:
    """The function ``name`` writes, or None if the syntax has none."""
    return next((known for known in _ARITY if known == name), None)


def _literal(text: str) -> FilterValue | None:
    """A bare literal's value, by its form, or None if it has none."""
    if text in {"true", "false"}:
        return text == "true"
    if _UUID.fullmatch(text):
        return UUID(text)
    if _INTEGER.fullmatch(text):
        return int(text)
    if _DECIMAL.fullmatch(text):
        return Decimal(text)
    if _DATE.fullmatch(text):
        return date.fromisoformat(text)
    return _timestamp(text)


def _timestamp(text: str) -> datetime | None:
    if not _DATE.match(text):
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None
