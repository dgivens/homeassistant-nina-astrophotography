"""The guiding quality alert blueprint, run rather than schema-checked."""

import asyncio
from datetime import timedelta

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)

BLUEPRINT = "guiding_alert.yaml"
RMS = "sensor.rig_guider_rms_total"
RA = "sensor.rig_guider_rms_ra"
DEC = "sensor.rig_guider_rms_declination"
STATUS = "sensor.rig_guider_status"
LIGHTS = "sensor.rig_last_image_hfr"
SEQUENCER = "binary_sensor.rig_sequencer_running"

INPUTS = {
    "rms_sensor": RMS,
    "guider_status": STATUS,
    "rms_ra": [RA],
    "rms_dec": [DEC],
    "last_image_hfr": [LIGHTS],
    "sequencer_running": [SEQUENCER],
    "notify_target": ["notify.phone"],
}

# What the RMS total publishes on the reference rig, at 1.551″/px.
JUDGED = {
    "image_scale": 1.551,
    "guider_pixel_scale": 1.65012,
    "rms_early_warning": 1.163,
    "rms_danger": 1.551,
}
NOT_JUDGED = {**JUDGED, "guider_pixel_scale": None} | dict.fromkeys(
    ("rms_early_warning", "rms_danger")
)

EARLY_WARNING = "⚠️ Guiding: early warning"
DANGER = "🚨 Guiding: hurting the subs"
STAR_LOSS = "⚠️ Guide star keeps dropping"
CLEARED = "✅ Guiding cleared"


async def _settle() -> None:
    """Zero-delay yields, never `async_block_till_done`: a run parked in its
    wait for "cleared" never finishes, and under `freezer` a real sleep never
    wakes.
    """
    for _ in range(50):
        await asyncio.sleep(0)


@pytest.fixture
def notified(hass: HomeAssistant):
    return async_mock_service(hass, "notify", "send_message")


@pytest.fixture
def later(hass: HomeAssistant, freezer):
    """A second at a time, so each timer runs at its own moment."""

    async def _later(minutes: float) -> None:
        for _ in range(round(minutes * 60)):
            freezer.tick(timedelta(seconds=1))
            async_fire_time_changed(hass)
            await _settle()

    return _later


async def _guiding(
    hass: HomeAssistant,
    total: str = "0.41",
    ra: str = "0.37",
    dec: str = "0.18",
    attributes: dict = JUDGED,
) -> None:
    hass.states.async_set(RMS, total, attributes)
    hass.states.async_set(RA, ra)
    hass.states.async_set(DEC, dec)
    await _settle()


@pytest.fixture
def guiding(hass: HomeAssistant, installed, freezer):
    """The blueprint over a rig guiding well, set up with `inputs` added."""

    async def _set_up(attributes: dict = JUDGED, **inputs: object) -> None:
        freezer.move_to("2026-11-22T05:00:00+00:00")
        hass.states.async_set(STATUS, "Guiding", {"star_losses_30m": 0})
        hass.states.async_set(SEQUENCER, "on")
        hass.states.async_set(
            LIGHTS, "2.31", {"recent_lights": [{"stars": 412, "hfr": 2.31}]}
        )
        await _guiding(hass, attributes=attributes)
        await installed(BLUEPRINT, INPUTS | inputs)

    return _set_up


def _titles(notified) -> list[str]:
    return [call.data["title"] for call in notified]


@pytest.mark.parametrize(
    ("readings", "hold", "title"),
    [
        ({"total": "1.30", "ra": "1.05", "dec": "0.75"}, 10, EARLY_WARNING),
        ({"total": "1.80", "ra": "1.60", "dec": "0.83"}, 5, DANGER),
        # Past 1/√2 of the danger limit on RA, with the total short of it.
        ({"total": "1.40", "ra": "1.20", "dec": "0.72"}, 5, DANGER),
    ],
    ids=["early warning", "danger", "danger on one axis"],
)
async def test_each_tier_alerts_after_its_hold_and_not_before(
    hass: HomeAssistant, guiding, notified, later, readings, hold: int, title: str
) -> None:
    await guiding()
    await _guiding(hass, **readings)
    await later(hold - 0.1)
    quiet = len(notified)

    await later(0.2)

    assert (quiet, _titles(notified)) == (0, [title])


