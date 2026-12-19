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
# Over three times the raw median, as a sky must be with no dark frame to place
# the pedestal.
BRIGHT: dict[str, object] = {"median": 1700.0}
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
def test_since_is_the_first_worse_light_and_confirmed_the_one_that_held_it() -> None:
    night = _night(CLEAR, CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, CLOUD)
    (degraded,) = _degraded(night)
    assert (degraded.since, degraded.confirmed) == (night[4].date, night[5].date)


@pytest.mark.synthetic
def test_a_clean_light_leaves_the_reading_on_the_newest_worse_one() -> None:
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, CLEAR)
    assert [d.value for d in _degraded(night)] == [1500]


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
def test_a_new_target_ends_the_last_ones_verdict() -> None:
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, CLOUD | {"target_name": "M 101"})
    assert not _degraded(night)


@pytest.mark.synthetic
@pytest.mark.parametrize(("lights_since", "holds"), [(7, True), (8, False)])
def test_a_verdict_goes_with_the_filter_the_plan_moved_on_from(
    lights_since: int, holds: bool
) -> None:
    luminance = {"filter_name": "L"}
    night = _night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, *[luminance] * lights_since)
    assert bool(_degraded(night)) is holds


@pytest.mark.synthetic
def test_cloud_across_filters_goes_once_the_plan_moves_on_from_both() -> None:
    """Lights through filters with no baseline yet are never judged clean."""
    filters = [{"filter_name": name} for name in "RGB" for _ in range(3)]
    assert not _degraded(_night(CLEAR, CLEAR, CLEAR, CLOUD, CLOUD, *filters))


@pytest.mark.synthetic
def test_a_target_started_under_cloud_still_shows_the_next_one() -> None:
    clouded, clear = ({"target_name": "M 101", **r} for r in (CLOUD, CLEAR))
    night = _night(CLEAR, *[clouded] * 4, *[clear] * 4, clouded, clouded)
    assert _reasons(night) == ["stars_low"]


@pytest.mark.synthetic
@pytest.mark.parametrize(
    "setting", [{"exposure_time": 60.0}, {"gain": 0}, {"offset": 10}]
)
def test_a_change_of_exposure_gain_or_offset_has_its_own_baseline(
    setting: dict[str, object],
) -> None:
    assert not _degraded(_night(*[CLEAR] * 3, *[CLOUD | setting] * 3))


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
def test_cloud_holds_on_one_filter_between_lights_too_sparse_to_show_it() -> None:
    sparse, hidden = ({"filter_name": "O", "stars": stars} for stars in (12, 5))
    night = _night(*[CLEAR, sparse] * 3, CLOUD, hidden, CLOUD, hidden)
    assert _reasons(night) == ["stars_low"]


@pytest.mark.synthetic
def test_a_bright_sky_holds_through_a_rotation_longer_than_the_newest_eight() -> None:
    others = [{"filter_name": str(n)} for n in range(9)]
    night = _night(*[CLEAR, *others] * 3, *[BRIGHT, *others] * 2)
    assert _reasons(night) == ["background_high"]


@pytest.mark.synthetic
def test_since_stays_put_as_one_filter_hands_the_verdict_to_another() -> None:
    """The blueprint alerts again on a later `since`."""
    luminance = {"filter_name": "L"}
    night = _night(
        *[luminance, CLEAR] * 3, luminance | CLOUD, CLOUD, CLOUD, luminance, luminance
    )
    assert [d.since for d in _degraded(night)] == [night[6].date]


@pytest.mark.synthetic
def test_a_bright_sky_through_one_filter_of_an_interleave_holds() -> None:
    """The moon raises a narrowband filter's sky too little to count."""
    hydrogen = {"filter_name": "H"}
    night = _night(*[CLEAR, hydrogen] * 3, BRIGHT, hydrogen, BRIGHT, hydrogen)
    assert _reasons(night) == ["background_high"]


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
def test_a_second_autofocus_before_the_check_is_held_to_the_same_focus() -> None:
    night = _night(CLEAR, CLEAR, CLEAR, SOFT, SOFT, SOFT)
    runs = [_autofocus_after(night[2]), _autofocus_after(night[3])]
    assert _reasons(night, runs) == ["hfr_high"]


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


def _crescent_oxygen() -> list[Frame]:
    return [
        f
        for f in _captured("image_history_session.json")
        if f.target_name == "Crescent Nebula" and f.filter_name == "O"
    ]


def _captured_dark(saved: datetime, **changes: object) -> Frame:
    """The captured dark: one second at gain 100, offset 50, uncooled."""
    dark = map_image_save(load_fixture("live_image_save_push.json"), "g1")
    assert dark is not None
    return replace(dark, date=saved, **changes)


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("dark", "reads"),
    [
        pytest.param({}, True, id="short"),
        pytest.param({"exposure_time": 300.0}, False, id="long-and-warm"),
        pytest.param({"exposure_time": 300.0, "temperature": -10.0}, True, id="cold"),
        pytest.param({"image_type": "BIAS"}, True, id="bias"),
        pytest.param(
            {"image_type": "DARKFLAT", "exposure_time": 30.0}, True, id="dark-flat"
        ),
        pytest.param({"gain": 0}, False, id="another-gain"),
        pytest.param({"offset": 10}, False, id="another-offset"),
    ],
)
def test_the_crescent_moonrise_reads_bright_where_a_frame_gives_the_pedestal(
    dark: dict[str, object], reads: bool
) -> None:
    """The captured OIII lights of a night the moon rose on: their sky reaches
    five times the first lights' over the pedestal, but their raw medians climb
    by a fifth. A long warm dark's current would inflate the rise.
    """
    oxygen = _crescent_oxygen()
    frame = _captured_dark(oxygen[0].date - timedelta(hours=1), **dark)
    assert _reasons([frame, *oxygen]) == (["background_high"] if reads else [])


@pytest.mark.synthetic
def test_a_dark_saved_after_the_lights_does_not_judge_them_again() -> None:
    """Darks at the end of the night would otherwise alert at dawn on a moon
    long set.
    """
    oxygen = _crescent_oxygen()
    dark = _captured_dark(oxygen[-1].date + timedelta(minutes=30))
    assert not _degraded([*oxygen, dark])
