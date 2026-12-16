"""The degraded-frames blueprint, run against the integration's own sensor."""

from datetime import timedelta

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from helpers import clouded_light, dawn_light, state_of

FRAMES_DEGRADED = "binary_sensor.n_i_n_a_frames_degraded"
COOLDOWN = timedelta(minutes=30)

pytestmark = [
    pytest.mark.synthetic,
    pytest.mark.usefixtures("inside_the_dawn_session"),
]


@pytest.fixture
async def sent(hass: HomeAssistant, loaded_entry: MockConfigEntry, installed):
    """The alerts sent by the blueprint with its defaults: every reason, a
    30-minute cooldown.
    """
    calls = async_mock_service(hass, "notify", "send_message")
    await installed(
        "frames_degraded_alert.yaml",
        {"frames_degraded": FRAMES_DEGRADED, "notify_target": ["notify.phone"]},
    )
    return calls


@pytest.fixture
def lights(hass: HomeAssistant, push):
    """Push dawn lights saved at each time, reading as `statistics` say."""

    async def _lights(*saved: str, **statistics: object) -> None:
        for time in saved:
            push(dawn_light(time, **statistics))
        await hass.async_block_till_done()

    return _lights


@pytest.mark.parametrize(
    ("alert_reasons", "alerts"),
    [(["stars_low"], 1), (["background_high", "hfr_high"], 0)],
)
async def test_clouded_lights_alert_only_when_their_reason_is_chosen(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    installed,
    push,
    alert_reasons: list[str],
    alerts: int,
) -> None:
    sent = async_mock_service(hass, "notify", "send_message")
    await installed(
        "frames_degraded_alert.yaml",
        {
            "frames_degraded": FRAMES_DEGRADED,
            "alert_reasons": alert_reasons,
            "notify_target": ["notify.phone"],
        },
    )
    push(clouded_light("04:36:20"))
    push(clouded_light("04:46:40"))
    await hass.async_block_till_done()

    assert len(sent) == alerts


async def test_a_reason_muted_does_not_hide_one_chosen_behind_it(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    installed,
    lights,
    events_complete,
) -> None:
    sent = async_mock_service(hass, "notify", "send_message")
    await installed(
        "frames_degraded_alert.yaml",
        {
            "frames_degraded": FRAMES_DEGRADED,
            "alert_reasons": ["hfr_high"],
            "notify_target": ["notify.phone"],
        },
    )
    await lights("04:36:20", "04:46:40", "04:57:00", Stars=1000, HFR=2.2)

    assert [call.data["title"] for call in sent] == ["🔭 Stars soft"]


async def test_the_alert_names_the_filter_target_and_star_counts(
    hass: HomeAssistant, sent, lights
) -> None:
    await lights("04:36:20", "04:46:40", Stars=1000)

    assert "S lights of NGC 281 have 1000 stars" in sent[0].data["message"]


async def test_the_sky_background_is_given_as_a_ratio(
    hass: HomeAssistant, sent, lights
) -> None:
    await lights("04:36:20", "04:46:40", Median=1500.0)

    assert "a sky 6.0× as bright as at the start" in sent[0].data["message"]


async def test_cloud_coming_and_going_alerts_once_per_cooldown(
    hass: HomeAssistant, sent, lights, freezer
) -> None:
    await lights("04:36:20", "04:46:40", Stars=1000)
    await lights("04:57:00", "05:07:20")
    await lights("05:17:40", "05:28:00", Stars=1000)
    first = len(sent)
    freezer.tick(COOLDOWN)
    await lights("05:38:20", "05:48:40")
    await lights("05:59:00", "06:09:20", Stars=1000)

    assert (first, len(sent)) == (1, 2)


@pytest.mark.parametrize(("wait", "alerts"), [(timedelta(), 1), (COOLDOWN, 2)])
async def test_a_further_reason_alerts_once_the_cooldown_has_passed(
    hass: HomeAssistant, sent, lights, freezer, wait: timedelta, alerts: int
) -> None:
    await lights("04:36:20", "04:46:40", Stars=1000)
    freezer.tick(wait)
    await lights("04:57:00", "05:07:20", Stars=1000, Median=1500.0)

    assert len(sent) == alerts


async def test_n_i_n_a_returning_from_an_outage_does_not_repeat_the_alert(
    hass: HomeAssistant, sent, lights, outage, advance
) -> None:
    await lights("04:36:20", "04:46:40", Stars=1000)
    await outage()
    await advance("imaging")
    await advance("imaging")

    assert (state_of(hass, FRAMES_DEGRADED).state, len(sent)) == ("on", 1)
