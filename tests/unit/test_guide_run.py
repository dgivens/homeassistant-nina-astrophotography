"""`GuideRun`: which guide steps are the current run's, and their RMS.

The graphs are synthetic, built by `scenarios.states.guide_graph`: each case
places its steps where its arithmetic is plain, and no capture holds a list
cleared or renumbered. `tests/ha/test_guide_rms.py` reads captured ones.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from nina_astrophotography.api.models import GuideGraph, GuiderModel
from nina_astrophotography.api.v2.mapper import map_equipment_info, map_guide_graph
from nina_astrophotography.derive import RUNAWAY_STEPS
from nina_astrophotography.polling import (
    FALLBACK_GUIDE_CYCLE,
    MIN_RUN_STEPS,
    SETTLE_WAIT,
    GuideRun,
)
import pytest

from helpers import load_fixture as load
from scenarios.states import guide_graph

pytestmark = pytest.mark.synthetic

T0 = datetime(2026, 12, 9, 22, 20, tzinfo=timezone(timedelta(hours=-6)))
SCALE = 2.35731  # the captured graph's `PixelScale`

_CAPTURED = map_equipment_info(load("imaging_guiding_equipment_info.json")).guider
assert _CAPTURED is not None
GUIDING: GuiderModel = _CAPTURED
STOPPED = replace(GUIDING, state="Stopped", guiding=False)
LOST = replace(GUIDING, state="LostLock", guiding=False)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def steps(first: int, last: int, swing: float) -> list[tuple[int, float, float]]:
    """Ids `first`..`last`, RA swinging ±`swing` px and Dec ±`swing` / 2."""
    return [
        (step_id, swing * (-1) ** step_id, swing / 2 * (-1) ** step_id)
        for step_id in range(first, last + 1)
    ]


def graph(
    *runs: list[tuple[int, float, float]], dithers: tuple[int, ...] = ()
) -> GuideGraph:
    listed = [step for run in runs for step in run]
    return map_guide_graph(guide_graph(listed, dithers=dithers)["Response"])


OLD = steps(1, 100, 3.0)  # the run before: a wide swing


def runaway(first: int, last: int) -> list[tuple[int, float, float]]:
    """Ids `first`..`last`, RA 12 px farther from the lock at each."""
    return [
        (step_id, 12.0 * (step_id - first + 1), -2.0)
        for step_id in range(first, last + 1)
    ]


def poll(
    run: GuideRun,
    seconds: float,
    guider: GuiderModel = GUIDING,
    read: GuideGraph | None = None,
    *,
    start: float | None = None,
    stop: float | None = None,
    stale: bool = False,
) -> float | None:
    """One poll at `seconds`, `start` and `stop` the newest events' times;
    the run's total RMS after it.
    """
    run.observe(
        guider.state,
        guider.guiding,
        start=None if start is None else at(start),
        stop=None if stop is None else at(stop),
        at=at(seconds),
        stale=stale,
    )
    if read is not None:
        run.read(read, at(seconds))
    elif guider.guiding:
        run.read_failed()
    return run.rms(guider, at(seconds)).total


def restarted(run: GuideRun) -> None:
    """Stopped at 0, then guiding from a start at 15 with the run before's
    steps still listed.
    """
    poll(run, 0, STOPPED, stop=-5)
    poll(run, 20, read=graph(OLD), start=15, stop=-5)


def test_the_run_is_the_steps_since_the_first_read_after_its_start() -> None:
    run = GuideRun()
    restarted(run)
    total = poll(run, 60, read=graph(OLD, steps(101, 124, 0.2)), start=15, stop=-5)
    assert total == pytest.approx(0.2 * SCALE * (1 + 1 / 4) ** 0.5)


@pytest.mark.parametrize(
    ("new_steps", "reading"), [(MIN_RUN_STEPS - 1, False), (MIN_RUN_STEPS, True)]
)
def test_a_run_reads_nothing_until_it_has_enough_steps(
    new_steps: int, reading: bool
) -> None:
    run = GuideRun()
    restarted(run)
    new = steps(101, 100 + new_steps, 0.2)
    total = poll(run, 60, read=graph(OLD, new), start=15, stop=-5)
    assert (total is not None) == reading


@pytest.mark.parametrize(
    "cleared", [steps(1, 24, 0.2), []], ids=["renumbered", "emptied"]
)
def test_a_cleared_list_makes_every_step_the_runs(
    cleared: list[tuple[int, float, float]],
) -> None:
    """A connect and the graph's Clear empty the list and restart the `Id`s."""
    run = GuideRun()
    restarted(run)
    poll(run, 30, read=graph(cleared), start=15, stop=-5)
    total = poll(run, 60, read=graph(steps(1, 24, 0.2)), start=15, stop=-5)
    assert total == pytest.approx(0.2 * SCALE * (1 + 1 / 4) ** 0.5)


