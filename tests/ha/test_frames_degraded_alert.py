"""The degraded-frames blueprint, run against the integration's own sensor."""

from datetime import timedelta, timezone

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from helpers import clouded_light, dawn_light, state_of

FRAMES_DEGRADED = "binary_sensor.n_i_n_a_frames_degraded"
# The blueprint's default 30-minute cooldown is six lights apart.
EVERY = timedelta(minutes=5)
RIG = timezone(timedelta(hours=-5))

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
def lights(hass: HomeAssistant, push, freezer):
    """Push `count` dawn lights, each saved now and `EVERY` apart, reading
    as `statistics` say.
    """

    async def _lights(count: int, **statistics: object) -> None:
        for _ in range(count):
            saved = dt_util.now(RIG).strftime("%H:%M:%S")
            push(dawn_light(saved, **statistics))
            await hass.async_block_till_done()
            freezer.tick(EVERY)
            async_fire_time_changed(hass)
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
    await lights(3, Stars=1000, HFR=2.2)

    assert [call.data["title"] for call in sent] == ["🔭 Stars soft"]


async def test_the_alert_names_the_filter_target_and_star_counts(
    hass: HomeAssistant, sent, lights
) -> None:
    await lights(2, Stars=1000)

    assert "S lights of NGC 281 have 1000 stars" in sent[0].data["message"]


async def test_the_sky_background_is_given_as_a_ratio(
    hass: HomeAssistant, sent, lights
) -> None:
    await lights(2, Median=1500.0)

    assert "a sky 6.0× as bright as at the start" in sent[0].data["message"]


async def test_cloud_coming_and_going_alerts_once_per_cooldown(
    hass: HomeAssistant, sent, lights
) -> None:
    await lights(2, Stars=1000)
    await lights(2)
    await lights(2, Stars=1000)
    first = len(sent)
    await lights(3)
    await lights(2, Stars=1000)

    assert (first, len(sent)) == (1, 2)


async def test_a_reason_begun_inside_the_cooldown_alerts_once_it_ends(
    hass: HomeAssistant, sent, lights, freezer
) -> None:
    """Even with no light after it: a clouded-out sequence may stop."""
    await lights(2, Stars=1000)
    await lights(2, Stars=1000, Median=1500.0)
    inside = len(sent)
    freezer.tick(timedelta(minutes=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert (inside, [call.data["title"] for call in sent]) == (
        1,
        ["☁️ Star count down", "🌕 Sky background up"],
    )


async def test_a_reason_held_through_the_cooldown_is_not_repeated(
    hass: HomeAssistant, sent, lights
) -> None:
    await lights(10, Stars=1000)

    assert len(sent) == 1


async def test_n_i_n_a_returning_from_an_outage_does_not_repeat_the_alert(
    hass: HomeAssistant, sent, lights, outage, advance
) -> None:
    await lights(2, Stars=1000)
    await outage()
    await advance("imaging")
    await advance("imaging")
    await lights(1, Stars=1000)

    assert (state_of(hass, FRAMES_DEGRADED).state, len(sent)) == ("on", 1)


async def test_cloud_on_the_next_target_alerts_once_the_first_cloud_has_cleared(
    hass: HomeAssistant, sent, lights
) -> None:
    await lights(2, Stars=1000)
    await lights(6, TargetName="IC 1396")
    await lights(2, TargetName="IC 1396", Stars=1000)

    assert [call.data["title"] for call in sent] == ["☁️ Star count down"] * 2


async def test_set_up_while_a_reason_holds_it_alerts_on_it_once(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, installed, lights
) -> None:
    await lights(2, Stars=1000)
    sent = async_mock_service(hass, "notify", "send_message")
    await installed(
        "frames_degraded_alert.yaml",
        {"frames_degraded": FRAMES_DEGRADED, "notify_target": ["notify.phone"]},
    )
    await lights(2, Stars=1000)

    assert len(sent) == 1
