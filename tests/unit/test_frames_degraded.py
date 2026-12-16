"""`SessionStats.degraded`: the lights against their setting's baseline."""

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from nina_astrophotography.api.models import Frame, FrameDegradation, NinaEvent
from nina_astrophotography.api.v2.mapper import map_event, map_frame, map_image_save
from nina_astrophotography.session import fold
import pytest

from helpers import load_fixture

RIG = timezone(timedelta(hours=-5))
_FIRST = datetime(2026, 9, 3, 23, 0, tzinfo=RIG)
_EVERY = timedelta(minutes=10)

CLEAR: dict[str, object] = {"stars": 4000, "hfr": 1.5, "median": 540.0}
CLOUD: dict[str, object] = {"stars": 1500}
# Over 2.5 times the raw median, as a sky must be with no dark frame to place
# the pedestal.
BRIGHT: dict[str, object] = {"median": 1400.0}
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


def _night(*readings: Mapping[str, object], every: timedelta = _EVERY) -> list[Frame]:
    """One frame per reading, `every` apart, oldest first."""
    return [
        replace(
            _BASE,
            date=_FIRST + index * every,
            filename=f"frame_{index:04d}.fits",
            **reading,
        )
        for index, reading in enumerate(readings)
    ]


def _autofocus_after(frame: Frame) -> NinaEvent:
    return NinaEvent("AUTOFOCUS-FINISHED", frame.date + timedelta(minutes=4), {}, "g1")


def _degraded(
    frames: list[Frame], events: Iterable[NinaEvent] = ()
) -> tuple[FrameDegradation, ...]:
    return fold(frames, events, "g1", now=frames[-1].date).degraded


def _reasons(frames: list[Frame], events: Iterable[NinaEvent] = ()) -> list[str]:
    return [degraded.reason for degraded in _degraded(frames, events)]


def _captured(name: str) -> list[Frame]:
    return sorted(
        (map_frame(f, "g1") for f in load_fixture(name)), key=lambda f: f.identity
    )


@pytest.mark.parametrize(
    ("history", "events"),
    [
        ("dawn_image_history_with_flats.json", "dawn_event_history.json"),
        (
            "imaging_guiding_image_history_all.json",
            "imaging_guiding_event_history.json",
        ),
        (
            "scheduler_waiting_lost_lock_image_history_all.json",
            "scheduler_waiting_lost_lock_event_history.json",
        ),
        ("image_history_session.json", None),
    ],
)
def test_no_light_of_a_captured_night_reads_degraded(
    history: str, events: str | None
) -> None:
    """Clear nights still move their readings: one run's star count falls by a
    third, another's HFR rises by an eighth. Each light is folded with only
    the events before it, as the rig delivered them.
    """
    frames = _captured(history)
    logged = [map_event(e, "g1") for e in load_fixture(events)] if events else []

    assert not [
        frames[n - 1].filename
        for n in range(1, len(frames) + 1)
        if _degraded(frames[:n], [e for e in logged if e.time <= frames[n - 1].date])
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
    assert _reasons(_night(CLEAR, CLEAR, CLEAR, *[worse] * persistence)) == [reason]


@pytest.mark.synthetic
@pytest.mark.parametrize(("worse", "reason", "persistence"), WORSE)
def test_one_light_short_of_its_persistence_is_not_degraded(
    worse: Mapping[str, object], reason: str, persistence: int
) -> None:
    assert not _degraded(_night(CLEAR, CLEAR, CLEAR, *[worse] * (persistence - 1)))


@pytest.mark.synthetic
def test_since_is_when_the_first_light_judged_worse_was_saved() -> None:
    night = _night(CLEAR, CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, CLOUD)
    assert _degraded(night)[0].since == night[4].date


@pytest.mark.synthetic
@pytest.mark.parametrize(("clean", "holds"), [(1, True), (2, False)])
def test_it_takes_two_clean_lights_to_clear(clean: int, holds: bool) -> None:
    """Patchy cloud lets one clean light through between clouded ones."""
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, *[CLEAR] * clean)
    assert bool(_degraded(night)) is holds


