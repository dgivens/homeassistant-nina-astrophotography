"""Whether the newest lights have degraded: cloud, a bright sky or soft stars.

Pure; `session.fold` calls `degradations` over the session's frames in the
order they were saved, and each light is judged with only what was saved up
to it. Each light is judged against a baseline set by earlier lights of its
setting — target, filter, exposure, gain and offset — so every test is a ratio
within one camera setting, whatever the pixel scale, bit depth or star
detector. A filter's name is a key, never read.

Everything but the pedestal starts again when the target changes: a target
returned to is at another altitude under another sky.
"""

from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from math import sqrt
from statistics import median

from .api.models import DegradationReason, Frame, FrameDegradation

_LIGHT = "LIGHT"

_PERSISTENCE: dict[DegradationReason, int] = {
    "stars_low": 2,
    "background_high": 2,
    "hfr_high": 3,
}
"""Consecutive lights judged worse before a reason holds, in the order reasons
take precedence. One passing cloud costs a light, not an alert; HFR waits out
a gust or a burst of bad seeing."""
_CLEAR_LIGHTS = 2
"""Consecutive lights back within the threshold before a reason clears, so
patchy cloud does not flap it."""
_BASELINE_LIGHTS = 3
"""A setting's first lights, whose median is its baseline: one soft or clouded
light cannot set it."""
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
_ACTIVE_LIGHTS = 8
"""A run of low stars or high HFR counts while the setting it last read worse on
is among those of the target's newest lights, this many: every filter of a
frame-by-frame interleave stays in, and a filter the plan has finished with
drops out. A bright sky holds until its own filter reads clean, as the moon
stays up while the plan is on filters that barely show it."""
_REFOCUS_CHECK_LIGHTS = 2
"""After an autofocus, a setting's first lights, this many in a row over the
threshold against its baseline before the run, hold `hfr_high`: the run landed
off focus."""
_PEDESTAL_DARK_SECONDS = 10.0
_PEDESTAL_DARK_C = 0.0
"""A dark this short, or taken this cold, carries too little dark current to
lift its median off the bias pedestal."""

type _Setting = tuple[str | None, float | None, int | None, int | None]


def _setting(light: Frame) -> _Setting:
    """Within one target. Keep in step with `_findRun` in
    `www/nina-frame-stats-card.js`.
    """
    return (light.filter_name, light.exposure_time, light.gain, light.offset)


def _reads_pedestal(frame: Frame) -> bool:
    if frame.image_type != "DARK":
        return frame.image_type in ("BIAS", "DARKFLAT")
    return (
        frame.exposure_time is not None
        and frame.exposure_time <= _PEDESTAL_DARK_SECONDS
    ) or (frame.temperature is not None and frame.temperature <= _PEDESTAL_DARK_C)


def _value(reason: DegradationReason, light: Frame) -> float | None:
    if reason == "stars_low":
        return light.stars
    return light.hfr if reason == "hfr_high" else light.median


@dataclass(frozen=True, slots=True)
class _Reading:
    light: Frame
    value: float
    baseline: float
    pedestal: float

    def worse(self, reason: DegradationReason) -> bool:
        value, baseline = self.value, self.baseline
        if reason == "stars_low":
            return (
                value < _STARS_LOW * baseline
                and baseline - value > _STARS_SIGMA * sqrt(baseline)
            )
        if reason == "hfr_high":
            return value > _HFR_HIGH * baseline
        sky = baseline - self.pedestal
        return (
            sky > 0
            and value - self.pedestal > _BACKGROUND_HIGH * sky
            and value - baseline > _BACKGROUND_MIN_RISE * baseline
        )


@dataclass(slots=True)
class _Run:
    """Lights judged worse or clean, in a row, with hysteresis."""

    persistence: int
    worse: int = 0
    clean: int = 0
    since: datetime | None = None
    held: bool = False
    newest: _Reading | None = None
    """The newest judged worse: a clean light does not say how bad it got."""

    def judge(self, reading: _Reading, worse: bool) -> None:
        if worse:
            if not self.worse:
                self.since = reading.light.date
            self.worse, self.clean = self.worse + 1, 0
            self.newest = reading
        else:
            self.worse, self.clean = 0, self.clean + 1
        self.held = self.worse >= self.persistence or (
            self.held and self.clean < _CLEAR_LIGHTS
        )

    def reset(self) -> None:
        self.worse = self.clean = 0
        self.held = False


@dataclass(slots=True)
class _Track:
    """One setting's baseline and run, for one reason."""

    run: _Run
    seed: list[float] = field(default_factory=list)
    seed_lights: int = _BASELINE_LIGHTS
    baseline: float | None = None
    before_focus: float | None = None
    """The baseline before the newest autofocus, until a light after it has
    been checked against it."""


