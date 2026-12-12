"""Filter expressions: building, rendering, parsing, and checking."""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest

from ucli.errors import FilterError
from ucli.filters import (
    EMPTINESS,
    MEMBERSHIP,
    SAME,
    Combination,
    Comparison,
    Expression,
    Filterable,
    FilterProperty,
    FilterValue,
    Negation,
    field,
    parse,
    render,
)

SOME_ID = UUID("6f2d1c1e-3b0a-4c55-9a52-0d1b8e7f4a10")

# An endpoint's table, with a property of each type, allowing what the
# tests below use.
SAMPLE = Filterable(
    properties=(
        FilterProperty(
            name="name", type="STRING", functions=frozenset({"eq", "in", "like"})
        ),
        FilterProperty(name="enabled", type="BOOLEAN", functions=SAME),
        FilterProperty(
            name="vlanId", type="INTEGER", functions=frozenset({"eq", "in"})
        ),
        FilterProperty(name="id", type="UUID", functions=frozenset({"eq"})),
        FilterProperty(name="deviceId", type="UUID", functions=frozenset({"isNull"})),
        FilterProperty(name="rate", type="DECIMAL", functions=frozenset({"gt"})),
        FilterProperty(name="createdAt", type="TIMESTAMP", functions=frozenset({"gt"})),
        FilterProperty(
            name="features", type="SET(STRING)", functions=MEMBERSHIP | EMPTINESS
        ),
        FilterProperty(
            name="ports", type="SET(INTEGER)", functions=frozenset({"contains"})
        ),
        FilterProperty(
            name="rates", type="SET(DECIMAL)", functions=frozenset({"contains"})
        ),
        FilterProperty(
            name="zoneIds", type="SET(UUID)", functions=frozenset({"contains"})
        ),
    )
)


@pytest.mark.parametrize(
    ("expression", "text"),
    [
        (field("name").eq("iot"), "name.eq('iot')"),
        (field("name").ne("guest's"), "name.ne('guest''s')"),
        (field("name").like("iot*"), "name.like('iot*')"),
        (field("enabled").eq(True), "enabled.eq(true)"),
        (field("enabled").eq(False), "enabled.eq(false)"),
        (field("vlanId").gt(10), "vlanId.gt(10)"),
        (field("vlanId").ge(10), "vlanId.ge(10)"),
        (field("vlanId").lt(10), "vlanId.lt(10)"),
        (field("vlanId").le(10), "vlanId.le(10)"),
        (field("vlanId").in_(10, 20), "vlanId.in(10, 20)"),
        (field("vlanId").not_in(10), "vlanId.notIn(10)"),
        (field("deviceId").is_null(), "deviceId.isNull()"),
        (field("deviceId").is_not_null(), "deviceId.isNotNull()"),
        (field("id").eq(SOME_ID), f"id.eq({SOME_ID})"),
        (field("rate").gt(Decimal("1.5")), "rate.gt(1.5)"),
        (field("createdAt").gt(date(2026, 1, 2)), "createdAt.gt(2026-01-02)"),
        (
            field("createdAt").lt(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)),
            "createdAt.lt(2026-01-02T03:04:05Z)",
        ),
        (
            field("metadata.origin").eq("USER_DEFINED"),
            "metadata.origin.eq('USER_DEFINED')",
        ),
        (field("features").is_empty(), "features.isEmpty()"),
        (field("features").contains("gateway"), "features.contains('gateway')"),
        (
            field("features").contains_any("gateway", "switching"),
            "features.containsAny('gateway', 'switching')",
        ),
        (
            field("features").contains_all("gateway", "switching"),
            "features.containsAll('gateway', 'switching')",
        ),
        (
            field("features").contains_exactly("gateway"),
            "features.containsExactly('gateway')",
        ),
    ],
)
def test_a_comparison_renders_in_the_apis_syntax(
    expression: Expression, text: str
) -> None:
    assert render(expression) == text


def test_operators_combine_flattening_the_same_operator() -> None:
    expression = (
        field("vlanId").ge(100)
        & field("enabled").eq(True)
        & ~field("name").like("guest*")
    ) | field("vlanId").eq(1)

    assert render(expression) == (
        "or(and(vlanId.ge(100), enabled.eq(true), not(name.like('guest*'))), "
        "vlanId.eq(1))"
    )


