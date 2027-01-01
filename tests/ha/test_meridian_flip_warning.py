"""The meridian flip blueprint, run rather than schema-checked."""

import asyncio
from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.nina_astrophotography.const import DOMAIN
from helpers import settle, state_of

BLUEPRINT = "meridian_flip_warning.yaml"
T0 = datetime.fromisoformat("2026-11-22T05:00:00+00:00")

COUNTDOWN = "sensor.rig_mount_time_to_meridian_flip"
TRACKING = "select.rig_mount_tracking_rate"
SIDE = "sensor.rig_mount_side_of_pier"
GUIDER = "sensor.rig_guider_status"
LIGHTS = "sensor.rig_last_image_hfr"
SEQUENCER = "binary_sensor.rig_sequencer_running"
WAITING = "binary_sensor.rig_sequence_waiting"
TARGET = "sensor.rig_sequence_target"
UNSAFE = "binary_sensor.rig_safety_monitor_unsafe"

OLD_INPUTS = {"flip_sensor": COUNTDOWN, "notify_target": ["notify.phone"]}
INPUTS = OLD_INPUTS | {
    "mount_tracking": TRACKING,
    "side_of_pier": SIDE,
    "guider_status": GUIDER,
    "last_image_hfr": LIGHTS,
    "longest_exposure_seconds": 300,
    "grace_minutes": 10,
    "sequencer_running": SEQUENCER,
    "sequence_waiting": WAITING,
    "sequence_target": TARGET,
    "safety_unsafe": UNSAFE,
}

FAR_FROM_A_FLIP = ("300", {"flip_fires_at_minutes": 10})
ON = ("Sidereal", {"tracking": True})
NOT_TRACKING = ("Stopped", {"tracking": False})
EARLIER_LIGHT = {"date": (T0 - timedelta(minutes=5)).isoformat(), "exposure": 300.0}
# A sequence imaging, just before a flip.
RIG = {
    COUNTDOWN: FAR_FROM_A_FLIP,
    TRACKING: ON,
    SIDE: "pierWest",
    GUIDER: "Guiding",
    LIGHTS: ("1.43", {"recent_lights": [EARLIER_LIGHT]}),
    SEQUENCER: ("on", {"area": "targets"}),
    WAITING: "off",
    TARGET: "M 45",
    UNSAFE: "off",
}

VERIFIED = (
    "After the flip: the mount was tracking, the side of pier changed from"
    " pierWest, the guider was guiding, a new light was saved."
)
UNVERIFIED = (
    "N.I.N.A. reports the flip over, but not whether it worked."
    " Not checked: tracking, side of pier, guiding, a new light."
)
CHECK_MOUNT = "Check the mount and the sequence in N.I.N.A."
CHECK_SEQUENCE = "Check the sequence in N.I.N.A."
NO_TRACKING = "The mount is not tracking."
SAME_SIDE = "The side of pier still reads pierWest, as before the flip"
STILL_TRACKING = (
    f"{SAME_SIDE}, and the mount is tracking. It may be tracking toward the pier."
    " Stop the sequence, then park the mount."
)
MOUNT_GONE = f"The mount stopped reporting and may still be tracking. {CHECK_MOUNT}"
STUCK = (
    "The flip has begun and the mount has been tracking for 5 minutes, but the"
    " side of pier still reads pierWest. It may be tracking toward the pier. Stop"
    " the sequence, then park the mount. N.I.N.A. may still be retrying the slew."
)
LATE = "15 minutes after the flip,"


def put(hass: HomeAssistant, changes: dict) -> None:
    """Set each entity to a state, or to a state and its attributes."""
    for entity, state in changes.items():
        value, attributes = state if isinstance(state, tuple) else (state, {})
        hass.states.async_set(entity, value, attributes)


@pytest.fixture
def notified(hass: HomeAssistant):
    return async_mock_service(hass, "notify", "send_message")


