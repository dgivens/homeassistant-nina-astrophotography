"""The polling decisions, as state machines with no I/O, clock or Home
Assistant; the coordinator composes them.

Nothing here clears anything: a N.I.N.A. restart is a generation change, which
the fold filters on.
"""

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import math
import time
from typing import Literal

from .api.models import (
    EquipmentSnapshot,
    FlatDeviceModel,
    Frame,
    GuideGraph,
    GuiderModel,
    GuideStep,
    NinaEvent,
    SequenceWait,
    SequenceWaitKind,
    WeatherModel,
)
from .derive import (
    RUNAWAY_FLOOR_PX,
    RUNAWAY_STEPS,
    guide_jolts,
    guide_new_lock,
    guide_rms,
    guide_runaway_end,
)
from .sequence import SequenceArea
from .session import CoverMove


class EventLedger:
    """Which events the fold has already taken.

    Keyed on `(generation, name, time)`, all the identity a replayed event
    has: `/event-history` stores only `{Event, Time}`. The generation keeps a
    restarted process's history, whose times can repeat, from reading as seen.

    `IMAGE-SAVE` cannot be deduplicated: the socket's copy is stamped from the
    frame's `Date`, the replayed one with the rig's `Time`. So events are never
    counted; frames are.
    """

    def __init__(self) -> None:
        self._taken: set[tuple[str | None, str, datetime]] = set()

    @staticmethod
    def _key(event: NinaEvent) -> tuple[str | None, str, datetime]:
        return (event.generation, event.name, event.time)

    def seen(self, event: NinaEvent) -> bool:
        return self._key(event) in self._taken

    def mark(self, event: NinaEvent) -> None:
        self._taken.add(self._key(event))


# States only a start produces, so any of them after a GUIDER-STOP means the
# guider is running again.
_GUIDER_RUNNING = frozenset({"Looping", "Calibrating", "Guiding"})

# A pushed and a replayed copy of one event differ by the clocks' skew: the
# socket's is stamped on arrival, the replayed one with the rig's `Time`.
_SAME_EVENT = timedelta(minutes=1)


class GuiderStopLatch:
    """Which `GUIDER-STOP` a poll has since seen the guider running past.

    `GUIDER-START` fires only once a start has settled, which can take
    minutes, so a star lost during the settle is a `LostLock` whose newest
    guider event is still the stop. Seeing the guider running since the stop
    tells that apart from the `LostLock` the stop left behind.

    Only the second poll to find a stop pending can pass it: N.I.N.A. raises
    `GUIDER-STOP` up to half a second before its state leaves `Guiding`, so
    the first may have read `Guiding` from before the stop.
    """

    def __init__(self) -> None:
        self._pending: datetime | None = None
        self._passed: datetime | None = None

    def observe(self, state: str | None, stop: datetime | None) -> None:
        """One poll: `stop` as read before its fetch, `state` as fetched."""
        if stop is None:
            self._passed = None
        elif state in _GUIDER_RUNNING and _same_event(stop, self._pending):
            self._passed = stop
        self._pending = stop

    def stopped(self, stop: datetime | None) -> bool:
        """Whether `stop` is still in force: logged, and not run past since."""
        return stop is not None and not _same_event(stop, self._passed)


def _same_event(time: datetime, other: datetime | None) -> bool:
    return other is not None and abs(time - other) <= _SAME_EVENT


# How long a `LostLock` must hold, with no start since, to read as stopped.
# PHD2 finds a star it lost mid-session again within seconds; a stop N.I.N.A.
# did not make holds `LostLock` until PHD2 next loops or guides: hours. An
# autofocus run, which can keep an off-axis guider's star defocused throughout
# and can outlast the hold, holds it back, and it begins again when one ends.
STALE_LOST_LOCK = timedelta(minutes=10)

# Polls come every 10 s; a longer silence is an outage, which restarts the
# hold, since nothing says what the guider did through it.
_POLL_GAP = timedelta(minutes=1)


