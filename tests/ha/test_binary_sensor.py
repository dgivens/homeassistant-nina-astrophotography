"""Binary sensors: what was cut, what survived, and the safety polarity.

Every assertion goes through `hass.states` or the entity registry — the
registry for the long tail, which ships disabled and so has no state.
"""

from datetime import datetime, timedelta

from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN  # pyright: ignore[reportPrivateImportUsage]
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.nina_astrophotography.api.errors import NinaRequestError
from custom_components.nina_astrophotography.api.v2.client import NinaClientV2
from custom_components.nina_astrophotography.polling import TierSchedule
from ha.registry import registered
from helpers import image_saved, state_of

AUTOFOCUS_FAILED = "binary_sensor.n_i_n_a_focuser_autofocus_failed"
AUTOFOCUS_RUNNING = "binary_sensor.n_i_n_a_focuser_autofocus_running"
MONITOR_CONNECTED = "binary_sensor.n_i_n_a_safety_monitor_connected"
SEQUENCER_RUNNING = "binary_sensor.n_i_n_a_sequencer_running"
IMAGING = "binary_sensor.n_i_n_a_imaging"
SEQUENCE_WAITING = "binary_sensor.n_i_n_a_sequence_waiting"
UNSAFE = "binary_sensor.n_i_n_a_safety_monitor_unsafe"
REACHABLE = "binary_sensor.n_i_n_a_reachable"
MERIDIAN_FLIP = "binary_sensor.n_i_n_a_mount_meridian_flip"
BEHIND_COVER = "binary_sensor.n_i_n_a_flat_panel_light_frames_behind_closed_cover"

_SEQUENCE_FINISHED = {"Event": "SEQUENCE-FINISHED", "Time": "2026-09-05T01:52:10-05:00"}


@pytest.mark.parametrize(
    "key",
    [
        # §5.2.1 — availability carries these.
        "camera_connected",
        "mount_connected",
        "focuser_connected",
        "filterwheel_connected",
        "guider_connected",
        "rotator_connected",
        "dome_connected",
        "flatdevice_connected",
        "weather_connected",
        "switch_connected",
        # §5.2.3 — read-only mirrors of a switch, number, select or sensor.
        "camera_cooling_enabled",
        "camera_dew_heater_on",
        "dome_following",
        "rotator_reversed",
        "guider_is_guiding",
        "dome_shutter_open",
        "flatdevice_cover_open",
        "flatdevice_light_on",
        "mount_tracking",
        "livestack_running",
        # No `Slewing` on MountModel: nothing above the seam can compute it.
        "mount_slewing",
        # Not reused: 1.4.5's `_sequence_running` published the imaging
        # heuristic, and `sequencer_running` answers a different question.
        "sequence_running",
    ],
)
async def test_the_cut_binary_sensors_are_not_registered(
    loaded_entry: MockConfigEntry, entity_registry, key: str
) -> None:
    assert registered(BINARY_SENSOR_DOMAIN, entity_registry, loaded_entry, key) is None


@pytest.mark.parametrize(
    "suffix",
    # The four 1.4.5 spellings are the point: a survivor keeps its unique_id,
    # so an upgraded install keeps the registry row and the automations on it.
    [
        "safetymonitor_is_safe",
        "safetymonitor_connected",
        "mount_parked",
        "camera_exposing",
        "mount_at_home",
        "focuser_is_moving",
        "filterwheel_is_moving",
        "rotator_is_moving",
        "rotator_synced",
        "autofocus_failed",
        "autofocus_running",
    ],
)
async def test_the_kept_binary_sensors_are_registered(
    loaded_entry: MockConfigEntry, entity_registry, suffix: str
) -> None:
    """The dome's are absent: the reference rig has none, so §5.2.2 gates them
    out. `test_dome.py` covers them against the simulator's.
    """
    assert (
        registered(BINARY_SENSOR_DOMAIN, entity_registry, loaded_entry, suffix)
        is not None
    )


@pytest.mark.parametrize(
    ("state", "expected"),
    [("imaging", "on"), ("imaging_guiding", "off")],
    ids=["IsSafe false", "IsSafe true"],
)
async def test_the_safety_sensor_reads_on_when_conditions_are_unsafe(
    hass: HomeAssistant, advance, state: str, expected: str
) -> None:
    """HA's SAFETY device class is on = problem, and the shipped blueprint
    triggers on `to: "on"`. Backwards, it ships an abort that fires when the
    sky clears and stays silent under cloud.
    """
    await advance(state)
    assert state_of(hass, UNSAFE).state == expected