@pytest.fixture
def later(hass: HomeAssistant, freezer):
    """Move the clock on in half minutes, letting the run follow each."""

    async def _later(minutes: float) -> None:
        for _ in range(round(minutes * 2)):
            freezer.tick(timedelta(seconds=30))
            async_fire_time_changed(hass)
            await settle()

    return _later


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Rig")
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        "countdown",
        config_entry=entry,
        suggested_object_id="rig_mount_time_to_meridian_flip",
    )
    return entry


@pytest.fixture
def watching(hass: HomeAssistant, installed, entry, freezer):
    """Set the blueprint up over a rig in `RIG` with `changes` applied."""

    async def _set_up(changes: dict | None = None, inputs: dict = INPUTS) -> None:
        freezer.move_to(T0)
        put(hass, RIG | (changes or {}))
        await installed(BLUEPRINT, inputs)

    return _set_up


@pytest.fixture
def fire(hass: HomeAssistant, entry):
    async def _fire(event: str) -> None:
        hass.bus.async_fire(
            f"nina_mount_{event}_flip", {"entry_id": entry.entry_id, "data": {}}
        )
        await settle()

    return _fire


@pytest.fixture
def flip(hass: HomeAssistant, notified, fire, later):
    """A flip that waits eight minutes at the meridian, tracking off, then takes
    two to slew. It leaves the rig flipped, with `outcome` applied. The
    notification that it began is dropped.
    """

    async def _flip(outcome: dict | None = None) -> None:
        await fire("before")
        put(hass, {GUIDER: "Stopped", TRACKING: NOT_TRACKING})
        await later(8)
        put(hass, {TRACKING: ON})
        await later(2)
        put(hass, {SIDE: "pierEast", GUIDER: "Guiding"} | (outcome or {}))
        await fire("after")
        notified.clear()

    return _flip


async def save_light(hass: HomeAssistant) -> None:
    lights = state_of(hass, LIGHTS).attributes["recent_lights"]
    saved = {"date": dt_util.utcnow().isoformat(), "exposure": 300.0}
    put(hass, {LIGHTS: ("1.43", {"recent_lights": [*lights, saved]})})
    await settle()


def messages(notified) -> list[str]:
    return [call.data["message"] for call in notified]


async def test_a_flip_that_passes_every_check_says_what_was_seen(
    hass: HomeAssistant, watching, flip, later, notified
) -> None:
    await watching()
    await flip()
    await later(7)
    quiet = len(notified)

    await save_light(hass)

    assert (quiet, messages(notified)) == (0, [VERIFIED])


@pytest.mark.parametrize(
    ("outcome", "lights", "expected"),
    [
        ({TRACKING: NOT_TRACKING}, True, [f"{NO_TRACKING} {CHECK_MOUNT}"]),
        (
            {SIDE: "pierWest"},
            True,
            [STILL_TRACKING],
        ),
        (
            {SIDE: "pierWest", TRACKING: "unknown"},
            True,
            [
                (
                    f"{SAME_SIDE}. If the mount is tracking, it may be heading for the"
                    " pier. Check it in N.I.N.A."
                )
            ],
        ),
        ({TRACKING: "unavailable"}, True, [MOUNT_GONE]),
        ({SIDE: "unavailable"}, True, [MOUNT_GONE]),
        (
            {GUIDER: "LostLock"},
            True,
            [f"{LATE} the guider reads LostLock, not Guiding. {CHECK_SEQUENCE}"],
        ),
        (
            {GUIDER: "unavailable"},
            True,
            [f"{LATE} the guider stopped reporting. {CHECK_SEQUENCE}"],
        ),
        ({}, False, [f"{LATE} no new light has been saved. {CHECK_SEQUENCE}"]),
        (
            {TRACKING: NOT_TRACKING, SIDE: "pierWest", GUIDER: "Stopped"},
            False,
            [
                f"{NO_TRACKING} {SAME_SIDE}. {CHECK_MOUNT}",
                (
                    f"{LATE} the guider reads Stopped, not Guiding, and no new light"
                    f" has been saved. {CHECK_SEQUENCE}"
                ),
            ],
        ),
    ],
    ids=[
        "tracking off",
        "side of pier unchanged",
        "side of pier unchanged, tracking unknown",
        "tracking gone",
        "side of pier gone",
        "guider lost",
        "guider gone",
        "no light",
        "cancelled",
    ],
)
async def test_each_failed_check_is_named(
    hass: HomeAssistant, watching, flip, later, notified, outcome, lights, expected
) -> None:
    await watching()
    await flip(outcome)
    await later(7)
    if lights:
        await save_light(hass)

    await later(20)

    assert messages(notified) == expected