class StaleLostLockLatch:
    """Whether a `LostLock` has held long enough to be a stop's leftover.

    N.I.N.A.'s guider state is a cache of PHD2's events. A stop that
    interrupts a guide exposure, from `Guiding` or while searching for a lost
    star, ends with PHD2 reporting looping stopped and then the lock position
    lost, which N.I.N.A. caches as `LostLock` until PHD2 next loops or guides.
    Only a stop N.I.N.A. makes raises `GUIDER-STOP`: PHD2's own Stop and a
    guide camera error leave none. The cached state cannot tell that from a
    guiding PHD2 hunting for its star, so time does: a `LostLock` read on
    every poll for `STALE_LOST_LOCK`, with no autofocus running and no
    `GUIDER-START` since, reads as stopped. A star lost to cloud for as long
    reads stopped too, and so does a calibration that loses its star for as
    long.

    A start counts when it is newer than the poll the hold began at and is
    not a copy of the start that was newest then, and the hold begins again
    from it. A pushed start is stamped with Home Assistant's clock, as polls
    are, so it compares exactly; a replayed one carries the rig's. Its copy of
    the newest start is recognised within `_SAME_EVENT`. A start older still,
    replayed only after the hold began, as at setup, counts only if the rig's
    clock leads by more than its age, and then the guider reads running.
    """

    def __init__(self) -> None:
        self._generation: str | None = None
        self._lost_since: datetime | None = None
        self._start: datetime | None = None
        self._polled_at: datetime | None = None

    def observe(
        self,
        state: str | None,
        start: datetime | None,
        generation: str | None,
        at: datetime,
        *,
        autofocusing: bool = False,
    ) -> None:
        """One poll: `start` and `at` as read before its fetch, `state` as
        fetched. A new `generation` is a restarted N.I.N.A., and a gap past
        `_POLL_GAP` an outage; both begin the hold again.
        """
        if generation != self._generation or (
            self._polled_at is not None and at - self._polled_at > _POLL_GAP
        ):
            self._generation = generation
            self._lost_since = None
        if state != "LostLock" or autofocusing:
            self._lost_since = None
        elif self._lost_since is None or self._started_since(start):
            self._lost_since, self._start = at, start
        self._polled_at = at

    def stopped(self, start: datetime | None) -> bool:
        """Whether the `LostLock` is a stop's; `start` is the newest
        `GUIDER-START` now.
        """
        if (
            self._lost_since is None
            or self._polled_at is None
            or self._polled_at - self._lost_since < STALE_LOST_LOCK
        ):
            return False
        return not self._started_since(start)

    def _started_since(self, start: datetime | None) -> bool:
        return (
            start is not None
            and self._lost_since is not None
            and start > self._lost_since
            and not _same_event(start, self._start)
        )


# How far back repeated star losses are counted.
STAR_LOSS_WINDOW = timedelta(minutes=30)


class StarLosses:
    """How often the guide star was lost mid-guiding over the last
    `STAR_LOSS_WINDOW`, as patchy cloud loses it again and again: `Guiding`
    on one poll and `LostLock` on the next.

    A loss counts only when nothing else explains it. N.I.N.A. stops the
    guider itself for an autofocus run, a slew and a meridian flip, and a stop
    that interrupts guiding leaves `LostLock` behind, so most `LostLock`s are
    a stop's. An autofocus run that keeps guiding can also defocus an
    off-axis guider's star out of reach. Those are known from events, so
    while events may be missing, nothing counts. Across an outage the
    `Guiding` before it says nothing about what came between, so that counts
    neither.

    A lower bound: a star PHD2 finds again between two polls is never seen.
    Held in memory only, so the count starts again with Home Assistant or a
    reload of the entry.
    """

    def __init__(self) -> None:
        self._state: str | None = None
        self._polled_at: datetime | None = None
        self._losses: deque[datetime] = deque()

    def observe(
        self,
        state: str | None,
        at: datetime,
        *,
        stopped: bool,
        flipping: bool,
        autofocusing: bool,
        events_known: bool,
    ) -> None:
        """One poll: the guider `state` read at `at`, whether a stop, a
        meridian flip or an autofocus run is in force, and whether the events
        those are read from are complete.
        """
        if (
            state == "LostLock"
            and self._state == "Guiding"
            and self._polled_at is not None
            and at - self._polled_at <= _POLL_GAP
            and events_known
            and not (stopped or flipping or autofocusing)
        ):
            self._losses.append(at)
        self._state, self._polled_at = state, at

    def count(self, now: datetime) -> int:
        """The losses inside the window ending `now`."""
        while self._losses and now - self._losses[0] >= STAR_LOSS_WINDOW:
            self._losses.popleft()
        return len(self._losses)


# Fewer of the current run's steps than this publish no RMS: the spread of a
# handful of steps says little. At a 2 s guide cycle it is 40 s of guiding.
MIN_RUN_STEPS = 20

# How long after guiding resumes its `GUIDER-START` may still come. N.I.N.A.
# raises it once the start has settled, which can take minutes, and the
# settle's steps are no measure of the guiding. A guider resumed in PHD2
# itself raises none, and its run counts from when guiding resumed.
SETTLE_WAIT = timedelta(minutes=5)

# N.I.N.A.'s default `HistorySize`, and a guide cycle longer than most rigs',
# standing in until the graph has given them. Too long a window only holds a
# reading back.
FALLBACK_HISTORY_SIZE = 100
FALLBACK_GUIDE_CYCLE = 4.0

# How many graph reads the guide cycle is averaged over: a minute of polls.
_CYCLE_READS = 6

# States in which PHD2 is still on its star, a lost one it is hunting for or
# a pause: guiding that resumes from either is the same run.
_HOLDING = frozenset({"LostLock", "Paused"})


@dataclass(frozen=True, slots=True)
class GuideRms:
    """The current guiding run's RMS, in arcseconds, and what it is judged
    over. Each is `None` while unknown.
    """

    total: float | None = None
    ra: float | None = None
    dec: float | None = None
    run_steps: int | None = None
    """The guide steps the RMS is over; fewer than `window_steps` early in a
    run, and `None` while the RMS is unknown or N.I.N.A.'s figure stands in."""
    outlier_steps: int | None = None
    """The run's steps in the window left out of the RMS as one-frame jolts,
    `derive.guide_jolts`; `None` like `run_steps`."""
    nina_total: float | None = None
    """N.I.N.A.'s own total, over its last `window_steps` steps of any run."""
    window_steps: int | None = None
    """N.I.N.A.'s `HistorySize`: the most steps the RMS is ever over, once a
    run is that long; not the span it is over now, which is `run_steps`."""
    guide_cycle_s: float | None = None
    """Seconds between guide steps."""
    runaway: bool | None = None
    """Whether the run's guide star ran away (`derive.guide_runaway`) and its
    newest step is beyond `RUNAWAY_FLOOR_PX` and at least as far off as the
    step that completed the runaway; `None` like `run_steps`."""

    @property
    def window_s(self) -> float | None:
        """`window_steps` in seconds of guiding: the full window the RMS
        settles to, not the span it is over now.
        """
        if self.window_steps is None or self.guide_cycle_s is None:
            return None
        return self.window_steps * self.guide_cycle_s


