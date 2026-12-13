"""Pure, version-independent maths. No wire vocabulary reaches this module."""

from datetime import datetime

from nina_astrophotography.api.v2.mapper import map_guide_graph
from nina_astrophotography.derive import (
    JOLT_MIN_STEPS,
    MAX_RECOVERY_STEPS,
    NEW_LOCK_FACTOR,
    RUNAWAY_FLOOR_PX,
    dew_point,
    flip_offset_minutes,
    guide_jolts,
    guide_new_lock,
    guide_rms,
    guide_runaway,
    hfr_arcsec,
    hours_to_meridian,
    image_scale_arcsec_per_px,
    rms_limits,
    rotator_fold,
    session_start,
    sun_altitude,
    time_to_meridian_flip,
)
import pytest

from helpers import load_fixture


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        # A real midnight-spanning night: both frames belong to one session.
        ("2026-09-03T21:39:10-05:00", "2026-09-03T12:00:00-05:00"),
        ("2026-09-04T02:35:12-05:00", "2026-09-03T12:00:00-05:00"),
        # Exactly noon starts the new session.
        ("2026-09-04T12:00:00-05:00", "2026-09-04T12:00:00-05:00"),
        ("2026-09-04T11:59:59-05:00", "2026-09-03T12:00:00-05:00"),
    ],
)
def test_the_session_boundary_is_the_most_recent_local_noon(moment, expected) -> None:
    assert session_start(datetime.fromisoformat(moment)) == datetime.fromisoformat(
        expected
    )


def test_the_rollover_hour_is_configurable() -> None:
    moment = datetime.fromisoformat("2026-09-04T10:00:00-05:00")
    assert session_start(moment, rollover_hour=8) == datetime.fromisoformat(
        "2026-09-04T08:00:00-05:00"
    )


@pytest.mark.parametrize(
    ("pixel_size", "focal_length", "binning", "expected"),
    [
        # This rig: CameraInfo.PixelSize 3.76 um, every frame's FocalLength 500 mm.
        (3.76, 500.0, 1, pytest.approx(1.5511, abs=1e-4)),
        # At bin 2 the true scale is 2x; an unbinned formula would halve every
        # derived arcsecond figure.
        (3.76, 500.0, 2, pytest.approx(3.1022, abs=1e-4)),
        # Absent, not zero: a disconnected camera reports PixelSize 0, and a
        # scale of 0 arcsec/px would make every HFR read as perfect.
        (3.76, 0.0, 1, None),
        (0.0, 500.0, 1, None),
    ],
    ids=["standard", "binned", "no-focal-length", "no-pixel-size"],
)
def test_image_scale_is_the_206_265_formula_or_nothing(
    pixel_size, focal_length, binning, expected
) -> None:
    assert (
        image_scale_arcsec_per_px(pixel_size, focal_length, binning=binning) == expected
    )


@pytest.mark.parametrize(
    ("hfr", "expected"),
    [
        # The last light frame of the captured night: HFR 1.4545 px at 1.5511.
        (1.4545, pytest.approx(2.2561, abs=1e-4)),
        # A calibration frame's HFR is nulled by the mapper, not zeroed.
        (None, None),
    ],
)
def test_hfr_in_arcseconds_is_pixels_times_scale(hfr, expected) -> None:
    assert hfr_arcsec(hfr, 1.5511) == expected


@pytest.mark.parametrize(
    ("image_scale", "guider_pixel_scale", "limits"),
    [
        # This rig: 1.551″/px, from `imaging_guiding`'s camera and focal length.
        (1.551, 3.88, (1.163, 1.551)),
        (3.5, 3.88, (2.625, 3.5)),
        # Oversampled, seeing sets the floor.
        (0.5, 3.88, (0.75, 1.0)),
        (None, 3.88, (1.5, 2.0)),
        # The guider's RMS is not in arcseconds.
        (1.551, None, (None, None)),
    ],
    ids=["captured", "wide field", "floor", "no image scale", "not judged"],
)
def test_guide_rms_limits_follow_the_imaging_scale(
    image_scale, guider_pixel_scale, limits
) -> None:
    assert rms_limits(image_scale, guider_pixel_scale) == limits


