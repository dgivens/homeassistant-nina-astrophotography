"""Pure maths. Values arrive with the mapper's sentinels already `None`."""

from collections.abc import Sequence
from datetime import datetime, timedelta
import math
from statistics import median, pstdev

_ARCSEC_PER_RADIAN_MICRON_MM = 206.265


def session_start(moment: datetime, rollover_hour: int = 12) -> datetime:
    """The latest `rollover_hour` at or before `moment`, in `moment`'s zone.

    A night, as N.I.N.A.'s image history and Target Scheduler count one.
    """
    boundary = moment.replace(hour=rollover_hour, minute=0, second=0, microsecond=0)
    return boundary if moment >= boundary else boundary - timedelta(days=1)


def image_scale_arcsec_per_px(
    pixel_size_um: float, focal_length_mm: float, binning: int = 1
) -> float | None:
    """206.265 × pixel size (µm) × binning ÷ focal length (mm).

    Frames carry their focal length but not their binning, which comes from
    the camera's current `BinX`: a frame shot at another binning is scaled
    wrongly, undetectably.
    """
    if not focal_length_mm or not pixel_size_um:
        return None
    return _ARCSEC_PER_RADIAN_MICRON_MM * pixel_size_um * binning / focal_length_mm


def hfr_arcsec(hfr_px: float | None, scale_arcsec_per_px: float | None) -> float | None:
    """HFR in arcseconds, comparable between rigs."""
    if hfr_px is None or scale_arcsec_per_px is None:
        return None
    return hfr_px * scale_arcsec_per_px


# The imaging scale a rig with none known is judged at: a typical 2″/px.
_TYPICAL_IMAGE_SCALE = 2.0


def rms_limits(
    image_scale: float | None, guider_pixel_scale: float | None
) -> tuple[float, float] | tuple[None, None]:
    """Total guide RMS, in arcseconds, past which guiding earns an early
    warning and is hurting the subs: max(0.75 px, 0.75″) and max(1 px, 1″) of
    the imaging camera.

    A whole pixel of total RMS grows stars of about 3 px FWHM by about 15%, a
    common point for rejecting subs. Below 1″/px seeing hides guiding error, so the limits
    stop falling there. Not judged, `(None, None)`, without a guide pixel
    scale: the guider converts RMS from guide pixels by it, so the figures are
    then not arcseconds.
    """
    if guider_pixel_scale is None:
        return None, None
    danger = max(image_scale or _TYPICAL_IMAGE_SCALE, 1.0)
    return round(0.75 * danger, 3), round(danger, 3)


def guide_rms(
    ra_px: Sequence[float], dec_px: Sequence[float], pixel_scale: float
) -> tuple[float, float, float]:
    """`(RA, Dec, total)` guide RMS in arcseconds, as N.I.N.A. computes its own.

    Each axis is the population standard deviation of its offsets about their
    mean, not a raw RMS, so a constant offset from the lock position cancels;
    the total is the two axes added in quadrature.
    """
    ra = pstdev(ra_px) * pixel_scale
    dec = pstdev(dec_px) * pixel_scale
    return ra, dec, math.hypot(ra, dec)


# Fewer steps than this give no typical error to judge a jolt against.
JOLT_MIN_STEPS = 20
# A jolt is this many times the window's median distance from the lock
# position: guiding's own scatter stays within a few times the median.
JOLT_FACTOR = 10
# Nor less than this, so a window of very tight guiding takes no ordinary
# scatter for a jolt. The floors are in guide pixels, whose size in arcseconds
# varies tenfold between an off-axis guider and a guide scope; the median
# factors set the limits except at the coarsest scales.
JOLT_FLOOR_PX = 3.0
# Back within this many times the median the guiding has recovered: PHD2
# over-corrects a jolt, and the steps after it run a few pixels the other way.
RECOVERED_FACTOR = 3
# Nor less than this, so tight guiding's recovery is not held to a fraction
# of a pixel.
RECOVERED_FLOOR_PX = 1.5
# The most steps a recovery may take; a longer one is a real excursion. In
# steps, not seconds, as PHD2 corrects once a step.
MAX_RECOVERY_STEPS = 5
# More jolts than this per hundred steps, and never fewer than this in a
# window, are recurring trouble, not one-offs. The window is the operator's
# `HistorySize`, so the limit scales with it.
MAX_JOLTS_PER_100_STEPS = 2