def _guide_steps(graph: GuideGraph) -> list[GuideStep]:
    """The graph's guide steps, without its dither markers."""
    return [step for step in graph.steps if not step.dither]


class GuideRun:
    """Which guide steps are the current run's, and their RMS.

    N.I.N.A.'s RMS is over its last `HistorySize` steps, whichever run took
    them. A run begins when the guider guides again after an interruption: a
    `GUIDER-STOP`, or a poll reading it neither guiding nor holding its star.
    `GUIDER-START` alone is no boundary, since N.I.N.A. raises one after every
    dither and whenever a sequence starts a guider that is already guiding,
    which a sequence can do before every exposure. One that ends an
    interruption moves the run's beginning to when the start had settled.

    The run's steps are those with an `Id` above the newest at the first graph
    read after it began. An empty list, or a newest `Id` below the last read's,
    means the list was cleared, by a connect or the graph's Clear, so every
    step is the run's.
    Steps carry no time, so the guide cycle is the steps added between reads
    over the time between them.

    The run's steps exclude dither markers, which N.I.N.A. lists among them,
    and the RMS leaves out one-frame jolts (`derive.guide_jolts`), which
    N.I.N.A.'s figure keeps.

    A run whose guide star runs away (`derive.guide_runaway`) is judged at
    once, settling or not and from as few as `RUNAWAY_STEPS` steps. N.I.N.A.
    raises `GUIDER-START` when a settle times out as well as when it settles,
    so while the star is still off the lock a start ends such a run's settle
    without moving its beginning; once the star is back, a start begins a new
    run. A start on the poll whose graph first shows the runaway still begins
    a new run, which reads the runaway again once it has `RUNAWAY_STEPS` steps
    of its own. A slow runaway reads low at first, as the RMS is the spread
    about the steps' mean and grows as they accumulate. A step back on the
    lock that ends the runaway (`derive.guide_new_lock`) is a lock PHD2 took
    afresh with no stop between, and begins a new run there, not settling, so
    a start after it continues that run.

    Without the graph, N.I.N.A.'s own figure stands in once the run has lasted
    twice its window. A dither marker defeats N.I.N.A.'s eviction, so its
    figure can be over up to about twice `HistorySize` steps.

    A run already under way at the first poll began by the newest
    `GUIDER-START` at the latest, so its whole window is its own once that
    start is a window old. Held in memory only.
    """

    def __init__(self) -> None:
        self._seen = False
        self._stop: datetime | None = None
        self._interrupted_at: datetime | None = None
        self._since: datetime | None = None
        self._settling = False
        self._unwatched = False
        self._boundary_due = False
        self._boundary: int | None = None
        self._runaway_from: int | None = None
        self._runaway_px = 0.0
        self._off_lock = False
        self._running_away = False
        self._graph: GuideGraph | None = None
        self._history_size: int | None = None
        self._newest: int | None = None
        self._read_at: datetime | None = None
        self._cycles: deque[tuple[int, float]] = deque(maxlen=_CYCLE_READS)

    def observe(
        self,
        state: str | None,
        guiding: bool,
        *,
        start: datetime | None,
        stop: datetime | None,
        at: datetime,
        stale: bool = False,
    ) -> None:
        """One poll: the guider's `state`, and whether it is `guiding`, as
        fetched; `start` and `stop` the newest `GUIDER-START` and `GUIDER-STOP`
        as of the poll's end, after any replay. `stale` says a `LostLock` is a
        stop's leftover, as `StaleLostLockLatch` judges it, which ends the run
        rather than holding it.
        """
        first = not self._seen
        self._seen = True
        stopped = stop is not None and (
            self._stop is None
            or (stop > self._stop and not _same_event(stop, self._stop))
        )
        self._stop = stop
        if first:
            if not guiding:
                self._interrupt(at)
            elif start is not None and (stop is None or start > stop):
                self._begin(start, unwatched=True)
            else:
                self._begin(at, settling=stop is not None)
            return
        if stopped and stop is not None:
            self._interrupt(stop)
        if not guiding:
            if state not in _HOLDING or stale:
                self._interrupt(at)
            self._graph = None
            self._read_at = None
            return
        if self._interrupted_at is not None:
            if start is not None and start > self._interrupted_at:
                self._begin(start)
            else:
                self._begin(at, settling=True)
        elif self._settling and self._since is not None:
            if start is not None and start > self._since:
                if self._runaway_from is not None and self._off_lock:
                    # A settle that times out raises a start too.
                    self._settling = False
                else:
                    self._begin(start)
            elif at - self._since > SETTLE_WAIT:
                self._settling = False

    def read(self, graph: GuideGraph, at: datetime) -> None:
        """The graph, read at `at` on a poll that found the guider guiding."""
        real = _guide_steps(graph)
        newest = real[-1].id if real else None
        prior = self._newest
        if self._newest is not None and (newest is None or newest < self._newest):
            self._boundary = None
            self._read_at = None
            prior = None
            if self._runaway_from is not None:
                # Every step listed since the clear is newer than the latch.
                self._runaway_from = 0
        elif self._read_at is not None and self._newest is not None:
            added = sum(1 for step in real if step.id > self._newest)
            self._cycles.append((added, (at - self._read_at).total_seconds()))
        if graph.history_size is not None:
            self._history_size = graph.history_size
        if self._boundary_due:
            self._boundary_due = False
            whole = self._unwatched and self._lasted_window(at)
            self._boundary = None if whole else newest
        self._newest = newest
        self._read_at = at
        self._graph = graph
        run = self._run(graph)
        if self._runaway_from is not None:
            latched = self._runaway_from
            lock = guide_new_lock(
                [step.ra_px for step in run],
                [step.dec_px for step in run],
                graph.pixel_scale,
                first=next(
                    (i for i, step in enumerate(run) if step.id >= latched), len(run)
                ),
            )
            if lock is not None:
                self._begin(at)
                # From the new lock's step, not from the newest.
                self._boundary_due = False
                self._boundary = run[lock].id - 1
                run = run[lock:]
        if self._runaway_from is None:
            end = guide_runaway_end(
                [step.ra_px for step in run], [step.dec_px for step in run]
            )
            if end is not None:
                self._runaway_from = next(
                    (step.id for step in run if prior is None or step.id > prior),
                    run[-1].id,
                )
                self._runaway_px = math.hypot(run[end].ra_px, run[end].dec_px)
        newest_px = math.hypot(run[-1].ra_px, run[-1].dec_px) if run else 0.0
        self._off_lock = newest_px > RUNAWAY_FLOOR_PX
        # A runaway grows; a star held off the lock nearer than where the
        # runaway was first seen is not running away now.
        self._running_away = (
            self._runaway_from is not None
            and self._off_lock
            and newest_px >= self._runaway_px
        )

    def read_failed(self) -> None:
        """The graph cannot be read: not served, or in a shape the mapper does
        not know. N.I.N.A.'s figure stands in. A transient failure is not this:
        the last read stands until the next.
        """
        self._graph = None

    @property
    def guide_cycle(self) -> float | None:
        """Seconds per guide step, over the last `_CYCLE_READS` reads."""
        steps = sum(added for added, _ in self._cycles)
        seconds = sum(elapsed for _, elapsed in self._cycles)
        return seconds / steps if steps else None

    def rms(self, guider: GuiderModel | None, now: datetime) -> GuideRms:
        """The current run's RMS, with what it is judged over."""
        graph = self._graph
        history = self._history_size
        unknown = GuideRms(
            nina_total=guider.rms_total if guider is not None else None,
            window_steps=history,
            guide_cycle_s=self.guide_cycle,
        )
        if (
            guider is None
            or not guider.guiding
            or self._since is None
            or (self._settling and self._runaway_from is None)
        ):
            return unknown
        if graph is None:
            if not self._lasted_window(now, windows=2):
                return unknown
            return replace(
                unknown, total=guider.rms_total, ra=guider.rms_ra, dec=guider.rms_dec
            )
        pixel_scale = graph.pixel_scale or guider.pixel_scale
        run = self._run(graph)
        fewest = MIN_RUN_STEPS if self._runaway_from is None else RUNAWAY_STEPS
        if self._boundary_due or pixel_scale is None or len(run) < fewest:
            return unknown
        jolts = guide_jolts([step.ra_px for step in run], [step.dec_px for step in run])
        kept = [step for index, step in enumerate(run) if index not in jolts]
        ra, dec, total = guide_rms(
            [step.ra_px for step in kept], [step.dec_px for step in kept], pixel_scale
        )
        return replace(
            unknown,
            total=total,
            ra=ra,
            dec=dec,
            run_steps=len(kept),
            outlier_steps=len(jolts),
            runaway=self._running_away,
        )

    def _run(self, graph: GuideGraph) -> list[GuideStep]:
        """The run's steps in N.I.N.A.'s window."""
        real = _guide_steps(graph)
        steps = real[-self._history_size :] if self._history_size is not None else real
        return [
            step for step in steps if self._boundary is None or step.id > self._boundary
        ]

    def _lasted_window(self, now: datetime, windows: int = 1) -> bool:
        """Whether the run has lasted `windows` of N.I.N.A.'s window."""
        if self._since is None:
            return False
        window = (self._history_size or FALLBACK_HISTORY_SIZE) * (
            self.guide_cycle or FALLBACK_GUIDE_CYCLE
        )
        return (now - self._since).total_seconds() >= windows * window

    def _interrupt(self, moment: datetime) -> None:
        if self._interrupted_at is None:
            self._interrupted_at = moment
        self._since = None
        self._settling = False

    def _begin(
        self, since: datetime, *, settling: bool = False, unwatched: bool = False
    ) -> None:
        self._interrupted_at = None
        self._since = since
        self._settling = settling
        self._unwatched = unwatched
        self._boundary_due = True
        self._boundary = None
        self._runaway_from = None
        self._runaway_px = 0.0
        self._off_lock = False
        self._running_away = False