@pytest.mark.parametrize(
    ("ra", "lst", "expected"),
    [
        # LST 21.021944, RA 22.071111 → 01:02:57, verified to the second (§11).
        (22.071111, 21.021944, pytest.approx(1 + 2 / 60 + 57 / 3600, abs=1 / 3600)),
        # Past the meridian the target is nearly a full 12 hours from the next.
        (21.9, 22.0, pytest.approx(11.9)),
    ],
    ids=["matches the rig", "wraps just after transit"],
)
def test_hours_to_meridian(ra, lst, expected) -> None:
    assert hours_to_meridian(ra, lst) == expected


@pytest.mark.parametrize(
    ("hours_to_meridian_value", "expected"),
    [
        (1.0, 1.25),
        # The rig's own pierEast row: hours past transit, and no +12 h.
        (9.4908, 9.7408),
        # Five minutes past transit reads 11.9167, and the flip is ten minutes
        # off — N.I.N.A. wraps mod 12 and so must this.
        (11.9167, 10 / 60),
    ],
    ids=["before-transit", "past-transit", "inside-the-limit"],
)
def test_time_to_meridian_flip_adds_the_profile_offset_and_wraps(
    hours_to_meridian_value, expected
) -> None:
    """`(HoursToMeridian + Max/60) mod 12`, the base N.I.N.A. computes. The
    +12 h it can add needs the expected pier side, which the API never
    reports.
    """
    assert time_to_meridian_flip(
        hours_to_meridian_value, max_minutes_after_meridian=15.0
    ) == pytest.approx(expected, abs=1e-4)


def test_the_flip_fires_before_the_reading_reaches_zero() -> None:
    """It fires at (Max − Min), so a warning written as `below: 10` fires AT
    the flip rather than ten minutes ahead of it.
    """
    assert flip_offset_minutes(min_minutes_after=5, max_minutes_after=15) == 10


@pytest.mark.parametrize(
    ("temperature", "humidity", "expected"),
    [
        # Captured readings beside the station's own dew point: the dawn
        # station, and the simulator's below-freezing one.
        (26.3, 75.0, pytest.approx(21.5, abs=0.05)),
        (7.1, 54.83333333333347, pytest.approx(-1.3706, abs=0.05)),
        # Saturated air is at its dew point; a reading past 100 % is too.
        (10.0, 100.0, pytest.approx(10.0)),
        (10.0, 102.0, pytest.approx(10.0)),
        # Dry air has no dew point, and a missing reading gives none.
        (10.0, 0.0, None),
        (None, 50.0, None),
        (10.0, None, None),
    ],
    ids=[
        "station",
        "below-freezing",
        "saturated",
        "past-100",
        "dry",
        "no-temp",
        "no-rh",
    ],
)
def test_the_dew_point_is_the_magnus_formula(temperature, humidity, expected) -> None:
    assert dew_point(temperature, humidity) == expected


@pytest.mark.parametrize(
    ("angle", "start", "span", "expected"),
    [
        (90, 0, 360, 90),
        (360, 0, 360, 0),
        (179.9, 0, 180, 179.9),
        (180, 0, 180, 0),
        (270, 0, 180, 90),
        # A range wrapping past 0: 300° to 120°.
        (310, 300, 180, 310),
        (30, 300, 180, 30),
        (200, 300, 180, 20),
        (299, 300, 180, 119),
        # A quarter range turns by 90s, which changes a non-square framing.
        (100, 0, 90, 10),
        (200, 0, 90, 20),
        (300, 0, 90, 30),
    ],
)
def test_rotator_fold_lands_where_nina_turns_the_rotator(
    angle: float, start: float, span: float, expected: float
) -> None:
    assert rotator_fold(angle, start, span) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("latitude", "longitude", "moment", "altitude"),
    [
        # The sun overhead: the equator at an equinox noon, the tropic of
        # Cancer at the June solstice's.
        (0.0, 0.0, "2026-03-20T12:07:00+00:00", 90.0),
        (23.44, 0.0, "2026-06-21T12:02:00+00:00", 90.0),
        # And underfoot, twelve hours on.
        (0.0, 0.0, "2026-03-21T00:07:00+00:00", -90.0),
        # East longitude is positive: noon at 90° E comes six hours earlier.
        (0.0, 90.0, "2026-03-20T06:07:00+00:00", 90.0),
    ],
    ids=["equinox", "solstice", "midnight", "east"],
)
def test_the_sun_altitude(
    latitude: float, longitude: float, moment: str, altitude: float
) -> None:
    found = sun_altitude(latitude, longitude, datetime.fromisoformat(moment))
    assert found == pytest.approx(altitude, abs=1.0)


