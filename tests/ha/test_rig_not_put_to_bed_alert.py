"""The put-to-bed check, run rather than schema-checked."""

import asyncio
from datetime import datetime, timedelta

from astral import LocationInfo, SunDirection
from astral.sun import time_at_elevation
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)

BLUEPRINT = "rig_not_put_to_bed_alert.yaml"
# 01:00 in San Diego, Home Assistant's test location: hours from dawn.
T0 = datetime.fromisoformat("2026-09-17T08:00:00+00:00")
SAN_DIEGO = (32.87336, -117.22743)
# An hour and more east of San Diego, so its dawn comes well before.
HOSTED = (31.5, -99.4)

SEQUENCER = "binary_sensor.rig_sequencer_running"
TRACKING = "select.rig_mount_tracking_rate"
PARKED = "binary_sensor.rig_mount_at_park"
HOME = "binary_sensor.rig_mount_at_home"
GUIDER = "switch.rig_guider"
COOLER = "switch.rig_camera_cooler"
SHUTTER = "sensor.rig_dome_shutter_status"
LATITUDE = "sensor.rig_site_latitude"
LONGITUDE = "sensor.rig_site_longitude"

INPUTS = {
    "sequencer_running": SEQUENCER,
    "mount_tracking": TRACKING,
    "mount_at_park": PARKED,
    "guider": GUIDER,
    "camera_cooler": COOLER,
    "dome_shutter": SHUTTER,
    "notify_target": ["notify.phone"],
}
# A rig mid-sequence that its End area has already put to bed.
PUT_TO_BED = {
    SEQUENCER: "on",
    TRACKING: "Stopped",
    PARKED: "on",
    HOME: "off",
    GUIDER: "off",
    COOLER: "off",
    SHUTTER: "closed",
}


async def settle() -> None:
    """Let a run take its next steps.

    Not `async_block_till_done`: a run waiting out the time after a stop is a
    task it would wait on.
    """
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.fixture
def notified(hass: HomeAssistant):
    return async_mock_service(hass, "notify", "send_message")


@pytest.fixture
def later(hass: HomeAssistant, freezer):
    """Move the clock on and let the run take its next steps."""

    async def _later(minutes: float) -> None:
        freezer.tick(timedelta(minutes=minutes))
        async_fire_time_changed(hass)
        await settle()

    return _later


@pytest.fixture
def watching(hass: HomeAssistant, installed, freezer):
    """Set the blueprint up over a rig whose states are `PUT_TO_BED` with
    `changes` applied, and whose inputs are `INPUTS` with `overrides`. A
    change is a state, or a state and its attributes.
    """

    async def _set_up(changes: dict | None = None, **overrides) -> None:
        freezer.move_to(T0)
        for entity, state in (PUT_TO_BED | (changes or {})).items():
            state, attributes = state if isinstance(state, tuple) else (state, {})
            hass.states.async_set(entity, state, attributes)
        await installed(BLUEPRINT, INPUTS | overrides)

    return _set_up


async def stop(hass: HomeAssistant) -> None:
    hass.states.async_set(SEQUENCER, "off")
    await settle()


