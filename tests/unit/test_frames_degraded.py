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
        (
            "imaging_session_image_history_all.json",
            "imaging_session_event_history.json",
        ),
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


# Lights of another target after a cloud on the first, seeded under the cloud.
TARGET_B: dict[str, object] = {"target_name": "IC 1396"}


def _clouded_then(*readings: Mapping[str, object]) -> list[Frame]:
    """A clear start and a cloud on NGC 281, then `readings` of target B."""
    return _night(
        CLEAR,
        CLEAR,
        CLEAR,
        CLOUD,
        CLOUD,
        *[{**TARGET_B, **reading} for reading in readings],
    )


@pytest.mark.synthetic
def test_patchy_cloud_through_a_change_of_target_still_holds() -> None:
    """Target B's baseline is the cloud, so it cannot say the sky cleared."""
    thin, thick = {"stars": 1200}, {"stars": 800}
    degraded = _degraded(_clouded_then(*[thin, thick] * 6))
    assert [(d.reason, d.target_name) for d in degraded] == [("stars_low", "NGC 281")]


@pytest.mark.synthetic
@pytest.mark.parametrize(("after_seed", "holds"), [(2, True), (3, False)])
def test_a_steady_star_count_after_the_change_releases_the_cloud(
    after_seed: int, holds: bool
) -> None:
    """The cloud cleared as the target changed: B's baseline is the clear sky,
    which can never read twice as many stars as itself.
    """
    assert bool(_degraded(_clouded_then(*[CLEAR] * (3 + after_seed)))) is holds


@pytest.mark.synthetic
def test_uniform_overcast_after_the_change_releases_too() -> None:
    """A steady overcast is indistinguishable from a steady clear sky; it
    alerted when it arrived.
    """
    assert not _degraded(_clouded_then(*[{"stars": 1500}] * 6))


@pytest.mark.synthetic
def test_a_filter_steady_under_a_cloud_another_still_reads_does_not_release_it() -> (
    None
):
    """A steady count is a steady sky only while no setting seeded clear says
    otherwise: uniform overcast holds a new filter just as steady.
    """
    green = {"filter_name": "G", "stars": 1500}
    night = _night(CLEAR, CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, *[CLOUD, green] * 12)
    assert {
        tuple(d.since for d in _degraded(night[:n])) for n in range(6, len(night) + 1)
    } == {(night[4].date,)}


@pytest.mark.synthetic
def test_cloud_on_the_next_target_after_a_release_holds_from_its_own_start() -> None:
    night = _clouded_then(*[CLEAR] * 20, CLOUD, CLOUD)
    assert [(d.target_name, d.since) for d in _degraded(night)] == [
        ("IC 1396", night[-2].date)
    ]


@pytest.mark.synthetic
def test_a_target_seeded_under_cloud_clears_it_by_doubling_its_stars() -> None:
    clouded, cleared = {"stars": 800}, {"stars": 1700}
    assert not _degraded(_clouded_then(clouded, clouded, clouded, cleared))


@pytest.mark.synthetic
def test_a_filter_seeded_under_a_verdict_is_seeded_again_once_it_clears() -> None:
    """Otherwise it would never count toward cloud across the interleave."""
    hydrogen = {"filter_name": "H"}
    night = _night(
        CLEAR,
        CLEAR,
        CLEAR,
        CLOUD,
        CLOUD,
        *[hydrogen] * 3,
        CLEAR,
        CLEAR,
        *[hydrogen] * 3,
        hydrogen | CLOUD,
        CLOUD,
    )
    assert _reasons(night) == ["stars_low"]


@pytest.mark.synthetic
def test_a_sky_like_a_clear_one_on_the_last_target_releases_the_moon() -> None:
    """The sky above the pedestal depends on filter, exposure, gain and
    offset, not on the target.
    """
    night = _night(CLEAR, CLEAR, CLEAR, BRIGHT, BRIGHT, *[TARGET_B | CLEAR] * 3)
    assert not _degraded(night)


@pytest.mark.synthetic
def test_the_moon_still_up_on_the_next_target_holds() -> None:
    night = _night(CLEAR, CLEAR, CLEAR, BRIGHT, BRIGHT, *[TARGET_B | BRIGHT] * 8)
    assert _reasons(night) == ["background_high"]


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
def test_an_autofocus_after_softening_lights_is_checked_against_the_baseline() -> None:
    """An autofocus triggered by HFR rising follows the softest lights."""
    softening = [{"hfr": hfr} for hfr in (1.8, 1.85, 1.9)]
    landed = {"hfr": 2.1}
    night = _night(CLEAR, CLEAR, CLEAR, *softening, landed, landed)
    assert _reasons(night, [_autofocus_after(night[5])]) == ["hfr_high"]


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


def _crescent_oxygen() -> list[Frame]:
    return [
        f
        for f in _captured("image_history_session.json")
        if f.image_type == "LIGHT" and f.filter_name == "O"
    ]


def _captured_dark(saved: datetime, **changes: object) -> Frame:
    """The captured dark: one second at gain 100, offset 50, uncooled."""
    dark = map_image_save(load_fixture("live_image_save_push.json"), "g1")
    assert dark is not None
    return replace(dark, date=saved, **changes)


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
    """
    oxygen = _crescent_oxygen()
    darks = [_captured_dark(oxygen[0].date - timedelta(hours=1))] * dark
    assert _reasons([*darks, *oxygen]) == reasons


@pytest.mark.synthetic
def test_a_dark_saved_after_the_lights_does_not_judge_them_again() -> None:
    """Darks at the end of the night would otherwise alert at dawn on a moon
    long set.
    """
    oxygen = _crescent_oxygen()
    dark = _captured_dark(oxygen[-1].date + timedelta(minutes=30))
    assert not _degraded([*oxygen, dark])


@pytest.mark.synthetic
def test_a_long_warm_dark_gives_the_pedestal_but_not_the_whole_test() -> None:
    """Its dark current lifts its median above the pedestal, so the raw sky
    must still rise by 2.5 times.
    """
    oxygen = _crescent_oxygen()
    dark = _captured_dark(oxygen[0].date - timedelta(hours=1), exposure_time=300.0)
    assert not _degraded([dark, *oxygen])
