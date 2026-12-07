"""`www/nina-units.js` against core's own unit converters, and its other
pure helpers.

A card converts a reading into the unit the integration publishes before it
compares it with a threshold, so every unit Home Assistant can show one of our
sensors in has to come back to that unit as core would convert it.
`convert_units.mjs` runs the shipped module under node; a Python copy of the
table would only prove itself right.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
import json
from pathlib import Path
import statistics

from homeassistant.components.sensor.const import DEVICE_CLASS_UNITS, UNIT_CONVERTERS
from homeassistant.const import UnitOfTemperature
from homeassistant.util.unit_conversion import TemperatureDeltaConverter
import pytest

from custom_components.nina_astrophotography.sensor import (
    DESCRIPTIONS,
    WEATHER_CHANNELS,
)
from helpers import needs_node, run_node

DRIVER = Path(__file__).parent / "convert_units.mjs"

pytestmark = needs_node

VALUES = (0.5, 3.0, 250.75)

# Each convertible device class a sensor of ours has, with the unit it is
# published in. The number platform's one conversion is the temperature setpoint,
# in °C, which the sensors already cover.
CONVERTIBLE = sorted(
    {
        (device_class, description.native_unit_of_measurement)
        for description in DESCRIPTIONS + WEATHER_CHANNELS
        if (device_class := description.device_class) is not None
        and device_class in UNIT_CONVERTERS
    }
)


def _run(cases: Sequence[Sequence[object]]) -> list[object]:
    return run_node(DRIVER, cases)


def test_every_unit_core_can_show_converts_back_as_core_does() -> None:
    cases = [
        (device_class, value, str(unit), native)
        for device_class, native in CONVERTIBLE
        for unit in sorted(DEVICE_CLASS_UNITS[device_class], key=str)
        for value in VALUES
    ]
    converted = _run(
        [["convert", value, unit, native] for _, value, unit, native in cases]
    )

    assert converted == [
        pytest.approx(UNIT_CONVERTERS[device_class].convert(value, unit, native))
        for device_class, value, unit, native in cases
    ]


def test_a_temperature_difference_converts_as_an_interval() -> None:
    units = sorted(UnitOfTemperature, key=str)
    shown = _run([["interval", 3.0, UnitOfTemperature.CELSIUS, unit] for unit in units])

    assert shown == [
        pytest.approx(
            TemperatureDeltaConverter.convert(3.0, UnitOfTemperature.CELSIUS, unit)
        )
        for unit in units
    ]


def test_units_that_measure_different_things_do_not_convert() -> None:
    cases: list[list[str | float | None]] = [
        ["convert", 3.0, "m/s", "mm/h"],
        ["convert", 3.0, "°C", "s"],
    ]
    assert _run(cases) == [None] * len(cases)


FLIP = "sensor.n_i_n_a_mount_time_to_meridian_flip"
CARD_STATES = json.loads(
    (Path(__file__).parent / "snapshots" / "card_states.json").read_text(
        encoding="utf-8"
    )
)


def _flip_hass(dump: str, state: str, unit: str = "min") -> dict[str, object]:
    """The captured flip row, with only its reading and unit changed: a card
    reads `flip_fires_at_minutes` as the sensor publishes it.
    """
    row = CARD_STATES[dump]["states"][FLIP]
    attributes = {**row["attributes"], "unit_of_measurement": unit}
    return {"states": {FLIP: {"state": state, "attributes": attributes}}}


@pytest.mark.parametrize(
    ("dump", "state", "unit", "window"),
    [
        # A profile with Min 5 and Max 15: the window is ten minutes wide.
        ("site_configured", "22", "min", {"earliest": 12, "latest": 22}),
        ("site_configured", "6", "min", {"earliest": 0, "latest": 6}),
        ("site_configured", "0.5", "h", {"earliest": 20, "latest": 30}),
        # The profile not read yet: the countdown is all there is.
        ("dawn_flats", "22", "min", {"earliest": 22, "latest": 22}),
        ("site_configured", "unknown", "min", None),
    ],
)
def test_the_flip_window_runs_from_the_earliest_slew_to_the_countdown(
    dump: str, state: str, unit: str, window: dict[str, float] | None
) -> None:
    assert _run([["flipWindow", _flip_hass(dump, state, unit), FLIP]]) == [
        None if window is None else pytest.approx(window)
    ]


@pytest.mark.parametrize(
    ("earliest", "latest", "shown"),
    [(12.4, 22.4, "12–22"), (0, 6, "≤ 6"), (22.2, 22.4, "22"), (0, 0.2, "0")],
)
def test_a_flip_window_prints_in_whole_minutes(
    earliest: float, latest: float, shown: str
) -> None:
    assert _run([["flipRange", {"earliest": earliest, "latest": latest}]]) == [shown]


@pytest.mark.parametrize(
    ("window", "soon"),
    [
        ({"earliest": 10, "latest": 20}, True),
        ({"earliest": 15, "latest": 25}, False),
        ({"earliest": 0, "latest": 6}, True),
        ({"earliest": 0, "latest": 0}, False),
        ({"earliest": 14.9, "latest": 14.9}, True),
        (None, False),
    ],
    ids=["inside", "at the edge", "imminent", "zero", "just inside", "no window"],
)
def test_a_flip_is_soon_inside_fifteen_minutes_of_the_earliest_slew(
    window: dict[str, float] | None, soon: bool
) -> None:
    assert _run([["flipSoon", window]]) == [soon]


FLIP_UNDERWAY = "binary_sensor.n_i_n_a_mount_meridian_flip"
# 2026-09-05T07:00:00Z in milliseconds, the `now` each flip case is read at.
NOW_MS = 1788591600000


def _underway(state: str, slews_at: str | None) -> dict[str, object]:
    return {
        "states": {
            FLIP_UNDERWAY: {"state": state, "attributes": {"slews_at": slews_at}}
        }
    }


@pytest.mark.parametrize(
    ("state", "slews_at", "tracking", "underway"),
    [
        ("off", None, True, None),
        ("on", "2026-09-05T07:04:30+00:00", False, {"waiting": True, "slewsIn": 4.5}),
        # Tracking still on in the moment before N.I.N.A. turns it off.
        ("on", "2026-09-05T07:04:30+00:00", True, {"waiting": True, "slewsIn": 4.5}),
        ("on", "2026-09-05T06:59:00+00:00", False, {"waiting": True, "slewsIn": None}),
        ("on", "2026-09-05T06:59:00+00:00", True, {"waiting": False, "slewsIn": None}),
        ("on", None, None, {"waiting": False, "slewsIn": None}),
    ],
    ids=[
        "no flip",
        "waiting",
        "about to stop tracking",
        "due, tracking still off",
        "slewing",
        "nothing placed it",
    ],
)
def test_a_flip_waits_until_its_slew_or_while_tracking_is_off(
    state: str,
    slews_at: str | None,
    tracking: bool | None,
    underway: dict[str, object] | None,
) -> None:
    hass = _underway(state, slews_at)
    assert _run([["flipUnderway", hass, FLIP_UNDERWAY, tracking, NOW_MS]]) == [
        None if underway is None else pytest.approx(underway)
    ]


@pytest.mark.parametrize(
    ("underway", "shown"),
    [
        ({"waiting": True, "slewsIn": 3.2}, "Waiting to flip · slews in 4 min"),
        ({"waiting": True, "slewsIn": None}, "Waiting to flip"),
        ({"waiting": False, "slewsIn": None}, "Flipping"),
    ],
)
def test_a_flip_under_way_reads_as_its_phase(
    underway: dict[str, object], shown: str
) -> None:
    assert _run([["flipStatus", underway]]) == [shown]


WAITING = "binary_sensor.n_i_n_a_sequence_waiting"


def _wait_hass(dump: str, **changes: object) -> dict[str, object]:
    row = CARD_STATES[dump]["states"][WAITING]
    attributes = {**row["attributes"], **changes}
    return {"states": {WAITING: {"state": row["state"], "attributes": attributes}}}


def _ms(at: str) -> int:
    return int(datetime.fromisoformat(at).timestamp() * 1000)


@pytest.mark.parametrize(
    ("rows", "now", "wait"),
    [
        (
            _wait_hass("scheduler_waiting"),
            "2026-09-16T01:45:00+00:00",
            {"kind": "scheduler", "atMost": False, "approx": False, "left": 1240.808},
        ),
        (
            _wait_hass("wait_for_time"),
            "2026-11-11T23:57:00+00:00",
            {"kind": "time", "atMost": False, "approx": False, "left": 558.999},
        ),
        (
            _wait_hass("simulator_altitude_wait"),
            "2026-11-24T01:58:00+00:00",
            {"kind": "altitude", "atMost": False, "approx": True, "left": 1440.0},
        ),
        (
            _wait_hass("scheduler_waiting"),
            "2026-09-16T02:06:00+00:00",
            {"kind": "scheduler", "atMost": False, "approx": False, "left": None},
        ),
        # No capture caught a Wait for Time Span running, or an altitude wait
        # N.I.N.A. places no end for (`--`).
        pytest.param(
            _wait_hass(
                "wait_for_time", kind="time_span", ends_at=None, span_seconds=300
            ),
            "2026-11-11T23:58:00+00:00",
            {"kind": "time_span", "atMost": True, "approx": False, "left": 240.0},
            marks=pytest.mark.synthetic,
        ),
        pytest.param(
            _wait_hass("simulator_altitude_wait", ends_at=None),
            "2026-11-24T01:58:00+00:00",
            {"kind": "altitude", "atMost": False, "approx": False, "left": None},
            marks=pytest.mark.synthetic,
        ),
        (_wait_hass("site_configured"), "2026-09-16T01:45:00+00:00", None),
    ],
    ids=[
        "Target Scheduler",
        "Wait for Time",
        "altitude, expected to the minute",
        "past its end, the read not yet in",
        "Wait for Time Span",
        "altitude, no end expected",
        "no wait",
    ],
)
def test_a_wait_counts_down_to_the_end_it_names_or_is_placed_at(
    rows: dict[str, object], now: str, wait: dict[str, object] | None
) -> None:
    [read] = _run([["sequenceWait", rows, WAITING, _ms(now)]])
    if isinstance(read, dict):
        del read["ends"]
    assert read == (None if wait is None else pytest.approx(wait))


@pytest.mark.parametrize(
    ("wait", "shown"),
    [
        ({"left": 3846.2, "atMost": False, "approx": False}, "Waiting · 1:04:07"),
        ({"left": 246.5, "atMost": True, "approx": False}, "Waiting · ≤ 4:07"),
        ({"left": 1439.5, "atMost": False, "approx": True}, "Waiting · ≈ 24 min"),
        ({"left": 3846.2, "atMost": False, "approx": True}, "Waiting · ≈ 1 h 05 min"),
        ({"left": None, "atMost": False, "approx": False}, "Waiting"),
    ],
)
def test_a_wait_reads_as_its_time_left(wait: dict[str, object], shown: str) -> None:
    assert _run([["waitCountdown", wait]]) == [shown]


@pytest.mark.parametrize(
    ("kind", "shown"),
    [
        ("scheduler", "Waiting for next target"),
        ("time", "Wait for Time"),
        ("time_span", "Wait for Time Span"),
        ("altitude", "Waiting for an altitude"),
        (None, "Waiting"),
    ],
)
def test_a_wait_reads_as_what_it_waits_for(kind: str | None, shown: str) -> None:
    assert _run([["waitReason", {"kind": kind}]]) == [shown]


@pytest.mark.parametrize(
    ("maxima", "full_scale"),
    [
        ([65535.0], 65535),
        # 12- and 14-bit data shifted up to 16 bits.
        ([65520.0], 65535),
        ([65532.0], 65535),
        ([16383.0, 9000.0], 16383),
        ([4095.0], 4095),
        # A DSLR raw saturates below its ADC's full scale.
        ([15520.0], 16383),
        # Dim 16-bit flats with nothing saturated.
        ([30000.0], 65535),
        # A 16-bit bias or dark-flat run alone underestimates it.
        ([5000.0], 16383),
        # Nothing over 12 bits still reads as 12.
        ([800.0], 4095),
        ([None, 4095.0], 4095),
        ([], 65535),
        ([None, 0], 65535),
    ],
)
def test_the_full_scale_is_the_brightest_pixel_rounded_up_to_a_bit_depth(
    maxima: list[float | None], full_scale: int
) -> None:
    assert _run([["aduFullScale", maxima]]) == [full_scale]


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (0.0, "0"),
        (1.0, "1"),
        (80123.0, "80123"),
        (94.66666666666694, "94.7"),
        (0.5, "0.5"),
        (0.0012345, "0.00123"),
    ],
)
def test_a_significant_reading_keeps_its_whole_part_and_sheds_padding(
    value: float, shown: str
) -> None:
    q = {"value": value, "unit": "lx", "precision": None}
    assert _run([["significant", q, 3]]) == [shown]


def test_a_registry_precision_overrides_significant_figures() -> None:
    q = {"value": 94.66666666666694, "unit": "lx", "precision": 0}
    assert _run([["significant", q, 3]]) == ["95"]


GUIDER_STATUS = "sensor.n_i_n_a_guider_status"
GUIDER_RMS = "sensor.n_i_n_a_guider_rms_total"
GUIDER = "switch.n_i_n_a_guider"
LIGHTS = "sensor.n_i_n_a_last_image_hfr"
IDS = {"status": GUIDER_STATUS, "rms": GUIDER_RMS, "guider": GUIDER, "lights": LIGHTS}
GRACE = 180
# `weather_frozen` holds the corpus's one mid-session `LostLock`, with RMS
# unknown and the night's lights; the clock is its newest light.
LIGHT = datetime.fromisoformat(
    CARD_STATES["weather_frozen"]["states"][LIGHTS]["attributes"]["recent_lights"][-1][
        "date"
    ]
)


def _guider(
    dump: str = "weather_frozen",
    changed: dict[str, float | None] | None = None,
    **readings: str,
) -> dict[str, object]:
    """`dump`'s guider and lights rows, each in `changed` last changed that
    many minutes from `LIGHT`; a row given `None` is left out. `readings` moves
    a row's state, keyed as in `IDS`.
    """
    states = CARD_STATES[dump]["states"]
    rows = {}
    for key, entity_id in IDS.items():
        minutes = (changed or {}).get(entity_id, 0.0)
        if minutes is None:
            continue
        rows[entity_id] = {
            **states[entity_id],
            "last_changed": (LIGHT + timedelta(minutes=minutes)).isoformat(),
        }
        if key in readings:
            rows[entity_id]["state"] = readings[key]
    return {"states": rows}


def _not_guiding(rows: dict[str, object], minutes: float = 0) -> dict | None:
    now = _ms((LIGHT + timedelta(minutes=minutes)).isoformat())
    [read] = _run([["notGuiding", rows, IDS, GRACE, now]])
    assert read is None or isinstance(read, dict)
    return read


@pytest.mark.parametrize(
    ("rows", "warning"),
    [
        # The `LostLock` a stop leaves, or a star lost ten minutes.
        (_guider(), "Guide star lost, or guiding stopped"),
        (
            _guider("simulator_guider_looping_after_guiding"),
            "Guider looping, not guiding",
        ),
        (_guider("simulator_guider_paused"), "Guider paused, not guiding"),
        (_guider("site_configured"), None),
        # Without the switch, only `Stopped` is told from a stop's leftover.
        (_guider(changed={GUIDER: None}), None),
        # No dump holds these mid-session.
        pytest.param(
            _guider(guider="on"), "Guide star lost", marks=pytest.mark.synthetic
        ),
        pytest.param(
            _guider("simulator_guider_looping_after_guiding", status="Selected"),
            "Guider looping, not guiding",
            marks=pytest.mark.synthetic,
        ),
        pytest.param(
            _guider(guider="on", status="Calibrating"),
            "Guider calibrating, not guiding",
            marks=pytest.mark.synthetic,
        ),
        pytest.param(
            _guider(changed={GUIDER: None}, status="Stopped"),
            "Guiding stopped",
            marks=pytest.mark.synthetic,
        ),
    ],
    ids=[
        "stopped",
        "looping",
        "paused",
        "guiding",
        "no switch",
        "lost",
        "selected",
        "calibrating",
        "stopped, no switch",
    ],
)
def test_a_guider_not_guiding_is_named(
    rows: dict[str, object], warning: str | None
) -> None:
    read = _not_guiding(rows)
    assert (read and read["warning"]) == warning


@pytest.mark.parametrize(
    ("changed", "readings", "left"),
    [
        ({GUIDER_STATUS: -1, GUIDER_RMS: -1, GUIDER: -60}, {}, 120),
        # Lost, then looping, then lost again: RMS unknown throughout.
        ({GUIDER_STATUS: -1, GUIDER_RMS: -4, GUIDER: -60}, {}, 0),
        # The switch turned off partway through, as a long `LostLock` does.
        ({GUIDER_STATUS: -60, GUIDER_RMS: -60, GUIDER: -2}, {}, 0),
        # A stop's leftover, then guiding restarted.
        pytest.param(
            {GUIDER_STATUS: -60, GUIDER_RMS: -60, GUIDER: -2},
            {"guider": "on"},
            60,
            marks=pytest.mark.synthetic,
        ),
        # No RMS row, or one still reading, to say when guiding stopped.
        ({GUIDER_STATUS: -1, GUIDER_RMS: None, GUIDER: -60}, {}, 120),
        pytest.param(
            {GUIDER_STATUS: -1, GUIDER_RMS: -4, GUIDER: -60},
            {"rms": "0.41"},
            120,
            marks=pytest.mark.synthetic,
        ),
    ],
    ids=[
        "one status",
        "a run of statuses",
        "the switch off since",
        "the switch on since",
        "no RMS row",
        "RMS still reading",
    ],
)
def test_not_guiding_is_timed_from_when_guiding_stopped(
    changed: dict[str, float | None], readings: dict[str, str], left: float
) -> None:
    read = _not_guiding(_guider(changed=changed, **readings))
    assert read is not None
    assert read["left"] == pytest.approx(left)


def test_a_stretch_of_unknown_age_is_never_due() -> None:
    rows = {
        entity_id: CARD_STATES["weather_frozen"]["states"][entity_id]
        for entity_id in IDS.values()
    }
    assert _not_guiding({"states": rows}) == {
        "kind": "LostOrStopped",
        "warning": "Guide star lost, or guiding stopped",
        "left": None,
        "lit": False,
    }


@pytest.mark.parametrize(
    ("dump", "began", "lit"),
    [
        # `weather_frozen`'s newest light is a 300 s sub.
        ("weather_frozen", -6, True),
        # Begun before the stop, so partly guided.
        ("weather_frozen", -1, False),
        # N.I.N.A. stops guiding about 3 s after saving a light, which a rig
        # clock 10 s ahead of Home Assistant's stamps 7 s after the stop.
        ("weather_frozen", -7 / 60, False),
        # As through an autofocus run, which exposes and saves no light.
        ("weather_frozen", 1, False),
        ("simulator_guider_looping_after_guiding", -1, False),
    ],
    ids=[
        "begun after guiding stopped",
        "begun before",
        "saved just before, the rig clock ahead",
        "none since",
        "no light at all",
    ],
)
def test_only_a_light_begun_after_guiding_stopped_is_unguided(
    dump: str, began: float, lit: bool
) -> None:
    changed = {GUIDER_STATUS: began, GUIDER_RMS: began, GUIDER: -60}
    read = _not_guiding(_guider(dump, changed), minutes=5)
    assert read is not None
    assert read["lit"] is lit


@pytest.mark.parametrize(
    ("status", "shown"),
    [
        ("Guiding", "Active"),
        ("LostLock", "Lost lock"),
        ("Looping", "Looping"),
        ("Calibrating", "Calibrating"),
    ],
)
def test_the_guiding_heading_names_the_guider_status(status: str, shown: str) -> None:
    assert _run([["guiderStatus", status]]) == [shown]


def _scaled(**scales: float | None) -> dict[str, object]:
    """The captured total RMS row with only the named scales changed."""
    row = CARD_STATES["site_configured"]["states"][GUIDER_RMS]
    attributes = {**row["attributes"], **scales}
    return {"states": {GUIDER_RMS: {**row, "attributes": attributes}}}


@pytest.mark.parametrize(
    ("scales", "limits"),
    [
        # Half a pixel warns, and the published danger is a whole one.
        ({}, {"warn": 0.7755, "danger": 1.551, "scale": 1.551, "judged": True}),
        (
            {"image_scale": 3.5, "rms_danger": 3.5},
            {"warn": 1.75, "danger": 3.5, "scale": 3.5, "judged": True},
        ),
        # Oversampled, seeing sets the floor.
        (
            {"image_scale": 0.5, "rms_danger": 1.0},
            {"warn": 0.5, "danger": 1, "scale": 0.5, "judged": True},
        ),
        # No scale: a 2″/px rig's.
        (
            {"image_scale": None, "rms_danger": 2.0},
            {"warn": 1, "danger": 2, "scale": None, "judged": True},
        ),
        # The guider's RMS is not in arcseconds, and a 2″/px rig's danger
        # only sizes the bars.
        (
            {"guider_pixel_scale": None, "rms_danger": None},
            {"warn": 1, "danger": 2, "scale": None, "judged": False},
        ),
        # The danger limit is the integration's, not the card's own.
        (
            {"rms_danger": 1.8},
            {"warn": 0.7755, "danger": 1.8, "scale": 1.551, "judged": True},
        ),
    ],
    ids=[
        "captured",
        "wide field",
        "oversampled",
        "no scale",
        "no guide scale",
        "published danger",
    ],
)
def test_guide_rms_limits_follow_the_imaging_scale(
    scales: dict[str, float | None], limits: dict[str, float | bool | None]
) -> None:
    assert _run([["rmsLimits", _scaled(**scales), GUIDER_RMS]]) == [
        pytest.approx(limits)
    ]


@pytest.mark.parametrize(
    ("rms", "axis", "judged", "grade"),
    [
        (1.0, False, True, ""),
        (1.01, False, True, "warn"),
        (2.01, False, True, "danger"),
        # An axis is judged against its 1/√2 share of the total.
        (0.7, True, True, ""),
        (0.71, True, True, "warn"),
        (1.42, True, True, "danger"),
        (None, False, True, ""),
        (2.01, False, False, ""),
    ],
)
def test_guide_rms_grades_against_the_limits(
    rms: float | None, axis: bool, judged: bool, grade: str
) -> None:
    limits = {"warn": 1, "danger": 2, "judged": judged}
    assert _run([["rmsGrade", rms, limits, axis]]) == [grade]


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("<b>Ha</b> & OIII", "&lt;b&gt;Ha&lt;/b&gt; &amp; OIII"),
        ('Ha "7nm"', "Ha &quot;7nm&quot;"),
        ("&lt;", "&amp;lt;"),
        (12.5, "12.5"),
    ],
)
def test_rig_text_is_escaped_for_markup(text: str | float, shown: str) -> None:
    assert _run([["safe", text]]) == [shown]


FRAMES = "sensor.n_i_n_a_last_image_mean_adu"
# `site_configured`'s history, oldest first: three B lights of one target and
# three S lights of NGC 281, then fourteen H lights of it.
HISTORY: list[dict[str, object]] = sorted(
    (
        frame
        for frame in CARD_STATES["site_configured"]["states"][FRAMES]["attributes"][
            "recent_frames"
        ]
        if frame["image_type"] == "LIGHT"
    ),
    key=lambda frame: frame["date"],
)


def _graded(
    light: dict[str, object], lights: list[dict[str, object]]
) -> dict[str, object] | None:
    [graded] = _run([["hfrGrade", light, lights]])
    assert graded is None or isinstance(graded, dict)
    return graded


def _judged(
    light: dict[str, object], lights: list[dict[str, object]]
) -> tuple[object, object] | None:
    """The grade and what set it."""
    graded = _graded(light, lights)
    return None if graded is None else (graded["grade"], graded["why"])


def _hfr(light: dict[str, object], factor: float) -> dict[str, object]:
    hfr = light["hfr"]
    assert isinstance(hfr, float)
    return {**light, "hfr": hfr * factor}


@pytest.mark.parametrize(
    ("factor", "judged"),
    [
        (1.0, ("good", None)),
        pytest.param(1.05, ("good", None), marks=pytest.mark.synthetic),
        pytest.param(1.1, ("", None), marks=pytest.mark.synthetic),
        pytest.param(1.25, ("warn", "soft"), marks=pytest.mark.synthetic),
    ],
)
def test_a_light_is_graded_against_the_lights_before_it_in_its_run(
    factor: float, judged: tuple[str, str | None]
) -> None:
    newest = _hfr(HISTORY[-1], factor)
    assert _judged(newest, [*HISTORY[:-1], newest]) == judged


def test_the_baseline_is_the_median_of_the_ten_lights_before() -> None:
    graded = _graded(HISTORY[-1], HISTORY)
    assert graded is not None
    before = [light["hfr"] for light in HISTORY[-11:-1]]
    assert graded["baseline"] == pytest.approx(statistics.median(before))  # type: ignore[type-var]
    assert graded["count"] == 10


def test_a_light_listed_twice_is_counted_once() -> None:
    graded = _graded(HISTORY[-1], [*HISTORY, *HISTORY])
    assert graded is not None
    assert graded["count"] == 10


def test_a_light_that_has_left_the_list_is_still_graded() -> None:
    assert _judged(HISTORY[-1], HISTORY[:-1]) == ("good", None)


@pytest.mark.synthetic
@pytest.mark.parametrize("scale", [0.4, 3.0])
@pytest.mark.parametrize("factor", [1.0, 1.1, 1.25])
def test_a_grade_does_not_depend_on_the_image_scale(
    scale: float, factor: float
) -> None:
    scaled = [_hfr(light, scale) for light in HISTORY]
    assert _judged(_hfr(scaled[-1], factor), scaled[:-1]) == _judged(
        _hfr(HISTORY[-1], factor), HISTORY[:-1]
    )


def test_a_light_with_two_before_it_in_its_run_is_not_graded() -> None:
    third = [light for light in HISTORY if light["filter"] == "H"][2]
    graded = _graded(third, HISTORY)
    assert graded == {"grade": "", "why": "few", "count": 2}


def _light(
    minute: int,
    hfr: float | None = 1.44,
    *,
    stars: int | None = 4000,
    target: str = "NGC 281",
    filter_name: str = "H",
    exposure: float = 600.0,
) -> dict[str, object]:
    return {
        "date": f"2026-09-05T01:{minute:02d}:00-05:00",
        "target": target,
        "filter": filter_name,
        "exposure": exposure,
        "hfr": hfr,
        "stars": stars,
    }


def _run_of(*runs: tuple[int, dict[str, object]]) -> list[dict[str, object]]:
    """Lights a minute apart: `count` of each `_light` variation in turn."""
    lights: list[dict[str, object]] = []
    for count, variation in runs:
        for _ in range(count):
            lights.append(_light(len(lights), **variation))  # type: ignore[arg-type]
    return lights


SOFT = 1.8


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("before", "judged"),
    [
        (_run_of((2, {}), (5, {"filter_name": "S"})), ("", "few")),
        (_run_of((2, {}), (5, {"exposure": 300.0})), ("", "few")),
        (_run_of((5, {}), (2, {"target": "M 31"}), (2, {})), ("", "few")),
        (_run_of((4, {}), (1, {"hfr": 3.0})), ("warn", "soft")),
        (
            _run_of((3, {"hfr": 1.7}), (15, {"hfr": 1.0}), (10, {"hfr": 1.7})),
            ("", None),
        ),
    ],
    ids=[
        "other filters do not count",
        "other exposures do not count",
        "a target returned to starts its run again",
        "one spoilt light does not move the median",
        "only the newest ten count",
    ],
)
def test_a_run_is_the_lights_since_the_target_changed_of_one_filter_and_exposure(
    before: list[dict[str, object]], judged: tuple[str, str | None]
) -> None:
    light = _light(59, SOFT)
    assert _judged(light, [*before, light]) == judged


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("before", "hfr", "judged"),
    [
        # Graded on whole percent, as printed: 1.05 and 1.15 of 2.0.
        (_run_of((3, {"hfr": 2.0})), 2.1, ("good", None)),
        (_run_of((3, {"hfr": 2.0})), 2.3, ("", None)),
        (_run_of((3, {"hfr": 2.0})), 2.32, ("warn", "soft")),
        # A slow rise: under 15% over the ten before, over 25% since the start.
        (_run_of((3, {"hfr": 2.0}), (10, {"hfr": 2.3})), 2.5, ("", None)),
        (_run_of((3, {"hfr": 2.0}), (10, {"hfr": 2.3})), 2.52, ("warn", "drift")),
    ],
    ids=["5% over", "15% over", "16% over", "25% drift", "26% drift"],
)
def test_a_light_is_soft_over_15_percent_or_drifted_over_25(
    before: list[dict[str, object]], hfr: float, judged: tuple[str, str | None]
) -> None:
    light = _light(59, hfr)
    assert _judged(light, [*before, light]) == judged


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("stars", "judged"),
    [(2000, ("good", None)), (1999, ("", "stars")), (None, ("good", None))],
    ids=["half the stars", "under half", "no star count"],
)
def test_a_sharp_light_with_under_half_the_stars_is_not_called_sharp(
    stars: int | None, judged: tuple[str, str | None]
) -> None:
    light = _light(59, 1.3, stars=stars)
    assert _judged(light, [*_run_of((5, {})), light]) == judged


@pytest.mark.synthetic
def test_lights_after_a_light_do_not_grade_it() -> None:
    light = _light(0, SOFT)
    after = [_light(minute) for minute in range(1, 11)]
    assert _judged(light, [light, *after]) == ("", "few")


def test_a_frame_with_no_hfr_is_not_graded() -> None:
    flat = next(
        frame
        for frame in CARD_STATES["dawn_flats"]["states"][FRAMES]["attributes"][
            "recent_frames"
        ]
        if frame["image_type"] == "FLAT"
    )
    assert _graded(flat, HISTORY) is None


@pytest.mark.parametrize(
    ("state", "has"),
    [
        ("on", True),
        ("Stopped", True),
        ("unknown", False),
        ("unavailable", False),
        (None, False),
    ],
    ids=["on", "Stopped", "unknown", "unavailable", "no row"],
)
def test_a_row_reads_only_with_a_reading(state: str | None, has: bool) -> None:
    """The rule a card's connected check follows unless it says why: `unknown`
    is no more evidence a device answered than `unavailable` is.
    """
    hass = {"states": {} if state is None else {"sensor.x": {"state": state}}}
    assert _run([["reads", hass, "sensor.x"]]) == [has]


@pytest.mark.parametrize(
    ("state", "on"),
    [("Sidereal", True), ("Stopped", False), ("unknown", None)],
)
def test_tracking_is_any_rate_but_stopped(state: str, on: bool | None) -> None:
    hass = {"states": {"select.rate": {"state": state}}}
    assert _run([["trackingOn", hass, "select.rate"]]) == [on]


NOW = 1_700_000_000_000


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [
        (59, "just now"),
        (60, "1 min ago"),
        (59 * 60 + 59, "59 min ago"),
        (90 * 60, "1 h 30 min ago"),
        (2 * 3600 + 59, "2 h ago"),
        (47 * 3600, "1 d ago"),
        (-120, "just now"),
    ],
)
def test_an_age_counts_whole_units_down(seconds: int, shown: str) -> None:
    assert _run([["ago", NOW - seconds * 1000, NOW]]) == [shown]


def test_no_time_has_no_age() -> None:
    assert _run([["ago", None, NOW]]) == [None]


@pytest.mark.parametrize(
    ("link", "badge"),
    [
        ({"lost": False, "stale": False, "since": None}, None),
        ({"lost": True, "stale": False, "since": None}, "N.I.N.A. unreachable"),
        ({"lost": True, "stale": True, "since": None}, "No answer"),
    ],
    ids=["up", "lost with nothing held", "readings held"],
)
def test_a_lost_link_badges_the_card(
    link: dict[str, object], badge: str | None
) -> None:
    assert _run([["linkBadge", link]]) == [badge]


CAMERA_TEMP = "sensor.n_i_n_a_camera_temperature"
SETPOINT = "number.n_i_n_a_camera_target_temperature"
COOLER = "switch.n_i_n_a_camera_cooler"
COOLING = {"temperature": CAMERA_TEMP, "setpoint": SETPOINT, "cooler": COOLER}
COOLING_GRACE = 900
DRIFT_HOLD = 120
# Any instant: every row is stamped relative to it.
SET_AT = datetime.fromisoformat("2026-09-16T03:00:00+00:00")


def _cooling(
    dump: str = "site_configured",
    changed: dict[str, float] | None = None,
    **readings: str,
) -> dict[str, object]:
    """`dump`'s camera rows, each last changed at `SET_AT` or as many minutes
    after it as `changed` says. `readings` moves a row's state, keyed as in
    `COOLING`.
    """
    states = CARD_STATES[dump]["states"]
    rows = {}
    for key, entity_id in COOLING.items():
        minutes = (changed or {}).get(entity_id, 0.0)
        rows[entity_id] = {
            **states[entity_id],
            "last_changed": (SET_AT + timedelta(minutes=minutes)).isoformat(),
        }
        if key in readings:
            rows[entity_id]["state"] = readings[key]
    return {"states": rows}


def _off_setpoint(
    rows: dict[str, object], seen: float | None = 150, minutes: float = 20
) -> dict | None:
    """`offSetpoint` `minutes` after `SET_AT`, of a drift first seen `seen`
    seconds before then, or never.
    """
    now = _ms((SET_AT + timedelta(minutes=minutes)).isoformat())
    since = None if seen is None else now - seen * 1000
    options = {"grace": COOLING_GRACE, "hold": DRIFT_HOLD, "since": since}
    [read] = _run([["offSetpoint", rows, COOLING, options, now]])
    assert read is None or isinstance(read, dict)
    return read


def _moved(rows: dict[str, object], warning: str | None, name: str) -> object:
    return pytest.param(rows, warning, id=name, marks=pytest.mark.synthetic)


# `site_configured` holds −5 °C on a −5 °C setpoint, which its US customary
# twin shows as 23 °F. Every captured cooler holds its setpoint.
@pytest.mark.parametrize(
    ("rows", "warning"),
    [
        pytest.param(_cooling(), None, id="holding"),
        _moved(
            _cooling(temperature="2.0"),
            "Camera 7.0 °C above its setpoint",
            "warm night",
        ),
        _moved(
            _cooling(temperature="-6.5"),
            "Camera 1.5 °C below its setpoint: ambient is colder",
            "colder than its setpoint",
        ),
        _moved(
            _cooling("site_configured_us_customary", temperature="25.0"),
            "Camera 2.0 °F above its setpoint",
            "1.1 °C off, shown in °F",
        ),
        _moved(_cooling(temperature="2.0", cooler="off"), None, "cooler off"),
        _moved(_cooling(temperature="2.0", setpoint="unknown"), None, "no setpoint"),
    ],
)
def test_a_camera_off_its_setpoint_is_named(
    rows: dict[str, object], warning: str | None
) -> None:
    read = _off_setpoint(rows)
    assert (read and read["warning"]) == warning


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("dump", "temperature", "seen", "drifting"),
    [
        ("site_configured", "-4.0", None, False),
        ("site_configured", "-3.9", None, True),
        # A drift seen ends only back within 0.7 °C.
        ("site_configured", "-4.2", None, False),
        ("site_configured", "-4.2", 150, True),
        ("site_configured", "-4.4", 150, False),
        # 0.8 °C, then 1.1 °C.
        ("site_configured_us_customary", "24.5", None, False),
        ("site_configured_us_customary", "25.0", None, True),
    ],
    ids=[
        "a degree off",
        "past a degree",
        "0.8 off, not seen",
        "0.8 off, seen",
        "0.6 off, seen",
        "0.8 off in °F",
        "1.1 off in °F",
    ],
)
def test_a_drift_starts_past_a_degree_and_ends_within_0_7(
    dump: str, temperature: str, seen: float | None, drifting: bool
) -> None:
    rows = _cooling(dump, temperature=temperature)
    assert (_off_setpoint(rows, seen) is not None) == drifting


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("changed", "seen", "left"),
    [
        ({}, 150, 0),
        ({}, None, DRIFT_HOLD),
        ({}, 60, 60),
        ({SETPOINT: 15}, 150, 600),
        ({SETPOINT: 15, COOLER: 18}, 150, 780),
    ],
    ids=[
        "set long ago, held",
        "just seen",
        "seen a minute ago",
        "setpoint just changed",
        "cooler just on",
    ],
)
def test_a_drift_warns_once_held_and_past_the_setpoint_grace(
    changed: dict[str, float], seen: float | None, left: float
) -> None:
    read = _off_setpoint(_cooling(changed=changed, temperature="2.0"), seen)
    assert read is not None
    assert read["left"] == pytest.approx(left)


@pytest.mark.synthetic
@pytest.mark.parametrize("seen", [None, 150])
def test_a_drift_is_dated_from_when_it_was_first_seen(seen: float | None) -> None:
    now = _ms((SET_AT + timedelta(minutes=20)).isoformat())
    read = _off_setpoint(_cooling(temperature="2.0"), seen)
    assert read is not None
    assert read["since"] == now - (seen or 0) * 1000


@pytest.mark.synthetic
def test_off_setpoint_of_unknown_age_is_never_due() -> None:
    rows = {
        entity_id: {**CARD_STATES["site_configured"]["states"][entity_id]}
        for entity_id in COOLING.values()
    }
    rows[CAMERA_TEMP]["state"] = "2.0"
    read = _off_setpoint({"states": rows})
    assert read is not None
    assert read["left"] is None