@pytest.mark.synthetic
def test_every_reason_that_holds_is_listed_in_precedence() -> None:
    worse = CLOUD | SOFT
    assert _reasons(_night(CLEAR, CLEAR, CLEAR, worse, worse, worse)) == [
        "stars_low",
        "hfr_high",
    ]


@pytest.mark.synthetic
def test_a_new_target_starts_its_baselines_again() -> None:
    """A sparse galaxy field after a Milky Way one has a fraction of its stars."""
    galaxy = {"target_name": "M 101", "stars": 800}
    milky_way = {"target_name": "NGC 7000"}
    night = _night(milky_way, milky_way, milky_way, galaxy, galaxy, galaxy, galaxy)
    assert not _degraded(night)


@pytest.mark.synthetic
def test_interleaved_filters_are_each_judged_against_their_own() -> None:
    luminance = {"filter_name": "L", "exposure_time": 180.0, "stars": 6000}
    hydrogen = {"filter_name": "H", "stars": 1500}
    assert not _degraded(_night(*[luminance, hydrogen] * 5))


@pytest.mark.synthetic
def test_clouded_lights_of_two_filters_in_a_row_hold_stars_low() -> None:
    """Each against its own filter's baseline: cloud reaches an interleave's
    every filter long before any one has two clouded lights of its own.
    """
    luminance = {"filter_name": "L", "stars": 6000}
    clouded = {"filter_name": "L", "stars": 1500}
    night = _night(*[luminance, CLEAR] * 3, clouded, CLOUD)
    assert _reasons(night) == ["stars_low"]


@pytest.mark.synthetic
def test_seeing_through_an_interleave_holds_hfr_between_hourly_autofocus_runs() -> None:
    """Four filters of five-minute lights give each filter three lights an
    hour, too few to judge on its own after the autofocus restarts its HFR.
    """
    filters = [{"filter_name": name} for name in "LRGB"]
    soft = [{**f, "hfr": 2.0} for f in filters]
    first_hour = filters * 3
    night = _night(
        *first_hour,
        *filters,
        filters[0],
        filters[1],
        *soft[2:],
        *soft,
        every=timedelta(minutes=5),
    )
    assert _reasons(night, [_autofocus_after(night[11])]) == ["hfr_high"]


@pytest.mark.synthetic
def test_cloud_persisting_into_a_filter_seeded_under_it_still_holds() -> None:
    """The new filter's baseline is the cloud, so it cannot say the sky cleared."""
    oxygen = {"filter_name": "O", "stars": 800}
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, *[oxygen] * 8)
    degraded = _degraded(night)
    assert [(d.reason, d.filter_name) for d in degraded] == [("stars_low", "S")]


@pytest.mark.synthetic
def test_a_filter_seeded_under_cloud_clears_it_by_doubling_its_stars() -> None:
    oxygen = {"filter_name": "O", "stars": 800}
    cleared = {"filter_name": "O", "stars": 1600}
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, *[oxygen] * 8, cleared)
    assert not _degraded(night)


@pytest.mark.synthetic
@pytest.mark.parametrize(("lights_since", "holds"), [(8, True), (9, False)])
def test_a_filter_seeded_in_clear_sky_clears_cloud_the_plan_moved_on_from(
    lights_since: int, holds: bool
) -> None:
    """S drops out after eight lights of L; L, seeded before the cloud, has
    read clean since.
    """
    luminance = {"filter_name": "L"}
    night = _night(
        CLEAR, CLEAR, CLEAR, *[luminance] * 3, CLOUD, CLOUD, *[luminance] * lights_since
    )
    assert bool(_degraded(night)) is holds


@pytest.mark.synthetic
def test_cloud_persisting_onto_a_new_target_still_holds() -> None:
    galaxy = {"target_name": "M 101", "stars": 800}
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, *[galaxy] * 5)
    assert _reasons(night) == ["stars_low"]