async def test_a_mount_that_failed_is_reported_within_two_minutes(
    watching, flip, later, notified
) -> None:
    await watching()
    await flip({TRACKING: NOT_TRACKING})

    await later(2)

    assert len(notified) == 1


async def test_a_side_of_pier_read_a_poll_late_passes(
    hass: HomeAssistant, watching, flip, later, notified
) -> None:
    await watching()
    await flip({SIDE: "pierWest"})
    await later(0.5)
    put(hass, {SIDE: "pierEast"})
    await later(7)

    await save_light(hass)

    assert messages(notified) == [VERIFIED]


@pytest.mark.parametrize("dropped", ["during the flip", "during the checks"])
async def test_a_light_sensor_that_stopped_reporting_is_a_failed_check(
    hass: HomeAssistant, watching, flip, later, notified, dropped
) -> None:
    gone = {LIGHTS: "unavailable"}
    await watching()
    await flip(gone if dropped == "during the flip" else None)
    await later(3)
    put(hass, gone)

    await later(20)

    assert messages(notified) == [
        f"{LATE} the last image sensor stopped reporting. {CHECK_SEQUENCE}"
    ]


async def test_an_earlier_light_read_again_after_a_drop_out_is_not_new(
    hass: HomeAssistant, watching, flip, later, notified
) -> None:
    await watching()
    await flip({LIGHTS: "unavailable"})
    await later(3)
    put(hass, {LIGHTS: RIG[LIGHTS]})

    await later(20)

    assert messages(notified) == [
        f"{LATE} no new light has been saved. {CHECK_SEQUENCE}"
    ]


@pytest.mark.parametrize(
    ("before", "outcome", "inputs", "unchecked"),
    [
        ({SIDE: "pierUnknown"}, {}, {}, "side of pier"),
        ({}, {SIDE: "unknown"}, {}, "side of pier"),
        ({GUIDER: "unavailable"}, {GUIDER: "unavailable"}, {}, "guiding"),
        ({}, {GUIDER: "LostLock"}, {"guider_status": []}, "guiding"),
        # N.I.N.A.'s Direct Guider never reads `Guiding`.
        ({GUIDER: "Idle"}, {GUIDER: "Idle"}, {}, "guiding"),
    ],
    ids=[
        "side unknown before",
        "side unknown after",
        "guider never connected",
        "no guider picked",
        "guider with other states",
    ],
)
async def test_a_check_that_cannot_be_made_does_not_wait_or_read_as_all_clear(
    hass: HomeAssistant,
    watching,
    flip,
    later,
    notified,
    before,
    outcome,
    inputs,
    unchecked,
) -> None:
    await watching(before, INPUTS | inputs)
    await flip(outcome)
    await later(7)

    await save_light(hass)

    [sent] = notified
    assert sent.data["title"] == "🔄 Meridian flip over"
    assert sent.data["message"].endswith(f"was saved. Not checked: {unchecked}.")


@pytest.mark.parametrize(
    ("status", "passes"),
    [
        ("Guiding", True),
        ("Locked and Guiding", True),
        ("LostLock", False),
        ("Looping", False),
        ("Selected", False),
        ("Paused", False),
        ("Calibrating", False),
        ("Stopped", False),
    ],
)
async def test_the_guider_passes_only_on_a_guiding_state(
    hass: HomeAssistant, watching, flip, later, notified, status, passes
) -> None:
    await watching()
    await flip({GUIDER: status})
    await later(7)

    await save_light(hass)

    assert messages(notified) == ([VERIFIED] if passes else [])


