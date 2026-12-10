"""What every list endpoint offers: listing, filtered or not, and finding one
item by name or ID. Each resource's operations build on it, so all of them
list, find, and resolve the same way."""

from uuid import UUID

from pydantic import TypeAdapter

from ucli.errors import AmbiguousNameError, NotFoundError
from ucli.filters import Expression, Filterable, field, render
from ucli.transport import Identified, Page, Transport


class Listing[S: Identified]:
    """The list endpoint at ``path``, whose pages are parsed as ``page`` and
    which can be filtered as ``filters`` declares; ``noun`` names one of its
    items in errors, such as ``network``."""

    def __init__(
        self,
        transport: Transport,
        path: str,
        *,
        page: TypeAdapter[Page[S]],
        filters: Filterable,
        noun: str,
    ) -> None:
        self._transport = transport
        self._path = path
        self._page = page
        self._filters = filters
        self._noun = noun

    async def list(
        self, *, where: Expression | None = None, limit: int | None = None
    ) -> tuple[S, ...]:
        """Every item ``where`` matches, or every item, or the first
        ``limit`` of them. An expression the endpoint does not allow is
        refused before any request."""
        if where is not None:
            self._filters.check(where)
        return await self._transport.pages(
            self._path,
            self._page,
            filter_text=None if where is None else render(where),
            limit=limit,
        )

    async def find(self, name: str) -> S:
        """The one item named ``name``; none or more than one is refused."""
        matches = await self.list(where=self._named(name))
        if not matches:
            raise NotFoundError(f"No {self._noun} is named '{name}'.")
        if len(matches) > 1:
            ids = [str(match.id) for match in matches]
            raise AmbiguousNameError(
                f"{len(matches)} {self._noun}s are named '{name}'; "
                f"give one's ID instead: {', '.join(ids)}.",
                ids=ids,
            )
        return matches[0]

    async def resolve(self, reference: str) -> UUID:
        """The ID of the item ``reference`` names: what reads as a UUID is
        an ID, given back as it is, without a request; anything else is a
        name, which ``find`` finds."""
        try:
            return UUID(reference)
        except ValueError:
            return (await self.find(reference)).id

    def _named(self, name: str) -> Expression:
        """What an item named ``name`` matches."""
        return field("name").eq(name)