@pytest.mark.synthetic
def test_soft_stars_go_with_the_filter_the_plan_moved_on_from() -> None:
    """A new filter has its own focus and HFR, so it starts afresh."""
    luminance = {"filter_name": "L"}
    night = _night(CLEAR, CLEAR, CLEAR, SOFT, SOFT, SOFT, *[luminance] * 8)
    assert not _degraded(night)


@pytest.mark.synthetic
def test_hfr_is_judged_against_the_first_light_after_an_autofocus() -> None:
    """Soft lights before the run would set a baseline the drift never reaches."""
    drifted = {"hfr": 2.2}
    night = _night(drifted, drifted, drifted, CLEAR, SOFT, SOFT, SOFT)
    assert _reasons(night, [_autofocus_after(night[2])]) == ["hfr_high"]


@pytest.mark.synthetic
@pytest.mark.parametrize(("after", "holds"), [(1, False), (2, True)])
def test_an_autofocus_landing_off_focus_holds_hfr_high(after: int, holds: bool) -> None:
    night = _night(CLEAR, CLEAR, CLEAR, *[SOFT] * after)
    degraded = _degraded(night, [_autofocus_after(night[2])])
    assert [(d.reason, d.since) for d in degraded] == (
        [("hfr_high", night[3].date)] if holds else []
    )


@pytest.mark.synthetic
def test_an_autofocus_keeps_the_star_count_baseline() -> None:
    """A run accepted in thin cloud must not make the cloud the baseline."""
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD)
    assert _reasons(night, [_autofocus_after(night[3])]) == ["stars_low"]


@pytest.mark.synthetic
def test_hfr_is_withheld_while_events_may_be_missing() -> None:
    """A missed autofocus would leave the baseline on the far side of a focus
    move.
    """
    night = _night(CLEAR, CLEAR, CLEAR, SOFT, SOFT, SOFT)
    stats = fold(night, (), "g1", now=night[-1].date, events_missing_since=_FIRST)
    assert stats.degraded == ()


@pytest.mark.synthetic
def test_a_sparse_field_halving_within_its_noise_is_not_degraded() -> None:
    sparse = {"stars": 12}
    halved = {"stars": 5}
    assert not _degraded(_night(sparse, sparse, sparse, halved, halved, halved))


@pytest.mark.synthetic
def test_a_broadband_sky_doubling_with_no_dark_is_not_degraded() -> None:
    """The captured Dark Shark luminance run alone, its sky doubled above a
    ~500 ADU pedestal: its lights' darkest pixels sit 200 ADU above that, which
    alone would read the doubling as 2.2 times.
    """
    luminance = [
        f
        for f in _captured("dawn_image_history_with_flats.json")
        if f.filter_name == "L" and f.image_type == "LIGHT"
    ]
    assert luminance[0].median is not None
    doubled = [
        replace(f, median=2 * f.median - 500) if f.median is not None else f
        for f in luminance[6:]
    ]
    assert not _degraded([*luminance[:6], *doubled])


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("dark", "reasons"), [(False, []), (True, ["background_high"])]
)
def test_the_crescent_moonrise_reads_bright_where_a_dark_gives_the_pedestal(
    dark: bool, reasons: list[str]
) -> None:
    """The captured OIII lights of a night the moon rose on, their sky five
    times the first lights' over the pedestal. With no dark, the darkest light
    pixel stands in for the pedestal 170 ADU low, and the rise reads 1.5 times.
    The dark is the captured one, moved to that night.
    """
    oxygen = [
        f
        for f in _captured("image_history_session.json")
        if f.image_type == "LIGHT" and f.filter_name == "O"
    ]
    captured_dark = map_image_save(load_fixture("live_image_save_push.json"), "g1")
    assert captured_dark is not None
    frames = [replace(captured_dark, date=oxygen[0].date - timedelta(hours=1))] * dark
    assert _reasons([*frames, *oxygen]) == reasons