def test_a_start_with_no_interruption_continues_the_run() -> None:
    """N.I.N.A. raises `GUIDER-START` after every dither, and whenever a
    sequence starts a guider already guiding.
    """
    run = GuideRun()
    restarted(run)
    poll(run, 60, read=graph(OLD, steps(101, 130, 0.2)), start=15, stop=-5)
    total = poll(run, 70, read=graph(OLD, steps(101, 131, 0.2)), start=65, stop=-5)
    assert total is not None


def test_a_lost_star_found_again_continues_the_run() -> None:
    run = GuideRun()
    restarted(run)
    poll(run, 60, read=graph(OLD, steps(101, 130, 0.2)), start=15, stop=-5)
    poll(run, 70, LOST, start=15, stop=-5)
    total = poll(run, 80, read=graph(OLD, steps(101, 131, 0.2)), start=15, stop=-5)
    assert total is not None


def test_a_stale_lost_lock_ends_the_run() -> None:
    """A guide camera error, or a stop made in PHD2, leaves a `LostLock` with
    no `GUIDER-STOP`; guiding again is a new run, settling until a start.
    """
    run = GuideRun()
    restarted(run)
    poll(run, 60, read=graph(OLD, steps(101, 130, 0.2)), start=15, stop=-5)
    poll(run, 700, LOST, start=15, stop=-5, stale=True)
    total = poll(run, 720, read=graph(OLD, steps(101, 160, 0.2)), start=15, stop=-5)
    assert total is None


def test_dither_markers_are_not_steps_of_the_run() -> None:
    run = GuideRun()
    restarted(run)
    poll(run, 30, read=graph(OLD, steps(101, 106, 0.2)), start=15, stop=-5)
    run.observe("Guiding", True, start=at(15), stop=at(-5), at=at(40))
    run.read(graph(OLD, steps(101, 112, 0.2), dithers=(113,)), at(40))
    run.observe("Guiding", True, start=at(15), stop=at(-5), at=at(50))
    run.read(
        graph(OLD, steps(101, 112, 0.2), steps(114, 125, 0.2), dithers=(113,)), at(50)
    )
    reading = run.rms(GUIDING, at(50))
    assert (reading.run_steps, reading.guide_cycle_s) == (24, pytest.approx(30 / 24))


@pytest.mark.parametrize(
    ("start", "seconds", "reading"),
    [
        # Settling: the start not raised yet.
        (None, 60, False),
        # Raised: the run begins at the read after it, so the settle's steps
        # are not the run's.
        (50, 60, False),
        # Never raised, as when PHD2 is told to guide by hand.
        (None, 40 + SETTLE_WAIT.total_seconds(), True),
    ],
    ids=["settling", "settled", "never raised"],
)
def test_guiding_resumed_reads_nothing_until_its_start_has_settled(
    start: float | None, seconds: float, reading: bool
) -> None:
    run = GuideRun()
    poll(run, 0, STOPPED, stop=-5)
    poll(run, 30, read=graph(OLD), stop=-5)
    total = poll(
        run, seconds, read=graph(OLD, steps(101, 140, 0.2)), start=start, stop=-5
    )
    assert (total is not None) == reading


