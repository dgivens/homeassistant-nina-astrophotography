"""The session fold: pure, stateless and idempotent, so push, poll and
/event-history replay give the same result in any order.

Frame identity is `(Date, Filename)`. `Date` is the save time, after the
exposure and download, so when a frame was taken is `Date - ExposureTime`.

Aggregates are computed from a sorted iteration, never accumulated: float sums
depend on order. A N.I.N.A. restart is handled by filtering on the generation
tag, never by clearing.
"""

from collections.abc import Callable, Container, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise
from math import fsum
from operator import attrgetter
from statistics import fmean

from .api.models import (
    AutoFocusFailure,
    AutoFocusReport,
    AutoFocusState,
    FlipReading,
    Frame,
    MeridianFlip,
    NinaEvent,
    SessionStats,
    StackState,
    TargetBreakdown,
)
from .degradation import degradations
from .derive import session_start

_LIGHT = "LIGHT"
_IDENTITY = attrgetter("identity")
_AUTOFOCUS_STARTING = "AUTOFOCUS-STARTING"
_AUTOFOCUS_FINISHED = "AUTOFOCUS-FINISHED"
_STACK_UPDATED = "STACK-UPDATED"
# Announced with the time it expects to resume; nothing announces its end.
_SCHEDULER_WAIT_STARTED = "TS-WAITSTART"
_SEQUENCE_FINISHED = "SEQUENCE-FINISHED"
# NEWTARGETSTART fires on a change, TARGETSTART once per exposure; both name it.
_TARGET_STARTED = frozenset({"TS-TARGETSTART", "TS-NEWTARGETSTART"})

# There is no TS-WAITSTOP. SEQUENCE-FINISHED fires on a manual stop too.
_WAIT_ENDED_BY = _TARGET_STARTED | {"SEQUENCE-FINISHED"}

_FLIP_STARTED = "MOUNT-BEFORE-FLIP"
# AFTER-FLIP follows a failed or cancelled flip too. The others end a flip
# whose AFTER-FLIP never came, as when N.I.N.A. died mid-flip.
_FLIP_ENDED_BY = frozenset(
    {
        "MOUNT-AFTER-FLIP",
        "SEQUENCE-FINISHED",
        "MOUNT-PARKED",
        "MOUNT-HOMED",
        "MOUNT-DISCONNECTED",
    }
)
# N.I.N.A. slews at once rather than wait longer than this.
_LONGEST_FLIP_WAIT = timedelta(hours=2)
# The slew, recentering, an optional autofocus and the settles, generously.
_FLIP_STEPS = timedelta(hours=1)
# An older reading may predate a slew to another target.
_FRESH_FLIP_READING = timedelta(minutes=5)

# Not GUIDER-DITHER, which N.I.N.A. raises even for a dither it skipped.
_GUIDER_STARTED = "GUIDER-START"
_GUIDER_STOPPED = "GUIDER-STOP"
_GUIDER_STARTED_OR_STOPPED = frozenset({_GUIDER_STARTED, _GUIDER_STOPPED})
_COVER_CLOSED = "FLAT-COVER-CLOSED"
_COVER_MOVED = frozenset({_COVER_CLOSED, "FLAT-COVER-OPENED"})

_AUTOFOCUS_POINT = "AUTOFOCUS-POINT-ADDED"
# A run quiet this long, with no point and no report, is over: it ended or it
# hung. Longer where the run's own points come further apart, as with long
# focus exposures. N.I.N.A.'s own autofocus has no run timeout, and a
# plugin's is not exposed, so the run's activity is the only bound.
_QUIET = timedelta(minutes=5)
_QUIET_GAPS = 3
# An autofocuser writes its report a few milliseconds before it announces the
# run accepted; this covers that, and the event arriving after the report.
REPORT_GRACE = timedelta(minutes=1)

