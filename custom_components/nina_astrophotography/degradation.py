"""Whether the newest lights have degraded: cloud, a bright sky or soft stars.

Pure; `session.fold` calls `degradations` over the session's lights in the
order they were saved. Each light is judged against a baseline set by earlier
lights of its setting — target, filter, exposure, gain and offset — so every
test is a ratio within one camera setting, whatever the pixel scale, bit depth
or star detector. A light is never compared with another setting's, since
filters are interleaved by hand as well as by Target Scheduler, and a filter's
name is a key, never read.

A spell is the lights since the target last changed. Baselines start again
with each spell, as a target returned to is at another altitude under another
sky, and the HFR baselines after each autofocus, which moves focus.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from math import sqrt
from statistics import median

from .api.models import DegradationReason, Frame, FrameDegradation

_LIGHT = "LIGHT"
_DARK_TYPES = frozenset({"BIAS", "DARK", "DARKFLAT"})

_BASELINE_LIGHTS = 3
"""A setting's first lights in a spell, whose median is its baseline: one soft
or clouded light cannot set it."""
_STARS_LOW = 0.5
"""Cloud or dew. Seeing, focus and a sinking target move a clear night's count
by up to a third."""
_STARS_SIGMA = 3.0
"""The drop must also clear three Poisson sigmas, so a field of a few dozen
stars, common through a narrowband filter, does not fire on its own noise."""
_HFR_HIGH = 1.3
"""Focus or seeing. A clear night's run scatters by a few percent and drifts
by up to an eighth."""
_BACKGROUND_HIGH = 3.0
"""The moon, dawn or lit cloud, in ADU above the pedestal. A target sinking
toward the horizon can double it."""
_BACKGROUND_MIN_RISE = 0.05
"""The median must also rise by this fraction of itself, so a sky a few ADU
above the pedestal does not fire on the median's whole-ADU steps."""
_BACKGROUND_RAW_HIGH = 2.5
"""With no dark frame to give the pedestal, the raw median must also reach
this multiple of the baseline's. The raw ratio is always below the true one,
so it removes only false alarms: a light's darkest pixel overstates the
pedestal on a broadband night, which makes a sky that doubled read as more."""
_PERSISTENCE: dict[DegradationReason, int] = {
    "stars_low": 2,
    "background_high": 2,
    "hfr_high": 3,
}
"""Consecutive lights of one setting judged worse before a reason holds, in
the order reasons take precedence. One passing cloud costs a light, not an
alert; HFR waits out a gust or a burst of bad seeing."""
_CLEAR_LIGHTS = 2
"""Consecutive lights back within the threshold before a reason clears, so
patchy cloud does not flap it."""
_ACROSS_SETTINGS: dict[DegradationReason, int] = {"stars_low": 2, "hfr_high": 3}
"""Consecutive lights of any setting, each worse than its own setting's
baseline, that hold a reason. Cloud and seeing reach every filter of an
interleave at once, long before any one filter has lights enough of its own,
and an hourly autofocus restarts HFR before then. Not the sky background,
which the moon raises far more through a broadband filter than a narrowband
one."""
_ACTIVE_LIGHTS = 8
"""A setting judges while one of its lights is among the spell's newest this
many: every filter of a frame-by-frame interleave stays in, and a filter the
plan has finished with drops out."""
_HFR_SEED_LIGHTS = 1
"""After an autofocus, the HFR baseline is the first light. A clear night's
first light after a run sits within a tenth of those that follow."""
_REFOCUS_CHECK_LIGHTS = 2
"""After an autofocus, lights this many in a row over the threshold against
the lights before it hold `hfr_high`: the run landed off focus."""
_PRE_FOCUS_LIGHTS = 3
"""The lights before an autofocus that the ones after it are checked against."""
_CARRIED: frozenset[DegradationReason] = frozenset({"stars_low", "background_high"})
"""Reasons that outlast their setting dropping out or the target changing:
cloud does not clear because the plan moved on. HFR starts again, since a new
target or filter legitimately changes it."""


