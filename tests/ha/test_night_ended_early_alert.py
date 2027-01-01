"""The night-ended-early alert, run rather than schema-checked."""

import asyncio
from datetime import datetime, timedelta
from typing import NamedTuple

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)

BLUEPRINT = "night_ended_early_alert.yaml"
# 01:00 in San Diego, Home Assistant's test location. Its astronomical dawn
# that morning is 05:10 local, 12:10 UTC.
T0 = datetime.fromisoformat("2026-09-17T08:00:00+00:00")
SAN_DIEGO = (32.87336, -117.22743)
# Ten hours east of San Diego, in daylight at `T0`.
HOSTED = (37.5, 30.0)

SEQUENCER = "binary_sensor.rig_sequencer_running"
# The same sensor of the fake rig's own entry.
NINA_SEQUENCER = "binary_sensor.n_i_n_a_sequencer_running"
COUNT = "sensor.rig_session_image_count"
UNSAFE = "binary_sensor.rig_safety_monitor_unsafe"
FROZEN = "binary_sensor.rig_weather_readings_frozen"
LATITUDE = "sensor.rig_site_latitude"
LONGITUDE = "sensor.rig_site_longitude"

INPUTS = {
    "sequencer_running": SEQUENCER,
    "session_image_count": COUNT,
    "safety_unsafe": UNSAFE,
    "weather_frozen": [FROZEN],
    "notify_target": ["notify.phone"],
}


class Cut(NamedTuple):
    """What the sequencer says a N.I.N.A. restart cut short."""

    seen_at: datetime = T0
    area: str = "targets"
    unsafe: bool | None = False


LEFT = "The sequence ended with 4 h 11 min left until dawn."
LOOP_ENDED = (
    "Target Scheduler ended its loop: it found nothing more to image tonight, or"
    " its planner failed (see the N.I.N.A. log)."
)


async def settle() -> None:
    """Let a run take its next steps, without waiting for one in its hold."""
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
def sequencer(hass: HomeAssistant):
    """Publish the sequencer's state and area."""

    async def _publish(
        state: str,
        area: str | None = None,
        *,
        finished: bool | None = None,
        cut: Cut | None = None,
    ) -> None:
        attributes = {"area": area, "scheduler_finished": finished}
        if cut is not None:
            attributes |= {
                "restart_seen_at": cut.seen_at,
                "restart_cut_area": cut.area,
                "restart_cut_unsafe": cut.unsafe,
            }
        hass.states.async_set(
            SEQUENCER, state, {} if state == "unavailable" else attributes
        )
        await settle()

    return _publish


@pytest.fixture
def imaging(hass: HomeAssistant, installed, freezer, sequencer):
    """Set the blueprint up over a rig imaging its targets since an hour
    before `at`, in safe conditions, with `overrides` to its inputs.
    """

    async def _set_up(at: datetime = T0, **overrides) -> None:
        freezer.move_to(at - timedelta(hours=1))
        hass.config.latitude, hass.config.longitude = SAN_DIEGO
        assert await async_setup_component(hass, "zone", {})
        hass.states.async_set(COUNT, "50", {"light_count": 42})
        hass.states.async_set(UNSAFE, "off")
        hass.states.async_set(FROZEN, "off")
        await sequencer("on", "targets")
        await installed(BLUEPRINT, INPUTS | overrides)
        freezer.move_to(at)

    return _set_up


@pytest.mark.parametrize(
    "ending",
    [
        [("on", "end")],
        [("off", None)],
        [("on", "end"), ("off", None)],
        [("on", "end"), ("on", None), ("off", None)],
        [("on", "end"), ("unavailable", None)],
    ],
    ids=[
        "still in its end area",
        "stopped outside it",
        "shut down within the hold",
        "finish event late",
        "N.I.N.A. closed by the shutdown",
    ],
)
async def test_an_ending_is_reported_once(
    imaging, notified, later, sequencer, ending: list[tuple[str, str | None]]
) -> None:
    await imaging()
    for state, area in ending:
        await sequencer(state, area)

    await later(6)

    assert len(notified) == 1