# Events that end a running autofocus without it reporting; also any
# `-DISCONNECTED`, and SAFETY-CHANGED to unsafe. `MOUNT-PARKED` is from the
# spec, unconfirmed on the wire. Signals only, never counted: IMAGE-SAVE can
# appear twice, once pushed and once replayed.
_INTERRUPTIONS = frozenset({"SEQUENCE-FINISHED", "MOUNT-PARKED", "IMAGE-SAVE"})

_RECENT_LIGHTS_LIMIT = 60
"""A dashboard sparkline's width."""

_NOTHING = SessionStats(
    session_start=None,
    image_count=0,
    light_count=0,
    integration_seconds=0.0,
    hfr_mean=None,
    hfr_best=None,
    hfr_worst=None,
    star_count_mean=None,
    last_frame=None,
    recent_lights=(),
    by_target=(),
    by_filter=(),
    autofocus=AutoFocusState(last_finished_at=None, running_since=None, failure=None),
    degraded=(),
)


def _mean(values: Iterable[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return fmean(present) if present else None


def _integration(frames: Sequence[Frame]) -> float:
    return fsum(f.exposure_time for f in frames if f.exposure_time is not None)


def _breakdown(
    lights: Sequence[Frame], key: Callable[[Frame], str | None]
) -> tuple[TargetBreakdown, ...]:
    """One row per named group, sorted by name; unnamed lights get none."""
    groups: dict[str, list[Frame]] = {}
    for frame in lights:
        name = key(frame)
        if name is not None:
            groups.setdefault(name, []).append(frame)
    rows = []
    for name, members in sorted(groups.items()):
        hfrs = [f.hfr for f in members if f.hfr is not None]
        rows.append(
            TargetBreakdown(
                name=name,
                count=len(members),
                integration_seconds=_integration(members),
                hfr_mean=_mean(hfrs),
                hfr_best=min(hfrs, default=None),
            )
        )
    return tuple(rows)


def _interrupts(event: NinaEvent) -> bool:
    if event.name == "SAFETY-CHANGED":
        return event.data.get("IsSafe") is False
    return event.name in _INTERRUPTIONS or event.name.endswith("-DISCONNECTED")


def _judged(
    report: AutoFocusReport, threshold: float | None
) -> AutoFocusFailure | None:
    """What the report alone says: its R² under the profile's threshold, or
    its focus point outside its sweep. The R² check runs first.

    It misses what the report cannot show: a fit judged on χ², a final HFR
    worse than the start, and an accepted run's R² refitted after the check.
    """
    if (
        threshold is not None
        and report.r_squared is not None
        and report.r_squared < threshold
    ):
        return "rejected"
    return "out_of_range" if report.outside_sweep else None


@dataclass(frozen=True, slots=True)
class _Run:
    """One AUTOFOCUS-STARTING, up to the next."""

    started: datetime
    until: datetime | None
    """The next STARTING, or None for the newest run."""
    finished: bool
    points: tuple[datetime, ...]
    interruptions: tuple[datetime, ...]
    """Inside the run, in order."""

    def holds(self, moment: datetime) -> bool:
        return self.started <= moment and (self.until is None or moment < self.until)


def _runs(events: Sequence[NinaEvent]) -> list[_Run]:
    starts = sorted(e.time for e in events if e.name == _AUTOFOCUS_STARTING)
    runs = []
    for started, until in zip(starts, [*starts[1:], None], strict=False):
        inside = [
            e for e in events if started < e.time and (until is None or e.time < until)
        ]
        runs.append(
            _Run(
                started=started,
                until=until,
                finished=any(e.name == _AUTOFOCUS_FINISHED for e in inside),
                points=tuple(
                    sorted(e.time for e in inside if e.name == _AUTOFOCUS_POINT)
                ),
                interruptions=tuple(
                    sorted(
                        e.time
                        for e in inside
                        # The exposure before the run is often saved after
                        # it starts.
                        if _interrupts(e)
                        and not (e.frame is not None and e.frame.date < started)
                    )
                ),
            )
        )
    return runs


def _autofocus(
    events: Iterable[NinaEvent],
    report: AutoFocusReport | None,
    moment: datetime,
    *,
    threshold: float | None,
    missing_since: datetime | None,
) -> AutoFocusState:
    """The newest run's progress, and the verdict on the last run judged.

    A FINISHED is the verdict: autofocusers announce only a run they
    accepted. A run that wrote a report and drew none was rejected once it
    is over. Retried attempts write a report each, so a per-attempt report
    is final only when the run ends: the next start, an interruption after
    its last point, or the run going quiet. A run that went quiet without a
    report hung; one interrupted first was aborted, which is no failure.

    A hung newest run is the verdict; otherwise the run that wrote `report`
    is. A missing FINISHED proves nothing where events may be missing from
    when it would have come, nor where no start places the report; the
    report itself then judges the run.
    """
    events = list(events)
    runs = _runs(events)
    reported = None if report is None else report.timestamp
    last_finished_at = max(
        (e.time for e in events if e.name == _AUTOFOCUS_FINISHED), default=None
    )

    def witnessed(until: datetime) -> bool:
        """Every event up to `until` is on hand."""
        return missing_since is None or until <= missing_since

    def activity(run: _Run) -> list[datetime]:
        marks = [run.started, *run.points]
        if reported is not None and run.holds(reported):
            marks.append(reported)
        return sorted(marks)

    def quiet_from(run: _Run) -> datetime:
        """When the run, still silent, is over."""
        marks = activity(run)
        gaps = [later - earlier for earlier, later in pairwise(marks)]
        return marks[-1] + max(_QUIET, _QUIET_GAPS * max(gaps, default=timedelta(0)))

    def stopped(run: _Run) -> datetime | None:
        """The first interruption after the run's last activity."""
        last = activity(run)[-1]
        return next((t for t in run.interruptions if t > last), None)

    def quiet(run: _Run) -> bool:
        return moment > quiet_from(run) and witnessed(quiet_from(run))

    def rejected(run: _Run, report: AutoFocusReport, reported: datetime) -> bool:
        """The run wrote the report, drew no FINISHED, and has ended. The
        FINISHED would have followed the report within the grace.
        """
        if run.finished or moment < reported + REPORT_GRACE:
            return False
        ended = run.until is not None or stopped(run) is not None or quiet(run)
        return ended or not report.per_attempt

    running_since = None
    failure: AutoFocusFailure | None = None
    newest = runs[-1] if runs else None
    if newest is not None and not newest.finished:
        stop = stopped(newest)
        overdue = moment > quiet_from(newest)
        if report is not None and reported is not None and newest.holds(reported):
            # Where its FINISHED may be among the missing events, the report
            # judges it as a run that has ended.
            if (
                witnessed(reported + REPORT_GRACE)
                and stop is None
                and not overdue
                and not rejected(newest, report, reported)
            ):
                running_since = newest.started
        elif stop is None and not overdue:
            running_since = newest.started
        # An interruption after it went quiet shows the sequence carried on
        # past a hung run: it clears the run without excusing it.
        elif quiet(newest) and (stop is None or stop > quiet_from(newest)):
            failure = "hung"

    if failure is None and report is not None and reported is not None:
        run = next((r for r in reversed(runs) if r.holds(reported)), None)
        if run is not None and run.finished:
            pass
        elif run is None or not witnessed(reported + REPORT_GRACE):
            failure = _judged(report, threshold)
        elif rejected(run, report, reported):
            failure = _judged(report, threshold) or "rejected"

    return AutoFocusState(
        last_finished_at=last_finished_at,
        running_since=running_since,
        failure=failure,
    )


def _of_session(
    report: AutoFocusReport | None, start: datetime
) -> AutoFocusReport | None:
    if report is None or report.timestamp is None or report.timestamp < start:
        return None
    return report


def fold(
    frames: Iterable[Frame],
    events: Iterable[NinaEvent],
    generation: str | None,
    *,
    autofocus_report: AutoFocusReport | None = None,
    r_squared_threshold: float | None = None,
    events_missing_since: datetime | None = None,
    now: datetime | None = None,
    rollover_hour: int = 12,
) -> SessionStats:
    """Frames and events in, one session snapshot out.

    `now` defaults to the newest thing observed, which keeps the fold a pure
    function of its arguments; `autofocus.failure` needs a real clock, since a
    hung or rejected run produces nothing newer. `events_missing_since` is
    when events may have started going missing, as when the socket drops,
    until `/event-history` is replayed: an absent event after it is no
    evidence, and `hfr_high` is withheld until then, since a missing autofocus
    would leave an HFR baseline on the wrong side of a focus move.
    `autofocus_report` older than the session is a previous night's, and is
    ignored.

    The generation filter runs before the dedupe, or a stale pre-restart copy
    of a frame could win and then be filtered out.
    """
    kept_frames = list(
        {f.identity: f for f in frames if f.generation == generation}.values()
    )
    kept_events = [e for e in events if e.generation == generation]

    moment = now
    if moment is None:
        observed = [f.date for f in kept_frames] + [e.time for e in kept_events]
        if not observed:
            return _NOTHING
        moment = max(observed)
    start = session_start(moment, rollover_hour)

    session_frames = sorted((f for f in kept_frames if f.date >= start), key=_IDENTITY)
    lights = [f for f in session_frames if f.image_type == _LIGHT]
    hfrs = [f.hfr for f in lights if f.hfr is not None]
    session_events = [e for e in kept_events if e.time >= start]
    autofocus = _autofocus(
        session_events,
        _of_session(autofocus_report, start),
        moment,
        threshold=r_squared_threshold,
        missing_since=events_missing_since,
    )

    return SessionStats(
        session_start=start,
        image_count=len(session_frames),
        light_count=len(lights),
        integration_seconds=_integration(lights),
        hfr_mean=_mean(hfrs),
        hfr_best=min(hfrs, default=None),
        hfr_worst=max(hfrs, default=None),
        star_count_mean=_mean(f.stars for f in lights),
        # session_frames is sorted, so the newest light is the last one.
        last_frame=lights[-1] if lights else None,
        recent_lights=tuple(lights[-_RECENT_LIGHTS_LIMIT:]),
        by_target=_breakdown(lights, lambda f: f.target_name),
        by_filter=_breakdown(lights, lambda f: f.filter_name),
        autofocus=autofocus,
        degraded=degradations(
            lights,
            session_frames,
            sorted(e.time for e in session_events if e.name == _AUTOFOCUS_FINISHED),
            judge_hfr=events_missing_since is None,
        ),
    )


def _newest(
    events: Iterable[NinaEvent], names: Container[str], generation: str | None
) -> NinaEvent | None:
    """The newest event this generation named, or None if it named none."""
    matching = [
        event
        for event in events
        if event.name in names and event.generation == generation
    ]
    return max(matching, key=lambda event: event.time, default=None)


def scheduler_wait(
    events: Iterable[NinaEvent], generation: str | None, *, now: datetime
) -> datetime | None:
    """When Target Scheduler's current wait ends, or None if it is not waiting.

    `TS-WAITSTART` names its end time and has no stop event, so a target
    start, a `SEQUENCE-FINISHED`, or the time passing ends it. A re-planned
    wait is re-announced, so the newest is live. The event names no reason.
    """
    wait = _newest(events, {_SCHEDULER_WAIT_STARTED}, generation)
    if wait is None or wait.wait_end is None or wait.wait_end <= now:
        return None
    ended = _newest(events, _WAIT_ENDED_BY, generation)
    if ended is not None and ended.time > wait.time:
        return None
    return wait.wait_end


def latest_stack(
    events: Iterable[NinaEvent], generation: str | None
) -> StackState | None:
    """The newest stack a `STACK-UPDATED` named, or None if none has.

    Stacks do not survive a N.I.N.A. restart, hence the generation filter.
    """
    newest = _newest(
        (e for e in events if e.stack is not None), {_STACK_UPDATED}, generation
    )
    return None if newest is None else newest.stack


def stacks(
    events: Iterable[NinaEvent], generation: str | None, since: datetime | None
) -> tuple[StackState, ...]:
    """Each target and filter's stack as its newest update left it, updated at
    or after `since`, newest first.

    The plugin keeps every stack until N.I.N.A. restarts, so without `since` a
    long-running rig offers last week's targets beside tonight's.
    """
    newest: dict[tuple[str, str], StackState] = {}
    for event in events:
        stack = event.stack
        if stack is None or event.generation != generation:
            continue
        if since is not None and stack.updated < since:
            continue
        key = (stack.target, stack.filter_name)
        held = newest.get(key)
        if held is None or stack.updated >= held.updated:
            newest[key] = stack
    return tuple(sorted(newest.values(), key=attrgetter("updated"), reverse=True))


_RECENT_FRAMES_LIMIT = 20
"""Covers a card's thumbnail strip, of every type or of lights alone."""


@dataclass(frozen=True, slots=True)
class RecentFrame:
    frame: Frame
    age: int
    """How many frames this process saved after it, 0 the newest. The image
    proxy takes it and turns it into N.I.N.A.'s oldest-first index."""


def recent_frames(
    frames: Iterable[Frame], generation: str | None
) -> tuple[RecentFrame, ...]:
    """The 20 newest frames this process saved, of any type, then whichever of
    the 20 newest lights are older than those, newest first. Without the
    second part, twenty calibration frames in a row leave Lights only with no
    light to show.
    """
    newest_first = sorted(
        (f for f in frames if f.generation == generation), key=_IDENTITY, reverse=True
    )
    aged = [RecentFrame(frame, age) for age, frame in enumerate(newest_first)]
    lights = [r for r in aged if r.frame.image_type == _LIGHT][:_RECENT_FRAMES_LIMIT]
    return (
        *aged[:_RECENT_FRAMES_LIMIT],
        *(r for r in lights if r.age >= _RECENT_FRAMES_LIMIT),
    )


def latest_target(events: Iterable[NinaEvent], generation: str | None) -> str | None:
    """The target the newest `TS-*TARGETSTART` named, or None if none has.

    Target Scheduler only; a plain sequence names its target in
    `/sequence/json` (`sequence.py`).
    """
    start = _newest(events, _TARGET_STARTED, generation)
    if start is None:
        return None
    name = start.data.get("TargetName")
    return name if isinstance(name, str) and name else None


def pending_guider_stop(
    events: Iterable[NinaEvent], generation: str | None
) -> datetime | None:
    """When the newest `GUIDER-STOP` was, if no `GUIDER-START` has followed it.

    A stop that interrupts a guide exposure can leave `GuiderInfo.State` at
    `LostLock` until PHD2 next loops or guides (PHD2 clears its lock position after
    reporting looping stopped), which reads like a guider hunting for its
    star. The time identifies the stop to `polling.GuiderStopLatch`.
    """
    newest = _newest(events, _GUIDER_STARTED_OR_STOPPED, generation)
    return (
        newest.time if newest is not None and newest.name == _GUIDER_STOPPED else None
    )


def autofocus_running(
    events: Iterable[NinaEvent],
    generation: str | None,
    *,
    now: datetime,
) -> bool:
    """Whether this process has an autofocus run under way: started, not
    finished or interrupted, and its focus points still coming. See
    `_autofocus`.
    """
    state = _autofocus(
        (e for e in events if e.generation == generation),
        None,
        now,
        threshold=None,
        missing_since=None,
    )
    return state.running_since is not None


def latest_guider_start(
    events: Iterable[NinaEvent], generation: str | None
) -> datetime | None:
    """When the newest `GUIDER-START` this process logged was, or None.
    N.I.N.A. raises it once a start has settled. See `polling.StaleLostLockLatch`.
    """
    newest = _newest(events, {_GUIDER_STARTED}, generation)
    return newest.time if newest is not None else None


def latest_guider_stop(
    events: Iterable[NinaEvent], generation: str | None
) -> datetime | None:
    """When the newest `GUIDER-STOP` this process logged was, or None.

    Only a stop N.I.N.A. makes raises one. See `polling.GuideRun`.
    """
    newest = _newest(events, {_GUIDER_STOPPED}, generation)
    return newest.time if newest is not None else None


@dataclass(frozen=True, slots=True)
class CoverMove:
    """A cover move N.I.N.A. reported: `FLAT-COVER-CLOSED` or `-OPENED`.

    N.I.N.A. raises either only once its open or close has finished, so a
    cover that jams on the way reports neither.
    """

    closed: bool
    time: datetime
    """On the rig's clock, as frame dates are."""


def last_cover_move(
    events: Iterable[NinaEvent], generation: str | None
) -> CoverMove | None:
    """The newest cover move this process reported; `None` if it reported none."""
    newest = _newest(events, _COVER_MOVED, generation)
    if newest is None:
        return None
    return CoverMove(closed=newest.name == _COVER_CLOSED, time=newest.time)


def _flip_started(
    events: Iterable[NinaEvent], generation: str | None
) -> datetime | None:
    """When the newest `MOUNT-BEFORE-FLIP` was, if nothing has ended it since."""
    events = list(events)
    started = _newest(events, {_FLIP_STARTED}, generation)
    if started is None:
        return None
    ended = _newest(events, _FLIP_ENDED_BY, generation)
    if ended is not None and ended.time > started.time:
        return None
    return started.time


def flip_ended(events: Iterable[NinaEvent], generation: str | None) -> datetime | None:
    """When the newest flip ended: the first event after its
    `MOUNT-BEFORE-FLIP` that ends one. None while it runs, and for a flip that
    lapsed with no such event.

    Only events within the longest a flip can run count, so a park hours after
    a lapsed flip is not its end. The bound is that longest run, not the lapse
    `meridian_flip` places from `slews_at`: the countdown reading behind
    `slews_at` is replaced once the flip lapses, and this answer must not
    change with it.
    """
    events = list(events)
    started = _newest(events, {_FLIP_STARTED}, generation)
    if started is None:
        return None
    lapsed = started.time + _LONGEST_FLIP_WAIT + _FLIP_STEPS
    return min(
        (
            event.time
            for event in events
            if event.name in _FLIP_ENDED_BY
            and event.generation == generation
            and started.time < event.time <= lapsed
        ),
        default=None,
    )


def meridian_flip(
    events: Iterable[NinaEvent],
    generation: str | None,
    *,
    reading: FlipReading | None,
    window_minutes: float | None,
    now: datetime,
) -> MeridianFlip | None:
    """The flip N.I.N.A. is in, or None.

    `MOUNT-BEFORE-FLIP` comes first: before the guider stops, and before the
    wait until meridian + Min, which N.I.N.A. spends with tracking off and
    `TimeToMeridianFlip` at its 24 h sentinel. So the slew is placed from
    `reading`, the last tracked countdown: N.I.N.A. sets the wait to that
    countdown less `window_minutes` (Max − Min) when the flip begins, and
    counts it down once the guider has stopped.

    A flip whose end never arrives lapses once the wait, and an hour for the
    flip's own steps, are over.
    """
    events = list(events)
    started = _flip_started(events, generation)
    if started is None:
        return None
    slews_at = None
    if (
        reading is not None
        and window_minutes is not None
        and abs(started - reading.read_at) <= _FRESH_FLIP_READING
    ):
        remaining = timedelta(hours=reading.hours) - (started - reading.read_at)
        wait = max(timedelta(0), remaining - timedelta(minutes=window_minutes))
        if wait > _LONGEST_FLIP_WAIT:
            wait = timedelta(0)
        # No guider, no stop: the count starts at once.
        counted_from = min(
            (
                event.time
                for event in events
                if event.name == _GUIDER_STOPPED
                and event.generation == generation
                and event.time >= started
            ),
            default=started,
        )
        slews_at = counted_from + wait
    if now > (slews_at or started + _LONGEST_FLIP_WAIT) + _FLIP_STEPS:
        return None
    return MeridianFlip(started=started, slews_at=slews_at)
