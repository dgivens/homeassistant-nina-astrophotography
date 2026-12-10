"""The guide RMS sensors read the current guiding run, not N.I.N.A.'s window.

N.I.N.A. computes its RMS over its last `HistorySize` steps, and a start does
not clear them, so for a window after every restart its figure is the run
before's. `guider_guiding_after_stop` reports such a leftover, ten times the
captured figure.
"""

from datetime import timedelta

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nina_astrophotography.polling import FALLBACK_GUIDE_CYCLE
from helpers import failure, state_of
from scenarios.states import STATES, guide_graph

RMS_TOTAL = "sensor.n_i_n_a_guider_rms_total"
GRAPH = "/equipment/guider/graph"
LEFTOVER = STATES["guider_guiding_after_stop"]["/equipment/info"]["Response"]["Guider"][
    "RMSError"
]["Total"]["Arcseconds"]

pytestmark = pytest.mark.synthetic


def steps(first: int, last: int, swing: float) -> list[tuple[int, float, float]]:
    """Ids `first`..`last`, RA swinging ±`swing` px and Dec ±`swing` / 2."""
    return [
        (step_id, swing * (-1) ** step_id, swing / 2 * (-1) ** step_id)
        for step_id in range(first, last + 1)
    ]


# The run before's steps, with N.I.N.A.'s leftover figure computed over them.
OLD = steps(1, 100, 3.0)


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
    push({"Event": "GUIDER-START"})


async def test_a_restarted_run_reads_unknown_until_its_own_steps_arrive(
    hass: HomeAssistant, config_entry, rig, restarting
) -> None:
    readings = []
    for new in (0, 10, 24):
        rig.respond(GRAPH, guide_graph(OLD + steps(101, 100 + new, 0.2)))
        readings.append(await _poll(hass, config_entry))

    pixel_scale = 2.35731  # the captured graph's
    expected = 0.2 * pixel_scale * (1 + 1 / 4) ** 0.5
    assert readings[:2] == ["unknown", "unknown"]
    assert float(readings[2]) == pytest.approx(expected)


async def test_a_graph_read_failing_once_keeps_the_runs_rms(
    hass: HomeAssistant, config_entry, rig, restarting
) -> None:
    rig.respond(GRAPH, guide_graph(OLD))
    await _poll(hass, config_entry)
    rig.respond(GRAPH, guide_graph(OLD + steps(101, 124, 0.2)))
    computed = await _poll(hass, config_entry)
    rig.respond(GRAPH, failure("Guider graph unavailable", 500))

    assert await _poll(hass, config_entry) == computed


async def test_guiding_again_after_a_stale_lost_lock_is_a_new_run(
    hass: HomeAssistant, config_entry, rig, restarting, freezer
) -> None:
    """A guide camera error, or a stop made in PHD2, leaves a `LostLock` and
    no `GUIDER-STOP`; once it has held for ten minutes it reads as a stop.
    """
    rig.respond(GRAPH, guide_graph(OLD))
    await _poll(hass, config_entry)
    rig.serve_device("Guider", {"State": "LostLock"})
    for _ in range(11):
        freezer.tick(timedelta(minutes=1))
        await _poll(hass, config_entry)
    rig.serve_device("Guider", {"State": "Guiding"})
    rig.respond(GRAPH, guide_graph(OLD + steps(101, 140, 0.2)))

    assert await _poll(hass, config_entry) == "unknown"


@pytest.mark.parametrize(
    "graph",
    [None, failure("Guider graph unavailable", 500)],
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
