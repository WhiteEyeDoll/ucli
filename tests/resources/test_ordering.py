"""Moving one item of an order just before or just after another."""

from uuid import UUID

import pytest

from ucli.errors import InputError
from ucli.resources.ordering import Placement, Side, placed

A, B, C, D = (UUID(int=number) for number in range(1, 5))


@pytest.mark.parametrize(
    ("moving", "side", "other", "expected"),
    [
        (D, "before", A, (D, A, B, C)),
        (D, "after", A, (A, D, B, C)),
        (A, "after", D, (B, C, D, A)),
        (A, "before", D, (B, C, A, D)),
        (B, "after", A, (A, B, C, D)),
    ],
)
def test_a_moved_item_goes_beside_the_other(
    moving: UUID, side: Side, other: UUID, expected: tuple[UUID, ...]
) -> None:
    placement = Placement(side=side, other=other)

    assert placed((A, B, C, D), moving, placement, noun="item") == expected


@pytest.mark.parametrize(
    ("moving", "other", "message"),
    [
        (A, A, "cannot be moved before or after itself"),
        (D, A, f"The item {D} has no place in the order"),
        (A, D, f"The item {D} has no place in the order"),
    ],
)
def test_a_move_the_order_cannot_hold_is_refused(
    moving: UUID, other: UUID, message: str
) -> None:
    with pytest.raises(InputError, match=message):
        placed((A, B, C), moving, Placement(side="before", other=other), noun="item")