type _Key = tuple[str | None, str | None, float | None, int | None, int | None]
type _Test = Callable[[float, float], bool]


def _setting(frame: Frame) -> _Key:
    """Keep in step with `_findRun` in `www/nina-frame-stats-card.js`."""
    return (
        frame.target_name,
        frame.filter_name,
        frame.exposure_time,
        frame.gain,
        frame.offset,
    )


@dataclass(frozen=True, slots=True)
class _Pedestal:
    adu: float
    from_darks: bool


def _pedestals(
    frames: Iterable[Frame],
) -> dict[tuple[int | None, int | None], _Pedestal]:
    """The bias pedestal at each gain and offset: the lowest median of the
    session's bias, dark and dark flat frames, else the lowest of its lights'
    darkest pixels.

    A narrowband light's darkest pixel sits below the pedestal and a broadband
    one's above it, so the fallback makes narrowband less sensitive and
    broadband more, which `_BACKGROUND_RAW_HIGH` bounds. A pixel reading 0, as
    a hot-pixel map or a camera with no offset gives, makes it 0: the sky must
    then triple in raw ADU, which in practice disables the test.
    """
    darks: dict[tuple[int | None, int | None], float] = {}
    lights: dict[tuple[int | None, int | None], float] = {}
    for frame in frames:
        key = (frame.gain, frame.offset)
        if frame.image_type in _DARK_TYPES and frame.median is not None:
            darks[key] = min(darks.get(key, frame.median), frame.median)
        elif frame.image_type == _LIGHT and frame.min is not None:
            lights[key] = min(lights.get(key, frame.min), frame.min)
    pedestals = {key: _Pedestal(adu, from_darks=False) for key, adu in lights.items()}
    pedestals |= {key: _Pedestal(adu, from_darks=True) for key, adu in darks.items()}
    return pedestals


def _stars_low(value: float, baseline: float) -> bool:
    return value < _STARS_LOW * baseline and baseline - value > _STARS_SIGMA * sqrt(
        baseline
    )


def _stars_recovered(value: float, baseline: float) -> bool:
    return value * _STARS_LOW >= baseline


def _hfr_high(value: float, baseline: float) -> bool:
    return value > _HFR_HIGH * baseline


def _background_tests(pedestal: _Pedestal) -> tuple[_Test, _Test]:
    """Whether a sky reads too bright, and whether one reads clear again."""

    def high(value: float, baseline: float) -> bool:
        raw, raw_baseline = value + pedestal.adu, baseline + pedestal.adu
        return (
            baseline > 0
            and value > _BACKGROUND_HIGH * baseline
            and raw - raw_baseline > _BACKGROUND_MIN_RISE * raw_baseline
            and (pedestal.from_darks or raw >= _BACKGROUND_RAW_HIGH * raw_baseline)
        )

    def recovered(value: float, baseline: float) -> bool:
        return value * _BACKGROUND_HIGH <= baseline

    return high, recovered


@dataclass(slots=True)
class _Verdict:
    since: datetime
    light: Frame
    """The newest light judged while the verdict held."""
    value: float
    baseline: float


@dataclass(slots=True)
class _Run:
    """Lights judged worse or clean, in a row, with hysteresis."""

    persistence: int
    worse_from: Frame | None = None
    worse: int = 0
    clean: int = 0
    verdict: _Verdict | None = None

    def judge(self, light: Frame, value: float, baseline: float, worse: bool) -> None:
        if worse:
            if not self.worse:
                self.worse_from = light
            self.worse += 1
            self.clean = 0
            if self.verdict is None and self.worse >= self.persistence:
                assert self.worse_from is not None
                self.verdict = _Verdict(self.worse_from.date, light, value, baseline)
        else:
            self.clean += 1
            self.worse = 0
            if self.verdict is not None and self.clean >= _CLEAR_LIGHTS:
                self.verdict = None
        if self.verdict is not None:
            self.verdict.light, self.verdict.value = light, value
            self.verdict.baseline = baseline

    def drop(self) -> _Verdict | None:
        verdict, self.verdict = self.verdict, None
        self.worse = self.clean = 0
        return verdict


