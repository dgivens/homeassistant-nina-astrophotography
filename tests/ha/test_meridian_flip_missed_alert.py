"""The missed meridian flip alert, run rather than schema-checked."""

import asyncio
from datetime import timedelta

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)

BLUEPRINT = "meridian_flip_missed_alert.yaml"

RA = "sensor.rig_mount_right_ascension"
SIDEREAL = "sensor.rig_mount_sidereal_time"
SIDE = "sensor.rig_mount_side_of_pier"
TRACKING = "select.rig_mount_tracking_rate"

INPUTS = {
    "right_ascension": RA,
    "sidereal_time": SIDEREAL,
    "side_of_pier": SIDE,
    "mount_tracking": TRACKING,
    "notify_target": ["notify.phone"],
}
MISSED = "🚨 Meridian flip missed"
CLEAR = "✅ Mount clear of the meridian"
STOPPED = "ℹ️ Mount stopped tracking"


async def settle() -> None:
    """Let a run take its next steps.

    Not `async_block_till_done`: a run waiting for the mount to clear is a task
    it would wait on.
    """
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.fixture
def notified(hass: HomeAssistant):
    return async_mock_service(hass, "notify", "send_message")


@pytest.fixture
def later(hass: HomeAssistant, freezer):
    async def _later(minutes: float) -> None:
        freezer.tick(timedelta(minutes=minutes))
        async_fire_time_changed(hass)
        await settle()

    return _later


@pytest.fixture
def point(hass: HomeAssistant):
    """Put the mount `past` minutes of hour angle past the meridian."""

    async def _point(
        past: float, side: str = "pierWest", tracking: bool = True, ra: float = 3.8
    ) -> None:
        hass.states.async_set(RA, str(ra))
        hass.states.async_set(SIDEREAL, str((ra + past / 60) % 24))
        hass.states.async_set(SIDE, side)
        hass.states.async_set(
            TRACKING, "Sidereal" if tracking else "Stopped", {"tracking": tracking}
        )
        await settle()

    return _point


@pytest.fixture
async def watching(installed, point):
    """The blueprint, over a mount tracking 20 minutes short of the meridian."""
    await point(-20)
    await installed(BLUEPRINT, INPUTS)


def titles(notified) -> list[str]:
    return [call.data["title"] for call in notified]


@pytest.mark.parametrize(
    ("position", "alerts"),
    [
        ({"past": 21}, True),
        ({"past": 21, "ra": 23.9}, True),
        ({"past": 19}, False),
        ({"past": 21, "side": "pierEast"}, False),
        ({"past": 21, "tracking": False}, False),
        ({"past": 21, "side": "pierUnknown"}, False),
        ({"past": 21, "side": "unavailable"}, False),
        ({"past": 12 * 60 + 21, "side": "pierEast"}, True),
        ({"past": 12 * 60 + 21, "side": "pierWest"}, False),
        ({"past": 6 * 60, "side": "pierEast"}, False),
        ({"past": -6 * 60}, False),
        ({"past": -30, "side": "pierEast"}, False),
    ],
    ids=[
        "past the limit, unflipped",
        "sidereal time wrapped past 24 h",
        "within the limit",
        "flipped",
        "not tracking",
        "side not reported",
        "mount disconnected",
        "past the lower meridian, unflipped",
        "past the lower meridian, flipped",
        "tracking at home, pier east",
        "tracking at home, pier west",
        "flipped before the meridian",
    ],
)
async def test_only_an_unflipped_mount_past_the_limit_alerts(
    watching, point, later, notified, position: dict, alerts: bool
) -> None:
    await point(**position)
    await later(2)

    assert titles(notified) == ([MISSED] if alerts else [])


async def test_the_limit_is_configurable(installed, point, later, notified) -> None:
    await point(-20)
    await installed(BLUEPRINT, INPUTS | {"limit_minutes": 60})

    await point(59)
    await later(2)
    assert titles(notified) == []

    await point(61)
    await later(2)
    assert titles(notified) == [MISSED]


async def test_a_flip_within_the_minute_stays_quiet(
    watching, point, later, notified
) -> None:
    await point(20)
    await later(0.5)
    await point(21, side="pierEast")
    await later(2)

    assert titles(notified) == []


async def test_the_message_says_how_far_past(watching, point, later, notified) -> None:
    await point(21)
    await later(2)

    assert "21 minutes past the meridian" in notified[0].data["message"]


@pytest.mark.parametrize(
    ("position", "title", "says"),
    [
        ({"past": 30, "side": "pierEast"}, CLEAR, "changed sides and is tracking"),
        ({"past": -60}, CLEAR, "did not flip"),
        ({"past": 30, "tracking": False}, STOPPED, "has not reported a flip"),
        (
            {"past": 30, "side": "pierEast", "tracking": False},
            STOPPED,
            "changed sides and is not tracking",
        ),
        (
            {"past": 30, "side": "pierUnknown", "tracking": False},
            STOPPED,
            "has not reported a flip",
        ),
    ],
    ids=[
        "flipped",
        "slewed back east",
        "stopped",
        "flipped and stopped",
        "stopped with the side lost",
    ],
)
async def test_the_alert_closes_with_what_happened(
    watching, point, later, notified, position: dict, title: str, says: str
) -> None:
    await point(21)
    await later(2)
    await point(**position)
    await later(2)

    assert titles(notified) == [MISSED, title]
    assert says in notified[1].data["message"]


@pytest.mark.parametrize(
    "mid_slew",
    [{"past": -60}, {"past": 21, "tracking": False}],
    ids=["swinging back east", "tracking off"],
)
async def test_a_late_flip_is_not_reported_mid_slew(
    watching, point, later, notified, mid_slew: dict
) -> None:
    await point(21)
    await later(2)
    await point(**mid_slew)
    await later(0.5)
    assert titles(notified) == [MISSED]

    await point(23, side="pierEast")
    await later(2)
    assert titles(notified) == [MISSED, CLEAR]
    assert "changed sides" in notified[1].data["message"]


async def test_a_failed_flip_keeps_the_alert_open(
    watching, point, later, notified
) -> None:
    await point(21)
    await later(2)
    await point(-60)
    await later(0.5)
    await point(23)
    await later(2)
    await point(400)
    await later(2)

    assert titles(notified) == [MISSED]


async def test_an_outage_neither_closes_nor_repeats_the_alert(
    hass: HomeAssistant, watching, point, later, notified
) -> None:
    await point(21)
    await later(2)
    for entity in (RA, SIDEREAL, SIDE, TRACKING):
        hass.states.async_set(entity, "unavailable")
    await later(5)
    await point(30)
    await later(2)

    assert titles(notified) == [MISSED]


async def test_a_second_overrun_alerts_again(watching, point, later, notified) -> None:
    await point(21)
    await later(2)
    await point(-60)
    await later(2)
    await point(21)
    await later(2)

    assert titles(notified) == [MISSED, CLEAR, MISSED]
