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
# Nor less than this, so a window of very tight guiding takes no seeing
# wobble for a jolt.
JOLT_FLOOR_PX = 3.0
# Back within this many times the median the guiding has recovered: PHD2
# over-corrects a jolt, and the steps after it run a few pixels the other way.
RECOVERED_FACTOR = 3
# Nor less than this, so tight guiding's recovery is not held to a fraction
# of a pixel.
RECOVERED_FLOOR_PX = 1.5
# The most steps a recovery may take; a longer one is a real excursion.
MAX_RECOVERY_STEPS = 5
# More jolts than this in one window are recurring trouble, not a one-off.
MAX_JOLTS_PER_WINDOW = 2


def guide_jolts(ra_px: Sequence[float], dec_px: Sequence[float]) -> frozenset[int]:
    """Indices of the steps that are one-frame jolts or their recovery.

    A jolt is a step beyond `JOLT_FACTOR` times the window's median distance
    from the lock position while the step before it is not, such as one guide
    frame read as the filter wheel turns. Its recovery is the steps after it
    until one is back within `RECOVERED_FACTOR` times the median. Both are left
    out only if the recovery takes at most `MAX_RECOVERY_STEPS`: a longer one
    is a runaway, a drift or a run of bad steps, and every step of it is
    kept, a jolt inside it included. More than `MAX_JOLTS_PER_WINDOW` jolts
    leave nothing out: wind, a snagging cable or a star coming and going
    behind cloud jolt again and again.

    Each end of the window lacks a neighbour to judge by. A jolt still
    recovering at the newest end is left out until its recovery ends or runs
    too long, so a runaway shows up to `MAX_RECOVERY_STEPS` + 1 steps late.
    The oldest step is judged against the recovered limit: it is the run's
    first step while the run is shorter than the window, with nothing before
    it, and otherwise it may be recovering from a jolt that has just left the
    window. So an excursion's last few steps can leave the window that much
    early.
    """
    distances = [math.hypot(ra, dec) for ra, dec in zip(ra_px, dec_px, strict=True)]
    if len(distances) < JOLT_MIN_STEPS:
        return frozenset()
    typical = median(distances)
    jolt = max(JOLT_FACTOR * typical, JOLT_FLOOR_PX)
    recovered = max(RECOVERED_FACTOR * typical, RECOVERED_FLOOR_PX)
    left_out: set[int] = set()
    jolts = 0
    index = 0
    while index < len(distances):
        distance = distances[index]
        if index == 0:
            candidate = distance > recovered
        else:
            candidate = distance > jolt and distances[index - 1] <= jolt
        if not candidate:
            index += 1
            continue
        end = index + 1
        while end < len(distances) and distances[end] > recovered:
            end += 1
        if end - index - 1 <= MAX_RECOVERY_STEPS:
            left_out.update(range(index, end))
            jolts += 1
        index = end
    return frozenset(left_out) if jolts <= MAX_JOLTS_PER_WINDOW else frozenset()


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