def guide_jolts(ra_px: Sequence[float], dec_px: Sequence[float]) -> frozenset[int]:
    """Indices of the steps that are one-frame jolts.

    A jolt is a step beyond `JOLT_FACTOR` times the window's median distance
    from the lock position while the step before it is not, such as one guide
    frame read during a filter change. Its recovery is the steps after it
    until one is back within `RECOVERED_FACTOR` times the median. Only the
    jolt is left out, and only if its recovery takes at most
    `MAX_RECOVERY_STEPS`: the recovery is PHD2 really moving the mount in
    answer to the false frame, often during the next exposure, so it counts.
    A longer recovery is a runaway, a drift or a run of bad steps, and its jolt
    counts too, as does any jolt inside it. More than `MAX_JOLTS_PER_100_STEPS`
    jolts per hundred steps leave nothing out: wind, a snagging cable or a star
    coming and going behind cloud jolt again and again.

    An excursion that settles within `MAX_RECOVERY_STEPS` is a jolt whatever
    caused it, so an isolated gust's first step is left out too.

    Each end of the window lacks a neighbour to judge by. A jolt still
    recovering at the newest end is left out until its recovery ends or runs
    too long, so a runaway's first step counts up to `MAX_RECOVERY_STEPS` + 1
    steps late; the steps after it count at once. The oldest step has no step
    before it, so it is a jolt by its distance alone.
    """
    distances = [math.hypot(ra, dec) for ra, dec in zip(ra_px, dec_px, strict=True)]
    if len(distances) < JOLT_MIN_STEPS:
        return frozenset()
    typical = median(distances)
    jolt = max(JOLT_FACTOR * typical, JOLT_FLOOR_PX)
    recovered = max(RECOVERED_FACTOR * typical, RECOVERED_FLOOR_PX)
    jolts: set[int] = set()
    index = 0
    while index < len(distances):
        if distances[index] <= jolt or (index > 0 and distances[index - 1] > jolt):
            index += 1
            continue
        end = index + 1
        while end < len(distances) and distances[end] > recovered:
            end += 1
        if end - index - 1 <= MAX_RECOVERY_STEPS:
            jolts.add(index)
        index = end
    allowed = max(
        MAX_JOLTS_PER_100_STEPS, len(distances) * MAX_JOLTS_PER_100_STEPS // 100
    )
    return frozenset(jolts) if len(jolts) <= allowed else frozenset()


# The fewest consecutive steps, each farther from the lock than the last, that
# are a guide star running away rather than scatter.
RUNAWAY_STEPS = 3
# Each of them beyond this: past a resumed run's settle, a jolt's recovery and
# ordinary scatter on a fine guide scale. In guide pixels, so the same whatever
# the imaging camera's scale.
RUNAWAY_FLOOR_PX = 5.0
# A runaway's step back within the floor right after one farther off than this
# is a new lock. PHD2's longest pulse, 2.5 s at 0.9x sidereal, moves the mount
# about 34", and a gust's elastic return is not held to a pulse; this is well
# beyond both.
NEW_LOCK_ARCSEC = 60.0
# Nor less than this many times the floor, and this alone while the guide
# camera's scale is unknown.
NEW_LOCK_FACTOR = 4


def guide_runaway(ra_px: Sequence[float], dec_px: Sequence[float]) -> bool:
    """Whether some `RUNAWAY_STEPS` consecutive steps are each beyond
    `RUNAWAY_FLOOR_PX` from the lock and each farther than the step before.

    A settle converges toward the lock and a jolt's recovery falls back to it;
    a runaway grows away from it. A star swapped for a hot pixel at a constant
    offset is not one, and its RMS is near 0 anyway.
    """
    return guide_runaway_end(ra_px, dec_px) is not None


def guide_runaway_end(ra_px: Sequence[float], dec_px: Sequence[float]) -> int | None:
    """The index of the step that completes the first runaway
    `guide_runaway` finds, or `None`.
    """
    distances = [math.hypot(ra, dec) for ra, dec in zip(ra_px, dec_px, strict=True)]
    growing = 0
    for index, distance in enumerate(distances):
        if distance <= RUNAWAY_FLOOR_PX:
            growing = 0
        elif growing and distance > distances[index - 1]:
            growing += 1
        else:
            growing = 1
        if growing >= RUNAWAY_STEPS:
            return index
    return None