@pytest.mark.parametrize(
    ("ra_px", "dec_px", "expected"),
    [
        # Population, not sample: ±1 about 0 is 1, where the sample figure is
        # √(4/3).
        ([1, -1, 1, -1], [0, 0, 0, 0], (2.0, 0.0, 2.0)),
        # A constant offset from the lock position cancels.
        ([3, 1, 3, 1], [-5, -5, -5, -5], (2.0, 0.0, 2.0)),
        # The axes add in quadrature.
        ([1.5, -1.5], [2, -2], (3.0, 4.0, 5.0)),
    ],
    ids=["population", "offset", "quadrature"],
)
def test_guide_rms_is_the_spread_of_each_axis_in_arcseconds(
    ra_px: list[float], dec_px: list[float], expected: tuple[float, float, float]
) -> None:
    assert guide_rms(ra_px, dec_px, 2.0) == pytest.approx(expected)


def _guiding(
    count: int, placed: dict[int, tuple[float, float]]
) -> list[tuple[float, float]]:
    """`count` steps of steady guiding, 0.3 px RA and 0.2 px Dec off the lock,
    with the `placed` ones at their indices instead.
    """
    steps = [(0.3 * (-1) ** index, 0.2) for index in range(count)]
    for index, step in placed.items():
        steps[index] = step
    return steps


_JOLT = (10.0, 8.0)
_OVERSHOT = (-3.0, 0.0)
_RECOVERED = 11 + MAX_RECOVERY_STEPS  # after a jolt at 10, the longest recovery


def _jolts_at(*indices: int) -> dict[int, tuple[float, float]]:
    return {
        index: step
        for jolt in indices
        for index, step in ((jolt, _JOLT), (jolt + 1, _OVERSHOT))
    }


@pytest.mark.parametrize(
    ("steps", "left_out"),
    [
        (
            _guiding(30, {10: _JOLT} | dict.fromkeys(range(11, _RECOVERED), _OVERSHOT)),
            {10},
        ),
        (
            _guiding(
                30, {10: _JOLT} | dict.fromkeys(range(11, _RECOVERED + 1), _OVERSHOT)
            ),
            set(),
        ),
        (_guiding(30, {i: (12.0 * (i - 19), -2.0) for i in range(20, 30)}), set()),
        # The second jolt is inside the first's excursion, not one of its own.
        (
            _guiding(
                30, dict.fromkeys(range(10, 18), (2.0, 0.0)) | {10: _JOLT, 14: _JOLT}
            ),
            set(),
        ),
        (_guiding(30, {12: (0.0, -10.0)}), {12}),
        (_guiding(30, _jolts_at(5, 20)), {5, 20}),
        (_guiding(30, _jolts_at(5, 15, 25)), set()),
        (_guiding(150, _jolts_at(10, 50, 90)), {10, 50, 90}),
        # Nothing before the run's first step says it is not a jolt.
        (_guiding(30, {0: _JOLT, 1: _OVERSHOT}), {0}),
        (_guiding(30, {0: (2.0, 0.0)}), set()),
        # Left out until its recovery is over or too long.
        (_guiding(30, {29: _JOLT}), {29}),
        (
            _guiding(30, {24: _JOLT} | dict.fromkeys(range(25, 30), _OVERSHOT)),
            {24},
        ),
        (_guiding(30, {23: _JOLT} | dict.fromkeys(range(24, 30), _OVERSHOT)), set()),
        (_guiding(JOLT_MIN_STEPS - 1, {10: _JOLT}), set()),
    ],
    ids=[
        "jolt",
        "recovery too long",
        "runaway",
        "jolt inside an excursion",
        "dec only, negative",
        "two jolts",
        "too many jolts",
        "too many scales with the window",
        "first step",
        "first step merely noisy",
        "still recovering",
        "still recovering at the cap",
        "still recovering past the cap",
        "too few to judge",
    ],
)
def test_guide_jolts_are_lone_steps_far_off(
    steps: list[tuple[float, float]], left_out: set[int]
) -> None:
    ra, dec = zip(*steps, strict=True)
    assert guide_jolts(ra, dec) == left_out