@pytest.mark.parametrize(
    ("entity_id", "expected"),
    [(MONITOR_CONNECTED, "off"), (UNSAFE, "unavailable")],
    ids=["the connectivity sensor", "the safety sensor"],
)
async def test_only_the_connectivity_sensor_survives_the_monitors_disconnection(
    hass: HomeAssistant, advance, entity_id: str, expected: str
) -> None:
    """The one §7.3 level-2 exemption, and its boundary.

    A roof-close automation triggering on `to: "off"` must still fire when the
    monitor itself drops out, and `to: "unavailable"` cannot substitute — it
    conflates device-disconnected, N.I.N.A.-unreachable, HA-restarting and
    coordinator-failed. The exemption is per descriptor, not per device.
    """
    await advance("safety_monitor_disconnected")
    assert state_of(hass, entity_id).state == expected


async def test_reachable_turns_off_on_the_first_missed_poll(
    hass: HomeAssistant, loaded_entry, advance
) -> None:
    """Inside the grace, when every other entity still shows its last value."""
    await advance("nina_unreachable")
    assert state_of(hass, REACHABLE).state == "off"


async def test_reachable_stays_available_through_an_outage(
    hass: HomeAssistant, outage, loaded_entry
) -> None:
    await outage()
    assert state_of(hass, REACHABLE).state == "off"


async def test_reachable_turns_off_with_no_grace_to_hold(
    hass: HomeAssistant, config_entry: MockConfigEntry, rig
) -> None:
    """The failure that marks every other entity unavailable must still reach
    the one that reports it.
    """
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, options={"outage_grace": 0})
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    rig.goto("nina_unreachable")
    await config_entry.runtime_data.coordinator.async_refresh()
    assert state_of(hass, REACHABLE).state == "off"


@pytest.mark.parametrize("answer", ["imaging", "refusal"])
async def test_an_answer_turns_reachable_back_on(
    hass: HomeAssistant, outage, loaded_entry, advance, monkeypatch, answer
) -> None:
    """A refusal is an answer too: the rig is up."""
    await outage()
    if answer == "refusal":
        monkeypatch.setattr(NinaClientV2, "get_equipment", _refusing)
    await advance("imaging")
    assert state_of(hass, REACHABLE).state == "on"


async def _refusing(self):
    raise NinaRequestError("400")


async def test_an_unreachable_rig_still_makes_the_connectivity_sensor_unavailable(
    hass: HomeAssistant, outage, loaded_entry
) -> None:
    """Level 1 is not exempted: nothing is known about the monitor when nothing
    is known about the rig.
    """
    await outage()
    assert state_of(hass, MONITOR_CONNECTED).state == "unavailable"


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("sequence_complete_tracking_off", "off"),
        ("imaging_guiding", "on"),
    ],
)
async def test_imaging_follows_activity_and_not_node_status(
    hass: HomeAssistant, advance, state: str, expected: str
) -> None:
    """Frames arriving, never the tree: a sequence executing a wait reads
    RUNNING throughout and takes nothing.
    """
    await advance(state)
    assert state_of(hass, IMAGING).state == expected


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(15, "on"), (130, "off")],
    ids=["downloading and saving", "no frame saved two minutes on"],
)
async def test_imaging_holds_from_the_end_of_an_exposure_until_its_save(
    hass: HomeAssistant,
    config_entry,
    rig,
    set_up_at,
    freezer,
    seconds: int,
    expected: str,
) -> None:
    """`IsExposing` is false from the end of the exposure until the save, and
    on a sub longer than five minutes the previous save is older than that.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    rig.goto("imaging_guiding_exposure_ended")
    await _poll_after(hass, freezer, seconds)
    assert state_of(hass, IMAGING).state == expected


@pytest.mark.synthetic
async def test_sequence_finished_ends_the_exposure_hold(
    hass: HomeAssistant, config_entry, rig, set_up_at, freezer, push
) -> None:
    """`imaging_guiding_exposure_ended` moves the camera to `IsExposing` false,
    `CameraState` `Idle`.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    rig.goto("imaging_guiding_exposure_ended")
    push(_SEQUENCE_FINISHED)
    await _poll_after(hass, freezer, 15)
    assert state_of(hass, IMAGING).state == "off"


