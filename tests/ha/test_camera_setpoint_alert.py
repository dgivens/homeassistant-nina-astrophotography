"""The camera off its setpoint blueprint, run rather than schema-checked."""

from datetime import timedelta

from homeassistant.components.automation.const import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)

BLUEPRINT = "camera_setpoint_alert.yaml"
TEMPERATURE = "sensor.rig_camera_temperature"
SETPOINT = "number.rig_camera_target_temperature"
COOLER = "switch.rig_camera_cooler"
POWER = "sensor.rig_camera_cooler_power"
SEQUENCER = "binary_sensor.rig_sequencer_running"
IMAGING = "binary_sensor.rig_imaging"

INPUTS = {
    "camera_temperature": TEMPERATURE,
    "camera_target_temperature": SETPOINT,
    "camera_cooler": COOLER,
    "camera_cooler_power": POWER,
    "sequencer_running": SEQUENCER,
    "imaging": IMAGING,
    "notify_target": ["notify.phone"],
}

CELSIUS = {"unit_of_measurement": "°C"}


@pytest.fixture
def notified(hass: HomeAssistant):
    return async_mock_service(hass, "notify", "send_message")


@pytest.fixture
def later(hass: HomeAssistant, freezer):
    """Ten seconds at a time, so each timer runs near its own moment."""

    async def _later(minutes: float) -> None:
        for _ in range(round(minutes * 6)):
            freezer.tick(timedelta(seconds=10))
            async_fire_time_changed(hass)
            await hass.async_block_till_done()

    return _later


async def _set(
    hass: HomeAssistant, entity_id: str, state: str, attributes: dict | None = None
) -> None:
    hass.states.async_set(entity_id, state, attributes)
    await hass.async_block_till_done()


async def _imaging(
    hass: HomeAssistant,
    installed,
    freezer,
    *,
    setpoint: str = "-10.0",
    reading: str | None = None,
    unit: str = "°C",
    restarted: bool = False,
    **inputs: object,
) -> None:
    """Lights being taken with the camera at `reading`, at its setpoint by
    default, every row set an hour ago, or just now as after a restart.
    """
    freezer.move_to("2026-12-15T04:00:00+00:00")
    degrees = {"unit_of_measurement": unit}
    hass.states.async_set(TEMPERATURE, reading or setpoint, degrees)
    hass.states.async_set(SETPOINT, setpoint, degrees)
    hass.states.async_set(COOLER, "on")
    hass.states.async_set(POWER, "62", {"unit_of_measurement": "%"})
    hass.states.async_set(SEQUENCER, "on", {"area": "targets"})
    hass.states.async_set(IMAGING, "on")
    if not restarted:
        freezer.tick(timedelta(hours=1))
    await installed(BLUEPRINT, INPUTS | inputs)


@pytest.fixture
async def imaging(hass: HomeAssistant, installed, freezer):
    await _imaging(hass, installed, freezer)


def _messages(notified) -> list[str]:
    return [call.data["message"] for call in notified]


@pytest.mark.usefixtures("imaging")
@pytest.mark.parametrize(
    ("temperature", "minutes", "alerts"),
    [("-8", 9.5, 0), ("-8", 10.5, 1), ("-12", 10.5, 1)],
)
async def test_a_camera_off_its_setpoint_alerts_once_the_drift_has_lasted(
    hass: HomeAssistant, notified, later, temperature: str, minutes: float, alerts: int
) -> None:
    await _set(hass, TEMPERATURE, temperature, CELSIUS)

    await later(minutes)

    assert len(notified) == alerts


@pytest.mark.usefixtures("imaging")
@pytest.mark.parametrize(
    "temperature",
    ["-9", "-8.5", "-11.5"],
    ids=["a whole-degree step", "the limit", "the limit below"],
)
async def test_a_camera_at_or_inside_the_limit_never_alerts(
    hass: HomeAssistant, notified, later, temperature: str
) -> None:
    await _set(hass, TEMPERATURE, temperature, CELSIUS)

    await later(30)

    assert notified == []


@pytest.mark.usefixtures("imaging")
async def test_a_saturated_cooler_holding_its_setpoint_does_not_alert(
    hass: HomeAssistant, notified, later
) -> None:
    await _set(hass, POWER, "100", {"unit_of_measurement": "%"})

    await later(30)

    assert notified == []


@pytest.mark.usefixtures("imaging")
async def test_a_reading_back_inside_the_limit_starts_the_count_again(
    hass: HomeAssistant, notified, later
) -> None:
    await _set(hass, TEMPERATURE, "-8", CELSIUS)
    await later(8)
    await _set(hass, TEMPERATURE, "-9", CELSIUS)
    await _set(hass, TEMPERATURE, "-8", CELSIUS)

    await later(8)

    assert notified == []


@pytest.mark.usefixtures("imaging")
@pytest.mark.parametrize(
    ("entity_id", "state", "attributes"),
    [
        (COOLER, "off", None),
        (SEQUENCER, "off", {"area": None}),
        (SEQUENCER, "on", {"area": "start"}),
        (SEQUENCER, "on", {"area": "end"}),
        (IMAGING, "off", None),
        (TEMPERATURE, "unknown", CELSIUS),
    ],
    ids=[
        "cooler off",
        "sequence stopped",
        "start area",
        "end area",
        "not imaging",
        "no temperature",
    ],
)
async def test_a_drift_while_a_gate_is_shut_does_not_alert(
    hass: HomeAssistant,
    notified,
    later,
    entity_id: str,
    state: str,
    attributes: dict | None,
) -> None:
    await _set(hass, TEMPERATURE, "-4", CELSIUS)
    await _set(hass, entity_id, state, attributes)

    await later(30)

    assert notified == []


