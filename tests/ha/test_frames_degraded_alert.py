"""The degraded-frames blueprint, run against the integration's own sensor."""

from datetime import timedelta, timezone

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from helpers import dawn_light, state_of

FRAMES_DEGRADED = "binary_sensor.n_i_n_a_frames_degraded"
# The blueprint's default 30-minute cooldown is six lights apart.
EVERY = timedelta(minutes=5)
RIG = timezone(timedelta(hours=-5))

pytestmark = [
    pytest.mark.synthetic,
    pytest.mark.usefixtures("inside_the_dawn_session"),
]


@pytest.fixture
async def alerting(hass: HomeAssistant, loaded_entry: MockConfigEntry, installed):
    """Install the blueprint, with a 30-minute cooldown and every reason unless
    `inputs` say otherwise, and return the alerts it sends.
    """

    async def _alerting(**inputs: object) -> list[ServiceCall]:
        calls = async_mock_service(hass, "notify", "send_message")
        await installed(
            "frames_degraded_alert.yaml",
            {
                "frames_degraded": FRAMES_DEGRADED,
                "notify_target": ["notify.phone"],
                **inputs,
            },
        )
        return calls

    return _alerting


@pytest.fixture
async def sent(alerting):
    """The alerts sent by the blueprint with its defaults."""
    return await alerting()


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


async def test_a_reason_muted_does_not_hide_one_chosen_behind_it(
    alerting, lights, events_complete
) -> None:
    sent = await alerting(alert_reasons=["hfr_high"])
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
    await lights(2, Median=2168.0)

    assert "a sky at least 4.2× as bright as at the start" in sent[0].data["message"]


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
    sent, lights
) -> None:
    await lights(2, Stars=1000)
    await lights(2, Stars=1000, Median=2168.0)
    inside = len(sent)
    await lights(5, Stars=1000, Median=2168.0)
    await lights(1, Stars=1000, Median=2175.0)

    assert (inside, [call.data["title"] for call in sent]) == (
        1,
        ["☁️ Star count down", "🌕 Sky background up"],
    )


async def test_a_reason_confirmed_after_the_alert_for_another_still_alerts(
    sent, lights, events_complete
) -> None:
    """Cloud that softens the stars too: HFR takes one light more to hold, from
    the same first light.
    """
    await lights(7, Stars=1000, HFR=2.2)
    await lights(1, Stars=1000, HFR=2.3)

    assert [call.data["title"] for call in sent] == [
        "☁️ Star count down",
        "🔭 Stars soft",
    ]


async def test_a_reason_held_through_the_cooldown_is_not_repeated(
    hass: HomeAssistant, sent, lights
) -> None:
    await lights(10, Stars=1000)

    assert len(sent) == 1


async def test_the_moon_alerts_once_as_the_plan_returns_to_a_filter(
    sent, lights
) -> None:
    """Filters shot in blocks: the narrowband one reads no brighter between."""
    for _ in range(3):
        await lights(3, Median=2168.0)
        await lights(9, Filter="H")

    assert [call.data["title"] for call in sent] == ["🌕 Sky background up"]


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
    alerting, lights
) -> None:
    await lights(2, Stars=1000)
    sent = await alerting()
    await lights(1, Stars=990)
    await lights(1, Stars=980)

    assert len(sent) == 1