class _Judge:
    """One reason, judged light by light over one target's lights."""

    def __init__(self, reason: DegradationReason) -> None:
        self._reason: DegradationReason = reason
        self._tracks: dict[_Setting, _Track] = {}
        # Lights of any settings in a row, each against its own baseline: cloud
        # and seeing reach every filter of an interleave long before any one
        # filter has lights enough of its own.
        self._across = _Run(_PERSISTENCE[reason])
        self._recent: deque[_Setting] = deque(maxlen=_ACTIVE_LIGHTS)
        # Stable while one run hands over to another, so an alert keyed on
        # them does not repeat.
        self._since: datetime | None = None
        self._confirmed: datetime | None = None

    def refocus(self) -> None:
        """An autofocus moved focus: HFR starts again from the next light. A
        clear night's first light after a run sits within a tenth of those
        that follow, so it is baseline enough.
        """
        if self._reason != "hfr_high":
            return
        self._across.reset()
        for track in self._tracks.values():
            if track.baseline is not None:
                track.before_focus = track.baseline
            track.seed, track.seed_lights, track.baseline = [], 1, None
            track.run.reset()

    def add(self, light: Frame, pedestal: float) -> None:
        setting = _setting(light)
        self._recent.append(setting)
        value = _value(self._reason, light)
        if self._reason != "background_high":
            pedestal = 0.0
        if value is not None:
            track = self._tracks.setdefault(
                setting, _Track(_Run(_PERSISTENCE[self._reason]))
            )
            self._judge(track, light, value, pedestal)
        if self._reason != "background_high":
            for run in self._runs():
                if run.newest and _setting(run.newest.light) not in self._recent:
                    run.reset()
        starts = [run.since for run in self._runs() if run.held and run.since]
        if not starts:
            self._since = self._confirmed = None
        elif self._since is None:
            self._since, self._confirmed = min(starts), light.date

    def _judge(
        self, track: _Track, light: Frame, value: float, pedestal: float
    ) -> None:
        if track.before_focus is not None:
            reading = _Reading(light, value, track.before_focus, pedestal)
            if reading.worse(self._reason):
                track.run.judge(reading, worse=True)
                if track.run.worse >= _REFOCUS_CHECK_LIGHTS:
                    track.run.held = True
                    track.baseline, track.before_focus = track.before_focus, None
                return
            track.before_focus = None
            track.run.reset()
        if track.baseline is None:
            track.seed.append(value)
            if len(track.seed) == track.seed_lights:
                track.baseline = median(track.seed)
            return
        reading = _Reading(light, value, track.baseline, pedestal)
        worse = reading.worse(self._reason)
        track.run.judge(reading, worse)
        # The moon raises a broadband filter's sky far more than a narrowband
        # one's, so each is left to its own lights.
        if self._reason != "background_high":
            self._across.judge(reading, worse)
        # A baseline under half the stars was itself taken through cloud, and
        # would hide the next.
        if (
            self._reason == "stars_low"
            and not track.run.held
            and value * _STARS_LOW > track.baseline
        ):
            track.seed, track.baseline = [value], None

    def _runs(self) -> Iterator[_Run]:
        yield self._across
        for track in self._tracks.values():
            yield track.run

    def verdict(self) -> FrameDegradation | None:
        """Read from the newest light that a run that holds judged worse."""
        newest = max(
            (run.newest for run in self._runs() if run.held and run.newest),
            key=lambda reading: reading.light.identity,
            default=None,
        )
        if newest is None or self._since is None or self._confirmed is None:
            return None
        return FrameDegradation(
            reason=self._reason,
            target_name=newest.light.target_name,
            filter_name=newest.light.filter_name,
            since=self._since,
            confirmed=self._confirmed,
            value=newest.value - newest.pedestal,
            baseline=newest.baseline - newest.pedestal,
        )


def degradations(
    frames: Sequence[Frame],
    refocused: Sequence[datetime],
    *,
    judge_hfr: bool = True,
) -> tuple[FrameDegradation, ...]:
    """Each reason the newest target's lights hold, in order of precedence.

    `frames` are the session's, in the order they were saved, and `refocused`
    when each autofocus finished. Without every autofocus to place HFR's
    baselines, `judge_hfr` false withholds `hfr_high`.

    The pedestal at a gain and offset is the lowest median of the bias-like
    frames saved before the light. Without one it is 0, so the raw median must
    triple: the pedestal hides a smaller rise, but never invents one.
    """
    pedestals: dict[tuple[int | None, int | None], float] = {}
    judges: list[_Judge] = []
    previous: Frame | None = None
    for frame in frames:
        camera = (frame.gain, frame.offset)
        if _reads_pedestal(frame) and frame.median is not None:
            pedestals[camera] = min(pedestals.get(camera, frame.median), frame.median)
        if frame.image_type != _LIGHT:
            continue
        if previous is None or previous.target_name != frame.target_name:
            judges = [
                _Judge(reason)
                for reason in _PERSISTENCE
                if judge_hfr or reason != "hfr_high"
            ]
        elif any(previous.date < finished <= frame.date for finished in refocused):
            for judge in judges:
                judge.refocus()
        for judge in judges:
            judge.add(frame, pedestals.get(camera, 0.0))
        previous = frame
    return tuple(
        verdict for judge in judges if (verdict := judge.verdict()) is not None
    )