async def test_guiding_stopped_for_an_autofocus_passes_once_it_resumes(
    hass: HomeAssistant, watching, flip, later, notified
) -> None:
    await watching()
    await flip()
    await later(7)
    put(hass, {GUIDER: "LostLock"})
    await save_light(hass)
    await later(4)
    quiet = len(notified)

    put(hass, {GUIDER: "Guiding"})
    await settle()

    assert (quiet, messages(notified)) == (0, [VERIFIED])


@pytest.mark.parametrize("minutes", [0.5, 7], ids=["at once", "later"])
@pytest.mark.parametrize(
    "change",
    [
        {SEQUENCER: "off"},
        {SEQUENCER: ("on", {"area": "end"})},
        {WAITING: "on"},
        {TARGET: "M 42", SIDE: "pierWest"},
        {UNSAFE: "on"},
    ],
    ids=["stopped", "end area", "waiting", "next target", "unsafe"],
)
async def test_a_rig_with_a_reason_not_to_image_is_not_reported(
    hass: HomeAssistant, watching, flip, later, notified, change, minutes
) -> None:
    """Tracking off and guiding stopped are what these leave behind."""
    await watching()
    await flip()
    await later(minutes)

    put(hass, {TRACKING: NOT_TRACKING, GUIDER: "Stopped"} | change)
    await later(20)

    assert notified == []


async def test_an_automation_with_only_the_old_inputs_says_nothing_was_checked(
    watching, fire, notified
) -> None:
    await watching(inputs=OLD_INPUTS)
    await fire("before")
    notified.clear()

    await fire("after")

    assert messages(notified) == [UNVERIFIED]


async def test_a_flip_whose_start_was_missed_checks_all_but_the_side_of_pier(
    hass: HomeAssistant, watching, fire, later, notified
) -> None:
    """A Home Assistant restart mid-flip loses the run holding the side."""
    await watching()
    await fire("after")
    await later(7)

    await save_light(hass)

    assert messages(notified) == [
        (
            "After the flip: the mount was tracking, the guider was guiding, a new"
            " light was saved. Not checked: side of pier."
        )
    ]


async def test_the_next_warning_is_not_held_up_by_the_checks(
    hass: HomeAssistant, watching, flip, later, notified
) -> None:
    await watching()
    await flip()
    await later(3)

    put(hass, {COUNTDOWN: ("15", {"flip_fires_at_minutes": 10})})
    await settle()

    assert messages(notified) == ["Meridian flip in 5–15 minutes."]


async def test_a_flip_whose_end_never_came_is_not_checked_with_the_next(
    hass: HomeAssistant, watching, fire, flip, later, notified
) -> None:
    await watching()
    await fire("before")
    await later(30)
    await flip()
    await later(7)

    await save_light(hass)

    assert messages(notified) == [VERIFIED]


@pytest.mark.parametrize(
    ("span", "alerts"), [(60, 1), (1200, 0), (None, 0)], ids=["short", "long", "none"]
)
async def test_only_a_wait_as_long_as_the_grace_stops_the_checks(
    hass: HomeAssistant, watching, flip, later, notified, span, alerts
) -> None:
    """A Wait for Time Span can pace a retry loop."""
    await watching()
    await flip()
    await later(3)
    put(hass, {WAITING: ("on", {"span_seconds": span})})

    await later(20)

    assert len(notified) == alerts


async def test_a_second_flip_during_the_first_ones_checks_is_checked(
    hass: HomeAssistant, watching, flip, later, notified
) -> None:
    await watching({SIDE: "pierUnknown"})
    await flip({SIDE: "pierUnknown"})
    await later(3)

    await flip({SIDE: "pierUnknown", TRACKING: NOT_TRACKING})
    await later(2)

    assert f"{NO_TRACKING} {CHECK_MOUNT}" in messages(notified)


