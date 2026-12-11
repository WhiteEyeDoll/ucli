"""Checks every resource a user changes is put through, against the fake API
in the main suite and against the test server in the live suite."""

from typing import Any
from uuid import UUID

import pytest

from ucli.errors import NotFoundError
from ucli.models import WriteModel
from ucli.resources.editable import Editable, EditableDetails


async def written_back[D: EditableDetails](
    resource: Editable[Any, D, Any], item_id: UUID
) -> D:
    """The item ``item_id``, the only one, once a list and a get read it
    alike, with no unknown fields, and an update with what ``as_write``
    makes of it leaves it as it was."""
    [listed] = await resource.list()
    item = await resource.get(item_id)
    after = await resource.update(item_id, item.as_write())
    assert listed == item == after
    assert item.unknown_fields() == ()
    return item


async def updated_and_deleted[W: WriteModel](
    resource: Editable[Any, Any, W], item_id: UUID, changed: W
) -> None:
    """Check that an update of ``item_id`` to ``changed`` gives it back as
    changed, and that once deleted it is not found."""
    assert (await resource.update(item_id, changed)).as_write() == changed
    await resource.delete(item_id)
    with pytest.raises(NotFoundError):
        await resource.get(item_id)