# What N.I.N.A. reports a cover moving, or stuck, as; and a driver's fault.
_COVER_FAULTS = frozenset({"NeitherOpenNorClosed", "Error"})


class CoverClosedLatch:
    """Whether the newest frame is a light saved behind the flat panel's
    closed cover.

    "A sequence running with the cover closed" is no test: flats and darks run
    that way. What gives a light away is arriving after the cover was seen
    closed, so the latch keeps the newest frame at the moment a connected
    panel first reads `Closed`, and flags a newer one.

    It clears on a connected reading other than `Closed`, or once N.I.N.A.
    reports the cover opened after it latched. A disconnect clears nothing:
    a panel powered off once its cover has moved leaves it where it was, so a
    cover that jammed shut, or an open N.I.N.A. never reported, keeps
    flagging every light. An open N.I.N.A. reported before the cover was seen
    closed means the cover was closed outside N.I.N.A., and the latch holds.

    Arriving later is not enough on its own. N.I.N.A. saves in the
    background, so the next instruction — closing the cover for flats — can
    run before the last light's `IMAGE-SAVE`. A light whose exposure began
    before N.I.N.A. reported the close is therefore not flagged. Both times
    are the rig's; without a reported close, arrival order decides.

    Pushed events publish with the last poll's snapshot, so a reading is
    acted on when it changes, not each time it is seen: a stale `Closed`
    after a reported open would otherwise latch again.
    """

    def __init__(self) -> None:
        self._reading: str | None = None
        self._closed = False
        self._before: tuple[datetime, str] | None = None
        self._latched_with: CoverMove | None = None

    def update(
        self,
        flat: FlatDeviceModel | None,
        newest: Frame | None,
        move: CoverMove | None,
    ) -> bool:
        """`move`: the newest cover move N.I.N.A. reported, `None` if none."""
        if flat is not None and flat.connected:
            if flat.cover_state != "Closed":
                self._closed = False
            elif self._reading != "Closed" and not self._closed:
                self._closed = True
                self._before = None if newest is None else newest.identity
                self._latched_with = move
            self._reading = flat.cover_state
        else:
            # A reconnect reading `Closed` is a fresh sighting.
            self._reading = None
        if (
            self._closed
            and move is not None
            and not move.closed
            and move != self._latched_with
        ):
            self._closed = False
        if (
            not self._closed
            or newest is None
            or newest.image_type != "LIGHT"
            or newest.identity == self._before
        ):
            return False
        if move is None or not move.closed:
            return True
        # `date` is the save time, so this start is late by the download and
        # the save: a light shorter than those can still be flagged.
        started = newest.date - timedelta(seconds=newest.exposure_time or 0)
        return started >= move.time