@pytest.mark.usefixtures("imaging")
@pytest.mark.parametrize(("minutes", "alerts"), [(14, 0), (16, 1)])
@pytest.mark.parametrize(
    "changes",
    [
        [(SETPOINT, "-20.0", CELSIUS)],
        [(COOLER, "off", None), (TEMPERATURE, "-4", CELSIUS), (COOLER, "on", None)],
    ],
    ids=["setpoint moved", "cooler turned on"],
)
async def test_a_new_setpoint_is_given_the_cooling_time(
    hass: HomeAssistant,
    notified,
    later,
    changes: list[tuple[str, str, dict | None]],
    minutes: float,
    alerts: int,
) -> None:
    for entity_id, state, attributes in changes:
        await _set(hass, entity_id, state, attributes)

    await later(minutes)

    assert len(notified) == alerts


@pytest.mark.usefixtures("imaging")
async def test_a_camera_reaching_a_new_setpoint_in_the_cooling_time_does_not_alert(
    hass: HomeAssistant, notified, later
) -> None:
    await _set(hass, SETPOINT, "-20.0", CELSIUS)
    for reading in ("-13", "-16", "-18", "-19", "-20"):
        await later(2.5)
        await _set(hass, TEMPERATURE, reading, CELSIUS)

    await later(30)

    assert notified == []


@pytest.mark.usefixtures("imaging")
async def test_a_drift_found_again_inside_the_cooldown_does_not_alert_again(
    hass: HomeAssistant, notified, later
) -> None:
    await _set(hass, TEMPERATURE, "-8", CELSIUS)
    await later(11)
    await _set(hass, TEMPERATURE, "-10", CELSIUS)
    await later(1)
    await _set(hass, TEMPERATURE, "-8", CELSIUS)

    await later(11)

    assert len(notified) == 1


@pytest.mark.parametrize(
    ("unit", "setpoint", "temperature", "alerts"),
    [
        ("°F", "14.0", "17.6", 1),
        ("°F", "14.0", "16.5", 0),
        ("K", "263.15", "265.15", 1),
        ("K", "263.15", "264.55", 0),
    ],
    ids=["2 °C in °F", "1.4 °C in °F", "2 °C in K", "1.4 °C in K"],
)
async def test_the_limit_is_in_celsius_whatever_the_unit(
    hass: HomeAssistant,
    installed,
    freezer,
    notified,
    later,
    unit: str,
    setpoint: str,
    temperature: str,
    alerts: int,
) -> None:
    await _imaging(hass, installed, freezer, setpoint=setpoint, unit=unit)
    await _set(hass, TEMPERATURE, temperature, {"unit_of_measurement": unit})

    await later(11)

    assert len(notified) == alerts


@pytest.mark.usefixtures("imaging")
@pytest.mark.parametrize(
    ("temperature", "power", "message"),
    [
        (
            "-4.0",
            "100",
            (
                "The camera reads -4.0 °C, 6.0 °C above its -10.0 °C setpoint, with"
                " the cooler at 100%: it cannot cool that far tonight. Darks taken"
                " at the setpoint won't match these lights."
            ),
        ),
        (
            "-8.0",
            "71.4",
            (
                "The camera reads -8.0 °C, 2.0 °C above its -10.0 °C setpoint, with"
                " the cooler at 71%. Darks taken at the setpoint won't match these"
                " lights."
            ),
        ),
        (
            "-13.0",
            "0",
            (
                "The camera reads -13.0 °C, 3.0 °C below its -10.0 °C setpoint: the"
                " air is colder than the setpoint, and a cooler only cools. Darks"
                " taken at the setpoint won't match these lights."
            ),
        ),
        (
            "-13.0",
            "40",
            (
                "The camera reads -13.0 °C, 3.0 °C below its -10.0 °C setpoint, with"
                " the cooler at 40%. Darks taken at the setpoint won't match these"
                " lights."
            ),
        ),
    ],
    ids=["saturated", "above", "below, cooler idle", "below, cooler working"],
)
async def test_the_alert_says_how_far_off_and_why(
    hass: HomeAssistant, notified, later, temperature: str, power: str, message: str
) -> None:
    await _set(hass, POWER, power, {"unit_of_measurement": "%"})
    await _set(hass, TEMPERATURE, temperature, CELSIUS)

    await later(11)

    assert _messages(notified) == [message]


async def test_a_drift_under_way_at_a_restart_is_counted_again(
    hass: HomeAssistant, installed, freezer, notified, later
) -> None:
    """A template trigger arms only on a false first render, which the cooling
    time gives even when it is shorter than the drift time.
    """
    await _imaging(
        hass, installed, freezer, reading="-4", restarted=True, cooling_minutes=5
    )

    await later(12)

    assert len(notified) == 1


@pytest.mark.usefixtures("imaging")
async def test_running_it_by_hand_at_the_setpoint_sends_the_readings(
    hass: HomeAssistant, notified
) -> None:
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {"entity_id": hass.states.async_entity_ids(AUTOMATION_DOMAIN)},
        blocking=True,
    )

    assert _messages(notified) == [
        "The camera reads -10.0 °C against its -10.0 °C setpoint."
    ]
