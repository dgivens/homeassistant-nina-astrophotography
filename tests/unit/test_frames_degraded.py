"""`SessionStats.degraded`: the newest lights against their setting's baseline."""

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from nina_astrophotography.api.models import Frame, FrameDegradation, NinaEvent
from nina_astrophotography.api.v2.mapper import map_event, map_frame
from nina_astrophotography.session import fold
import pytest

from helpers import load_fixture

RIG = timezone(timedelta(hours=-5))
_FIRST = datetime(2026, 9, 3, 23, 0, tzinfo=RIG)
_EVERY = timedelta(minutes=10)

CLEAR: dict[str, object] = {"stars": 4000, "hfr": 1.5, "median": 540.0}
CLOUD: dict[str, object] = {"stars": 1500}
BRIGHT: dict[str, object] = {"median": 960.0}
SOFT: dict[str, object] = {"hfr": 2.0}


_BASE = Frame(
    date=_FIRST,
    filename="frame_0000.fits",
    target_name="NGC 281",
    filter_name="S",
    image_type="LIGHT",
    exposure_time=600.0,
    hfr=1.5,
    stars=4000,
    mean=548.0,
    median=540.0,
    std_dev=260.0,
    min=360.0,
    max=65535.0,
    rms_arcsec=0.5,
    temperature=-10.0,
    gain=100,
    offset=50,
    focal_length=1000.0,
    generation="g1",
)


def _frame(index: int, reading: Mapping[str, object]) -> Frame:
    return replace(
        _BASE,
        date=_FIRST + index * _EVERY,
        filename=f"frame_{index:04d}.fits",
        **reading,
    )


def _night(*readings: Mapping[str, object]) -> list[Frame]:
    """One frame per reading, ten minutes apart, oldest first."""
    return [_frame(index, reading) for index, reading in enumerate(readings)]


def _autofocus_after(frame: Frame) -> NinaEvent:
    return NinaEvent("AUTOFOCUS-FINISHED", frame.date + timedelta(minutes=4), {}, "g1")


def _degraded(
    frames: list[Frame], events: Iterable[NinaEvent] = ()
) -> FrameDegradation | None:
    return fold(frames, events, "g1", now=frames[-1].date).degraded


@pytest.mark.parametrize("capture", ["dawn", "imaging_guiding"])
def test_no_light_of_a_captured_night_reads_degraded(capture: str) -> None:
    """A clear night still moves its readings: one run's star count falls by a
    third, another's HFR rises by an eighth.
    """
    history = load_fixture(
        "dawn_image_history_with_flats.json"
        if capture == "dawn"
        else f"{capture}_image_history_all.json"
    )
    frames = sorted((map_frame(f, "g1") for f in history), key=lambda f: f.identity)
    events = [map_event(e, "g1") for e in load_fixture(f"{capture}_event_history.json")]

    assert not [
        frames[n - 1].filename
        for n in range(1, len(frames) + 1)
        if _degraded(frames[:n], events) is not None
    ]


# A reading worse than its threshold, and how many lights in a row it takes.
WORSE = [
    pytest.param(CLOUD, "stars_low", 2, id="stars"),
    pytest.param(BRIGHT, "background_high", 2, id="background"),
    pytest.param(SOFT, "hfr_high", 3, id="hfr"),
]


@pytest.mark.synthetic
@pytest.mark.parametrize(("worse", "reason", "persistence"), WORSE)
def test_a_reading_held_past_its_threshold_names_its_reason(
    worse: Mapping[str, object], reason: str, persistence: int
) -> None:
    degraded = _degraded(_night(CLEAR, CLEAR, CLEAR, *[worse] * persistence))
    assert degraded is not None
    assert degraded.reason == reason


@pytest.mark.synthetic
@pytest.mark.parametrize(("worse", "reason", "persistence"), WORSE)
def test_one_light_short_of_its_persistence_is_not_degraded(
    worse: Mapping[str, object], reason: str, persistence: int
) -> None:
    assert _degraded(_night(CLEAR, CLEAR, CLEAR, *[worse] * (persistence - 1))) is None


@pytest.mark.synthetic
def test_since_is_when_the_first_light_judged_worse_was_saved() -> None:
    night = _night(CLEAR, CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, CLOUD)
    degraded = _degraded(night)
    assert degraded is not None
    assert degraded.since == night[4].date


