"""Device tags: named groups of a site's devices, which WiFi broadcasts use
to choose the access points that broadcast them.

The list has no get.
"""

from uuid import UUID

from pydantic import TypeAdapter

from ucli.filters import MEMBERSHIP, Filterable, FilterProperty
from ucli.models import Item, Metadata
from ucli.resources.devices import DeviceId
from ucli.resources.listing import BY_ID, BY_NAME, Endpoint, Identified
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type DeviceTagId = UUID


class DeviceTag(Item):
    """A device tag."""

    id: DeviceTagId
    name: str
    device_ids: tuple[DeviceId, ...]
    """The IDs of the tagged devices."""
    metadata: Metadata


DEVICE_TAG_FILTERS = Filterable(
    properties=(
        BY_ID,
        BY_NAME,
        FilterProperty(name="deviceIds", type="SET(UUID)", functions=MEMBERSHIP),
    )
)

_PAGE = TypeAdapter(Page[DeviceTag])


class DeviceTags(Identified[DeviceTag]):
    """The device tags of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/device-tags",
                filters=DEVICE_TAG_FILTERS,
                noun="device tag",
            ),
            page=_PAGE,
        )
