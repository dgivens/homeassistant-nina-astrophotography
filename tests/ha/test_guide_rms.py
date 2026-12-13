"""The guide RMS sensors read the current guiding run, not N.I.N.A.'s window.

N.I.N.A. computes its RMS over its last `HistorySize` steps, and a start does
not clear them, so for a window after every restart its figure is the run
before's. The graphs are those read around a `GUIDER-START` that ended an
autofocus: the first holds Ids 3618–3717, the next two 19 and 48 steps more.
The runaway graphs are those read as guiding resumed after the main camera
reconnected and the guide star ran off in RA, up to the `GUIDER-START` its
timed-out settle raised.
"""

from datetime import timedelta

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.nina_astrophotography.polling import FALLBACK_GUIDE_CYCLE
from helpers import failure, load_envelope, load_fixture, settle, state_of
from scenarios.states import STATES

RMS_TOTAL = "sensor.n_i_n_a_guider_rms_total"
GRAPH = "/equipment/guider/graph"
LEFTOVER = STATES["guider_guiding_after_stop"]["/equipment/info"]["Response"]["Guider"][
    "RMSError"
]["Total"]["Arcseconds"]

AT_START = load_envelope("guider_restarted_guider_graph.json")
AFTER_19 = load_envelope("guider_restarted_19_steps_guider_graph.json")
AFTER_48 = load_envelope("guider_restarted_48_steps_guider_graph.json")
JOLTED = load_envelope("guiding_jolted_guider_graph.json")
RUNAWAY = [
    load_envelope("guider_runaway_guider_graph.json"),
    load_envelope("guider_runaway_2_steps_guider_graph.json"),
    load_envelope("guider_runaway_3_steps_guider_graph.json"),
]
RUNAWAY_AFTER_START = load_envelope("guider_runaway_after_start_guider_graph.json")