def test_a_combination_keeps_a_nested_other_operator() -> None:
    expression = field("a").eq(1) & (field("b").eq(2) | field("c").eq(3))

    assert render(expression) == "and(a.eq(1), or(b.eq(2), c.eq(3)))"


@pytest.mark.parametrize(
    "text",
    [
        "name.eq('iot')",
        "name.ne('guest''s')",
        "name.like('')",
        "enabled.eq(true)",
        "vlanId.in(10, 20, 30)",
        "deviceId.isNull()",
        f"id.eq({SOME_ID})",
        "rate.gt(1.5)",
        "createdAt.gt(2026-01-02)",
        "createdAt.lt(2026-01-02T03:04:05Z)",
        "metadata.origin.eq('USER_DEFINED')",
        "features.containsAny('gateway', 'switching')",
        "features.isEmpty()",
        "and(enabled.eq(true), or(vlanId.ge(100), not(name.like('guest*'))))",
    ],
)
def test_parsing_and_rendering_round_trip(text: str) -> None:
    assert render(parse(text)) == text


def test_parsing_builds_the_same_tree_as_python() -> None:
    parsed = parse("  and ( enabled.eq( true ) ,vlanId.ge(100) )  ")

    assert parsed == field("enabled").eq(True) & field("vlanId").ge(100)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("true", True),
        ("false", False),
        ("0", 0),
        ("4009", 4009),
        ("0.25", Decimal("0.25")),
        (str(SOME_ID), SOME_ID),
        ("2026-01-02", date(2026, 1, 2)),
        ("2026-01-02T03:04:05Z", datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)),
        (
            "2026-01-02T03:04:05+02:00",
            datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=2))),
        ),
        ("'it''s'", "it's"),
    ],
)
def test_a_literal_is_read_by_its_form(text: str, value: FilterValue) -> None:
    parsed = parse(f"x.eq({text})")

    assert isinstance(parsed, Comparison)
    assert parsed.arguments == (value,)
    assert type(parsed.arguments[0]) is type(value)


@pytest.mark.parametrize(
    ("text", "message", "position"),
    [
        ("", "Expected a property or and, or, not at position 1.", 0),
        (
            "name",
            "Expected property.function(...), such as name.eq('x'), not 'name'",
            0,
        ),
        ("name.equals('x')", "not 'name.equals'", 0),
        ("name.eq('x)", "A string is not closed at position 9.", 8),
        ("name.eq('x'", "Expected ')' at position 12.", 11),
        ("name.eq('x' 'y')", "Expected ')' at position 13.", 12),
        ("name.eq", "Expected '(' at position 8.", 7),
        ("name.eq()x", "Expected the end of the filter at position 10.", 9),
        ("name.eq(iot)", "'iot' is not a value; quote a string", 8),
        ("name.eq(,)", "Expected a value at position 9.", 8),
        (
            "features.containsAny(['a'])",
            (
                "A set is given as arguments, as in containsAny('a', 'b'), not in "
                "brackets at position 22."
            ),
            21,
        ),
        ("and(name.eq('x'))", "'and' needs two or more expressions at position 1.", 0),
        ("or()", "Expected a property or and, or, not at position 4.", 3),
        ("not(name.eq('x'), name.eq('y'))", "Expected ')' at position 17.", 16),
        ("x.eq(2026-01-02T03:04:05)", "'2026-01-02T03:04:05' is not a value", 5),
        ("x.eq(2026-13-45T00:00:00Z)", "'2026-13-45T00:00:00Z' is not a value", 5),
    ],
)
def test_a_mistake_is_refused_with_its_position(
    text: str, message: str, position: int
) -> None:
    with pytest.raises(FilterError) as raised:
        parse(text)

    assert message in raised.value.message
    assert raised.value.position == position
    assert raised.value.code == "invalid_filter"


