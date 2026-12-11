"""What every list endpoint offers: listing, filtered or not, and finding one
item by name or ID; and, where the API has it, getting one in full. Each
resource's operations build on it, so all of them read the same way."""

from uuid import UUID

from pydantic import TypeAdapter

from ucli.errors import AmbiguousNameError, NotFoundError
from ucli.filters import Expression, Filterable, field, render
from ucli.models import Item, Record
from ucli.transport import Page, Transport


class Endpoint(Record):
    """Where a resource's list is, at ``path``; what it can be filtered by;
    and what one of its items is called in errors, such as ``network``."""

    path: str
    filters: Filterable
    noun: str
    total_counts_filter: bool = True
    """Whether a page's total counts only what a filter matches, as the
    API reference says; not for an endpoint that counts every item."""


class Listing[S: Item]:
    """The list at ``endpoint``, whose pages are parsed as ``page``."""

    def __init__(
        self, transport: Transport, endpoint: Endpoint, *, page: TypeAdapter[Page[S]]
    ) -> None:
        self._transport = transport
        self._endpoint = endpoint
        self._page = page

    async def list(
        self, *, where: Expression | None = None, limit: int | None = None
    ) -> tuple[S, ...]:
        """Every item ``where`` matches, or every item, or the first
        ``limit`` of them. An expression the endpoint does not allow is
        refused before any request."""
        if where is not None:
            self._endpoint.filters.check(where)
        return await self._transport.pages(
            self._endpoint.path,
            self._page,
            filter_text=None if where is None else render(where),
            limit=limit,
            total_counts_filter=self._endpoint.total_counts_filter,
        )

    async def find(self, name: str) -> S:
        """The one item named ``name``; none or more than one is refused."""
        matches = await self.list(where=self._named(name))
        if not matches:
            raise NotFoundError(f"No {self._endpoint.noun} is named '{name}'.")
        if len(matches) > 1:
            ids = [str(match.id) for match in matches]
            raise AmbiguousNameError(
                f"More than one {self._endpoint.noun} is named '{name}'; "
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


class Detailed[S: Item, D](Listing[S]):
    """A list whose items can each be read in full, parsed as ``details``."""

    def __init__(
        self,
        transport: Transport,
        endpoint: Endpoint,
        *,
        page: TypeAdapter[Page[S]],
        details: TypeAdapter[D],
    ) -> None:
        super().__init__(transport, endpoint, page=page)
        self._details = details

    async def get(self, resource_id: UUID, /) -> D:
        """The item ``resource_id``, in full."""
        return await self._transport.get(self._item(resource_id), self._details)

    def _item(self, resource_id: UUID) -> str:
        """The path of the item ``resource_id``."""
        return f"{self._endpoint.path}/{resource_id}"