@pytest.mark.synthetic
async def test_a_sequence_finished_during_a_poll_ends_the_exposure_hold(
    hass: HomeAssistant, config_entry, rig, set_up_at, freezer, push
) -> None:
    """The event lands after `/equipment/info` has read the camera exposing,
    so that snapshot is already stale. `imaging_guiding_exposure_ended` moves
    the camera to `IsExposing` false, `CameraState` `Idle`.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    rig.on_read("/application-start", lambda: push(_SEQUENCE_FINISHED))
    await _poll_after(hass, freezer, 11)
    rig.goto("imaging_guiding_exposure_ended")
    await _poll_after(hass, freezer, 11)
    assert state_of(hass, IMAGING).state == "off"


async def _poll_after(hass: HomeAssistant, freezer, seconds: float) -> None:
    """Move the clock on and let the coordinator's poll run."""
    freezer.tick(seconds)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("state", "now", "expected"),
    [
        ("scheduler_waiting", "2026-09-16T01:45:00+00:00", "on"),
        ("sequence_stopped", "2026-09-16T01:45:00+00:00", "off"),
        ("wait_for_time", "2026-11-11T23:57:00+00:00", "on"),
    ],
    ids=[
        "Target Scheduler waiting until 21:05",
        "stopped, with that wait still in the history",
        "the sequence's own Wait for Time, with no TS-WAITSTART",
    ],
)
async def test_the_waiting_sensor_reads_the_wait_in_progress(
    hass: HomeAssistant,
    config_entry,
    rig,
    freezer,
    state: str,
    now: str,
    expected: str,
    set_up_at,
) -> None:
    """There is no TS-WAITSTOP: `sequence_stopped` still holds two TS-WAITSTART
    naming 21:05, so a sensor keyed on the newest wait alone would report a
    stopped rig as waiting. A sequence's own wait sends no event at all.
    """
    freezer.move_to(now)
    await set_up_at(hass, config_entry, rig, state)
    assert state_of(hass, SEQUENCE_WAITING).state == expected


async def test_a_wait_for_time_is_over_at_its_own_end(
    hass: HomeAssistant, config_entry, rig, set_up_at, freezer
) -> None:
    """A rig that is not imaging has `/sequence/json` read every five minutes,
    and the read after the end can still show the wait running.
    """
    freezer.move_to("2026-11-11T23:57:00+00:00")
    await set_up_at(hass, config_entry, rig, "wait_for_time")
    freezer.move_to("2026-11-12T00:07:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    waiting = state_of(hass, SEQUENCE_WAITING)
    ended = waiting.attributes["recent_waits"][0]
    assert (waiting.state, ended["kind"], ended["ended_at"]) == (
        "off",
        "time",
        datetime.fromisoformat("2026-11-11T18:06:18.99998-06:00"),
    )


@pytest.mark.parametrize(
    "later", ["2026-11-24T02:30:00+00:00", "2026-11-24T03:30:00+00:00"]
)
async def test_an_altitude_wait_past_its_expected_time_still_reads_waiting(
    hass: HomeAssistant, config_entry, rig, set_up_at, freezer, later: str
) -> None:
    """N.I.N.A.'s estimate is printed to the minute, and the wait runs until
    the altitude is reached.
    """
    freezer.move_to("2026-11-24T01:58:00+00:00")
    await set_up_at(hass, config_entry, rig, "simulator_altitude_wait")
    freezer.move_to(later)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert state_of(hass, SEQUENCE_WAITING).state == "on"


async def test_the_sequencer_runs_through_a_wait_that_takes_no_frames(
    hass: HomeAssistant, config_entry, rig, set_up_at
) -> None:
    """The two entities read the two fields, and a wait is where they diverge —
    which is what the shutdown blueprint waits on, and what the meridian
    blueprint gates on.
    """
    await set_up_at(hass, config_entry, rig, "scheduler_waiting")
    assert state_of(hass, SEQUENCER_RUNNING).state == "on"
    assert state_of(hass, IMAGING).state == "off"


@pytest.mark.parametrize(
    ("state", "area"),
    [
        ("wait_for_time", "start"),
        ("imaging_guiding", "targets"),
        pytest.param("parked_in_end_area", "end", marks=pytest.mark.synthetic),
        ("sequence_stopped", None),
    ],
)
async def test_the_sequencer_names_the_area_it_is_running(
    hass: HomeAssistant, config_entry, rig, set_up_at, state: str, area: str | None
) -> None:
    """The End area parks and warms the camera on purpose, which the stall
    alert must tell from a park mid-night.
    """
    await set_up_at(hass, config_entry, rig, state)
    assert state_of(hass, SEQUENCER_RUNNING).attributes["area"] == area


@pytest.mark.synthetic
async def test_the_sequencer_dates_the_area_from_the_read_that_first_showed_it(
    hass: HomeAssistant, config_entry, rig, set_up_at, freezer
) -> None:
    entered = dt_util.utcnow()
    await set_up_at(hass, config_entry, rig, "parked_in_end_area")
    freezer.tick(timedelta(minutes=10))
    await config_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, SEQUENCER_RUNNING).attributes["area_since"] == entered


@pytest.mark.parametrize(
    ("state", "expected"),
    [("imaging", True), ("sequence_stopped", False), ("wait_for_time", False)],
    ids=["ran to its end", "stopped by hand", "before its targets"],
)
async def test_the_sequencer_says_whether_target_scheduler_finished(
    hass: HomeAssistant, config_entry, rig, set_up_at, state: str, expected: bool
) -> None:
    await set_up_at(hass, config_entry, rig, state)
    attributes = state_of(hass, SEQUENCER_RUNNING).attributes
    assert attributes["scheduler_finished"] is expected