def guide_new_lock(
    ra_px: Sequence[float],
    dec_px: Sequence[float],
    pixel_scale: float | None,
    *,
    first: int = 0,
) -> int | None:
    """The index, `first` or later, of the newest step within
    `RUNAWAY_FLOOR_PX` of the lock that ends a runaway: the step before it is
    beyond `NEW_LOCK_ARCSEC`, or `NEW_LOCK_FACTOR` times the floor if farther,
    and ends `RUNAWAY_STEPS` that `guide_runaway` reads as one. `None` if none.

    Such a step is PHD2 guiding on a lock it took afresh, as after a lost
    star it found again, not its corrections bringing the old one back. A lone
    jolt ends no runaway, so its recovery is never one.
    """
    distances = [math.hypot(ra, dec) for ra, dec in zip(ra_px, dec_px, strict=True)]
    far = NEW_LOCK_FACTOR * RUNAWAY_FLOOR_PX
    if pixel_scale:
        far = max(far, NEW_LOCK_ARCSEC / pixel_scale)
    for index in range(len(distances) - 1, max(first, RUNAWAY_STEPS) - 1, -1):
        streak = slice(index - RUNAWAY_STEPS, index)
        if (
            distances[index] <= RUNAWAY_FLOOR_PX
            and distances[index - 1] > far
            and guide_runaway(ra_px[streak], dec_px[streak])
        ):
            return index
    return None


def hours_to_meridian(
    right_ascension_hours: float, sidereal_time_hours: float
) -> float:
    """(RA_JNOW − LST) mod 12.

    RA in hours, in the mount's own epoch like its LST, as `MountInfo`
    reports it; `MountModel.epoch` names the epoch.
    """
    return (right_ascension_hours - sidereal_time_hours) % 12


def time_to_meridian_flip(
    hours_to_meridian_value: float, max_minutes_after_meridian: float
) -> float:
    """Hours until the flip fires: `(HoursToMeridian + Max/60) mod 12`.

    `MountInfo.TimeToMeridianFlip` is authoritative: it is what N.I.N.A. acts
    on. This matches it except inside the two one-hour windows where N.I.N.A.
    adds 12 h for a pier side the coordinates do not expect, which needs
    ASCOM's `DestinationSideOfPier`, not on the wire.
    """
    return (hours_to_meridian_value + max_minutes_after_meridian / 60) % 12


def flip_offset_minutes(min_minutes_after: float, max_minutes_after: float) -> float:
    """The `TimeToMeridianFlip` reading at which the flip actually fires.

    (Max − Min), not zero, and per profile.
    """
    return max_minutes_after - min_minutes_after


# Magnus coefficients over water (Sonntag 1990): within 0.35 °C from −45 to
# 60 °C, well inside any dew margin.
_MAGNUS_B = 17.62
_MAGNUS_C = 243.12


def dew_point(temperature_c: float | None, humidity_pct: float | None) -> float | None:
    """The Magnus dew point, in °C.

    A reading above 100 % is the station's error at saturation, so it is taken
    as 100 % rather than putting the dew point above the air. Dry air has none.
    """
    if temperature_c is None or humidity_pct is None or humidity_pct <= 0:
        return None
    gamma = math.log(min(humidity_pct, 100) / 100) + (
        _MAGNUS_B * temperature_c / (_MAGNUS_C + temperature_c)
    )
    return _MAGNUS_C * gamma / (_MAGNUS_B - gamma)


def rotator_fold(angle: float, start: float, span: float) -> float:
    """Where N.I.N.A. turns a rotator asked for mechanical `angle`, in [0, 360).

    An angle outside the arc of `span` degrees from `start` is moved back by
    whole spans: by 180 on a half range, so the same framing flipped.
    """
    offset = (angle - start) % 360
    return (angle - span * math.floor(offset / span)) % 360


def sun_altitude(latitude: float, longitude: float, moment: datetime) -> float:
    """The sun's geometric altitude in degrees, east longitude positive.

    The low-precision solar position, within about 0.01° of astral: the stall alert
    blueprint computes the same in Jinja, so the two agree on when it is dark.
    """
    rad = math.pi / 180
    n = moment.timestamp() / 86400 + 2440587.5 - 2451545.0
    g = ((357.528 + 0.9856003 * n) % 360) * rad
    mean_longitude = (280.460 + 0.9856474 * n) % 360
    sun_longitude = (
        mean_longitude + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)
    ) * rad
    obliquity = (23.439 - 0.0000004 * n) * rad
    declination = math.asin(math.sin(obliquity) * math.sin(sun_longitude))
    right_ascension = (
        math.atan2(
            math.cos(obliquity) * math.sin(sun_longitude), math.cos(sun_longitude)
        )
        / rad
    )
    sidereal = ((18.697374558 + 24.06570982441908 * n) % 24) * 15
    hour_angle = (sidereal + longitude - right_ascension + 180) % 360 - 180
    sin_altitude = math.sin(latitude * rad) * math.sin(declination) + math.cos(
        latitude * rad
    ) * math.cos(declination) * math.cos(hour_angle * rad)
    return math.asin(max(-1.0, min(1.0, sin_altitude))) / rad