@pytest.mark.parametrize(
    ("changes", "overrides", "alerts"),
    [
        ({}, {}, False),
        ({TRACKING: "Sidereal", PARKED: "off"}, {}, True),
        ({TRACKING: "Sidereal", PARKED: "off"}, {"check_tracking": False}, True),
        ({TRACKING: "Sidereal"}, {}, True),
        ({TRACKING: "Sidereal"}, {"check_parked": False}, False),
        ({TRACKING: "unavailable"}, {}, False),
        ({TRACKING: ("unknown", {"tracking": True})}, {"mount_at_park": []}, True),
        ({TRACKING: ("Sidereal", {"tracking": False})}, {"mount_at_park": []}, False),
        ({PARKED: "off"}, {}, True),
        ({PARKED: "off"}, {"check_parked": False}, False),
        ({GUIDER: "on"}, {}, True),
        ({GUIDER: "on"}, {"check_guiding": False}, False),
        ({GUIDER: "unavailable"}, {}, False),
        ({COOLER: "on"}, {}, True),
        ({COOLER: "on"}, {"check_cooler": False}, False),
        ({SHUTTER: "open"}, {}, True),
        ({SHUTTER: "error"}, {}, True),
        ({SHUTTER: "open"}, {"check_dome": False}, False),
        ({COOLER: "on"}, {"camera_cooler": []}, False),
    ],
    ids=[
        "put to bed",
        "tracking",
        "tracking check off, still not parked",
        "tracking at park",
        "tracking at park, park check off",
        "mount disconnected",
        "tracking at a rate outside the options",
        "rate reported while not tracking",
        "not parked",
        "not parked, check off",
        "guider running",
        "guider running, check off",
        "guider disconnected",
        "cooler on",
        "cooler on, check off",
        "shutter open",
        "shutter in error",
        "shutter open, check off",
        "cooler on, no cooler picked",
    ],
)
async def test_each_check_reports_what_was_left_running(
    hass: HomeAssistant,
    watching,
    notified,
    later,
    changes: dict,
    overrides: dict,
    alerts: bool,
) -> None:
    await watching(changes, **overrides)
    await stop(hass)

    await later(11)

    assert bool(notified) is alerts


@pytest.mark.parametrize(
    ("changes", "title"),
    [
        ({TRACKING: "Sidereal", PARKED: "off"}, "🚨 Mount still tracking"),
        ({PARKED: "off"}, "🛏️ Rig not put to bed"),
        ({TRACKING: "Sidereal"}, "🛏️ Rig not put to bed"),
        ({GUIDER: "on"}, "🛏️ Rig not put to bed"),
    ],
    ids=["tracking", "not parked", "tracking at park", "guider running"],
)
async def test_only_a_mount_still_tracking_raises_the_alarm(
    hass: HomeAssistant, watching, notified, later, changes: dict, title: str
) -> None:
    await watching(changes)
    await stop(hass)

    await later(11)

    assert notified[0].data["title"] == title


@pytest.mark.parametrize(
    ("rest", "parked", "home", "finding"),
    [
        ("either", "on", "off", None),
        ("either", "off", "on", None),
        ("either", "off", "off", "The mount is neither parked nor at home."),
        ("park", "off", "on", "The mount is not parked."),
        ("home", "off", "on", None),
        ("home", "on", "off", "The mount is not at home."),
        ("either", "unavailable", "unavailable", None),
    ],
)
async def test_the_mount_rests_where_the_choice_says(
    hass: HomeAssistant,
    watching,
    notified,
    later,
    rest: str,
    parked: str,
    home: str,
    finding: str | None,
) -> None:
    await watching({PARKED: parked, HOME: home}, mount_at_home=HOME, mount_rest=rest)
    await stop(hass)

    await later(11)

    messages = [call.data["message"] for call in notified]
    assert len(messages) == (finding is not None)
    assert finding is None or finding in messages[0]


async def test_a_mount_tracking_at_home_raises_the_alarm(
    hass: HomeAssistant, watching, notified, later
) -> None:
    await watching(
        {TRACKING: "Sidereal", PARKED: "off", HOME: "on"}, mount_at_home=HOME
    )
    await stop(hass)

    await later(11)

    assert notified[0].data["title"] == "🚨 Mount still tracking"


@pytest.mark.parametrize(("minutes", "alerts"), [(9, 0), (11, 1)])
async def test_the_check_waits_for_the_time_after_the_stop(
    hass: HomeAssistant, watching, notified, later, minutes: float, alerts: int
) -> None:
    await watching({COOLER: "on"})
    await stop(hass)

    await later(minutes)

    assert len(notified) == alerts