@pytest.mark.synthetic
async def test_a_sequence_leaves_its_end_area_and_stops_in_one_change(
    hass: HomeAssistant, config_entry, rig, set_up_at, push, freezer
) -> None:
    """The night ended early alert tells the stop after an End area by the
    area the sensor held just before it.
    """
    await set_up_at(hass, config_entry, rig, "parked_in_end_area")
    seen: list[State | None] = []
    async_track_state_change_event(
        hass,
        SEQUENCER_RUNNING,
        callback(lambda event: seen.append(event.data["new_state"])),
    )
    rig.goto("sequence_stopped")
    push(_SEQUENCE_FINISHED)
    freezer.tick(timedelta(minutes=6))
    await config_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert [(s.state, s.attributes["area"]) for s in seen if s] == [("off", None)]


def _restart_cut(hass: HomeAssistant) -> dict[str, object]:
    attributes = state_of(hass, SEQUENCER_RUNNING).attributes
    keys = ("restart_seen_at", "restart_cut_area", "restart_cut_unsafe")
    return {key: attributes[key] for key in keys}


NOTHING_CUT = {
    "restart_seen_at": None,
    "restart_cut_area": None,
    "restart_cut_unsafe": None,
}


@pytest.mark.parametrize("long_outage", [False, True], ids=["at once", "after outage"])
async def test_a_restart_stops_the_sequencer_and_says_what_it_cut_short(
    hass: HomeAssistant,
    config_entry,
    rig,
    freezer,
    set_up_at,
    advance_to,
    outage,
    long_outage: bool,
) -> None:
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    if long_outage:
        await outage()
    await advance_to("nina_restarted")
    assert state_of(hass, SEQUENCER_RUNNING).state == "off"
    assert _restart_cut(hass) == {
        "restart_seen_at": dt_util.utcnow(),
        "restart_cut_area": "targets",
        "restart_cut_unsafe": False,
    }


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("monitor", "unsafe"),
    [({"IsSafe": False}, True), (None, None)],
    ids=["unsafe", "no reading"],
)
async def test_a_restart_keeps_the_safety_monitors_last_reading(
    hass: HomeAssistant,
    config_entry,
    rig,
    set_up_at,
    advance_to,
    monitor: dict | None,
    unsafe: bool | None,
) -> None:
    rig.goto("imaging_guiding")
    rig.serve_device("SafetyMonitor", monitor)
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    await advance_to("nina_restarted")
    assert _restart_cut(hass)["restart_cut_unsafe"] is unsafe


@pytest.mark.parametrize(
    ("before", "area"),
    [
        pytest.param("parked_in_end_area", "end", marks=pytest.mark.synthetic),
        ("sequence_stopped", None),
    ],
    ids=["in its end area", "nothing running"],
)
async def test_a_restart_names_the_area_it_cut_short(
    hass: HomeAssistant,
    config_entry,
    rig,
    set_up_at,
    advance_to,
    before: str,
    area: str | None,
) -> None:
    await set_up_at(hass, config_entry, rig, before)
    await advance_to("nina_restarted")
    assert _restart_cut(hass)["restart_cut_area"] == area


async def test_a_restart_reads_the_new_sequence_without_waiting_for_its_tier(
    hass: HomeAssistant, config_entry, rig, freezer, set_up_at, advance_to
) -> None:
    """An idle rig's sequence is otherwise read every five minutes."""
    await set_up_at(hass, config_entry, rig, "scheduler_waiting")
    freezer.tick(TierSchedule.SEQUENCE_DEBOUNCE)
    await advance_to("wait_for_time")
    assert state_of(hass, SEQUENCER_RUNNING).attributes["area"] == "start"


async def test_an_outage_without_a_restart_keeps_the_last_one(
    hass: HomeAssistant, config_entry, rig, set_up_at, advance_to, outage
) -> None:
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    await advance_to("nina_restarted")
    before = _restart_cut(hass)
    await outage()
    await advance_to("nina_restarted")
    assert _restart_cut(hass) == before


async def test_reloading_the_entry_is_not_a_restart(
    hass: HomeAssistant, config_entry, rig, set_up_at
) -> None:
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _restart_cut(hass) == NOTHING_CUT


@pytest.mark.synthetic
async def test_a_restart_whose_start_reads_null_at_first_is_one_restart(
    hass: HomeAssistant, config_entry, rig, freezer, set_up_at, advance_to
) -> None:
    """The emptied history gives it away before `/application-start` does."""
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    start = rig.states["nina_restarted"]["/application-start"]
    rig.goto("nina_restarted")
    rig.respond("/application-start", {**start, "Response": None})
    await advance_to("nina_restarted")
    seen = _restart_cut(hass)
    rig.respond("/application-start", start)
    freezer.tick(10)
    await advance_to("nina_restarted")
    assert (seen["restart_cut_area"], _restart_cut(hass)) == ("targets", seen)