@pytest.mark.parametrize(
    "area", ["end", None], ids=["from the end area", "finish event late"]
)
async def test_the_stop_after_a_long_shutdown_is_not_a_second_ending(
    imaging, notified, later, sequencer, area: str | None
) -> None:
    await imaging()
    await sequencer("on", "end")
    await later(6)
    await sequencer("on", area)
    await sequencer("off")

    await later(6)

    assert len(notified) == 1


@pytest.mark.parametrize(
    "steps",
    [
        [("off", None), ("on", None)],
        [("off", None), ("on", None), ("on", "start")],
        [("on", "end"), ("on", "targets")],
    ],
    ids=["started, area not read yet", "started", "back to its targets"],
)
async def test_a_sequence_back_at_work_within_the_hold_is_not_reported(
    imaging, notified, later, sequencer, steps: list[tuple[str, str | None]]
) -> None:
    await imaging()
    for state, area in steps:
        await sequencer(state, area)
        await later(1)

    await later(6)

    assert not notified


async def test_the_ending_after_a_restart_is_reported(
    imaging, notified, later, sequencer
) -> None:
    await imaging()
    await sequencer("on", "end")
    await later(1)
    await sequencer("on", "targets")
    await later(30)
    await sequencer("on", "end")

    await later(6)

    assert len(notified) == 1


@pytest.mark.parametrize(
    ("ended", "overrides", "alerts"),
    [
        ("2026-09-17T11:00:00+00:00", {}, True),
        ("2026-09-17T11:25:00+00:00", {}, False),
        ("2026-09-17T11:25:00+00:00", {"dawn_margin_minutes": 30}, True),
        ("2026-09-17T20:00:00+00:00", {}, False),
        ("2026-09-18T02:15:00+00:00", {}, False),
        ("2026-09-18T04:00:00+00:00", {}, True),
    ],
    ids=[
        "long before dawn",
        "near dawn",
        "near dawn, shorter margin",
        "midday",
        "dusk",
        "after dusk",
    ],
)
async def test_only_an_ending_in_the_dark_and_far_from_dawn_is_reported(
    imaging, notified, later, sequencer, ended: str, overrides: dict, alerts: bool
) -> None:
    await imaging(datetime.fromisoformat(ended), **overrides)
    await sequencer("off")

    await later(6)

    assert bool(notified) is alerts


@pytest.mark.parametrize(
    ("site", "alerts"),
    [({}, True), ({"site_latitude": LATITUDE, "site_longitude": LONGITUDE}, False)],
    ids=["home's location", "rig's site"],
)
async def test_night_is_at_the_rig_when_its_site_is_wired(
    hass: HomeAssistant, imaging, notified, later, sequencer, site: dict, alerts: bool
) -> None:
    hass.states.async_set(LATITUDE, str(HOSTED[0]))
    hass.states.async_set(LONGITUDE, str(HOSTED[1]))
    await imaging(**site)
    await sequencer("off")

    await later(6)

    assert bool(notified) is alerts


@pytest.mark.parametrize(
    ("ended", "alerts"),
    [("2026-09-18T01:30:00+00:00", True), ("2026-09-17T15:00:00+00:00", False)],
    ids=["evening", "morning"],
)
async def test_target_scheduler_ending_before_dark_is_reported(
    imaging, notified, later, sequencer, ended: str, alerts: bool
) -> None:
    await imaging(datetime.fromisoformat(ended))
    await sequencer("on", "end", finished=True)

    await later(6)

    assert [call.data["message"][:31] for call in notified] == (
        ["The sequence ended before dark."] if alerts else []
    )


async def test_with_no_location_at_all_nothing_is_reported(
    hass: HomeAssistant, imaging, notified, later, sequencer
) -> None:
    await imaging()
    hass.states.async_remove("zone.home")
    await sequencer("off")

    await later(6)

    assert not notified