@dataclass(slots=True)
class _Track:
    """One setting's baseline and run, for one reason."""

    run: _Run
    seed_lights: int
    seed: list[float] = field(default_factory=list)
    baseline: float | None = None
    trusted: bool = True
    """Seeded while the reason did not hold, or judging HFR. A baseline seeded
    under cloud is the cloud, and cannot say it has cleared."""
    readings: list[float] = field(default_factory=list)
    before_focus: float | None = None
    """The median of the lights before the newest autofocus, while the ones
    after it are checked against it."""
    after_focus: list[tuple[Frame, float]] = field(default_factory=list)

    def reseed(self, seed_lights: int) -> None:
        self.seed_lights = seed_lights
        self.seed, self.baseline = [], None
        self.run.drop()


def _newest(*verdicts: _Verdict | None) -> _Verdict | None:
    """The verdict on the newest light; of those, the one held longest."""
    present = [v for v in verdicts if v is not None]
    return max(
        present,
        key=lambda v: (v.light.identity, -v.since.timestamp()),
        default=None,
    )


@dataclass(slots=True)
class _Judge:
    """One reason, judged light by light through the session."""

    reason: DegradationReason
    pedestals: dict[tuple[int | None, int | None], _Pedestal]
    tracks: dict[_Key, _Track] = field(default_factory=dict)
    across: _Run = field(init=False)
    carried: _Verdict | None = None
    spell: list[Frame] = field(default_factory=list)
    refocused: bool = False
    """Whether an autofocus has finished since the spell began."""

    def __post_init__(self) -> None:
        self.across = _Run(_ACROSS_SETTINGS.get(self.reason, 0))

    def holds(self) -> bool:
        return (
            self.carried is not None
            or self.across.verdict is not None
            or any(t.run.verdict is not None for t in self.tracks.values())
        )

    def carry(self, verdict: _Verdict | None) -> None:
        if self.reason in _CARRIED:
            self.carried = _newest(self.carried, verdict)

    def new_spell(self) -> None:
        for track in self.tracks.values():
            self.carry(track.run.drop())
        self.carry(self.across.drop())
        self.tracks, self.spell, self.refocused = {}, [], False

    def refocus(self) -> None:
        """An autofocus moved focus: HFR starts again from the next light."""
        self.refocused = True
        if self.reason != "hfr_high":
            return
        self.across.drop()
        for track in self.tracks.values():
            before = track.readings[-_PRE_FOCUS_LIGHTS:]
            track.before_focus = median(before) if before else None
            track.after_focus = []
            track.reseed(_HFR_SEED_LIGHTS)

    def tests(self, frame: Frame) -> tuple[float, _Test, _Test] | None:
        """The light's reading, and whether it reads worse or recovered."""
        if self.reason == "stars_low":
            if frame.stars is None:
                return None
            return float(frame.stars), _stars_low, _stars_recovered
        if self.reason == "hfr_high":
            if frame.hfr is None:
                return None
            return frame.hfr, _hfr_high, lambda value, baseline: False
        pedestal = self.pedestals.get((frame.gain, frame.offset))
        if pedestal is None or frame.median is None:
            return None
        return frame.median - pedestal.adu, *_background_tests(pedestal)

    def add(self, frame: Frame) -> None:
        self.spell.append(frame)
        key = _setting(frame)
        tests = self.tests(frame)
        if tests is not None:
            self._judge(key, frame, *tests)
        active = {_setting(f) for f in self.spell[-_ACTIVE_LIGHTS:]}
        for setting, track in self.tracks.items():
            if setting not in active:
                self.carry(track.run.drop())

    def _judge(
        self, key: _Key, frame: Frame, value: float, worse: _Test, recovered: _Test
    ) -> None:
        track = self.tracks.get(key)
        if track is None:
            seed = (
                _HFR_SEED_LIGHTS
                if self.refocused and self.reason == "hfr_high"
                else _BASELINE_LIGHTS
            )
            track = self.tracks[key] = _Track(_Run(_PERSISTENCE[self.reason]), seed)
        track.readings.append(value)
        if track.before_focus is not None and self._landed_off_focus(
            track, frame, value
        ):
            return
        if track.baseline is None:
            self._seed(track, value)
            return

        is_worse = worse(value, track.baseline)
        track.run.judge(frame, value, track.baseline, is_worse)
        if track.trusted:
            if self.reason in _ACROSS_SETTINGS:
                self.across.judge(frame, value, track.baseline, is_worse)
            if self.carried is not None and track.run.clean >= _CLEAR_LIGHTS:
                self._clear_carried()
        elif self.carried is not None and recovered(value, track.baseline):
            self._clear_carried()
            track.reseed(track.seed_lights)
            self._seed(track, value)

    def _seed(self, track: _Track, value: float) -> None:
        track.seed.append(value)
        if len(track.seed) == track.seed_lights:
            track.baseline = median(track.seed)
            # HFR is a setting's own focus, so it is never carried to one
            # seeded under another's soft stars.
            track.trusted = self.reason not in _CARRIED or not self.holds()

    def _clear_carried(self) -> None:
        """The sky has cleared, so a baseline seeded under the verdict is
        seeded again from the next light.
        """
        self.carried = None
        self.across.drop()
        for track in self.tracks.values():
            if not track.trusted:
                track.reseed(track.seed_lights)

    def _landed_off_focus(self, track: _Track, frame: Frame, value: float) -> bool:
        """Checks the first lights after an autofocus against those before it;
        True once they hold `hfr_high` from the first of them.
        """
        assert track.before_focus is not None
        track.after_focus.append((frame, value))
        if len(track.after_focus) < _REFOCUS_CHECK_LIGHTS:
            return False
        before, after = track.before_focus, track.after_focus
        track.before_focus, track.after_focus = None, []
        if not all(_hfr_high(v, before) for _, v in after):
            return False
        track.seed, track.baseline = [], before
        track.run.worse, track.run.clean = len(after), 0
        track.run.worse_from = after[0][0]
        track.run.verdict = _Verdict(after[0][0].date, frame, value, before)
        return True

    def verdict(self) -> _Verdict | None:
        """The newest that holds: a setting's, the target's, or one carried."""
        return _newest(
            self.carried,
            self.across.verdict,
            *(track.run.verdict for track in self.tracks.values()),
        )