@pytest.mark.synthetic
def test_a_light_back_at_its_baseline_clears_it() -> None:
    assert _degraded(_night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, CLEAR)) is None


@pytest.mark.synthetic
def test_cloud_outranks_soft_stars() -> None:
    worse = CLOUD | SOFT
    degraded = _degraded(_night(CLEAR, CLEAR, CLEAR, worse, worse, worse))
    assert degraded is not None
    assert degraded.reason == "stars_low"


@pytest.mark.synthetic
def test_a_new_target_starts_its_baselines_again() -> None:
    """A sparse galaxy field after a Milky Way one has a fraction of its stars."""
    galaxy = {"target_name": "M 101", "stars": 800}
    milky_way = {"target_name": "NGC 7000"}
    night = _night(milky_way, milky_way, milky_way, galaxy, galaxy, galaxy, galaxy)
    assert _degraded(night) is None


@pytest.mark.synthetic
def test_interleaved_filters_are_each_judged_against_their_own() -> None:
    luminance = {"filter_name": "L", "exposure_time": 180.0, "stars": 6000}
    hydrogen = {"filter_name": "H", "stars": 1500}
    assert _degraded(_night(*[luminance, hydrogen] * 5)) is None


@pytest.mark.synthetic
def test_persistence_counts_lights_of_one_filter_not_frames_in_a_row() -> None:
    """Two clouded frames in a row, one through each filter."""
    luminance = {"filter_name": "L", "stars": 6000}
    clouded = {"filter_name": "L", "stars": 1500}
    night = _night(*[luminance, CLEAR] * 3, clouded, CLOUD)
    assert _degraded(night) is None


@pytest.mark.synthetic
@pytest.mark.parametrize(("lights_since", "degraded"), [(7, True), (8, False)])
def test_a_filter_the_plan_has_moved_on_from_drops_out(
    lights_since: int, degraded: bool
) -> None:
    luminance = {"filter_name": "L"}
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, *[luminance] * lights_since)
    assert (_degraded(night) is not None) is degraded


@pytest.mark.synthetic
def test_hfr_is_judged_against_the_lights_since_the_newest_autofocus() -> None:
    """Soft lights before the run would set a baseline the drift never reaches."""
    drifted = {"hfr": 2.2}
    refocused = {"hfr": 1.5}
    night = _night(
        drifted, drifted, drifted, refocused, refocused, refocused, SOFT, SOFT, SOFT
    )
    degraded = _degraded(night, [_autofocus_after(night[2])])
    assert degraded is not None
    assert degraded.reason == "hfr_high"


@pytest.mark.synthetic
def test_an_autofocus_keeps_the_star_count_baseline() -> None:
    """A run accepted in thin cloud must not make the cloud the baseline."""
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD)
    degraded = _degraded(night, [_autofocus_after(night[3])])
    assert degraded is not None
    assert degraded.reason == "stars_low"


@pytest.mark.synthetic
def test_a_sparse_field_halving_within_its_noise_is_not_degraded() -> None:
    sparse = {"stars": 12}
    halved = {"stars": 5}
    assert _degraded(_night(sparse, sparse, sparse, halved, halved, halved)) is None


@pytest.mark.synthetic
def test_a_narrowband_sky_is_measured_above_the_pedestal() -> None:
    """540 ADU to 680 is a quarter on the raw median, and four times the sky
    over a 500 ADU pedestal.
    """
    dark_sky = {"median": 540.0, "min": 500.0}
    moonlit = {"median": 680.0, "min": 500.0}
    degraded = _degraded(_night(dark_sky, dark_sky, dark_sky, moonlit, moonlit))
    assert degraded is not None
    assert degraded.reason == "background_high"


@pytest.mark.synthetic
@pytest.mark.parametrize(("dark", "degraded"), [(False, True), (True, False)])
def test_a_dark_frame_bounds_the_pedestal(dark: bool, degraded: bool) -> None:
    """A broadband light's darkest pixel sits above the pedestal, which a dark's
    median at the same gain and offset corrects.
    """
    sky = {"median": 1000.0, "min": 900.0}
    brighter = {"median": 1600.0, "min": 900.0}
    night = _night(sky, sky, sky, brighter, brighter)
    if dark:
        night.insert(
            0, _frame(-1, {"image_type": "DARK", "median": 500.0, "stars": None})
        )
    assert (_degraded(night) is not None) is degraded