async def test_unknown_rms_restarts_the_hold(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    """PHD2 reports no RMS outside `Guiding`, as through a lost star."""
    await guiding()
    await _guiding(hass, total="1.80", ra="1.60", dec="0.83")
    await later(4)
    await _guiding(hass, total="unknown", ra="unknown", dec="unknown")
    await _guiding(hass, total="1.80", ra="1.60", dec="0.83")
    await later(4)
    quiet = len(notified)

    await later(1.1)

    assert (quiet, _titles(notified)) == (0, [DANGER])


@pytest.mark.parametrize(
    ("total", "alerts"), [("2.10", [DANGER]), ("1.90", [])], ids=["past", "short"]
)
async def test_a_fixed_danger_limit_applies_where_the_scale_is_not_judged(
    hass: HomeAssistant, guiding, notified, later, total: str, alerts: list[str]
) -> None:
    await guiding(NOT_JUDGED, rms_threshold=2.0, rms_ra=[], rms_dec=[])
    await _guiding(hass, total=total, attributes=NOT_JUDGED)

    await later(5.1)

    assert _titles(notified) == alerts


async def test_rms_not_in_arcseconds_is_not_judged(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(NOT_JUDGED)
    await _guiding(hass, total="5.00", ra="4.00", dec="3.00", attributes=NOT_JUDGED)

    await later(11)

    assert notified == []


async def test_an_early_warning_inside_the_cooldown_is_not_sent(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(cooldown_minutes=30)
    await _guiding(hass, total="1.30", ra="1.05", dec="0.75")
    await later(10.1)
    await _guiding(hass)
    await _guiding(hass, total="1.30", ra="1.05", dec="0.75")

    await later(10.1)

    assert _titles(notified) == [EARLY_WARNING]


async def test_danger_alerts_inside_the_cooldown(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(cooldown_minutes=30)
    await _guiding(hass, total="1.30", ra="1.05", dec="0.75")
    await later(10.1)
    await _guiding(hass, total="1.80", ra="1.60", dec="0.83")

    await later(5.1)

    assert _titles(notified) == [EARLY_WARNING, DANGER]


async def test_danger_names_the_limit_and_the_rms_in_both_units(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding()
    await _guiding(hass, total="1.80", ra="1.60", dec="0.83")

    await later(5.1)

    message = (
        "Guide RMS has been past the danger limit of 1.55″ (1.00 px) for 5"
        " minutes: total 1.80″ (1.16 px), RA 1.60″ (1.03 px), Dec 0.83″"
        " (0.54 px)."
    )
    assert [call.data["message"] for call in notified] == [message]


async def test_repeated_star_losses_alert_with_the_newest_light(
    hass: HomeAssistant, guiding, notified
) -> None:
    await guiding()

    hass.states.async_set(STATUS, "LostLock", {"star_losses_30m": 3})
    await _settle()

    message = (
        "The guide star has been lost 3 times in 30 minutes while guiding."
        " The newest light has 412 stars, HFR 2.31 px."
    )
    sent = [(call.data["title"], call.data["message"]) for call in notified]
    assert sent == [(STAR_LOSS, message)]


async def test_a_cleared_alert_says_so_once_rms_has_stayed_low(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding()
    await _guiding(hass, total="1.30", ra="1.05", dec="0.75")
    await later(10.1)
    await _guiding(hass, total="0.80", ra="0.70", dec="0.39")

    await later(10.1)

    message = (
        "Guide RMS has stayed under 0.93″ for 10 minutes: total 0.80″"
        " (0.52 px), RA 0.70″ (0.45 px), Dec 0.39″ (0.25 px)."
    )
    sent = [(call.data["title"], call.data["message"]) for call in notified]
    assert sent[1:] == [(CLEARED, message)]


async def test_no_cleared_message_once_the_sequence_stops(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding()
    await _guiding(hass, total="1.30", ra="1.05", dec="0.75")
    await later(10.1)
    hass.states.async_set(SEQUENCER, "off")
    await _guiding(hass, total="0.80", ra="0.70", dec="0.39")

    await later(10.1)

    assert _titles(notified) == [EARLY_WARNING]
