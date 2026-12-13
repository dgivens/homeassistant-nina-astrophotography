"""The guide RMS sensors read the current guiding run, not N.I.N.A.'s window.

N.I.N.A. computes its RMS over its last `HistorySize` steps, and a start does
not clear them, so for a window after every restart its figure is the run
before's. The graphs are those read around a `GUIDER-START` that ended an
autofocus: the first holds Ids 3618–3717, the next two 19 and 48 steps more.
"""

from datetime import timedelta

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nina_astrophotography.polling import FALLBACK_GUIDE_CYCLE
from helpers import failure, load_envelope, load_fixture, state_of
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
