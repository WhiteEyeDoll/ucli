"""Creating, changing, deleting, and reordering a resource, each confirmed
before it is sent, the same way for every resource.

What only a front end can do, asking a person or running their editor,
reaches a change as a callback. A callback may block, so it runs in a worker
thread, never in the event loop; it refuses by raising, and then nothing is
sent.
"""

import asyncio
from collections.abc import Callable, Sequence
from typing import Protocol
from uuid import UUID


class Writable[W](Protocol):
    """A resource's details, which give back what an update would send to
    keep it unchanged."""

    def as_write(self) -> W: ...


class Creatable[D, W](Protocol):
    """A resource that creates what ``W`` describes, and returns it as ``D``."""

    async def create(self, write: W, /) -> D: ...


class Changeable[D, W](Protocol):
    """A resource whose items are read, and replaced, whole."""

    async def get(self, resource_id: UUID, /) -> Writable[W]: ...

    async def update(self, resource_id: UUID, write: W, /) -> D: ...


class Deletable[D](Protocol):
    """A resource whose items are read and deleted."""

    async def get(self, resource_id: UUID, /) -> D: ...

    async def delete(self, resource_id: UUID, /) -> None: ...


class Reorderable(Protocol):
    """A resource whose items apply in an order, which is read, and
    replaced, whole."""

    async def ordering(self) -> tuple[UUID, ...]: ...

    async def reorder(self, ordered: Sequence[UUID], /) -> tuple[UUID, ...]: ...


async def create[D, W](
    resource: Creatable[D, W], write: W, *, confirm: Callable[[W], None]
) -> D:
    """Create ``write`` once ``confirm`` lets it through."""
    await asyncio.to_thread(confirm, write)
    return await resource.create(write)


async def change[D, W](
    resource: Changeable[D, W],
    resource_id: UUID,
    *,
    changed: Callable[[W], W],
    confirm: Callable[[W, W], None],
) -> D | None:
    """Replace the item ``resource_id`` with what ``changed`` makes of it,
    once ``confirm`` lets the change, from before to after, through.

    An update replaces the whole item, so the change starts from what the
    console holds now. A change that changes nothing sends nothing, asks
    nothing, and returns None.
    """
    now = (await resource.get(resource_id)).as_write()
    after = await asyncio.to_thread(changed, now)
    if after == now:
        return None
    await asyncio.to_thread(confirm, now, after)
    return await resource.update(resource_id, after)


async def delete[D](
    resource: Deletable[D], resource_id: UUID, *, confirm: Callable[[D], None]
) -> D:
    """Delete the item ``resource_id`` once ``confirm``, shown it, lets it
    through; returns what was deleted."""
    item = await resource.get(resource_id)
    await asyncio.to_thread(confirm, item)
    await resource.delete(resource_id)
    return item


async def reorder(
    resource: Reorderable,
    *,
    changed: Callable[[tuple[UUID, ...]], tuple[UUID, ...]],
    confirm: Callable[[tuple[UUID, ...], tuple[UUID, ...]], None],
) -> tuple[UUID, ...] | None:
    """Give ``resource`` the order ``changed`` makes of the one it has, once
    ``confirm`` lets the change, from before to after, through; the order
    the console then has.

    A change that changes nothing sends nothing, asks nothing, and returns
    None.
    """
    now = await resource.ordering()
    after = await asyncio.to_thread(changed, now)
    if after == now:
        return None
    await asyncio.to_thread(confirm, now, after)
    return await resource.reorder(after)
