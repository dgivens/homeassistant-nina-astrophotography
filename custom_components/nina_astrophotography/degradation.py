"""Whether the newest lights have degraded: cloud, a bright sky or soft stars.

Pure; `session.fold` calls `degradations` over the session's frames in the
order they were saved, and each light is judged with only what was saved up
to it. Each light is judged against a baseline set by earlier lights of its
setting — target, filter, exposure, gain and offset — so every test is a ratio
within one camera setting, whatever the pixel scale, bit depth or star
detector. A filter's name is a key, never read.

A spell is the lights since the target last changed. Baselines start again
with each spell, as a target returned to is at another altitude under another
sky, and the HFR baselines after each autofocus, which moves focus.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from math import sqrt
from statistics import median

from .api.models import DegradationReason, Frame, FrameDegradation

_LIGHT = "LIGHT"
_DARK_TYPES = frozenset({"BIAS", "DARK", "DARKFLAT"})
_BIAS_TYPES = frozenset({"BIAS", "DARKFLAT"})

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
"""Unless a bias-like frame gives the pedestal, the raw median must also reach
this multiple of the baseline's. The raw ratio is always below the true one,
so it removes only false alarms: a broadband light's darkest pixel, or a long
warm dark's dark current, overstates the pedestal and inflates the ratio."""
_BIAS_LIKE_DARK_SECONDS = 10.0
"""A dark this short carries too little dark current to lift its median off
the pedestal, cooled or not."""
_COOLED_C = 0.0
"""A dark taken at or below this sensor temperature carries negligible dark
current at any exposure."""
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
the focus before it hold `hfr_high`: the run landed off focus."""
_PRE_FOCUS_LIGHTS = 3
"""The lights before an autofocus that the ones after it are checked against."""
_CARRIED: frozenset[DegradationReason] = frozenset({"stars_low", "background_high"})
"""Reasons that outlast their setting dropping out or the target changing:
cloud does not clear because the plan moved on. HFR starts again, since a new
target or filter legitimately changes it."""
_STABLE_LIGHTS = 3
_STABLE_STARS = 0.2
"""A star count seeded under a carried `stars_low` whose next three lights all
stay within this fraction of it is a steady sky, which releases the verdict.
On the captured clear nights a target sinking or rising moves the three
lights after a seed by up to 17%; passing cloud moves a light by far more. A
setting that fails it seeds again, so cloud thinning through its seed does
not keep the verdict."""
_SKY_LIKE_CLEAR = 1.5
"""A sky seeded under a carried `background_high` within this multiple of the
last clear-sky baseline of its filter, exposure, gain and offset, on any
target, releases the verdict: the sky above the pedestal does not depend on
the target."""


type _Key = tuple[str | None, str | None, float | None, int | None, int | None]
type _Camera = tuple[str | None, float | None, int | None, int | None]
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


def _camera(key: _Key) -> _Camera:
    return key[1:]


@dataclass(frozen=True, slots=True)
class _Pedestal:
    adu: float
    exact: bool
    """From a bias-like frame, so the raw gate is not needed."""


def _bias_like(frame: Frame) -> bool:
    if frame.image_type in _BIAS_TYPES:
        return True
    return (
        frame.exposure_time is not None
        and frame.exposure_time <= _BIAS_LIKE_DARK_SECONDS
    ) or (frame.temperature is not None and frame.temperature <= _COOLED_C)


@dataclass(slots=True)
class _Pedestals:
    """The bias pedestal at each gain and offset, from the frames saved so far:
    the lowest median of the bias, dark and dark flat frames, else the lowest
    of the lights' darkest pixels.

    A narrowband light's darkest pixel sits below the pedestal and a broadband
    one's above it, so the fallback makes narrowband less sensitive and
    broadband more, which `_BACKGROUND_RAW_HIGH` bounds. A pixel reading 0, as
    a hot-pixel map or a camera with no offset gives, makes it 0: the sky must
    then triple in raw ADU, which in practice disables the test.
    """

    darks: dict[tuple[int | None, int | None], _Pedestal] = field(default_factory=dict)
    lights: dict[tuple[int | None, int | None], float] = field(default_factory=dict)

    def add(self, frame: Frame) -> None:
        key = (frame.gain, frame.offset)
        if frame.image_type in _DARK_TYPES and frame.median is not None:
            lowest = self.darks.get(key)
            if lowest is None or frame.median < lowest.adu:
                self.darks[key] = _Pedestal(frame.median, exact=_bias_like(frame))
        elif frame.image_type == _LIGHT and frame.min is not None:
            self.lights[key] = min(self.lights.get(key, frame.min), frame.min)

    def get(self, frame: Frame) -> _Pedestal | None:
        key = (frame.gain, frame.offset)
        if key in self.darks:
            return self.darks[key]
        if key in self.lights:
            return _Pedestal(self.lights[key], exact=False)
        return None


def _stars_low(value: float, baseline: float) -> bool:
    return value < _STARS_LOW * baseline and baseline - value > _STARS_SIGMA * sqrt(
        baseline
    )


def _stars_recovered(value: float, baseline: float) -> bool:
    return value * _STARS_LOW >= baseline


def _hfr_high(value: float, baseline: float) -> bool:
    return value > _HFR_HIGH * baseline


def _never(value: float, baseline: float) -> bool:
    return False


@dataclass(frozen=True, slots=True)
class _Sky:
    """The background tests at one pedestal, over raw medians."""

    pedestal: _Pedestal

    def above(self, raw: float) -> float:
        return raw - self.pedestal.adu

    def high(self, raw: float, raw_baseline: float) -> bool:
        value, baseline = self.above(raw), self.above(raw_baseline)
        return (
            baseline > 0
            and value > _BACKGROUND_HIGH * baseline
            and raw - raw_baseline > _BACKGROUND_MIN_RISE * raw_baseline
            and (self.pedestal.exact or raw >= _BACKGROUND_RAW_HIGH * raw_baseline)
        )

    def recovered(self, raw: float, raw_baseline: float) -> bool:
        return self.above(raw) * _BACKGROUND_HIGH <= self.above(raw_baseline)


@dataclass(frozen=True, slots=True)
class _Reading:
    """One light's reading for one reason, and its tests."""

    value: float
    """Raw: a star count, HFR, or median ADU including the pedestal."""
    worse: _Test
    recovered: _Test
    shown: Callable[[float], float]
    """As published: the sky above the pedestal at the time of judging."""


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

    def hold_from(
        self, first: Frame, worse: int, light: Frame, value: float, baseline: float
    ) -> None:
        """Hold now, as `worse` lights in a row from `first` have read worse."""
        self.worse_from, self.worse, self.clean = first, worse, 0
        self.verdict = _Verdict(first.date, light, value, baseline)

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
    under cloud is the cloud, and cannot say on its own that it has cleared."""
    since_seed: list[float] = field(default_factory=list)
    """An untrusted star count's ratios to its baseline, for the steady-sky
    release."""
    readings: list[float] = field(default_factory=list)
    before_focus: float | None = None
    """The focus before the newest autofocus, while the lights after it are
    checked against it."""
    after_focus: list[tuple[Frame, float]] = field(default_factory=list)

    def reseed(self, seed_lights: int) -> None:
        self.seed_lights = seed_lights
        self.seed, self.baseline, self.since_seed = [], None, []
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
    pedestals: _Pedestals
    tracks: dict[_Key, _Track] = field(default_factory=dict)
    across: _Run = field(init=False)
    carried: _Verdict | None = None
    spell: list[Frame] = field(default_factory=list)
    refocused: bool = False
    """Whether an autofocus has finished since the spell began."""
    clear_skies: dict[_Camera, float] = field(default_factory=dict)
    """The newest raw sky baseline seeded clear, per filter, exposure, gain and
    offset, kept across spells."""
    episode_since: datetime | None = None
    """When the reason last began to hold, unbroken since: stable while one
    verdict hands over to another, so an alert keyed on it does not repeat."""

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
            # Autofocus is often triggered by HFR rising, so the lights just
            # before it can be the softest of the run.
            focus = [*track.readings[-_PRE_FOCUS_LIGHTS:]]
            before = median(focus) if focus else None
            if track.baseline is not None:
                before = (
                    track.baseline if before is None else min(before, track.baseline)
                )
            track.before_focus = before
            track.after_focus = []
            track.reseed(_HFR_SEED_LIGHTS)

    def reading(self, frame: Frame) -> _Reading | None:
        if self.reason == "stars_low":
            if frame.stars is None:
                return None
            return _Reading(float(frame.stars), _stars_low, _stars_recovered, float)
        if self.reason == "hfr_high":
            if frame.hfr is None:
                return None
            return _Reading(frame.hfr, _hfr_high, _never, float)
        pedestal = self.pedestals.get(frame)
        if pedestal is None or frame.median is None:
            return None
        sky = _Sky(pedestal)
        return _Reading(frame.median, sky.high, sky.recovered, sky.above)

    def add(self, frame: Frame) -> None:
        held = self.holds()
        self.spell.append(frame)
        reading = self.reading(frame)
        if reading is not None:
            self._judge(_setting(frame), frame, reading)
        active = {_setting(f) for f in self.spell[-_ACTIVE_LIGHTS:]}
        for setting, track in self.tracks.items():
            if setting not in active:
                self.carry(track.run.drop())
        if not self.holds():
            if held:
                self._retrust()
            self.episode_since = None
        elif self.episode_since is None:
            verdict = self.verdict()
            assert verdict is not None
            self.episode_since = verdict.since

    def _judge(self, key: _Key, frame: Frame, reading: _Reading) -> None:
        track = self.tracks.get(key)
        if track is None:
            seed = (
                _HFR_SEED_LIGHTS
                if self.refocused and self.reason == "hfr_high"
                else _BASELINE_LIGHTS
            )
            track = self.tracks[key] = _Track(_Run(_PERSISTENCE[self.reason]), seed)
        value = reading.value
        track.readings.append(value)
        if track.before_focus is not None and self._landed_off_focus(
            track, frame, value
        ):
            return
        if track.baseline is None:
            self._seed(key, track, value, reading)
            return

        is_worse = reading.worse(value, track.baseline)
        shown, shown_baseline = reading.shown(value), reading.shown(track.baseline)
        track.run.judge(frame, shown, shown_baseline, is_worse)
        if track.trusted:
            if self.reason in _ACROSS_SETTINGS:
                self.across.judge(frame, shown, shown_baseline, is_worse)
            if self.carried is not None and track.run.clean >= _CLEAR_LIGHTS:
                self._release()
        elif self.holds():
            if reading.recovered(value, track.baseline):
                self._release()
                track.reseed(track.seed_lights)
                self._seed(key, track, value, reading)
            elif self.reason == "background_high":
                if self._sky_like_clear(key, value, reading):
                    self._release_trusting()
            elif self.reason == "stars_low":
                self._steady(track, value)

    def _seed(self, key: _Key, track: _Track, value: float, reading: _Reading) -> None:
        track.seed.append(value)
        if len(track.seed) < track.seed_lights:
            return
        track.baseline = median(track.seed)
        track.trusted = self.reason not in _CARRIED or not self.holds()
        if self.reason != "background_high":
            return
        if track.trusted:
            self.clear_skies[_camera(key)] = track.baseline
        elif self._sky_like_clear(key, track.baseline, reading):
            self._release_trusting()

    def _sky_like_clear(self, key: _Key, raw: float, reading: _Reading) -> bool:
        clear = self.clear_skies.get(_camera(key))
        if clear is None:
            return False
        return reading.shown(raw) <= _SKY_LIKE_CLEAR * reading.shown(clear)

    def _steady(self, track: _Track, value: float) -> None:
        """A star count steady since its seed releases the verdict; one that
        is not seeds again, as cloud may have been thinning through it.
        """
        assert track.baseline is not None
        track.since_seed.append(value / track.baseline)
        if len(track.since_seed) < _STABLE_LIGHTS:
            return
        if not all(abs(ratio - 1) <= _STABLE_STARS for ratio in track.since_seed):
            track.reseed(track.seed_lights)
        elif not self._release_trusting():
            track.since_seed = []

    def _release(self) -> None:
        """The sky has shown clear: the carried verdict ends, and so does any
        held on a baseline seeded under it. A setting seeded clear keeps its
        own, to clear on its own lights.
        """
        self.carried = None
        for track in self.tracks.values():
            if not track.trusted:
                track.run.drop()

    def _release_trusting(self) -> bool:
        """Releases on a baseline seeded under the verdict reading like a
        clear sky, and trusts every such baseline; False, releasing nothing,
        while a setting seeded clear still reads worse, since a steady sky
        can as well be a steady overcast.
        """
        if self.across.verdict is not None or any(
            track.trusted and track.run.verdict is not None
            for track in self.tracks.values()
        ):
            return False
        self._release()
        for track in self.tracks.values():
            track.trusted = True
            track.since_seed = []
        return True

    def _retrust(self) -> None:
        """The reason no longer holds, so a baseline seeded under it is seeded
        again: as the cloud, it would hide the next.
        """
        for track in self.tracks.values():
            if not track.trusted:
                track.reseed(track.seed_lights)

    def _landed_off_focus(self, track: _Track, frame: Frame, value: float) -> bool:
        """Checks the first lights after an autofocus against the focus before
        it; True once they hold `hfr_high` from the first of them.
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
        track.run.hold_from(after[0][0], len(after), frame, value, before)
        return True

    def verdict(self) -> _Verdict | None:
        """The newest that holds: a setting's, the target's, or one carried."""
        return _newest(
            self.carried,
            self.across.verdict,
            *(track.run.verdict for track in self.tracks.values()),
        )


