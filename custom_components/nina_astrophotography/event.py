"""`event.nina_error`: failures that are occurrences, not conditions.

**Best-effort.** The plugin scrapes `ERROR-*` events from N.I.N.A.'s log:
`ERROR-PLATESOLVE` matches ASTAP only, and `ERROR-AF` never fires, so the
autofocus arm is the fold's hung verdict instead: a run that wrote no report
and went unanswered past the profile's timeout. `CAMERA-DOWNLOAD-TIMEOUT`
is named from the plugin's source, unconfirmed on the wire.
"""

from homeassistant.components.event import EventEntity, EventEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api.models import NinaEvent
from .coordinator import NinaConfigEntry, NinaCoordinator
from .entity import NinaEntity

PARALLEL_UPDATES = 0

PLATESOLVE_FAILED = "platesolve_failed"
CAMERA_DOWNLOAD_TIMEOUT = "camera_download_timeout"
AUTOFOCUS_TIMEOUT = "autofocus_timeout"

# The wire's event name → the event type this entity fires.
_FROM_SOCKET = {
    "ERROR-PLATESOLVE": PLATESOLVE_FAILED,
    "CAMERA-DOWNLOAD-TIMEOUT": CAMERA_DOWNLOAD_TIMEOUT,
}

DESCRIPTION = EventEntityDescription(
    key="nina_error",
    translation_key="nina_error",
    entity_category=EntityCategory.DIAGNOSTIC,
    event_types=[PLATESOLVE_FAILED, CAMERA_DOWNLOAD_TIMEOUT, AUTOFOCUS_TIMEOUT],
)


def _hung(coordinator: NinaCoordinator) -> bool:
    return coordinator.data.session.autofocus.failure == "hung"


class NinaErrorEvent(NinaEntity, EventEntity):
    """One entity for three failures, on the hub.

    Plate-solve and download failures arrive on the socket, so it subscribes
    to the stream. An autofocus timeout is an absence, so it watches the
    fold's verdict for its rising edge.
    """

    entity_description = DESCRIPTION

    def __init__(self, coordinator: NinaCoordinator, entry: NinaConfigEntry) -> None:
        super().__init__(coordinator, entry, DESCRIPTION.key)
        self._entry = entry
        # A failure from before Home Assistant started does not fire.
        self._autofocus_hung = _hung(coordinator)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._entry.runtime_data.events.subscribe(self._pushed))

    @callback
    def _pushed(self, event: NinaEvent) -> None:
        """Fire on a live socket event; replay does not reach subscribers."""
        event_type = _FROM_SOCKET.get(event.name)
        if event_type is None:
            return
        self._trigger_event(event_type)
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Fire on the rising edge of the fold's hung-autofocus verdict."""
        hung = _hung(self.coordinator)
        if hung and not self._autofocus_hung:
            self._trigger_event(AUTOFOCUS_TIMEOUT)
        self._autofocus_hung = hung
        super()._handle_coordinator_update()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NinaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([NinaErrorEvent(entry.runtime_data.coordinator, entry)])
