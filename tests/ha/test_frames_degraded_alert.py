"""The degraded-frames blueprint, run against the integration's own sensor."""

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from helpers import clouded_light

FRAMES_DEGRADED = "binary_sensor.n_i_n_a_frames_degraded"

pytestmark = [
    pytest.mark.synthetic,
    pytest.mark.usefixtures("inside_the_dawn_session"),
]


@pytest.mark.parametrize(
    ("reasons", "alerts"), [(["stars_low"], 1), (["background_high", "hfr_high"], 0)]
)
async def test_clouded_lights_alert_only_when_their_reason_is_chosen(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    installed,
    push,
    reasons: list[str],
    alerts: int,
) -> None:
    sent = async_mock_service(hass, "notify", "send_message")
    await installed(
        "frames_degraded_alert.yaml",
        {
            "frames_degraded": FRAMES_DEGRADED,
            "reasons": reasons,
            "notify_target": ["notify.phone"],
        },
    )
    push(clouded_light("04:36:20"))
    push(clouded_light("04:46:40"))
    await hass.async_block_till_done()

    assert len(sent) == alerts


async def test_the_alert_names_the_filter_target_and_star_counts(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, installed, push
) -> None:
    sent = async_mock_service(hass, "notify", "send_message")
    await installed(
        "frames_degraded_alert.yaml",
        {"frames_degraded": FRAMES_DEGRADED, "notify_target": ["notify.phone"]},
    )
    push(clouded_light("04:36:20"))
    push(clouded_light("04:46:40"))
    await hass.async_block_till_done()

    assert "S lights of NGC 281 have 1000 stars" in sent[0].data["message"]