def degradations(
    frames: Sequence[Frame],
    refocused: Sequence[datetime],
    *,
    judge_hfr: bool = True,
) -> tuple[FrameDegradation, ...]:
    """Each reason the session's lights hold, in order of precedence, judged
    on the newest setting that holds it.

    `frames` are the session's, in the order they were saved, and `refocused`
    when each autofocus finished, sorted. Each light is judged with the
    pedestal known from the frames before it. Without every autofocus to place
    HFR's baselines, `judge_hfr` false withholds `hfr_high`.

    A reason holds once a setting reads worse for its persistence, and clears
    once it reads clean twice in a row. `stars_low` and `background_high`
    outlast their setting dropping out and the target changing, until the
    sky shows clear: a setting seeded before them reads clean, or one seeded
    under them reads the inverse of its threshold better, a steady star count
    or a sky like a clear one.
    """
    pedestals = _Pedestals()
    judges = [
        _Judge(reason, pedestals)
        for reason in _PERSISTENCE
        if judge_hfr or reason != "hfr_high"
    ]
    autofocus = iter(refocused)
    pending = next(autofocus, None)
    for frame in frames:
        pedestals.add(frame)
        if frame.image_type != _LIGHT:
            continue
        for judge in judges:
            if judge.spell and judge.spell[-1].target_name != frame.target_name:
                judge.new_spell()
        while pending is not None and pending <= frame.date:
            for judge in judges:
                judge.refocus()
            pending = next(autofocus, None)
        for judge in judges:
            judge.add(frame)

    found = []
    for judge in judges:
        verdict = judge.verdict()
        if verdict is not None:
            assert judge.episode_since is not None
            found.append(
                FrameDegradation(
                    reason=judge.reason,
                    target_name=verdict.light.target_name,
                    filter_name=verdict.light.filter_name,
                    since=judge.episode_since,
                    value=verdict.value,
                    baseline=verdict.baseline,
                )
            )
    return tuple(found)