@pytest.mark.parametrize(
    "suffix", ["focuser_is_moving", "filterwheel_is_moving", "rotator_is_moving"]
)
async def test_the_long_tail_ships_diagnostic_and_disabled(
    loaded_entry: MockConfigEntry, entity_registry, suffix: str
) -> None:
    """Gold entity-category / entity-disabled-by-default. The dome's are in
    `test_dome.py`: the reference rig has none.
    """
    row = entity_registry.async_get(
        registered(BINARY_SENSOR_DOMAIN, entity_registry, loaded_entry, suffix)
    )
    assert (row.entity_category, row.disabled_by is not None) == (
        EntityCategory.DIAGNOSTIC,
        True,
    )


async def test_the_synced_sensor_ships_enabled_and_uncategorised(
    loaded_entry: MockConfigEntry, entity_registry
) -> None:
    """The observatory card reads it."""
    row = entity_registry.async_get(
        registered(
            BINARY_SENSOR_DOMAIN, entity_registry, loaded_entry, "rotator_synced"
        )
    )
    assert (row.entity_category, row.disabled_by) == (None, None)


async def test_a_device_observed_after_setup_gets_its_entities(
    hass: HomeAssistant, config_entry: MockConfigEntry, rig, caplog, set_up_at
) -> None:
    """Equipment routinely connects long after Home Assistant starts, and the
    focuser carries no DeviceId in the partial-connection capture.

    The second refresh pins the other half of the rule: the listener runs on
    every publish, so without the `added` set it would re-add every descriptor.
    The entity registry cannot show that — Home Assistant recognises the
    re-added `unique_id`, refuses the entity and logs it — so the assertion is
    on the log line, which is the only observable difference.
    """
    await set_up_at(hass, config_entry, rig, "partial_equipment_connection")
    assert hass.states.get(AUTOFOCUS_FAILED) is None

    coordinator = config_entry.runtime_data.coordinator
    rig.goto("imaging")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(AUTOFOCUS_FAILED) is not None

    caplog.clear()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert "does not generate unique IDs" not in caplog.text


async def test_a_hub_entity_is_not_on_an_equipment_device(
    loaded_entry: MockConfigEntry, entity_registry, device_registry
) -> None:
    """`kind=None` puts a rig-scoped entity on the hub (§5.1), which is what
    keeps `binary_sensor.<instance>_sequencer_running` free of a device word.
    """
    entry = entity_registry.async_get(SEQUENCER_RUNNING)
    assert device_registry.async_get(entry.device_id).name == "N.I.N.A."


@pytest.mark.synthetic
async def test_a_rejected_run_raises_the_problem_and_publishes_what_it_was_judged_against(
    hass: HomeAssistant, inside_the_guiding_session, config_entry, rig, set_up_at
) -> None:
    """The failure that costs a night: the run writes its report, with no
    verdict on it, and the AUTOFOCUS-FINISHED that marks a run accepted never
    comes. `on` alone cannot be acted on, so the R² against the profile's
    `RSquaredThreshold` rides along.
    """
    await set_up_at(hass, config_entry, rig, "autofocus_rejected_on_r_squared")
    problem = state_of(hass, AUTOFOCUS_FAILED)
    assert problem.state == "on"
    assert problem.attributes["reason"] == "rejected"
    assert (
        problem.attributes["r_squared"]
        < problem.attributes["r_squared_threshold"]
        == 0.7
    )


_AUTOFOCUS_STARTING = {
    "Event": "AUTOFOCUS-STARTING",
    "Time": "2026-09-05T01:57:00-05:00",
}


@pytest.mark.synthetic
async def test_a_report_with_no_finished_after_its_start_reads_rejected(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    freezer,
    push,
    socket_state,
) -> None:
    """Nothing announces a rejected run, so its report is read while a run
    is in progress rather than waiting for the five-minute floor.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    socket_state(config_entry, connected=True)
    push(_AUTOFOCUS_STARTING)
    rig.goto("autofocus_reported_at_0159")
    await _poll_after(hass, freezer, 11)
    assert state_of(hass, AUTOFOCUS_FAILED).attributes["reason"] == "rejected"


@pytest.mark.synthetic
async def test_an_autofocus_still_adding_points_is_not_failed(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    freezer,
    push,
    socket_state,
) -> None:
    """Twelve minutes in, with long focus exposures. N.I.N.A.'s own
    autofocus has no run timeout, so only the run going quiet ends it.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    socket_state(config_entry, connected=True)
    push({**_AUTOFOCUS_STARTING, "Time": "2026-09-05T01:48:00-05:00"})
    for minute in range(50, 60, 2):
        push(
            {
                "Event": "AUTOFOCUS-POINT-ADDED",
                "Time": f"2026-09-05T01:{minute}:00-05:00",
                "Position": 2472,
                "HFR": 4.19,
            }
        )
    await _poll_after(hass, freezer, 11)
    assert state_of(hass, AUTOFOCUS_FAILED).state == "off"