@pytest.mark.parametrize(
    ("latitude", "ended", "alerts"),
    [
        (65.0, "2026-06-21T08:00:00+00:00", False),
        (85.0, "2026-12-21T20:00:00+00:00", True),
    ],
    ids=["midnight sun", "polar night"],
)
async def test_a_night_without_a_dusk_or_a_dawn(
    hass: HomeAssistant,
    imaging,
    notified,
    later,
    sequencer,
    latitude: float,
    ended: str,
    alerts: bool,
) -> None:
    hass.states.async_set(LATITUDE, str(latitude))
    hass.states.async_set(LONGITUDE, str(SAN_DIEGO[1]))
    await imaging(
        datetime.fromisoformat(ended), site_latitude=LATITUDE, site_longitude=LONGITUDE
    )
    await sequencer("off")

    await later(6)

    assert bool(notified) is alerts


@pytest.mark.parametrize(
    ("unsafe", "frozen", "alerts"),
    [
        (["on"], "off", False),
        (["on", "off"], "off", False),
        (["on"], "on", True),
        (["unknown"], "off", True),
    ],
    ids=["unsafe", "just turned safe", "unsafe on frozen weather", "monitor dropped"],
)
async def test_an_ending_for_the_weather_is_not_reported(
    hass: HomeAssistant,
    imaging,
    notified,
    later,
    sequencer,
    unsafe: list[str],
    frozen: str,
    alerts: bool,
) -> None:
    await imaging()
    hass.states.async_set(FROZEN, frozen)
    for state in unsafe:
        hass.states.async_set(UNSAFE, state)
    await later(1)
    await sequencer("on", "end")

    await later(6)

    assert bool(notified) is alerts


async def test_the_stop_after_an_unsafe_ending_is_not_reported(
    hass: HomeAssistant, imaging, notified, later, sequencer
) -> None:
    """A finish event that arrives late leaves the sensor on with no area."""
    await imaging()
    hass.states.async_set(UNSAFE, "on")
    await sequencer("on", "end")
    hass.states.async_set(UNSAFE, "off")
    await later(10)
    await sequencer("on", None)
    await sequencer("off")

    await later(6)

    assert not notified


async def test_a_roof_closed_by_the_shutdown_does_not_hide_the_ending(
    hass: HomeAssistant, imaging, notified, later, sequencer
) -> None:
    await imaging()
    await sequencer("on", "end")
    await later(2)
    hass.states.async_set(UNSAFE, "on")

    await later(6)

    assert notified


async def test_an_outage_inside_the_end_area_is_not_a_second_ending(
    imaging, notified, later, sequencer
) -> None:
    await imaging()
    await sequencer("on", "end")
    await later(6)
    await sequencer("unavailable")
    await sequencer("on", "end")

    await later(6)

    assert len(notified) == 1


@pytest.mark.parametrize(
    ("finished", "lights", "expected"),
    [
        (None, 42, f"{LEFT} 42 lights were taken this session."),
        (True, 1, f"{LEFT} {LOOP_ENDED} 1 light was taken this session."),
        (
            True,
            0,
            (
                f"{LEFT} {LOOP_ENDED} No lights were taken this session. Check that its"
                " projects and targets are active and can be imaged tonight."
            ),
        ),
        (False, None, LEFT),
    ],
    ids=["neutral", "targets used up", "nothing to image all night", "no count"],
)
async def test_the_message_says_what_is_known(
    hass: HomeAssistant,
    imaging,
    notified,
    later,
    sequencer,
    finished: bool | None,
    lights: int | None,
    expected: str,
) -> None:
    await imaging()
    hass.states.async_set(COUNT, "50", {"light_count": lights})
    await sequencer("on", "end", finished=finished)

    await later(6)

    assert notified[0].data["message"] == expected


@pytest.mark.parametrize("dropped", [False, True], ids=["at once", "after outage"])
@pytest.mark.parametrize("hold", [0, 5], ids=["no hold", "held"])
async def test_a_nina_restart_is_reported_once(
    imaging, notified, later, sequencer, dropped: bool, hold: int
) -> None:
    await imaging(hold_minutes=hold)
    if dropped:
        await sequencer("unavailable")
    await sequencer("off", cut=Cut())

    await later(6)

    assert [call.data["title"] for call in notified] == [
        "🌙 N.I.N.A. restarted before dawn"
    ]