@pytest.mark.parametrize(
    "expression",
    [
        field("name").like("iot*") & ~field("enabled").eq(False),
        field("vlanId").in_(10, 20) | field("id").eq(SOME_ID),
        field("deviceId").is_null(),
        field("rate").gt(1),
        field("rate").gt(Decimal("0.5")),
        field("createdAt").gt(date(2026, 1, 2)),
        field("createdAt").gt(datetime(2026, 1, 2, tzinfo=UTC)),
        field("features").contains_all("gateway", "switching"),
        ~field("features").is_empty(),
        field("ports").contains(1),
        field("rates").contains(Decimal("2.5")),
        field("zoneIds").contains(SOME_ID),
    ],
)
def test_check_accepts_what_the_endpoint_allows(expression: Expression) -> None:
    SAMPLE.check(expression)


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        (
            field("colour").eq("red"),
            (
                "Cannot filter by 'colour'; filter by one of: createdAt, deviceId, "
                "enabled, features, id, name, ports, rate, rates, vlanId, zoneIds."
            ),
        ),
        (
            field("enabled").like("x"),
            "'enabled' cannot be filtered with 'like'; use one of: eq, ne.",
        ),
        (
            Comparison(property="deviceId", function="isNull", arguments=(1,)),
            "'isNull' takes no arguments, not 1.",
        ),
        (
            Comparison(property="name", function="eq", arguments=()),
            "'eq' takes 1 argument, not 0.",
        ),
        (
            Comparison(property="name", function="in", arguments=()),
            "'in' takes at least 1 argument, not 0.",
        ),
        (
            field("enabled").eq("true"),
            "'enabled' is boolean; a string does not fit it.",
        ),
        (field("name").eq(5), "'name' is string; a number does not fit it."),
        (field("vlanId").eq(True), "'vlanId' is integer; a boolean does not fit it."),
        (
            field("vlanId").eq(-1),
            "'vlanId' is integer; a negative number does not fit it.",
        ),
        (
            field("vlanId").eq(Decimal("1.5")),
            "'vlanId' is integer; a number does not fit it.",
        ),
        (field("id").eq(str(SOME_ID)), "'id' is uuid; a string does not fit it."),
        (field("rate").gt(-1), "'rate' is decimal; a negative number does not fit it."),
        (field("rate").gt(False), "'rate' is decimal; a boolean does not fit it."),
        (
            field("createdAt").gt(datetime(2026, 1, 2)),  # noqa: DTZ001 - the mistake under test.
            "'createdAt' is timestamp; a time without a time zone does not fit it.",
        ),
        (
            field("createdAt").gt(SOME_ID),
            "'createdAt' is timestamp; a UUID does not fit it.",
        ),
        (
            field("name").eq(date(2026, 1, 2)),
            "'name' is string; a date does not fit it.",
        ),
        (
            field("features").contains(1),
            "'features' is a set of string; a number does not fit it.",
        ),
        (
            field("ports").contains("1"),
            "'ports' is a set of integer; a string does not fit it.",
        ),
        (
            field("zoneIds").contains(str(SOME_ID)),
            "'zoneIds' is a set of uuid; a string does not fit it.",
        ),
        (
            Comparison(property="features", function="containsAny", arguments=()),
            "'containsAny' takes at least 1 argument, not 0.",
        ),
    ],
)
def test_check_refuses_what_the_endpoint_does_not_allow(
    expression: Expression, message: str
) -> None:
    with pytest.raises(FilterError) as raised:
        SAMPLE.check(expression)

    assert raised.value.message == message
    assert raised.value.position is None


def test_check_looks_inside_combinations_and_negations() -> None:
    with pytest.raises(FilterError, match="colour"):
        SAMPLE.check(field("name").eq("x") & ~(field("colour").eq("red")))


def test_a_list_that_cannot_be_filtered_refuses_any_filter() -> None:
    with pytest.raises(FilterError, match="This list cannot be filtered"):
        Filterable(properties=()).check(field("name").eq("x"))


def test_expressions_are_immutable_values() -> None:
    expression = field("name").eq("x")

    assert expression == parse("name.eq('x')")
    assert hash(expression) == hash(parse("name.eq('x')"))
    assert isinstance(~expression, Negation)
    assert isinstance(expression | expression, Combination)