@pytest.mark.synthetic
async def test_a_missing_finished_is_no_evidence_until_the_socket_first_connects(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    freezer,
    push,
    socket_state,
) -> None:
    """Setup replays `/event-history` before the socket connects, so events
    between the two are recovered only by the replay after it does. Until
    then the report alone judges the run, and this one fitted well.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    push({**_AUTOFOCUS_STARTING, "Time": "2026-09-05T02:00:30-05:00"})
    rig.goto("autofocus_reported_at_0201")
    await _poll_after(hass, freezer, 150)
    before = state_of(hass, AUTOFOCUS_FAILED).state

    socket_state(config_entry, connected=True)
    await _poll_after(hass, freezer, 11)
    assert (before, state_of(hass, AUTOFOCUS_FAILED).state) == ("off", "on")


@pytest.mark.synthetic
async def test_a_missing_finished_is_no_evidence_until_the_replay_after_a_drop(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    freezer,
    push,
    socket_state,
) -> None:
    """A run reported after the socket dropped may have been answered while
    it was down. Until `/event-history` is replayed, only the report itself
    judges the run, and this one fitted well.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    socket_state(config_entry, connected=True)
    await _poll_after(hass, freezer, 11)
    push({**_AUTOFOCUS_STARTING, "Time": "2026-09-05T01:55:00-05:00"})
    socket_state(config_entry, connected=False)
    rig.goto("autofocus_reported_at_0159")
    await _poll_after(hass, freezer, 11)
    before = state_of(hass, AUTOFOCUS_FAILED).state

    socket_state(config_entry, connected=True)
    await hass.async_block_till_done()
    assert (before, state_of(hass, AUTOFOCUS_FAILED).state) == ("off", "on")


@pytest.mark.parametrize(
    ("clock", "rig_state", "verdict", "attributes"),
    [
        # The same captured report unmodified: 0.971 against a 0.7 threshold.
        # The threshold is published whether or not anything failed: it says how
        # much headroom a passing run had. The sequence's refocus threshold
        # rides along for the autofocus card to flag drift against.
        (
            "inside_the_guiding_session",
            "imaging_guiding",
            "off",
            {
                "reason": None,
                "r_squared_threshold": 0.7,
                "refocus_temperature_delta": 2.0,
            },
        ),
        # There is no autofocus-failed event: the dawn night's eighth
        # AUTOFOCUS-STARTING going unanswered past the timeout is the whole
        # signal. A run that hangs never writes a report, so `last-af` still
        # holds the previous one and the reason says so.
        ("inside_the_dawn_session", "autofocus_timed_out", "on", {"reason": "hung"}),
        # The report file outlives a restart, and with no frozen clock this runs
        # a day or more after the capture, so the same rejected report is
        # older than the session. Believing it would raise a problem every
        # time Home Assistant started.
        (None, "autofocus_rejected_on_r_squared", "off", {}),
        pytest.param(
            None,
            "autofocus_focus_outside_the_sweep",
            "off",
            {},
            marks=pytest.mark.synthetic,
        ),
        # FINISHED means accepted, whatever the R²: the autofocuser may have
        # judged the fit on χ², or refitted it after the check.
        pytest.param(
            "inside_the_guiding_session",
            "autofocus_accepted_with_a_low_r_squared",
            "off",
            {"reason": None, "r_squared": 0.42},
            marks=pytest.mark.synthetic,
        ),
        # No FINISHED and nothing in the report to say why.
        pytest.param(
            "inside_the_guiding_session",
            "autofocus_rejected",
            "on",
            {"reason": "rejected"},
            marks=pytest.mark.synthetic,
        ),
        # The trend line's 0.0 is not what a hyperbolic run is judged on.
        pytest.param(
            "inside_the_guiding_session",
            "autofocus_hyperbolic_with_a_flat_trend_line",
            "off",
            {"reason": None, "r_squared": 0.988},
            marks=pytest.mark.synthetic,
        ),
        # A threshold of 0 or below turns N.I.N.A.'s R² check off, and an R²
        # can be negative: the run was applied, so nothing judges it.
        pytest.param(
            "inside_the_guiding_session",
            "autofocus_fitted_badly_with_the_r_squared_check_off",
            "off",
            {"reason": None, "r_squared": -0.3, "r_squared_threshold": None},
            marks=pytest.mark.synthetic,
        ),
        # Focus outside the positions the sweep measured is rejected whatever
        # the fit scored, with the R² check off, and with no R² at all.
        pytest.param(
            "inside_the_guiding_session",
            "autofocus_focus_outside_the_sweep",
            "on",
            {"reason": "out_of_range"},
            marks=pytest.mark.synthetic,
        ),
        pytest.param(
            "inside_the_guiding_session",
            "autofocus_outside_the_sweep_with_the_r_squared_check_off",
            "on",
            {"reason": "out_of_range"},
            marks=pytest.mark.synthetic,
        ),
        pytest.param(
            "inside_the_guiding_session",
            "autofocus_outside_the_sweep_with_no_r_squared",
            "on",
            {"reason": "out_of_range"},
            marks=pytest.mark.synthetic,
        ),
        # The R² check runs first, so it names a run failing both.
        pytest.param(
            "inside_the_guiding_session",
            "autofocus_rejected_on_r_squared_outside_the_sweep",
            "on",
            {"reason": "rejected"},
            marks=pytest.mark.synthetic,
        ),
    ],
    ids=[
        "fitted well",
        "unanswered start",
        "report older than the session",
        "out-of-range report older than the session",
        "accepted with a low R²",
        "rejected with a good fit",
        "unused curve fitted badly",
        "R² check off",
        "focus outside the sweep",
        "outside the sweep with the R² check off",
        "outside the sweep with no R²",
        "fitted badly and outside the sweep",
    ],
)
async def test_the_autofocus_problem_sensor_judges_this_sessions_runs(
    hass: HomeAssistant,
    config_entry,
    rig,
    set_up_at,
    request: pytest.FixtureRequest,
    clock: str | None,
    rig_state: str,
    verdict: str,
    attributes: dict,
) -> None:
    if clock:
        request.getfixturevalue(clock)
    await set_up_at(hass, config_entry, rig, rig_state)
    problem = state_of(hass, AUTOFOCUS_FAILED)
    assert problem.state == verdict
    assert {key: problem.attributes[key] for key in attributes} == attributes