@pytest.mark.parametrize(("distance", "is_jolt"), [(2.5, False), (3.5, True)])
def test_a_jolt_is_at_least_the_floor_when_guiding_is_near_perfect(
    distance: float, is_jolt: bool
) -> None:
    ra = [0.0] * 30
    ra[10] = distance
    assert (10 in guide_jolts(ra, [0.0] * 30)) is is_jolt


def _ra(*distances: float) -> tuple[list[float], list[float]]:
    return list(distances), [0.0] * len(distances)


@pytest.mark.parametrize(
    ("steps", "runaway"),
    [
        (_ra(12.0, 22.0, 34.0, 47.0), True),
        (_ra(0.3, 6.0, 9.0, 14.0, 0.4, 0.2), True),
        (([4.0, 5.0, 6.0], [4.0, 5.0, 6.0]), True),
        # Accepted: steps just past the floor that happen to grow.
        (_ra(6.0, 6.1, 6.2), True),
        (_ra(0.3, 0.2, 9.0, 14.0), False),
        (_ra(RUNAWAY_FLOOR_PX, 9.0, 14.0), False),
        (_ra(6.0, 6.0, 7.0), False),
        (_ra(12.0, 4.0, 3.0), False),
        (_ra(0.2, 0.3, 0.5, 12.0), False),
        (_ra(20.0, 12.0, 7.0, 4.0), False),
    ],
    ids=[
        "linear runaway",
        "runaway earlier in the list",
        "beyond the floor on both axes together",
        "plateau just past the floor",
        "only two growing",
        "first at the floor",
        "equal distances",
        "jolt then recovery",
        "one jolt",
        "converging to the lock",
    ],
)
def test_a_guide_runaway_is_steps_growing_beyond_the_floor(
    steps: tuple[list[float], list[float]], runaway: bool
) -> None:
    assert guide_runaway(*steps) is runaway


_GUIDE_SCALE = 2.35731  # " per guide px: NEW_LOCK_ARCSEC is about 25 px


@pytest.mark.parametrize(
    ("distances", "pixel_scale", "first", "lock"),
    [
        ([12.0, 18.0, 30.0, 0.3], None, 0, 3),
        ([12.0, 60.0, 96.0, 0.3, 10.0, 20.0, 40.0, 0.2], None, 0, 7),
        ([10.0, 15.0, NEW_LOCK_FACTOR * RUNAWAY_FLOOR_PX, 0.3], None, 0, None),
        ([96.0, 15.0, 3.0, 0.2], None, 0, None),
        ([0.2, 25.0, 0.3], None, 0, None),
        ([0.3, 22.0, 0.5], None, 0, None),
        ([12.0, 18.0, 24.0, 0.3], _GUIDE_SCALE, 0, None),
        ([12.0, 18.0, 30.0, 0.3], _GUIDE_SCALE, 0, 3),
        ([12.0, 18.0, 30.0, 0.3], None, 4, None),
    ],
    ids=[
        "ends a runaway",
        "the newest",
        "not far enough before",
        "brought back",
        "lone jolt",
        "lone jolt just past the pixel limit",
        "within the arcsecond limit",
        "beyond the arcsecond limit",
        "before first",
    ],
)
def test_a_new_lock_is_a_step_on_the_lock_that_ends_a_runaway(
    distances: list[float], pixel_scale: float | None, first: int, lock: int | None
) -> None:
    assert guide_new_lock(*_ra(*distances), pixel_scale, first=first) == lock


def test_guide_rms_over_a_captured_window_is_ninas_own() -> None:
    """The graph's `RMS` is in pixels, over the same 100 steps when the list
    holds no dither marker; the wire rounds each distance to 0.001 px.
    """
    wire = load_fixture("guider_restarted_48_steps_guider_graph.json")
    graph = map_guide_graph(wire)
    ra = [step.ra_px for step in graph.steps]
    dec = [step.dec_px for step in graph.steps]
    nina = wire["RMS"]
    assert guide_rms(ra, dec, 1.0) == pytest.approx(
        (nina["RA"], nina["Dec"], nina["Total"]), rel=1e-5
    )
