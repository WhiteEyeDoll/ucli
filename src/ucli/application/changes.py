"""Creating, changing, reordering, and acting on a resource, such as
deleting it, each confirmed before it is sent, the same way for every
resource.

What only a front end can do, asking a person or running their editor,
reaches a change as a callback. A callback may block, so it runs in a worker
thread, never in the event loop; it refuses by raising, and then nothing is
sent.
"""

import asyncio
from collections.abc import Awaitable, Callable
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


class Readable[D](Protocol):
    """A resource whose items are read one at a time."""

    async def get(self, resource_id: UUID, /) -> D: ...


class Reorderable[O](Protocol):
    """Items that apply in an order, ``O``, which is read, and replaced,
    whole."""

    async def ordering(self) -> O: ...

    async def reorder(self, ordered: O, /) -> O: ...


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


async def act[D, R](
    resource: Readable[D],
    resource_id: UUID,
    action: Callable[[D], Awaitable[R]],
    *,
    confirm: Callable[[D], None],
) -> R:
    """Do ``action`` to the item ``resource_id``, such as delete it, once
    ``confirm``, shown the item, lets it through; what ``action``, given the
    item as it was before, returns."""
    item = await resource.get(resource_id)
    await asyncio.to_thread(confirm, item)
    return await action(item)


async def reorder[O](
    resource: Reorderable[O],
    *,
    changed: Callable[[O], O],
    confirm: Callable[[O, O], None],
) -> O | None:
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
