"""Countries: the countries the console knows, by their ISO 3166-1 alpha-2
codes, which a firewall policy's regions name.

The list is the console's, not a site's, and has no get.
"""

from pydantic import TypeAdapter

from ucli.filters import EQUALITY, Filterable, FilterProperty
from ucli.models import Entry
from ucli.resources.listing import BY_NAME, Endpoint, Listing
from ucli.transport import Page, Transport


class Country(Entry):
    """A country, which its code tells apart."""

    code: str
    """The country's code in ISO 3166-1 alpha-2 format, such as ``FI``."""
    name: str

    def key(self) -> str:
        return self.code


COUNTRY_FILTERS = Filterable(
    properties=(
        FilterProperty(name="code", type="STRING", functions=EQUALITY),
        BY_NAME,
    )
)

_PAGE = TypeAdapter(Page[Country])


class Countries(Listing[Country]):
    """The countries the console knows."""

    def __init__(self, transport: Transport) -> None:
        super().__init__(
            transport,
            Endpoint(
                path="countries",
                filters=COUNTRY_FILTERS,
                noun="country",
                # spec/known-differences.toml, unfiltered-total-count.
                total_counts_filter=False,
            ),
            page=_PAGE,
        )
