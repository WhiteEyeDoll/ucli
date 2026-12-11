"""What every resource a user can create, change, and delete offers, and what
turns an item's details into what an update sends.

An update replaces the whole item, so both refuse rather than lose something
nobody asked to change (docs/design/client.md#models).
"""

from abc import abstractmethod
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError

from ucli.errors import UnwritableError
from ucli.models import Item, Payload, WriteModel
from ucli.resources.listing import Detailed


def kept_by_console(read: type[Payload]) -> frozenset[str]:
    """The wire names of the fields of ``read``: what an item's details hold
    that the console keeps itself and a write never sends, which a file read
    for a write ignores."""
    return frozenset(field.alias or name for name, field in read.model_fields.items())


def unchanged[W: WriteModel](details: BaseModel, write: type[W]) -> W:
    """What an update would send, as ``write``, to keep ``details`` as it is.

    Every field a write model has, the details of the same type have too, but
    they may hold a value the write refuses, such as a VLAN ID above 4009.
    """
    try:
        return write(**{name: getattr(details, name) for name in write.model_fields})
    except ValidationError as error:
        refused = tuple(
            dict.fromkeys(
                write.model_fields[name].alias or name
                for name in (str(problem["loc"][0]) for problem in error.errors())
            )
        )
        raise UnwritableError(
            f"It holds values the API refuses in a write, so it cannot be "
            f"updated: {', '.join(refused)}.",
            fields=refused,
            code="unwritable_values",
        ) from None


class EditableDetails(Item):
    """What a get of a resource a user can change returns; each resource's
    details narrow ``as_write`` to their own write model."""

    @abstractmethod
    def as_write(self) -> Any:
        """What an update would send to keep the item as it is."""


class Editable[S: Item, D: EditableDetails, W: WriteModel](Detailed[S, D]):
    """A resource whose items are created, replaced, and deleted."""

    async def create(self, write: W, /) -> D:
        """Create ``write``, and return it as the console made it."""
        return await self._transport.send(
            "POST", self._endpoint.path, body=write, parsed=self._details
        )

    async def update(self, resource_id: UUID, write: W, /) -> D:
        """Replace the item ``resource_id`` with ``write``: what ``write``
        leaves out is reset to the console's default.

        An item the console holds fields of that ucli does not know is
        refused, because the update would reset them too, and so is one
        ``_refuse_update`` refuses.
        """
        self._refuse_update(await self.get(resource_id))
        return await self._transport.send(
            "PUT", self._item(resource_id), body=write, parsed=self._details
        )

    def _refuse_update(self, current: D) -> None:
        """Refuse to update ``current``, as the console holds it, when the
        update would lose or break something: here, when it has fields ucli
        does not know. A resource adds what it knows of its own."""
        unknown = current.unknown_fields()
        if unknown:
            raise UnwritableError(
                f"The {self._endpoint.noun} has fields ucli does not know, which "
                f"an update would reset: {', '.join(unknown)}. Change it in UniFi "
                f"Network instead, or with a ucli that knows them.",
                fields=unknown,
            )

    async def delete(self, resource_id: UUID, /) -> None:
        """Delete the item ``resource_id``."""
        await self._transport.delete(self._item(resource_id))
