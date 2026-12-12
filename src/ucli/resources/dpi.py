"""DPI applications and categories: what the console's deep packet
inspection recognises, which a firewall policy's traffic filters name by
their IDs.

Both lists are the console's, not a site's, and have no get.
"""

from pydantic import TypeAdapter

from ucli.filters import EQUALITY, Filterable, FilterProperty
from ucli.models import Entry
from ucli.resources.listing import BY_NAME, Endpoint, Listing
from ucli.transport import Page, Transport

type DpiApplicationId = int
type DpiCategoryId = int


class _Recognised(Entry):
    id: int
    name: str

    def key(self) -> int:
        return self.id


class DpiApplication(_Recognised):
    """An application deep packet inspection recognises, such as Zoom."""

    id: DpiApplicationId


class DpiCategory(_Recognised):
    """A category of applications, such as Instant messengers."""

    id: DpiCategoryId


DPI_FILTERS = Filterable(
    properties=(
        FilterProperty(name="id", type="INTEGER", functions=EQUALITY),
        BY_NAME,
    )
)
"""What either list can be filtered by."""


class DpiApplications(Listing[DpiApplication]):
    """The applications the console's deep packet inspection recognises."""

    def __init__(self, transport: Transport) -> None:
        super().__init__(
            transport,
            Endpoint(
                path="dpi/applications",
                filters=DPI_FILTERS,
                noun="DPI application",
                # spec/known-differences.toml, unfiltered-total-count.
                total_counts_filter=False,
            ),
            page=TypeAdapter(Page[DpiApplication]),
        )


class DpiCategories(Listing[DpiCategory]):
    """The categories of the applications the console recognises."""

    def __init__(self, transport: Transport) -> None:
        super().__init__(
            transport,
            Endpoint(
                path="dpi/categories",
                filters=DPI_FILTERS,
                noun="DPI category",
                # spec/known-differences.toml, unfiltered-total-count.
                total_counts_filter=False,
            ),
            page=TypeAdapter(Page[DpiCategory]),
        )