class CoverFaultHold:
    """A disconnected flat panel's last cover reading, while that reading was
    a fault — part-way or `Error` — that N.I.N.A. has not resolved since.

    A panel powered off after a move leaves its cover where it was, and a
    disconnected panel reads nothing, so without this a cover left part-way
    or in error would vanish with the panel. What resolves it is a cover
    move N.I.N.A. reported after the cover was last seen at rest: N.I.N.A.
    raises `FLAT-COVER-OPENED` and `-CLOSED` only once the move has finished.

    The baseline is taken when the cover is first seen at rest, or while the
    panel is down and holds nothing, since nothing moves a disconnected
    cover; never when it is first seen part-way: a poll can still read a
    cover part-way after N.I.N.A. has reported it open, and a baseline taken
    then would hold the finished move as a fault.
    """

    def __init__(self) -> None:
        self._read = False
        self._reading: str | None = None
        self._since: CoverMove | None = None

    def update(
        self, flat: FlatDeviceModel | None, move: CoverMove | None
    ) -> str | None:
        """The held fault reading, or `None`: always while connected."""
        if flat is not None and flat.connected:
            reading = flat.cover_state
            if not self._read or (
                reading not in _COVER_FAULTS and reading != self._reading
            ):
                self._since = move
            self._read = True
            self._reading = reading
            return None
        # `move` reads `None` again after a N.I.N.A. restart, which moved nothing.
        if self._reading in _COVER_FAULTS and (move is None or move == self._since):
            return self._reading
        self._read, self._reading, self._since = True, None, move
        return None


# Channels a working station's readings drift in, minute to minute. The rest
# can legitimately hold all night: no rain, no wind, a clear sky, 0 lx.
DRIFTING_CHANNELS = frozenset(
    {"temperature", "humidity", "dew_point", "pressure", "sky_temperature"}
)
# N.I.N.A.'s own web sources, by the `Name` each gives itself. Each refreshes
# every ten minutes at best, from a gridded model or a provider's cache.
_WEB_SOURCES = frozenset(
    {"OpenMeteo", "OpenWeatherMap", "TheWeatherCompany", "Weather Underground"}
)
# Brighter than this with the sun below `_NIGHT_ALTITUDE` is no night sky: a
# full moon gives about 0.25 lx.
_NIGHT_SKY_LUX = 10.0
_NIGHT_ALTITUDE = -12.0