async def test_a_mount_tracking_on_its_first_side_alerts_once_during_the_flip(
    hass: HomeAssistant, watching, fire, later, notified
) -> None:
    """Tracking never reads off when the flip has no wait."""
    await watching({UNSAFE: "on"})
    await later(10)
    await fire("before")
    notified.clear()
    await later(4.5)
    quiet = len(notified)

    await later(15)

    assert (quiet, messages(notified)) == (0, [STUCK])


async def test_a_mount_that_changed_sides_does_not_alert_during_the_flip(
    hass: HomeAssistant, watching, fire, later, notified
) -> None:
    """Recentring and an autofocus keep a good flip going after its slew."""
    await watching()
    await fire("before")
    notified.clear()
    await later(3)
    put(hass, {SIDE: "pierEast"})

    await later(15)

    assert notified == []


async def test_the_five_minutes_run_from_when_tracking_last_came_on(
    hass: HomeAssistant, watching, fire, later, notified
) -> None:
    await watching()
    await fire("before")
    notified.clear()
    put(hass, {TRACKING: NOT_TRACKING})
    await later(8)
    put(hass, {TRACKING: ON})
    await later(4.5)
    quiet = len(notified)

    await later(2)

    assert (quiet, messages(notified)) == (0, [STUCK])


@pytest.mark.parametrize("missing", ["mount_tracking", "side_of_pier"])
async def test_the_alert_during_the_flip_needs_both_mount_entities(
    watching, fire, later, notified, missing
) -> None:
    await watching(inputs=INPUTS | {missing: []})
    await fire("before")
    notified.clear()

    await later(20)

    assert notified == []


@pytest.mark.parametrize("ended", [False, True], ids=["during the flip", "as it ends"])
async def test_a_mount_that_changes_sides_after_the_alert_is_reported_at_once(
    hass: HomeAssistant, watching, fire, later, notified, ended
) -> None:
    await watching()
    await fire("before")
    await later(7)
    if ended:
        await fire("after")
    notified.clear()

    put(hass, {SIDE: "pierEast"})
    await settle()

    assert messages(notified) == ["The side of pier now reads pierEast."]


async def test_a_mount_reported_during_the_flip_is_reported_again_after_it(
    watching, fire, later, notified
) -> None:
    await watching()
    await fire("before")
    await later(7)
    notified.clear()
    await fire("after")

    await later(2)

    assert messages(notified) == [STILL_TRACKING]


@pytest.fixture
def failing_push(hass: HomeAssistant):
    """`notify.send_message`, raising or never returning for one title; the
    messages the other titles sent.
    """

    def _register(title: str, how: str) -> list[str]:
        sent: list[str] = []

        async def send(call: ServiceCall) -> None:
            if title not in call.data["title"]:
                sent.append(call.data["message"])
            elif how == "raises":
                raise HomeAssistantError("push refused")
            else:
                await asyncio.Event().wait()

        hass.services.async_register("notify", "send_message", send)
        return sent

    return _register


@pytest.mark.parametrize(
    ("title", "how"),
    [
        ("starting", "raises"),
        ("starting", "hangs"),
        ("has not changed sides", "raises"),
        ("has not changed sides", "hangs"),
        ("check the mount", "raises"),
    ],
)
async def test_a_push_that_fails_does_not_stop_the_checks(
    hass: HomeAssistant, watching, fire, later, failing_push, title, how
) -> None:
    await watching()
    sent = failing_push(title, how)
    await fire("before")
    await later(7)
    put(hass, {GUIDER: "LostLock"})
    await fire("after")

    await later(16)

    assert sent[-1].startswith(f"{LATE} the guider reads LostLock")


async def test_another_rigs_flip_is_not_checked(
    hass: HomeAssistant, watching, fire, later, notified
) -> None:
    await watching()
    await fire("before")
    put(hass, {TRACKING: NOT_TRACKING})
    notified.clear()

    hass.bus.async_fire("nina_mount_after_flip", {"entry_id": "other", "data": {}})
    await later(20)

    assert notified == []
