"""Sites: the console's local sites, which every other resource belongs to.

The API lists sites but has no get by ID, so ``find`` lists them.
"""

from uuid import UUID

from pydantic import TypeAdapter

from ucli.filters import EQUALITY, Expression, Filterable, FilterProperty, field
from ucli.models import Item
from ucli.resources.listing import Endpoint, Listing
from ucli.transport import Page, Transport

type SiteId = UUID


class Site(Item):
    """A site, as the list of sites shows it."""

    id: SiteId
    internal_reference: str
    """The name the console uses for the site in its own paths, such as
    ``default``."""
    name: str


SITE_FILTERS = Filterable(
    properties=(
        FilterProperty(name="id", type="UUID", functions=EQUALITY),
        FilterProperty(name="internalReference", type="STRING", functions=EQUALITY),
        FilterProperty(name="name", type="STRING", functions=EQUALITY),
    )
)

_PAGE = TypeAdapter(Page[Site])


class Sites(Listing[Site]):
    """The console's sites."""

    def __init__(self, transport: Transport) -> None:
        super().__init__(
            transport,
            Endpoint(path="sites", filters=SITE_FILTERS, noun="site"),
            page=_PAGE,
        )

    def _named(self, name: str) -> Expression:
        # A site is known by its internal reference too, such as ``default``.
        return field("name").eq(name) | field("internalReference").eq(name)
