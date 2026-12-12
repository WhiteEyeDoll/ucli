"""WANs: a site's internet connections, which a network's settings name by
their IDs.

The list has no get, and cannot be filtered, so not searched by name
either.
"""

from uuid import UUID

from pydantic import TypeAdapter

from ucli.filters import Filterable
from ucli.models import Item
from ucli.resources.listing import Endpoint, Listing
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type WanId = UUID


class Wan(Item):
    """A WAN, as the list of them shows it."""

    id: WanId
    name: str


WAN_FILTERS = Filterable(properties=())
"""Nothing: the list cannot be filtered."""

_PAGE = TypeAdapter(Page[Wan])


class Wans(Listing[Wan]):
    """The WANs of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/wans",
                filters=Filterable(properties=()),
                noun="WAN",
            ),
            page=_PAGE,
        )