async def test_a_sequence_restarted_within_the_time_is_not_checked(
    hass: HomeAssistant, watching, notified, later
) -> None:
    await watching({COOLER: "on"})
    await stop(hass)
    await later(5)
    hass.states.async_set(SEQUENCER, "on")

    await later(10)

    assert not notified


async def test_an_outage_during_the_wait_does_not_lose_the_check(
    hass: HomeAssistant, watching, notified, later
) -> None:
    await watching({COOLER: "on"})
    await stop(hass)
    await later(5)
    hass.states.async_set(SEQUENCER, "unavailable")
    await later(1)
    hass.states.async_set(SEQUENCER, "off")

    await later(5)

    assert len(notified) == 1


async def at_dawn(hass: HomeAssistant, freezer, site, minutes: float) -> None:
    """Move the clock to `minutes` past civil dawn at `site`, the default."""
    observer = LocationInfo(latitude=site[0], longitude=site[1]).observer
    dawn = time_at_elevation(observer, -6, T0.date(), SunDirection.RISING)
    freezer.move_to(dawn + timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await settle()


@pytest.fixture
async def at_home(hass: HomeAssistant):
    hass.config.latitude, hass.config.longitude = SAN_DIEGO
    assert await async_setup_component(hass, "zone", {})


@pytest.mark.usefixtures("at_home")
@pytest.mark.parametrize(
    ("sequencer", "minutes", "alerts"),
    [("off", -3, False), ("off", 3, True), ("on", 3, False)],
    ids=["before dawn", "at dawn", "sequence still running"],
)
async def test_dawn_checks_a_stopped_rig(
    hass: HomeAssistant,
    watching,
    notified,
    freezer,
    sequencer: str,
    minutes: float,
    alerts: bool,
) -> None:
    await watching({SEQUENCER: sequencer, COOLER: "on"})

    await at_dawn(hass, freezer, SAN_DIEGO, minutes)

    assert bool(notified) is alerts


@pytest.mark.usefixtures("at_home")
async def test_dawn_check_can_be_turned_off(
    hass: HomeAssistant, watching, notified, freezer
) -> None:
    await watching({SEQUENCER: "off", COOLER: "on"}, check_at_dawn=False)

    await at_dawn(hass, freezer, SAN_DIEGO, 3)

    assert not notified


@pytest.mark.usefixtures("at_home")
@pytest.mark.parametrize(
    ("site", "alerts"),
    [({}, False), ({"site_latitude": LATITUDE, "site_longitude": LONGITUDE}, True)],
    ids=["home's location", "rig's site"],
)
async def test_dawn_is_at_the_rig_when_its_site_is_wired(
    hass: HomeAssistant, watching, notified, freezer, site: dict, alerts: bool
) -> None:
    hass.states.async_set(LATITUDE, str(HOSTED[0]))
    hass.states.async_set(LONGITUDE, str(HOSTED[1]))
    await watching({SEQUENCER: "off", COOLER: "on"}, **site)

    await at_dawn(hass, freezer, HOSTED, 3)

    assert bool(notified) is alerts


@pytest.mark.usefixtures("at_home")
async def test_a_stop_just_before_dawn_is_reported_once(
    hass: HomeAssistant, watching, notified, freezer, later
) -> None:
    await watching({COOLER: "on"})
    await at_dawn(hass, freezer, SAN_DIEGO, -5)
    await stop(hass)

    await at_dawn(hass, freezer, SAN_DIEGO, 3)
    await later(5)

    assert len(notified) == 1


@pytest.mark.usefixtures("at_home")
async def test_a_site_that_reads_no_number_falls_back_to_home(
    hass: HomeAssistant, watching, notified, freezer
) -> None:
    hass.states.async_set(LATITUDE, "unknown")
    hass.states.async_set(LONGITUDE, "unknown")
    await watching(
        {SEQUENCER: "off", COOLER: "on"},
        site_latitude=LATITUDE,
        site_longitude=LONGITUDE,
    )

    await at_dawn(hass, freezer, SAN_DIEGO, 3)

    assert notified