@dataclass(frozen=True, slots=True)
class FreezeWindows:
    """How long every reading may hold before the source counts as frozen."""

    station: timedelta
    web: timedelta
    """For `_WEB_SOURCES`, which refresh less often than hardware."""
    lit_night: timedelta
    """For a sky brighter than `_NIGHT_SKY_LUX` after astronomical dusk,
    which is a daytime reading held into the night."""


class WeatherFreeze:
    """Since when a connected weather source's readings have stood still.

    N.I.N.A. reports no age for a reading: `WeatherData` carries no update
    time, and ASCOM's `TimeSinceLastUpdate` is not read. A driver that stops
    updating, or throws on every read so that N.I.N.A. serves its last good
    value, keeps `Connected: true` and its last values. What gives it away is
    every channel holding bit-identical across polls.

    Every channel has to hold, so a source that mixes sensors is flagged only
    when all of them stop: fewer false alarms, at the cost of missing one
    stuck sensor beside a working one. A source reporting none of
    `DRIFTING_CHANNELS` is never judged, since its channels can all hold for
    hours on a still, clear night.

    Nothing resets the baseline but a change of readings: a source that
    reconnects, or a N.I.N.A. restart that reconnects it, serving the values
    it froze on is still frozen, and the time it was down counts. The first
    poll after it comes back is not judged: a source N.I.N.A. queries in the
    background, such as The Weather Company, serves the readings it had
    before the disconnect until its first answer. Measured between the polls
    that read the source, not against the clock.
    """

    def __init__(self, windows: FreezeWindows) -> None:
        self._windows = windows
        self._readings: Mapping[str, float | None] | None = None
        self._since: datetime | None = None
        self._last: datetime | None = None
        self._window: timedelta | None = None
        self._settled = False

    def observe(
        self,
        weather: WeatherModel | None,
        read_at: datetime,
        sun_altitude: float | None,
    ) -> None:
        """Take one poll's reading: `read_at` is when it was read, and
        `sun_altitude` the sun's at the site then, `None` with no site.
        """
        if (
            weather is None
            or not weather.connected
            or not any(
                weather.channels.get(channel) is not None
                for channel in DRIFTING_CHANNELS
            )
        ):
            self._window = None
            return
        self._settled = self._window is not None or self._readings is None
        if weather.channels != self._readings:
            self._readings, self._since = dict(weather.channels), read_at
        self._last = read_at
        windows = self._windows
        self._window = (
            windows.web if weather.meta.name in _WEB_SOURCES else windows.station
        )
        sky = weather.channels.get("sky_brightness")
        dark = sun_altitude is not None and sun_altitude < _NIGHT_ALTITUDE
        if dark and sky is not None and sky > _NIGHT_SKY_LUX:
            self._window = min(self._window, windows.lit_night)

    @property
    def frozen_since(self) -> datetime | None:
        """The first poll that read the held readings, once they have held
        for the source's window; `None` before that, and while the source is
        not judged.
        """
        if (
            not self._settled
            or self._window is None
            or self._since is None
            or self._last is None
        ):
            return None
        return self._since if self._last - self._since >= self._window else None


@dataclass
class RestartDetector:
    """Detects a N.I.N.A. restart.

    `/application-start` changing is authoritative; the frame count going
    backwards also reports one, which covers an `/application-start` that
    reads null. A first read has no baseline, so it is never a restart.
    """

    generation: str | None = None
    last_count: int = 0

    def observe(self, application_start: str | None, count: int) -> bool:
        if self.generation is None:
            return False
        if application_start and application_start != self.generation:
            return True
        return count < self.last_count

    def update(self, application_start: str | None, count: int) -> None:
        """Record the next baseline, keeping the last start time through an
        unreadable one.
        """
        if application_start is not None:
            self.generation = application_start
        self.last_count = count


@dataclass(frozen=True, slots=True)
class RestartCut:
    """A running sequence area that a N.I.N.A. restart cut short."""

    seen_at: datetime
    """When N.I.N.A. was first seen back, on Home Assistant's clock."""
    area: SequenceArea
    unsafe: bool | None
    """The safety monitor's last reading before the restart. The new process
    may not have connected the monitor yet, so its own cannot say."""


def restart_cut(
    held: RestartCut | None,
    *,
    published: str | None,
    generation: str | None,
    area: SequenceArea | None,
    unsafe: bool | None,
    now: datetime,
) -> RestartCut | None:
    """What the last restart cut short, or None if nothing was running.

    `published` is the generation last published, None before the first or
    while its start was unreadable, and `area` and `unsafe` went out with it.
    """
    if published is None or published == generation:
        return held
    return None if area is None else RestartCut(now, area, unsafe)


class ReseedGuard:
    """Refetch `?all=true` when the fold's size differs from `?count=true`.

    Only after two consecutive mismatches: a frame saved between the two
    requests mismatches once. A mismatch that survives a refetch is
    structural (a frame the mapper skips, or two sharing an identity), so
    `settle` silences the guard until the count moves.
    """

    def __init__(self, consecutive: int = 2) -> None:
        self._consecutive = consecutive
        self._mismatches = 0
        self.latched_count: int | None = None

    def check(self, fold_size: int, count: int) -> bool:
        if count == self.latched_count:
            return False
        self.latched_count = None
        if fold_size == count:
            self._mismatches = 0
            return False
        self._mismatches += 1
        if self._mismatches < self._consecutive:
            return False
        self.reset()
        return True

    def settle(self, fold_size: int, count: int) -> bool:
        """Record what a reseed left behind; True when the gap survived it."""
        self.reset()
        self.latched_count = None if fold_size == count else count
        return self.latched_count is not None

    def reset(self) -> None:
        self._mismatches = 0


