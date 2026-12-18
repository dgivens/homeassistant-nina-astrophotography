"""The equipment disconnected alert, run rather than schema-checked."""

import asyncio
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.nina_astrophotography.const import DOMAIN

BLUEPRINT = "equipment_disconnected_alert.yaml"
SEQUENCER = "binary_sensor.rig_sequencer_running"
REACHABLE = "binary_sensor.rig_reachable"
FOCUSER = "sensor.rig_focuser_position"
FILTER = "select.rig_filter_wheel_filter"

INPUTS = {
    "sequencer_running": SEQUENCER,
    "rig_reachable": REACHABLE,
    "watched": [FOCUSER, FILTER],
    "notify_target": ["notify.phone"],
}

# The integration's own entities, for the runs against the fake rig.
RIG_INPUTS = {
    "sequencer_running": "binary_sensor.n_i_n_a_sequencer_running",
    "rig_reachable": "binary_sensor.n_i_n_a_reachable",
    "watched": ["sensor.n_i_n_a_camera_state"],
    "notify_target": ["notify.phone"],
}
AT = "2026-09-05T01:41:53.9-05:00"


@pytest.fixture
def notified(hass: HomeAssistant):
    return async_mock_service(hass, "notify", "send_message")


@pytest.fixture
def later(hass: HomeAssistant, freezer):
    """Move the clock on ten seconds at a time, so each timer runs at its own
    moment rather than every one at the end of the move.

    Not `async_block_till_done`: a run in its delay is a task it would wait on.
    """

    async def _later(minutes: float) -> None:
        for _ in range(round(minutes * 6)):
            freezer.tick(timedelta(seconds=10))
            async_fire_time_changed(hass)
            await _settle()

    return _later


async def _settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.fixture
async def running(hass: HomeAssistant, installed, freezer):
    """The blueprint over a rig mid-sequence, in its Targets area."""
    freezer.move_to("2026-11-22T05:00:00+00:00")
    hass.states.async_set(SEQUENCER, "on", {"area": "targets"})
    hass.states.async_set(REACHABLE, "on")
    hass.states.async_set(FOCUSER, "12000")
    hass.states.async_set(FILTER, "Ha")
    await installed(BLUEPRINT, INPUTS)


async def _disconnected(
    hass: HomeAssistant, device: str, change: str = "disconnected"
) -> None:
    """The bus event the integration fires for a `<DEVICE>-DISCONNECTED` push,
    or the `-CONNECTED` one that `change` names.
    """
    hass.bus.async_fire(
        f"nina_{device}_{change}",
        {
            "event": f"{device.upper()}-{change.upper()}",
            "time": dt_util.utcnow().isoformat(),
            "instance": "Rig",
            "entry_id": "01JTESTENTRY0000000000000",
            "data": {},
            "frame": None,
        },
    )
    await _settle()


async def _unavailable(hass: HomeAssistant, *entity_ids: str) -> None:
    for entity_id in entity_ids or (FOCUSER,):
        hass.states.async_set(entity_id, "unavailable")
    await _settle()


@pytest.mark.usefixtures("running")
@pytest.mark.parametrize(("minutes", "alerts"), [(0.9, 0), (1.1, 1)])
async def test_a_disconnect_event_alerts_a_minute_later(
    hass: HomeAssistant, notified, later, minutes: float, alerts: int
) -> None:
    await _disconnected(hass, "focuser")

    await later(minutes)

    assert len(notified) == alerts


@pytest.mark.usefixtures("running")
@pytest.mark.parametrize(
    ("device", "title"),
    [
        ("filterwheel", "🔌 Filter Wheel disconnected"),
        ("safety", "🔌 Safety Monitor disconnected"),
    ],
)
async def test_the_alert_names_the_device_from_its_event(
    hass: HomeAssistant, notified, later, device: str, title: str
) -> None:
    await _disconnected(hass, device)

    await later(2)

    assert [call.data["title"] for call in notified] == [title]


