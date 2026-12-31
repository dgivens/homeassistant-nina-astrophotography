"""The meridian flip blueprint, run rather than schema-checked."""

import asyncio
from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.nina_astrophotography.const import DOMAIN
from helpers import state_of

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
NOT_TRACKING = ("Stopped", {"tracking": False})
EARLIER_LIGHT = {"date": (T0 - timedelta(minutes=5)).isoformat(), "exposure": 300.0}
# A sequence imaging, just before a flip.
RIG = {
    COUNTDOWN: FAR_FROM_A_FLIP,
    TRACKING: ("Sidereal", {"tracking": True}),
    SIDE: "pierWest",
    GUIDER: "Guiding",
    LIGHTS: ("1.43", {"recent_lights": [EARLIER_LIGHT]}),
    SEQUENCER: ("on", {"area": "targets"}),
    WAITING: "off",
    TARGET: "M 45",
    UNSAFE: "off",
}

VERIFIED = (
    "After the flip the mount was tracking, the side of pier changed from"
    " pierWest, the guider was guiding, a new light was saved."
)
UNVERIFIED = (
    "N.I.N.A. reports the flip over, as it does for one that failed or was"
    " cancelled. Not checked: tracking, side of pier, guiding, a new light."
)
NO_LIGHT = "No new light was saved in the 15 minutes after the flip."


async def settle() -> None:
    """Let a run take its next steps.

    Not `async_block_till_done`: a run waiting is a task it would wait on.
    """
    for _ in range(30):
        await asyncio.sleep(0)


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
    """A flip of ten minutes that leaves the rig flipped, with `outcome`
    applied. The notification that it began is dropped.
    """

    async def _flip(outcome: dict | None = None) -> None:
        await fire("before")
        put(hass, {GUIDER: "Stopped"})
        await later(10)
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
        ({TRACKING: NOT_TRACKING}, True, ["The mount is not tracking."]),
        ({TRACKING: "Stopped"}, True, ["The mount is not tracking."]),
        (
            {SIDE: "pierWest"},
            True,
            ["The side of pier is still pierWest, so the mount may not have flipped."],
        ),
        ({GUIDER: "LostLock"}, True, ["The guider reads LostLock, not Guiding."]),
        ({}, False, [NO_LIGHT]),
        (
            {TRACKING: NOT_TRACKING, SIDE: "pierWest", GUIDER: "Stopped"},
            False,
            [
                (
                    "The mount is not tracking. The side of pier is still pierWest,"
                    " so the mount may not have flipped."
                ),
                f"The guider reads Stopped, not Guiding. {NO_LIGHT}",
            ],
        ),
    ],
    ids=[
        "tracking off",
        "tracking off, no attribute",
        "side of pier unchanged",
        "guider lost",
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


@pytest.mark.parametrize(
    ("before", "outcome", "inputs", "unchecked"),
    [
        ({SIDE: "pierUnknown"}, {}, {}, "side of pier"),
        ({}, {SIDE: "unknown"}, {}, "side of pier"),
        ({}, {GUIDER: "unavailable"}, {}, "guiding"),
        ({}, {GUIDER: "LostLock"}, {"guider_status": []}, "guiding"),
        ({}, {TRACKING: "unavailable"}, {}, "tracking"),
    ],
    ids=[
        "side unknown before",
        "side unknown after",
        "guider disconnected",
        "no guider picked",
        "tracking unreadable",
    ],
)
async def test_a_check_with_nothing_to_read_is_skipped_and_said_to_be(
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
    await later(20)

    [message] = messages(notified)
    assert message.endswith(f"was saved. Not checked: {unchecked}.")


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
    """A wait turns tracking off, and each of them stops guiding."""
    await watching()
    await flip()
    await later(minutes)

    put(hass, {TRACKING: NOT_TRACKING, GUIDER: "Stopped"} | change)
    await later(20)

    assert notified == []


async def test_an_automation_with_only_the_old_inputs_says_nothing_was_checked(
    watching, flip, fire, notified
) -> None:
    await watching(inputs=OLD_INPUTS)
    await fire("before")
    notified.clear()

    await fire("after")

    assert messages(notified) == [UNVERIFIED]


async def test_a_flip_whose_start_was_missed_checks_all_but_the_side_of_pier(
    hass: HomeAssistant, watching, fire, later, notified
) -> None:
    """Home Assistant restarting mid-flip loses the run that held it."""
    await watching()
    await fire("after")
    await later(7)

    await save_light(hass)

    assert messages(notified) == [
        (
            "After the flip the mount was tracking, the guider was guiding, a new"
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


async def test_another_rigs_flip_is_not_checked(
    hass: HomeAssistant, watching, fire, later, notified
) -> None:
    await watching()
    await fire("before")
    notified.clear()

    hass.bus.async_fire("nina_mount_after_flip", {"entry_id": "other", "data": {}})
    await later(20)

    assert notified == []