def resumed(run: GuideRun) -> None:
    """Stopped at 0, then guiding again from 30 and settling, its start not
    raised, with the run before's steps still listed.
    """
    poll(run, 0, STOPPED, stop=-5)
    poll(run, 30, read=graph(OLD), stop=-5)


@pytest.mark.parametrize(
    ("new_steps", "reading"), [(RUNAWAY_STEPS - 1, False), (RUNAWAY_STEPS, True)]
)
def test_a_runaway_reads_while_settling_once_it_has_enough_steps(
    new_steps: int, reading: bool
) -> None:
    run = GuideRun()
    resumed(run)
    total = poll(run, 40, read=graph(OLD, runaway(101, 100 + new_steps)), stop=-5)
    assert (total is not None) == reading


def test_a_start_after_a_runaway_keeps_the_runs_steps() -> None:
    """N.I.N.A. raises `GUIDER-START` when a settle times out, too."""
    run = GuideRun()
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 103)), stop=-5)
    poll(run, 60, read=graph(OLD, runaway(101, 110)), start=55, stop=-5)
    assert run.rms(GUIDING, at(60)).run_steps == 10


def test_a_runaway_that_stops_growing_still_reads() -> None:
    run = GuideRun()
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 103)), stop=-5)
    held = [(step_id, 36.0, -2.0) for step_id in range(104, 110)]
    total = poll(run, 60, read=graph(OLD, runaway(101, 103), held), stop=-5)
    assert total is not None


def test_a_run_resumed_after_a_runaway_settles_again() -> None:
    run = GuideRun()
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 103)), stop=-5)
    poll(run, 50, STOPPED, stop=45)
    poll(run, 70, read=graph(OLD, runaway(101, 103)), stop=45)
    total = poll(
        run, 90, read=graph(OLD, runaway(101, 103), steps(104, 140, 0.2)), stop=45
    )
    assert total is None


def test_a_runaway_after_the_start_reads_before_the_run_has_enough_steps() -> None:
    run = GuideRun()
    restarted(run)
    total = poll(
        run,
        40,
        read=graph(OLD, steps(101, 105, 0.2), runaway(106, 108)),
        start=15,
        stop=-5,
    )
    assert total is not None


def test_a_start_once_a_runaway_is_back_on_the_lock_begins_a_new_run() -> None:
    run = GuideRun()
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 103)), stop=-5)
    back = [(104, 15.0, 0.0), (105, 3.0, 0.0), *steps(106, 110, 0.2)]
    poll(run, 50, read=graph(OLD, runaway(101, 103), back), stop=-5)
    at_start = poll(
        run, 60, read=graph(OLD, runaway(101, 103), back), start=55, stop=-5
    )
    poll(
        run,
        80,
        read=graph(OLD, runaway(101, 103), back, steps(111, 133, 0.2)),
        start=55,
        stop=-5,
    )
    assert (at_start, run.rms(GUIDING, at(80)).run_steps) == (None, 23)


def test_a_new_lock_after_a_runaway_begins_a_new_run_there() -> None:
    """PHD2 lost the star and locked afresh with no stop between; the start
    its settle raises continues the new run.
    """
    run = GuideRun()
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 108)), stop=-5)
    poll(run, 50, read=graph(OLD, runaway(101, 108), steps(109, 112, 0.3)), stop=-5)
    poll(
        run,
        70,
        read=graph(OLD, runaway(101, 108), steps(109, 128, 0.3)),
        start=65,
        stop=-5,
    )
    assert run.rms(GUIDING, at(70)).run_steps == 20


@pytest.mark.parametrize("peak", [22.0, 40.0])
def test_a_gust_in_a_run_reads_again_within_a_runs_fewest_steps(peak: float) -> None:
    run = GuideRun()
    restarted(run)
    poll(run, 60, read=graph(OLD, steps(101, 130, 0.2)), start=15, stop=-5)
    gust = [(131, 8.0, 0.0), (132, 14.0, 0.0), (133, peak, 0.0), (134, 2.0, 0.0)]
    poll(run, 70, read=graph(OLD, steps(101, 130, 0.2), gust), start=15, stop=-5)
    after = steps(135, 133 + MIN_RUN_STEPS, 0.2)
    total = poll(
        run, 110, read=graph(OLD, steps(101, 130, 0.2), gust, after), start=15, stop=-5
    )
    assert total is not None


