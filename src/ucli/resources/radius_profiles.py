"""RADIUS profiles: the RADIUS servers a site authenticates against, such
as for WPA Enterprise, which other settings name by their IDs.

The list has no get.
"""

from uuid import UUID

from pydantic import TypeAdapter

from ucli.filters import Filterable
from ucli.models import Item, Metadata
from ucli.resources.listing import BY_ID, BY_NAME, BY_ORIGIN, Endpoint, Identified
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type RadiusProfileId = UUID


class RadiusProfile(Item):
    """A RADIUS profile."""

    id: RadiusProfileId
    name: str
    metadata: Metadata


RADIUS_PROFILE_FILTERS = Filterable(properties=(BY_ID, BY_NAME, BY_ORIGIN))

_PAGE = TypeAdapter(Page[RadiusProfile])


class RadiusProfiles(Identified[RadiusProfile]):
    """The RADIUS profiles of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/radius/profiles",
                filters=RADIUS_PROFILE_FILTERS,
                noun="RADIUS profile",
            ),
            page=_PAGE,
        )