@pytest.fixture
async def before_flip(
    hass: HomeAssistant,
    config_entry,
    rig,
    push,
    set_up_at,
    inside_the_guiding_session,
) -> None:
    """The rig at `imaging_guiding` with a bare `MOUNT-BEFORE-FLIP` pushed,
    fabricated: no capture holds a flip underway.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    push({"Event": "MOUNT-BEFORE-FLIP"})
    await hass.async_block_till_done()


@pytest.mark.synthetic
async def test_the_flip_sensor_runs_from_the_flips_start_to_its_end(
    hass: HomeAssistant, before_flip, push, freezer
) -> None:
    """Fabricates the bare `MOUNT-AFTER-FLIP` push."""
    during = state_of(hass, MERIDIAN_FLIP).state
    freezer.tick(timedelta(minutes=2))
    push({"Event": "MOUNT-AFTER-FLIP"})
    await hass.async_block_till_done()
    assert (during, state_of(hass, MERIDIAN_FLIP).state) == ("on", "off")


@pytest.mark.synthetic
async def test_the_flip_sensor_dates_the_flips_end(
    hass: HomeAssistant, before_flip, push, freezer
) -> None:
    """Fabricates the bare `MOUNT-AFTER-FLIP` push. The stall alert restarts
    its quiet clock from this, which a reconnect does not move.
    """
    freezer.tick(timedelta(minutes=2))
    push({"Event": "MOUNT-AFTER-FLIP"})
    await hass.async_block_till_done()
    assert state_of(hass, MERIDIAN_FLIP).attributes["ended_at"] == dt_util.utcnow()


@pytest.mark.synthetic
async def test_the_flip_slews_when_the_tracked_countdown_reaches_the_window(
    hass: HomeAssistant, before_flip
) -> None:
    """The capture's mount reads 2.1036 h to the flip and its profile a
    15 − 5 minute window, so with the clock frozen N.I.N.A. would wait 116.2
    minutes.
    """
    slews_at = state_of(hass, MERIDIAN_FLIP).attributes["slews_at"]
    waits = slews_at - dt_util.utcnow()
    assert waits == timedelta(hours=2.1036111110833335) - timedelta(minutes=10)


@pytest.mark.synthetic
async def test_the_slew_estimate_survives_the_wait_with_tracking_off(
    hass: HomeAssistant, config_entry, rig, before_flip, freezer
) -> None:
    """A poll during the wait reads no countdown, and must not lose the one
    read before it.
    """
    placed = state_of(hass, MERIDIAN_FLIP).attributes["slews_at"]
    freezer.tick(timedelta(seconds=10))
    rig.goto("waiting_to_flip")
    await config_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state_of(hass, MERIDIAN_FLIP).attributes["slews_at"] == placed


@pytest.mark.synthetic
async def test_a_flip_that_lapsed_without_its_end_does_not_hold_the_next(
    hass: HomeAssistant, config_entry, before_flip, push, freezer
) -> None:
    """The first flip's 116-minute wait and its hour of steps pass with no
    `MOUNT-AFTER-FLIP`, so the next flip must be placed from a fresh reading.
    """
    freezer.tick(timedelta(hours=3))
    await config_entry.runtime_data.coordinator.async_refresh()
    push({"Event": "MOUNT-BEFORE-FLIP"})
    await hass.async_block_till_done()
    assert state_of(hass, MERIDIAN_FLIP).attributes["slews_at"] is not None


@pytest.mark.synthetic
@pytest.mark.parametrize(("image_type", "state"), [("LIGHT", "on"), ("DARK", "off")])
async def test_only_a_light_saved_behind_the_closed_cover_is_flagged(
    hass: HomeAssistant, loaded_entry, push, image_type: str, state: str
) -> None:
    push(image_saved(image_type))
    await hass.async_block_till_done()
    assert state_of(hass, BEHIND_COVER).state == state


@pytest.mark.synthetic
async def test_a_light_exposed_before_the_reported_close_is_not_flagged(
    hass: HomeAssistant, loaded_entry, push
) -> None:
    """N.I.N.A. saves in the background, so a target's last light can arrive
    after the cover closing for its flats. Saved after the dawn flats, but
    exposed from before the rig's 06:21:45 FLAT-COVER-CLOSED.
    """
    push(image_saved("LIGHT", Date="2026-09-04T06:27:00-05:00", ExposureTime=600.0))
    await hass.async_block_till_done()
    assert state_of(hass, BEHIND_COVER).state == "off"


@pytest.mark.synthetic
@pytest.mark.parametrize(
    "switched_off", [False, True], ids=["cover open", "panel switched off"]
)
async def test_a_light_saved_before_the_cover_closed_is_not_flagged(
    hass: HomeAssistant,
    set_up_with_flat_device,
    flat_device_changes,
    flat_panel_disconnects,
    push,
    switched_off: bool,
) -> None:
    """The cover closes at the end of every night, after its last light.
    Observatories power a panel off while imaging, so it cannot light.
    """
    await set_up_with_flat_device(cover_state="Open")
    if switched_off:
        await flat_panel_disconnects()
    push(image_saved("LIGHT"))
    await hass.async_block_till_done()

    await flat_device_changes()  # the dawn panel as captured: closed
    await hass.async_block_till_done()
    assert state_of(hass, BEHIND_COVER).state == "off"


@pytest.mark.synthetic
async def test_a_light_behind_the_closed_cover_stays_flagged_through_a_disconnect(
    hass: HomeAssistant, loaded_entry, push, flat_panel_disconnects
) -> None:
    """A panel powered off leaves its cover where it was: a cover jammed shut
    blanks the rest of the night.
    """
    push(image_saved("LIGHT"))
    await flat_panel_disconnects()
    await hass.async_block_till_done()
    assert state_of(hass, BEHIND_COVER).state == "on"


@pytest.mark.synthetic
async def test_a_light_after_the_cover_opened_and_the_panel_dropped_is_not_flagged(
    hass: HomeAssistant, loaded_entry, push, flat_panel_disconnects
) -> None:
    """The rig's own order: the sequence opens the cover, then disconnects the
    panel within the second, before a poll reads it open.
    """
    push({"Event": "FLAT-COVER-OPENED"})
    await flat_panel_disconnects()
    push(image_saved("LIGHT"))
    await hass.async_block_till_done()
    assert state_of(hass, BEHIND_COVER).state == "off"


async def test_a_panel_without_a_cover_has_no_closed_cover_sensor(
    hass: HomeAssistant, set_up_with_flat_device
) -> None:
    await set_up_with_flat_device(supports_open_close=False)
    assert hass.states.get(BEHIND_COVER) is None


STARTED = "2026-09-05T01:58:00-05:00"
FINISHED = "2026-09-05T02:01:00-05:00"


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("pushed", "state", "started_at"),
    [
        ([("AUTOFOCUS-STARTING", STARTED)], "on", datetime.fromisoformat(STARTED)),
        (
            [("AUTOFOCUS-STARTING", STARTED), ("AUTOFOCUS-FINISHED", FINISHED)],
            "off",
            None,
        ),
    ],
    ids=["started", "finished"],
)
async def test_autofocus_running_spans_a_run_from_its_start_to_its_finish(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    push,
    pushed: list[tuple[str, str]],
    state: str,
    started_at: datetime | None,
) -> None:
    """Its frames are exposures, so nothing else tells a card that the camera
    exposing is focusing rather than taking a light.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    for event, time in pushed:
        push({"Event": event, "Time": time})
    await hass.async_block_till_done()
    running = state_of(hass, AUTOFOCUS_RUNNING)
    assert (running.state, running.attributes["started_at"]) == (state, started_at)


async def test_a_hung_autofocus_is_not_running(
    hass: HomeAssistant, inside_the_dawn_session, config_entry, rig, set_up_at
) -> None:
    await set_up_at(hass, config_entry, rig, "autofocus_timed_out")
    assert state_of(hass, AUTOFOCUS_RUNNING).state == "off"