def test_a_gust_that_relocks_within_one_read_restarts_the_run_at_the_lock() -> None:
    run = GuideRun()
    restarted(run)
    poll(run, 60, read=graph(OLD, steps(101, 130, 0.2)), start=15, stop=-5)
    gust = [
        (131, 8.0, 0.0),
        (132, 14.0, 0.0),
        (133, 40.0, 0.0),
        (134, 2.0, 0.0),
        (135, 0.2, 0.0),
    ]
    poll(run, 70, read=graph(OLD, steps(101, 130, 0.2), gust), start=15, stop=-5)
    after = steps(136, 133 + MIN_RUN_STEPS, 0.2)
    poll(run, 90, read=graph(OLD, steps(101, 130, 0.2), gust, after), start=15, stop=-5)
    assert run.rms(GUIDING, at(90)).run_steps == MIN_RUN_STEPS


def test_a_new_lock_after_a_runaway_is_found_in_a_cleared_list() -> None:
    """A clear restarts the `Id`s below the latch's."""
    run = GuideRun()
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 103)), stop=-5)
    poll(run, 60, read=graph(runaway(1, 6), steps(7, 30, 0.3)), stop=-5)
    assert run.rms(GUIDING, at(60)).run_steps == 24


def test_a_lone_jolt_after_a_runaway_is_no_new_lock() -> None:
    run = GuideRun()
    restarted(run)
    plateau = [(121, 6.0, 0.0), (122, 6.5, 0.0), (123, 7.0, 0.0)]
    poll(run, 40, read=graph(OLD, steps(101, 120, 0.2), plateau), start=15, stop=-5)
    jolt = [(141, 40.0, 0.0), (142, 0.5, 0.0)]
    total = poll(
        run,
        80,
        read=graph(OLD, steps(101, 120, 0.2), plateau, steps(124, 140, 0.2), jolt),
        start=15,
        stop=-5,
    )
    assert total is not None


def test_a_start_after_a_runaway_held_through_a_lost_lock_keeps_its_steps() -> None:
    run = GuideRun()
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 103)), stop=-5)
    poll(run, 45, LOST, stop=-5)
    poll(run, 60, read=graph(OLD, runaway(101, 106)), start=55, stop=-5)
    assert run.rms(GUIDING, at(60)).run_steps == 6


def test_a_start_as_a_runaway_first_shows_reads_it_again_from_the_new_run() -> None:
    run = GuideRun()
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 102)), stop=-5)
    at_start = poll(run, 45, read=graph(OLD, runaway(101, 103)), start=44, stop=-5)
    poll(run, 55, read=graph(OLD, runaway(101, 106)), start=44, stop=-5)
    assert (at_start, run.rms(GUIDING, at(55)).run_steps) == (None, 3)


def test_the_guide_cycle_is_steps_added_over_time_between_reads() -> None:
    """Steps carry no time; dither markers are not steps."""
    run = GuideRun()
    restarted(run)
    poll(run, 30, read=graph(OLD, steps(101, 106, 0.2)), start=15, stop=-5)
    poll(run, 40, read=graph(OLD, steps(101, 112, 0.2)), start=15, stop=-5)
    reading = run.rms(GUIDING, at(40))
    assert (reading.guide_cycle_s, reading.window_s) == pytest.approx(
        (10 / 6, 100 * 10 / 6)
    )