class AreaClock:
    """When the read that first showed the sequence's running area was.

    Up to one sequence read after the area began, and reset by a Home
    Assistant restart, which loses it.
    """

    def __init__(self) -> None:
        self._area: SequenceArea | None = None
        self._since: datetime | None = None

    @property
    def area(self) -> SequenceArea | None:
        return self._area

    @property
    def since(self) -> datetime | None:
        return self._since

    def observe(self, area: SequenceArea | None, *, now: datetime) -> None:
        if area != self._area:
            self._area = area
            self._since = None if area is None else now


class TierSchedule:
    """Per-tier due times, checked inside the one 10 s tick."""

    SEQUENCE_IMAGING = 30.0
    SEQUENCE_IDLE = 300.0
    FLOOR = 300.0
    SEQUENCE_DEBOUNCE = 30.0

    def __init__(self) -> None:
        self._last: dict[str, float] = {}
        self._requested: float | None = None
        self.sequence_interval = self.SEQUENCE_IDLE
        self._pending: set[str] = set()

    def _interval(self, tier: str) -> float:
        """The tier's interval; `KeyError` for an unknown tier."""
        if tier == "sequence":
            return self.sequence_interval
        return {"floor": self.FLOOR}[tier]

    def due(self, tier: str, now: float | None = None) -> bool:
        # First, so an unknown tier raises rather than reading as due.
        interval = self._interval(tier)
        moment = time.monotonic() if now is None else now
        last = self._last.get(tier)
        return last is None or moment - last >= interval

    def mark(self, tier: str, now: float | None = None) -> None:
        self._last[tier] = time.monotonic() if now is None else now

    def set_imaging(self, imaging_now: bool) -> None:
        """Choose the sequence tier's cadence from the activity heuristic."""
        self.sequence_interval = (
            self.SEQUENCE_IMAGING if imaging_now else self.SEQUENCE_IDLE
        )

    def sequence_finished(self) -> None:
        """Drop to the idle interval now, rather than when activity goes quiet.

        Not a latch: renewed activity restores 30 s through `set_imaging`.
        """
        self.sequence_interval = self.SEQUENCE_IDLE

    def request_sequence_refetch(
        self, now: float | None = None, *, requeue: str | None = None
    ) -> bool:
        """True at most once per 30 s.

        When refused, `requeue` is held pending for a later tick rather than
        dropped.
        """
        moment = time.monotonic() if now is None else now
        if (
            self._requested is not None
            and moment - self._requested < self.SEQUENCE_DEBOUNCE
        ):
            if requeue is not None:
                self._pending.add(requeue)
            return False
        self._requested = moment
        return True

    def add_pending(self, endpoint: str) -> None:
        """Queue an endpoint an event asked for; the next tick drains it."""
        self._pending.add(endpoint)

    def take_pending(self) -> set[str]:
        """Return and clear the queued endpoints."""
        pending, self._pending = self._pending, set()
        return pending


class OutageGrace:
    """Whether a failed poll may keep the last data rather than fail.

    A remote link drops a poll routinely while the rig images on. Failing at
    once turns every entity `unavailable` for a tick, which the recorder keeps
    and an automation on `unavailable` fires on.

    Measured from the first failure, not the last answer: at a slow poll
    interval plus a request timeout, the first failure already lands more than
    the period after the last answer.
    """

    def __init__(self, period: float) -> None:
        self._period = period
        self._failing_since: float | None = None

    def answered(self) -> None:
        """Record that N.I.N.A. answered, which a refusal also is."""
        self._failing_since = None

    def failed(self, now: float | None = None) -> bool:
        """Record a failure; whether the outage is still inside the grace."""
        moment = time.monotonic() if now is None else now
        if self._failing_since is None:
            self._failing_since = moment
        return moment - self._failing_since < self._period


# An IMAGE-SAVE older than this is not activity.
_RECENT_SAVE = 300.0

# How long a frame stays activity after a poll last saw it exposing. `IsExposing`
# is false through the download, the image analysis and the save, and on a sub
# longer than `_RECENT_SAVE` the previous save has aged out by then. Covers one
# poll interval plus that work with room to spare, and is short so that a lone
# exposure on an idle rig, a plate solve say, does not read as minutes of imaging.
_RECENT_EXPOSURE = 120.0


def imaging(
    snapshot: EquipmentSnapshot,
    count: int,
    last_count: int,
    seconds_since_last_image_save: float,
    seconds_since_last_exposing: float,
) -> bool:
    """Infer imaging from activity, never from `/sequence/json` node status,
    which persists from the loaded file and earlier runs on an idle rig.

    Not from `CameraState` either: its `Download` lasts only as long as the
    download, seconds against a 10 s poll, and the camera is back to `Idle`
    for the analysis and the save that follow.
    """
    if count > last_count:
        return True
    camera = snapshot.camera
    if camera is not None and camera.is_exposing:
        return True
    return (
        seconds_since_last_exposing < _RECENT_EXPOSURE
        or seconds_since_last_image_save < _RECENT_SAVE
    )


