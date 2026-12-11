"""Firewall zones: groups of a site's gateway networks, which firewall policies
allow or block traffic between.

A site has its system-defined zones, such as Internal and External, and may
have custom ones. A gateway network is in exactly one zone: a zone's
``networkIds`` and each network's ``zoneId`` are two views of it, so putting
a network in one zone takes it out of the one it was in, and a deleted zone's
networks go back to Internal. A zone is listed in full, so a list and a get
return the same model. Several zones may share a name.

The firewall endpoints answer only once the site uses the zone-based
firewall, which UniFi Network turns on, for good, when a user upgrades a site
to it; before that, they refuse every request.
"""

from uuid import UUID

from pydantic import TypeAdapter

from ucli.errors import UnwritableError
from ucli.filters import EQUALITY, LIKE, PRESENCE, SAME, Filterable, FilterProperty
from ucli.models import Metadata, Settings, WriteModel
from ucli.resources.editable import (
    Editable,
    EditableDetails,
    kept_by_console,
    unchanged,
)
from ucli.resources.listing import Endpoint
from ucli.resources.networks import NetworkId
from ucli.resources.sites import SiteId
from ucli.transport import Page, Transport

type FirewallZoneId = UUID


class _Zone(Settings):
    name: str
    """The zone's name; a system-defined zone's cannot change."""
    network_ids: tuple[NetworkId, ...]
    """The IDs of the gateway networks in the zone, perhaps none. A network
    put here leaves the zone it was in."""


class FirewallZoneWrite(_Zone, WriteModel):
    """A custom zone, or a system-defined zone's networks."""


class _Read(EditableDetails):
    id: FirewallZoneId
    metadata: Metadata


KEPT_BY_CONSOLE = kept_by_console(_Read)
"""What of a firewall zone a file read for a write may hold, and is ignored."""


class FirewallZone(_Zone, _Read):
    def as_write(self) -> FirewallZoneWrite:
        """What an update would send to keep the zone as it is; refused for
        a zone nobody may change."""
        _require_configurable(self)
        return unchanged(self, FirewallZoneWrite)


def _require_configurable(zone: FirewallZone) -> None:
    # The console fails with 500 on any update of a zone it does not let a
    # user configure: spec/known-differences.toml,
    # unconfigurable-zone-server-error.
    if zone.metadata.configurable is False:
        raise UnwritableError(
            f"The firewall zone '{zone.name}' is system-defined, and cannot be "
            f"changed.",
            fields=(),
            code="not_configurable",
        )


FIREWALL_ZONE_FILTERS = Filterable(
    properties=(
        FilterProperty(name="id", type="UUID", functions=EQUALITY),
        FilterProperty(name="name", type="STRING", functions=EQUALITY | LIKE),
        FilterProperty(name="metadata.origin", type="STRING", functions=EQUALITY),
        FilterProperty(
            name="metadata.configurable", type="BOOLEAN", functions=SAME | PRESENCE
        ),
    )
)

_PAGE = TypeAdapter(Page[FirewallZone])
_ZONE = TypeAdapter(FirewallZone)


class FirewallZones(Editable[FirewallZone, FirewallZone, FirewallZoneWrite]):
    """The firewall zones of the site ``site_id``."""

    def __init__(self, transport: Transport, site_id: SiteId) -> None:
        super().__init__(
            transport,
            Endpoint(
                path=f"sites/{site_id}/firewall/zones",
                filters=FIREWALL_ZONE_FILTERS,
                noun="firewall zone",
                # spec/known-differences.toml, unfiltered-total-count.
                total_counts_filter=False,
            ),
            page=_PAGE,
            details=_ZONE,
        )

    def _refuse_update(self, current: FirewallZone) -> None:
        _require_configurable(current)
        super()._refuse_update(current)