@pytest.fixture
def on_another_rig(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """The sequencer registered to a rig other than the events'.

    Before its state is set, which would take the entity id.
    """
    other = MockConfigEntry(domain=DOMAIN, title="other rig")
    other.add_to_hass(hass)
    entity_registry.async_get_or_create(
        "binary_sensor",
        DOMAIN,
        "sequencer_running",
        config_entry=other,
        suggested_object_id=SEQUENCER.split(".")[1],
    )


@pytest.mark.usefixtures("on_another_rig", "running")
async def test_another_rig_s_event_is_ignored(
    hass: HomeAssistant, notified, later
) -> None:
    await _disconnected(hass, "focuser")

    await later(2)

    assert len(notified) == 0


@pytest.mark.usefixtures("running")
async def test_the_flat_panel_is_left_out_by_default(
    hass: HomeAssistant, notified, later
) -> None:
    await _disconnected(hass, "flat")

    await later(2)

    assert len(notified) == 0


MUTES = [
    pytest.param(SEQUENCER, "on", {"area": "end"}, id="End area"),
    pytest.param(REACHABLE, "off", {}, id="unreachable"),
]


@pytest.mark.usefixtures("running")
@pytest.mark.parametrize(
    ("entity_id", "state", "attributes"),
    [*MUTES, pytest.param(SEQUENCER, "off", {}, id="sequence not running")],
)
async def test_a_disconnect_event_is_muted(
    hass: HomeAssistant,
    notified,
    later,
    entity_id: str,
    state: str,
    attributes: dict,
) -> None:
    hass.states.async_set(entity_id, state, attributes)
    await _disconnected(hass, "focuser")

    await later(2)

    assert len(notified) == 0


@pytest.mark.usefixtures("running")
@pytest.mark.parametrize(
    ("entity_id", "state", "attributes"),
    [*MUTES, pytest.param(SEQUENCER, "off", {"area": None}, id="sequence stopped")],
)
async def test_a_disconnect_event_is_muted_by_what_follows_it(
    hass: HomeAssistant,
    notified,
    later,
    entity_id: str,
    state: str,
    attributes: dict,
) -> None:
    """The sequence is read up to half a minute after a drop, so a stop or
    the End area shows late, and N.I.N.A. closing disconnects everything
    before it stops answering.
    """
    await _disconnected(hass, "focuser")
    await later(0.5)
    hass.states.async_set(entity_id, state, attributes)

    await later(1)

    assert len(notified) == 0


@pytest.mark.usefixtures("running")
async def test_an_end_area_that_opens_by_disconnecting_stays_quiet(
    hass: HomeAssistant, notified, later
) -> None:
    """Disconnect All as the End area's first step, and the sequence finished
    before the tree was read in it.
    """
    for device in ("camera", "mount", "focuser", "filterwheel", "guider"):
        await _disconnected(hass, device)
    await later(0.5)
    hass.states.async_set(SEQUENCER, "off", {"area": None})

    await later(1)

    assert len(notified) == 0


@pytest.mark.usefixtures("running")
async def test_a_device_back_within_the_minute_stays_quiet(
    hass: HomeAssistant, notified, later
) -> None:
    await _disconnected(hass, "focuser")
    await later(0.5)
    await _disconnected(hass, "focuser", "connected")

    await later(1)

    assert len(notified) == 0


@pytest.mark.usefixtures("running")
@pytest.mark.parametrize(("minutes", "alerts"), [(0.9, 0), (1.1, 1)])
async def test_a_watched_entity_unavailable_for_a_minute_alerts(
    hass: HomeAssistant, notified, later, minutes: float, alerts: int
) -> None:
    await _unavailable(hass)

    await later(minutes)

    assert len(notified) == alerts


@pytest.mark.usefixtures("running")
async def test_the_message_reads_without_a_consequence(
    hass: HomeAssistant, notified, later
) -> None:
    """An entity with no device behind it names no consequence."""
    await _unavailable(hass)

    await later(1.1)

    assert "  " not in notified[0].data["message"]


@pytest.mark.usefixtures("running")
async def test_entities_dropping_together_alert_for_each(
    hass: HomeAssistant, notified, later
) -> None:
    """A USB hub lost with the socket down: no event, and both timers end at
    once.
    """
    await _unavailable(hass, FOCUSER, FILTER)

    await later(2)

    assert len(notified) == 2


@pytest.mark.usefixtures("running")
@pytest.mark.parametrize(
    "dropped_after", [0.5, 2.5], ids=["during the outage", "as it ends"]
)
async def test_a_drop_across_an_outage_alerts_once(
    hass: HomeAssistant, notified, later, dropped_after: float
) -> None:
    """An entity unavailable for its minute while N.I.N.A. is unreachable is
    reported once N.I.N.A. is back; one that drops as it comes back, through
    its own trigger.
    """
    hass.states.async_set(REACHABLE, "off")
    await later(dropped_after)
    await _unavailable(hass)
    await later(2.5 - dropped_after)
    hass.states.async_set(REACHABLE, "on")
    await _settle()

    await later(3)

    assert len(notified) == 1


@pytest.mark.usefixtures("running")
async def test_an_entity_dropping_with_its_event_alerts_once(
    hass: HomeAssistant, notified, later
) -> None:
    await _disconnected(hass, "focuser")
    await _unavailable(hass)

    await later(3)

    assert len(notified) == 1


@pytest.mark.synthetic
async def test_a_pushed_disconnect_alerts_once_naming_the_device(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    installed,
    push,
    notified,
    later,
) -> None:
    """Through the integration: the push fires the event and the refresh it
    prompts makes the camera unavailable, which must not alert twice.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    await installed(BLUEPRINT, RIG_INPUTS)
    rig.goto("imaging_guiding_camera_down")
    push({"Event": "CAMERA-DISCONNECTED", "Time": AT})
    # The refresh the push prompts, awaited here: settling would wait out the
    # run's delay.
    await config_entry.runtime_data.coordinator.async_refresh()

    await later(3)

    assert [call.data["message"].split(" at ")[0] for call in notified] == [
        "N.I.N.A. Camera disconnected"
    ]


async def test_a_drop_the_socket_missed_alerts_through_the_entity(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    installed,
    notified,
    later,
) -> None:
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    await installed(BLUEPRINT, RIG_INPUTS)
    rig.goto("imaging_guiding_camera_down")
    await config_entry.runtime_data.coordinator.async_refresh()

    await later(2)

    assert [call.data["title"] for call in notified] == ["🔌 Camera disconnected"]


async def test_an_entity_of_equipment_not_ticked_stays_quiet(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    installed,
    notified,
    later,
) -> None:
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    await installed(BLUEPRINT, RIG_INPUTS | {"equipment": ["focuser"]})
    rig.goto("imaging_guiding_camera_down")
    await config_entry.runtime_data.coordinator.async_refresh()

    await later(2)

    assert len(notified) == 0


async def test_losing_the_rig_does_not_alert(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    installed,
    outage,
    notified,
    later,
) -> None:
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    await installed(BLUEPRINT, RIG_INPUTS)
    await outage()

    await later(2)

    assert len(notified) == 0
