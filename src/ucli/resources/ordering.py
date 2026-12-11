"""Moving one item of an order, such as an ACL rule, just before or just
after another, for a resource whose items apply in an order that is read,
and replaced, whole."""

from collections.abc import Sequence
from typing import Literal

from ucli.errors import InputError
from ucli.models import Record

type Side = Literal["before", "after"]
"""Which side of another item a moved item goes to."""


class Placement[T](Record):
    """Where an item moves to: just before, or just after, another."""

    side: Side
    other: T


def placed[T](
    order: Sequence[T], moving: T, placement: Placement[T], *, noun: str
) -> tuple[T, ...]:
    """``order`` with ``moving``, one of ``noun``, where ``placement`` says."""
    for item in (moving, placement.other):
        if item not in order:
            raise InputError(
                f"The {noun} {item} has no place in the order: only user-defined "
                f"ones have."
            )
    if moving == placement.other:
        raise InputError(f"The {noun} cannot be moved before or after itself.")
    rest = [item for item in order if item != moving]
    at = rest.index(placement.other) + (placement.side == "after")
    return (*rest[:at], moving, *rest[at:])
