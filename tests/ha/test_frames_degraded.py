"""`binary_sensor.frames_degraded`, over the captured night and lights pushed
after it.
"""

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from helpers import clouded_light, dawn_light, state_of

pytestmark = pytest.mark.usefixtures("inside_the_dawn_session")

FRAMES_DEGRADED = "binary_sensor.n_i_n_a_frames_degraded"


async def test_the_captured_night_reads_not_degraded(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    assert state_of(hass, FRAMES_DEGRADED).state == "off"


@pytest.mark.synthetic
async def test_two_clouded_lights_read_degraded_with_their_reason(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, push
) -> None:
    push(clouded_light("04:36:20"))
    push(clouded_light("04:46:40"))
    await hass.async_block_till_done()

    state = state_of(hass, FRAMES_DEGRADED)
    assert (state.state, state.attributes["reason"], state.attributes["filter"]) == (
        "on",
        "stars_low",
        "S",
    )


@pytest.mark.synthetic
async def test_every_reason_that_holds_is_listed_with_its_reading(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, push, events_complete
) -> None:
    for saved in ("04:36:20", "04:46:40", "04:57:00"):
        push(dawn_light(saved, Stars=1000, HFR=2.2))
    await hass.async_block_till_done()

    attributes = state_of(hass, FRAMES_DEGRADED).attributes
    assert attributes["reasons"] == ["stars_low", "hfr_high"]
    assert [d["reason"] for d in attributes["degradations"]] == attributes["reasons"]