@pytest.mark.parametrize(
    "cut", [Cut(area="end"), None], ids=["in its end area", "nothing running"]
)
async def test_a_restart_that_cut_no_night_short_is_not_reported(
    imaging, notified, later, sequencer, cut: Cut | None
) -> None:
    await imaging()
    await sequencer("unavailable")
    await sequencer("off", cut=cut)

    await later(6)

    assert not notified


async def test_a_sequence_started_again_after_a_nina_restart_is_not_reported(
    imaging, notified, later, sequencer
) -> None:
    await imaging()
    await sequencer("off", cut=Cut())
    await later(2)
    await sequencer("on", cut=Cut())

    await later(6)

    assert not notified


async def test_a_later_outage_does_not_report_the_nina_restart_again(
    imaging, notified, later, sequencer
) -> None:
    await imaging()
    await sequencer("off", cut=Cut())
    await later(6)
    await sequencer("unavailable")
    await later(2)
    await sequencer("off", cut=Cut())

    await later(6)

    assert len(notified) == 1


async def test_a_stop_after_an_earlier_nina_restart_is_an_ordinary_ending(
    imaging, notified, later, sequencer
) -> None:
    await imaging()
    earlier = Cut(seen_at=T0 - timedelta(minutes=30))
    await sequencer("on", "targets", cut=earlier)
    await sequencer("off", cut=earlier)

    await later(6)

    assert [call.data["title"] for call in notified] == [
        "🌙 Sequence ended before dawn"
    ]


async def test_a_nina_restart_near_dawn_is_not_reported(
    imaging, notified, later, sequencer
) -> None:
    ended = datetime.fromisoformat("2026-09-17T11:25:00+00:00")
    await imaging(ended)
    await sequencer("off", cut=Cut(seen_at=ended))

    await later(6)

    assert not notified


async def test_a_nina_restart_while_unsafe_is_reported(
    hass: HomeAssistant, imaging, notified, later, sequencer
) -> None:
    """An unsafe hold keeps the sequence running, so nothing has shut the rig
    down.
    """
    await imaging()
    hass.states.async_set(UNSAFE, "on")
    await sequencer("off", cut=Cut(unsafe=True))

    await later(6)

    assert notified


@pytest.mark.parametrize(
    ("unsafe", "reading"),
    [(True, " The safety monitor last read unsafe."), (False, ""), (None, "")],
    ids=["unsafe", "safe", "no reading"],
)
async def test_the_message_after_a_nina_restart_says_what_to_check(
    imaging, notified, later, sequencer, unsafe: bool | None, reading: str
) -> None:
    await imaging()
    await sequencer("off", cut=Cut(unsafe=unsafe))

    await later(6)

    assert notified[0].data["message"] == (
        f"N.I.N.A. restarted mid-sequence with 4 h 11 min left until dawn.{reading}"
        " The sequence has not started again, and its shutdown steps have probably"
        " not run. The mount may still be tracking and a roof may be open. Check"
        " them and the camera cooler before starting the sequence again."
    )


@pytest.mark.parametrize("long_outage", [False, True], ids=["at once", "after outage"])
async def test_the_rigs_own_restart_is_reported_once(
    hass: HomeAssistant,
    freezer,
    config_entry,
    rig,
    set_up_at,
    advance_to,
    outage,
    installed,
    notified,
    long_outage: bool,
) -> None:
    """With no hold, so an ordinary ending could not hide behind this run."""
    freezer.move_to("2026-09-05T07:00:00+00:00")
    hass.config.latitude, hass.config.longitude = SAN_DIEGO
    assert await async_setup_component(hass, "zone", {})
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    await installed(
        BLUEPRINT,
        {
            "sequencer_running": NINA_SEQUENCER,
            "notify_target": ["notify.phone"],
            "hold_minutes": 0,
        },
    )
    if long_outage:
        await outage()

    await advance_to("nina_restarted")

    assert [call.data["title"] for call in notified] == [
        "🌙 N.I.N.A. restarted before dawn"
    ]