@pytest.mark.parametrize(
    ("seconds", "reading"),
    [
        (15 + 2 * 100 * FALLBACK_GUIDE_CYCLE - 1, None),
        (15 + 2 * 100 * FALLBACK_GUIDE_CYCLE, GUIDING.rms_total),
    ],
    ids=["inside two windows", "two windows since the start"],
)
def test_without_the_graph_ninas_rms_waits_out_two_windows(
    seconds: float, reading: float | None
) -> None:
    """A dither marker defeats N.I.N.A.'s eviction, so its figure can be over
    up to about twice `HistorySize` steps.
    """
    run = GuideRun()
    poll(run, 0, STOPPED, stop=-5)
    poll(run, 20, start=15, stop=-5)
    assert poll(run, seconds, start=15, stop=-5) == reading


@pytest.mark.parametrize(
    ("start", "reading"),
    [(-100 * FALLBACK_GUIDE_CYCLE, True), (-100 * FALLBACK_GUIDE_CYCLE + 1, False)],
    ids=["a window ago", "inside the window"],
)
def test_a_run_under_way_at_the_first_poll_is_whole_once_a_window_old(
    start: float, reading: bool
) -> None:
    run = GuideRun()
    total = poll(run, 0, read=graph(steps(1, 100, 0.2)), start=start, stop=start - 60)
    assert (total is not None) == reading


def _runaway_resumed(run: GuideRun) -> GuiderModel:
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 103)), stop=-5)
    return GUIDING


def _normal_run(run: GuideRun) -> GuiderModel:
    restarted(run)
    poll(run, 60, read=graph(OLD, steps(101, 124, 0.2)), start=15, stop=-5)
    return GUIDING


def _settling(run: GuideRun) -> GuiderModel:
    resumed(run)
    poll(run, 40, read=graph(OLD, steps(101, 140, 0.2)), stop=-5)
    return GUIDING


# These two read while settling only once a runaway has latched.


def _gust_back_on_the_lock(run: GuideRun) -> GuiderModel:
    resumed(run)
    gust = [(106, 8.0, 0.0), (107, 14.0, 0.0), (108, 22.0, 0.0), (109, 0.3, 0.0)]
    poll(run, 40, read=graph(OLD, steps(101, 105, 0.2), gust), stop=-5)
    return GUIDING


def _held_off_the_lock(run: GuideRun) -> GuiderModel:
    """Backlash holding Dec 6 px off, after an excursion that latched."""
    resumed(run)
    excursion = [(106, 7.0, 0.0), (107, 10.0, 0.0), (108, 14.0, 0.0)]
    excursion += [(109, 9.0, 0.0), (110, 4.0, 0.0)]
    held = [(step_id, 0.0, 6.0) for step_id in range(111, 121)]
    poll(run, 40, read=graph(OLD, steps(101, 105, 0.2), excursion), stop=-5)
    poll(run, 60, read=graph(OLD, steps(101, 105, 0.2), excursion, held), stop=-5)
    return GUIDING


def _lost_lock(run: GuideRun) -> GuiderModel:
    _runaway_resumed(run)
    poll(run, 45, LOST, stop=-5)
    return LOST


def _new_lock(run: GuideRun) -> GuiderModel:
    resumed(run)
    poll(run, 40, read=graph(OLD, runaway(101, 108)), stop=-5)
    poll(run, 50, read=graph(OLD, runaway(101, 108), steps(109, 112, 0.3)), stop=-5)
    poll(run, 70, read=graph(OLD, runaway(101, 108), steps(109, 128, 0.3)), stop=-5)
    return GUIDING


@pytest.mark.parametrize(
    ("scenario", "runaway"),
    [
        (_runaway_resumed, True),
        (_normal_run, False),
        (_settling, None),
        (_gust_back_on_the_lock, False),
        (_held_off_the_lock, False),
        (_lost_lock, None),
        (_new_lock, False),
    ],
    ids=[
        "running away",
        "a normal run",
        "settling",
        "a gust back on the lock",
        "held off the lock nearer than the runaway",
        "lost lock",
        "a new lock",
    ],
)
def test_runaway_is_set_only_while_latched_and_off_lock(
    scenario: Callable[[GuideRun], GuiderModel], runaway: bool | None
) -> None:
    run = GuideRun()
    guider = scenario(run)
    assert run.rms(guider, at(80)).runaway is runaway