WaitKind = Literal["scheduler"] | SequenceWaitKind


@dataclass(frozen=True, slots=True)
class Wait:
    """A wait the rig is in: Target Scheduler's, or an instruction of the
    sequence's own.
    """

    kind: WaitKind
    started: datetime
    """When a read first showed it, which lags its real start by up to a poll."""
    ends: datetime | None
    """Named by Target Scheduler and Wait for Time, and estimated by N.I.N.A.
    for an altitude wait; a span names none."""
    span_seconds: float | None
    """A Wait for Time Span's length; `None` on the other waits."""


@dataclass(frozen=True, slots=True)
class EndedWait:
    """A wait that is over."""

    kind: WaitKind
    started: datetime
    ended: datetime
    """Its named end where it had one, else the read that found it over. An
    altitude wait's estimate is not a named end."""
    span_seconds: float | None


_RECENT_WAITS = 10
"""Enough to keep a long wait behind the short settles that follow it."""

_SPAN_GRACE = timedelta(seconds=TierSchedule.SEQUENCE_IDLE)
"""A span is first seen up to one slow poll after it starts."""

_UNPLACED_WAIT = timedelta(hours=12)
"""How long a wait with no end to hold it to may run, and the least an
altitude wait with an estimate may."""

_ALTITUDE_OVERRUN = timedelta(hours=1)
"""How far past its estimate an altitude wait may run, where twelve hours
from its first read is sooner."""

_DAY_LATER = timedelta(hours=12)
"""An estimate this much later than the one held is the same minute placed a
day on, once the wait has run past it. N.I.N.A.'s own re-estimates move by
minutes, about ten at a time on a custom horizon."""


class WaitLedger:
    """The wait in progress, and the ones that have ended, across reads.

    A read only shows that a wait was running, so a short one is caught on
    some reads and missed on others. A wait still shown running past the
    point it can have ended is over: a Wait for Time at its end, a span its
    `Delay` and one slow poll after it was first seen, an altitude wait an
    hour past its estimate, or twelve hours after it was first seen where
    that is later or it has none. A status carried in from a loaded sequence
    file can show a wait running that never will, and this bounds it.

    Reads cannot tell one pass of a loop from the next at the same path. A
    span still shown past its length is taken as the next pass, so a loop of
    long spans stays waiting; a Wait for Time or an altitude wait that expires
    stays over until a read shows a different wait.
    """

    def __init__(self) -> None:
        self._current: Wait | None = None
        self._key: tuple | None = None
        self._expired: tuple | None = None
        self._ended: deque[EndedWait] = deque(maxlen=_RECENT_WAITS)

    @property
    def current(self) -> Wait | None:
        return self._current

    @property
    def ended(self) -> tuple[EndedWait, ...]:
        """Newest first."""
        return tuple(reversed(self._ended))

    def observe(
        self,
        scheduled_end: datetime | None,
        step: tuple[tuple[int, ...], SequenceWait] | None,
        *,
        now: datetime,
    ) -> None:
        """One read: Target Scheduler's wait end, and the running wait
        instruction with its path in the tree. Target Scheduler's wins: its
        own steps are not on the wire.
        """
        seen: tuple[tuple, WaitKind, datetime | None, float | None] | None = None
        if scheduled_end is not None:
            seen = (("scheduler",), "scheduler", scheduled_end, None)
        elif step is not None:
            path, wait = step
            seen = (("step", path), wait.kind, wait.ends, wait.span_seconds)
        key = None if seen is None else seen[0]
        if key != self._key:
            self._end(now)
            self._key = key
            self._expired = None
        if seen is None or key == self._expired:
            return
        _, kind, ends, span = seen
        held = None if self._current is None else self._current.ends
        if kind == "altitude" and held is not None:
            # A dateless estimate the wait has overrun reads as tomorrow's,
            # and one read with none (`--`) is not the wait's last word.
            if ends is None or ends - held > _DAY_LATER:
                ends = held
        started = now if self._current is None else self._current.started
        self._current = Wait(kind, started, ends, span)
        if self._expiry(self._current) <= now:
            self._end(now)
            if span is None:
                self._expired = key
            else:
                self._current = Wait(kind, now, ends, span)

    def _expiry(self, wait: Wait) -> datetime:
        if wait.kind == "altitude":
            unplaced = wait.started + _UNPLACED_WAIT
            if wait.ends is None:
                return unplaced
            return max(unplaced, wait.ends + _ALTITUDE_OVERRUN)
        if wait.ends is not None:
            return wait.ends
        if wait.span_seconds is not None:
            return wait.started + timedelta(seconds=wait.span_seconds) + _SPAN_GRACE
        return wait.started + _UNPLACED_WAIT

    def _end(self, now: datetime) -> None:
        wait = self._current
        if wait is None:
            return
        # An altitude wait's estimate is not when it ended.
        named = None if wait.kind == "altitude" else wait.ends
        ended = now if named is None else min(named, now)
        self._ended.append(EndedWait(wait.kind, wait.started, ended, wait.span_seconds))
        self._current = None