async def _poll(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    return state_of(hass, RMS_TOTAL).state


@pytest.fixture
async def restarting(hass, config_entry, rig, set_up_at, push, freezer):
    """Stopped by `GUIDER-STOP` at setup, then guiding again from a pushed
    `GUIDER-START` ten seconds later.
    """
    await set_up_at(hass, config_entry, rig, "scheduler_waiting_lost_lock")
    freezer.tick(timedelta(seconds=10))
    rig.goto("guider_guiding_after_stop")
    push(load_fixture("guider_restarted_push.json"))


@pytest.fixture
async def resuming(hass, config_entry, rig, set_up_at):
    """Stopped by `GUIDER-STOP` at setup, then guiding again with its
    `GUIDER-START` not raised yet: settling.
    """
    await set_up_at(hass, config_entry, rig, "scheduler_waiting_lost_lock")
    rig.goto("guider_guiding_after_stop")


async def test_a_restarted_run_reads_unknown_until_its_own_steps_arrive(
    hass: HomeAssistant, config_entry, rig, restarting
) -> None:
    readings = []
    for graph in (AT_START, AFTER_19, AFTER_48):
        rig.respond(GRAPH, graph)
        readings.append(await _poll(hass, config_entry))

    # Ids 3718–3765 alone; N.I.N.A.'s figure over its window reads 0.837".
    assert readings[:2] == ["unknown", "unknown"]
    assert float(readings[2]) == pytest.approx(0.7356807785805238)


async def test_a_runaway_guide_star_reads_while_guiding_settles(
    hass: HomeAssistant, config_entry, rig, resuming
) -> None:
    """The star leaves the lock 12 px at the first step after the resume, Id
    6086, then about 13 px farther at each; the run is Ids 6087 on.
    """
    readings = []
    for graph in RUNAWAY:
        rig.respond(GRAPH, graph)
        readings.append(await _poll(hass, config_entry))
    rms = state_of(hass, RMS_TOTAL)

    assert readings[:2] == ["unknown", "unknown"]
    assert float(rms.state) > 0
    assert rms.attributes["run_steps"] == 3


async def test_a_start_out_of_a_runaway_keeps_the_runs_steps(
    hass: HomeAssistant, config_entry, rig, resuming, push, freezer
) -> None:
    """N.I.N.A. raises `GUIDER-START` when the settle times out, as here, a
    minute after guiding resumed with the star still running away.
    """
    for graph in RUNAWAY:
        rig.respond(GRAPH, graph)
        await _poll(hass, config_entry)
    rig.respond(GRAPH, RUNAWAY_AFTER_START)
    freezer.tick(timedelta(minutes=1))
    push(load_fixture("guider_restarted_push.json"))
    await _poll(hass, config_entry)

    assert state_of(hass, RMS_TOTAL).attributes["run_steps"] == 15


async def test_a_run_resumed_steadily_reads_unknown_while_it_settles(
    hass: HomeAssistant, config_entry, rig, resuming
) -> None:
    """Guards against a false runaway on a captured steady resume."""
    readings = []
    for graph in (AT_START, AFTER_19, AFTER_48):
        rig.respond(GRAPH, graph)
        readings.append(await _poll(hass, config_entry))

    assert readings == ["unknown"] * 3


@pytest.mark.parametrize(
    ("graphs", "runaway"),
    [(RUNAWAY, True), ((AT_START, AFTER_19, AFTER_48), None)],
    ids=["running away", "settling steadily"],
)
async def test_the_rms_says_whether_a_resumed_runs_star_is_running_away(
    hass: HomeAssistant, config_entry, rig, resuming, graphs, runaway: bool | None
) -> None:
    for graph in graphs:
        rig.respond(GRAPH, graph)
        await _poll(hass, config_entry)

    assert state_of(hass, RMS_TOTAL).attributes["runaway"] is runaway


async def test_a_one_frame_jolt_is_no_runaway(
    hass: HomeAssistant, config_entry, rig, set_up_at
) -> None:
    rig.goto("imaging_guiding")
    rig.respond(GRAPH, JOLTED)
    await set_up_at(hass, config_entry, rig, "imaging_guiding")

    assert state_of(hass, RMS_TOTAL).attributes["runaway"] is False


async def test_a_one_frame_jolt_is_left_out_of_the_rms(
    hass: HomeAssistant, config_entry, rig, set_up_at
) -> None:
    """One guide frame read during a filter change, Id 8445, about 10 px off,
    then PHD2's over-correction for two steps, which counts: the mount really
    moved. A run under way for longer than a window owns every listed step.
    """
    rig.goto("imaging_guiding")
    rig.respond(GRAPH, JOLTED)
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    rms = state_of(hass, RMS_TOTAL)

    # N.I.N.A.'s figure over the same 100 steps reads 2.77".
    assert (float(rms.state), rms.attributes["outlier_steps"]) == (
        pytest.approx(1.1385950725584528),
        1,
    )


@pytest.mark.synthetic
async def test_a_graph_read_failing_once_keeps_the_runs_rms(
    hass: HomeAssistant, config_entry, rig, restarting
) -> None:
    rig.respond(GRAPH, AT_START)
    await _poll(hass, config_entry)
    rig.respond(GRAPH, AFTER_48)
    computed = await _poll(hass, config_entry)
    rig.respond(GRAPH, failure("Guider graph unavailable", 500))

    assert await _poll(hass, config_entry) == computed


@pytest.mark.synthetic
async def test_guiding_again_after_a_stale_lost_lock_is_a_new_run(
    hass: HomeAssistant, config_entry, rig, restarting, freezer
) -> None:
    """A guide camera error, or a stop made in PHD2, leaves a `LostLock` and
    no `GUIDER-STOP`; once it has held for ten minutes it reads as a stop.
    """
    rig.respond(GRAPH, AT_START)
    await _poll(hass, config_entry)
    rig.serve_device("Guider", {"State": "LostLock"})
    for _ in range(11):
        freezer.tick(timedelta(minutes=1))
        await _poll(hass, config_entry)
    rig.serve_device("Guider", {"State": "Guiding"})
    rig.respond(GRAPH, AFTER_48)

    assert await _poll(hass, config_entry) == "unknown"


@pytest.mark.parametrize(
    "graph",
    [
        None,
        pytest.param(
            failure("Guider graph unavailable", 500), marks=pytest.mark.synthetic
        ),
    ],
    ids=["not served", "failing"],
)
async def test_without_the_graph_ninas_rms_waits_a_window_from_the_start(
    hass: HomeAssistant, config_entry, rig, restarting, freezer, graph: dict | None
) -> None:
    """Two windows, since a dither marker lets N.I.N.A.'s figure cover up to
    about twice `HistorySize` steps. The window is N.I.N.A.'s default 100 steps
    at a guide cycle longer than most, while the graph has given neither.
    """
    if graph is not None:
        rig.respond(GRAPH, graph)
    window = timedelta(seconds=100 * FALLBACK_GUIDE_CYCLE)

    at_start = await _poll(hass, config_entry)
    freezer.tick(window)
    after_a_window = await _poll(hass, config_entry)
    freezer.tick(window)
    after_two = await _poll(hass, config_entry)

    assert [at_start, after_a_window] == ["unknown", "unknown"]
    assert float(after_two) == pytest.approx(LEFTOVER)


GUIDING_ALERT = {
    "rms_sensor": RMS_TOTAL,
    "guider_status": "sensor.n_i_n_a_guider_status",
    "notify_target": ["notify.phone"],
}


async def _guide(
    hass: HomeAssistant, entry: MockConfigEntry, rig, freezer, graphs, seconds: int
) -> list[tuple[int, str]]:
    """Serve `graphs` a poll each, then the last for `seconds` of 10 s polls;
    each notification's title, with the seconds since the graphs were served.
    """
    notified = async_mock_service(hass, "notify", "send_message")
    coordinator = entry.runtime_data.coordinator
    for graph in graphs:
        rig.respond(GRAPH, graph)
        await coordinator.async_refresh()
        await settle()
    titles = []
    for elapsed in range(10, seconds + 1, 10):
        freezer.tick(timedelta(seconds=10))
        async_fire_time_changed(hass)
        await coordinator.async_refresh()
        await settle()
        titles += [(elapsed, call.data["title"]) for call in notified[len(titles) :]]
    return titles


async def test_the_guiding_alert_raises_danger_on_a_captured_runaway(
    hass: HomeAssistant, config_entry, rig, resuming, installed, freezer
) -> None:
    """The star running off at about 13 px a step; the after-start read's
    newest step is 202 px from the lock.
    """
    # Timers set before `freezer` froze the clock are overdue, so installing
    # the blueprint runs a poll; served now, the graph is not latched as not
    # served.
    rig.respond(GRAPH, RUNAWAY[0])
    await installed("guiding_alert.yaml", GUIDING_ALERT)

    titles = await _guide(
        hass, config_entry, rig, freezer, [*RUNAWAY, RUNAWAY_AFTER_START], 120
    )

    assert titles[:1] == [(60, "🚨 Guide star running away")]


@pytest.mark.parametrize(
    ("set_up", "guiding", "graphs"),
    [
        (
            "scheduler_waiting_lost_lock",
            "guider_guiding_after_stop",
            [AT_START, AFTER_19, AFTER_48],
        ),
        ("imaging_guiding", "imaging_guiding", [JOLTED]),
    ],
    ids=["a steady resume", "a one-frame jolt"],
)
async def test_the_guiding_alert_stays_quiet_on_captured_guiding(
    hass: HomeAssistant,
    config_entry,
    rig,
    set_up_at,
    installed,
    freezer,
    set_up: str,
    guiding: str,
    graphs: list[dict],
) -> None:
    """Guards against captured steady guiding or a jolt alerting through the
    runaway tier end to end.
    """
    rig.goto(guiding)
    rig.respond(GRAPH, graphs[0])
    await set_up_at(hass, config_entry, rig, set_up)
    rig.goto(guiding)
    await installed("guiding_alert.yaml", GUIDING_ALERT)

    assert await _guide(hass, config_entry, rig, freezer, graphs, 120) == []