def degradations(
    lights: Sequence[Frame],
    frames: Iterable[Frame],
    refocused: Sequence[datetime],
    *,
    judge_hfr: bool = True,
) -> tuple[FrameDegradation, ...]:
    """Each reason the session's lights hold, in order of precedence, judged
    on the newest setting that holds it.

    `lights` are in the order they were saved, `frames` every frame of the
    session, for the pedestal, and `refocused` when each autofocus finished,
    sorted. Without every autofocus to place HFR's baselines, `judge_hfr`
    false withholds `hfr_high`.

    A reason holds once a setting reads worse for its persistence, and clears
    once it reads clean twice in a row. `stars_low` and `background_high`
    outlast their setting dropping out and the target changing; a setting
    seeded while one held cannot clear it, except by reading the inverse of
    its threshold better than its own baseline.
    """
    pedestals = _pedestals(frames)
    judges = [
        _Judge(reason, pedestals)
        for reason in _PERSISTENCE
        if judge_hfr or reason != "hfr_high"
    ]
    autofocus = iter(refocused)
    pending = next(autofocus, None)
    for light in lights:
        for judge in judges:
            if judge.spell and judge.spell[-1].target_name != light.target_name:
                judge.new_spell()
        while pending is not None and pending <= light.date:
            for judge in judges:
                judge.refocus()
            pending = next(autofocus, None)
        for judge in judges:
            judge.add(light)

    found = []
    for judge in judges:
        verdict = judge.verdict()
        if verdict is not None:
            found.append(
                FrameDegradation(
                    reason=judge.reason,
                    target_name=verdict.light.target_name,
                    filter_name=verdict.light.filter_name,
                    since=verdict.since,
                    value=verdict.value,
                    baseline=verdict.baseline,
                )
            )
    return tuple(found)
