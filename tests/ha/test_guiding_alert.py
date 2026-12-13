"""The guiding quality alert blueprint, run rather than schema-checked."""

import asyncio
from datetime import timedelta
import re

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.nina_astrophotography.blueprint_sync import SHIPPED_DIR
from custom_components.nina_astrophotography.const import DOMAIN
from helpers import state_of

BLUEPRINT = "guiding_alert.yaml"
RMS = "sensor.rig_guider_rms_total"
STATUS = "sensor.rig_guider_status"

INPUTS = {
    "rms_sensor": RMS,
    "guider_status": STATUS,
    "notify_target": ["notify.phone"],
}

# What the RMS total publishes on the reference rig, at 1.551″/px.
JUDGED = {
    "image_scale": 1.551,
    "guider_pixel_scale": 1.65012,
    "rms_early_warning": 1.163,
    "rms_danger": 1.551,
}
# A guide star running away, with a window whose 2x floor would hold danger
# for 10 minutes.
RUNNING_AWAY = JUDGED | {"window_s": 300.0, "runaway": True}
NOT_JUDGED = {
    "image_scale": 1.551,
    "guider_pixel_scale": None,
    "rms_early_warning": None,
    "rms_danger": None,
}

# Past the early warning, short of danger on the total and on each axis.
WARNING = ("1.30", "1.05", "0.75")
DANGER_READINGS = ("1.80", "1.60", "0.83")
# Past 1/√2 of the danger limit on RA, with the total short of it.
RA_DANGER = ("1.40", "1.20", "0.72")
GOOD = ("0.41", "0.37", "0.18")
# Under 0.9 of the early warning.
SETTLED = ("0.95", "0.85", "0.42")

EARLY_WARNING = "⚠️ Guiding: early warning"
DANGER = "🚨 Guiding: hurting the subs"
RUNAWAY = "🚨 Guide star running away"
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
    """A step at a time, so each timer runs at its own moment."""

    async def _later(minutes: float, step: int = 1) -> None:
        for _ in range(round(minutes * 60 / step)):
            freezer.tick(timedelta(seconds=step))
            async_fire_time_changed(hass)
            await _settle()

    return _later


async def _readings(
    hass: HomeAssistant,
    readings: tuple[str, str, str] = GOOD,
    attributes: dict = JUDGED,
) -> None:
    """The total as the state, and the axes as its attributes."""
    total, ra, dec = readings
    axes = {
        "rms_ra": None if ra == "unknown" else float(ra),
        "rms_dec": None if dec == "unknown" else float(dec),
    }
    hass.states.async_set(RMS, total, {**attributes, **axes})
    await _settle()


async def _lose_stars(hass: HomeAssistant, count: int, status: str = "Guiding") -> None:
    hass.states.async_set(STATUS, status, {"star_losses_30m": count})
    await _settle()


@pytest.fixture
def guiding(hass: HomeAssistant, installed, freezer):
    """The blueprint over a rig guiding well, set up with `inputs` added."""

    async def _set_up(attributes: dict = JUDGED, **inputs: object) -> None:
        freezer.move_to("2026-11-22T05:00:00+00:00")
        await _lose_stars(hass, 0)
        await _readings(hass, attributes=attributes)
        await installed(BLUEPRINT, INPUTS | inputs)

    return _set_up


def _titles(notified) -> list[str]:
    return [call.data["title"] for call in notified]


def _messages(notified) -> list[str]:
    return [call.data["message"] for call in notified]


@pytest.mark.parametrize(
    ("readings", "hold", "title"),
    [
        (WARNING, 10, EARLY_WARNING),
        (DANGER_READINGS, 5, DANGER),
        (RA_DANGER, 5, DANGER),
    ],
    ids=["early warning", "danger", "danger on one axis"],
)
async def test_each_tier_alerts_after_its_hold_and_not_before(
    hass: HomeAssistant, guiding, notified, later, readings, hold: int, title: str
) -> None:
    await guiding()
    await _readings(hass, readings)
    await later(hold - 0.1)
    quiet = len(notified)

    await later(0.2)

    assert (quiet, _titles(notified)) == (0, [title])


@pytest.mark.parametrize(
    ("readings", "window_s", "minutes", "alerts"),
    [
        (DANGER_READINGS, 240.0, 7.9, []),
        (DANGER_READINGS, 240.0, 8.1, [DANGER]),
        (DANGER_READINGS, None, 5.1, [DANGER]),
        (DANGER_READINGS, 330.0, 11.2, [DANGER]),
        (WARNING, 400.0, 13.2, []),
        (WARNING, 400.0, 13.5, [EARLY_WARNING]),
    ],
    ids=[
        "danger short of twice the window",
        "danger past twice the window",
        "danger with the window unknown",
        "danger past both holds at once",
        "early warning short of twice the window",
        "early warning past twice the window",
    ],
)
async def test_a_hold_lasts_at_least_twice_the_rms_window(
    hass: HomeAssistant,
    guiding,
    notified,
    later,
    readings,
    window_s: float | None,
    minutes: float,
    alerts: list[str],
) -> None:
    """A dither settling inside the window must not alert on its own."""
    attributes = JUDGED | {"window_s": window_s}
    await guiding(attributes)
    await _readings(hass, readings, attributes)
    await later(minutes)

    await _readings(hass, GOOD, attributes)
    await later(1)

    assert _titles(notified) == alerts


async def test_danger_gives_the_time_held(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    attributes = JUDGED | {"window_s": 240.0}
    await guiding(attributes)
    await _readings(hass, DANGER_READINGS, attributes)

    await later(8.1)

    assert _messages(notified)[0].startswith("Guiding has been in danger for 8 minutes")


async def test_unknown_rms_restarts_the_hold(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    """N.I.N.A. reports no RMS outside `Guiding`, as through a lost star."""
    await guiding()
    await _readings(hass, DANGER_READINGS)
    await later(4)
    await _readings(hass, ("unknown", "unknown", "unknown"))
    await _readings(hass, DANGER_READINGS)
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
    await guiding(NOT_JUDGED, rms_threshold=2.0)
    await _readings(hass, (total, "unknown", "unknown"), NOT_JUDGED)

    await later(5.1)

    assert _titles(notified) == alerts


async def test_rms_not_in_arcseconds_is_not_judged(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(NOT_JUDGED)
    await _readings(hass, ("5.00", "4.00", "3.00"), NOT_JUDGED)

    await later(11)

    assert notified == []


@pytest.mark.parametrize(
    ("inputs", "lose_stars"),
    [({"warn_minutes": 0}, False), ({"star_losses": 0}, True)],
    ids=["early warning off", "star losses off"],
)
async def test_a_tier_set_to_0_stays_quiet(
    hass: HomeAssistant, guiding, notified, later, inputs: dict, lose_stars: bool
) -> None:
    await guiding(**inputs)
    if lose_stars:
        await _lose_stars(hass, 3, "LostLock")
    else:
        await _readings(hass, WARNING)

    await later(11)

    assert notified == []


@pytest.mark.parametrize(
    ("cooldown", "alerts"),
    [(30, [EARLY_WARNING]), (5, [EARLY_WARNING, EARLY_WARNING])],
    ids=["inside", "past"],
)
async def test_an_early_warning_repeats_only_past_the_cooldown(
    hass: HomeAssistant, guiding, notified, later, cooldown: int, alerts: list[str]
) -> None:
    await guiding(cooldown_minutes=cooldown)
    await _readings(hass, WARNING)
    await later(10.1)
    await _readings(hass)
    await _readings(hass, WARNING)

    await later(10.1)

    assert _titles(notified) == alerts


async def test_an_early_warning_held_back_goes_out_once_the_cooldown_has_passed(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(cooldown_minutes=30)
    await _readings(hass, WARNING)
    await later(10.1)
    await _readings(hass)
    await _readings(hass, WARNING)
    await later(39.8, step=10)
    quiet = len(notified)

    await later(0.4, step=10)

    assert (quiet, _titles(notified)) == (1, [EARLY_WARNING, EARLY_WARNING])


async def test_an_early_warning_already_sent_is_not_repeated_for_its_stretch(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    """The second early warning trigger is for one the cooldown held back."""
    await guiding()
    await _readings(hass, WARNING)

    await later(26, step=10)

    assert _titles(notified) == [EARLY_WARNING]


@pytest.mark.parametrize(
    ("attributes", "hold", "title"),
    [(JUDGED, 5.1, DANGER), (RUNNING_AWAY, 1.1, RUNAWAY)],
    ids=["danger", "runaway"],
)
async def test_danger_alerts_inside_the_cooldown(
    hass: HomeAssistant,
    guiding,
    notified,
    later,
    attributes: dict,
    hold: float,
    title: str,
) -> None:
    await guiding(cooldown_minutes=30)
    await _readings(hass, WARNING)
    await later(10.1)
    await _readings(hass, DANGER_READINGS, attributes)

    await later(hold)

    assert _titles(notified) == [EARLY_WARNING, title]


@pytest.mark.parametrize("minutes", [1, 2.5])
async def test_a_runaway_alerts_after_its_own_hold_without_the_window_floor(
    hass: HomeAssistant, guiding, notified, later, minutes: float
) -> None:
    await guiding(RUNNING_AWAY, runaway_minutes=minutes)
    await _readings(hass, DANGER_READINGS, RUNNING_AWAY)
    await later(minutes - 0.1)
    quiet = len(notified)

    await later(0.2)

    assert (quiet, _titles(notified)) == (0, [RUNAWAY])


@pytest.mark.parametrize(
    ("readings", "attributes", "inputs"),
    [
        (DANGER_READINGS, RUNNING_AWAY | {"runaway": False}, {}),
        (WARNING, RUNNING_AWAY, {}),
        (DANGER_READINGS, RUNNING_AWAY, {"runaway_minutes": 0}),
    ],
    ids=["not running away", "short of danger", "turned off"],
)
async def test_a_runaway_alert_needs_danger_and_a_runaway(
    hass: HomeAssistant,
    guiding,
    notified,
    later,
    readings: tuple[str, str, str],
    attributes: dict,
    inputs: dict,
) -> None:
    await guiding(attributes, **inputs)
    await _readings(hass, readings, attributes)

    await later(3)

    assert notified == []


async def test_an_unknown_rms_restarts_the_runaway_hold(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(RUNNING_AWAY)
    await _readings(hass, DANGER_READINGS, RUNNING_AWAY)
    await later(0.8)
    unknown = RUNNING_AWAY | {"runaway": None}
    await _readings(hass, ("unknown", "unknown", "unknown"), unknown)
    await _readings(hass, DANGER_READINGS, RUNNING_AWAY)
    await later(0.8)
    quiet = len(notified)

    await later(0.3)

    assert (quiet, _titles(notified)) == (0, [RUNAWAY])


async def test_a_runaway_past_the_danger_hold_alerts_again_as_danger(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(RUNNING_AWAY, warn_minutes=0)
    await _readings(hass, DANGER_READINGS, RUNNING_AWAY)

    await later(10.1, step=10)

    assert _titles(notified) == [RUNAWAY, DANGER]


async def test_a_runaway_alert_holds_back_the_early_warning_for_its_stretch(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(RUNNING_AWAY, sustained_minutes=30)
    await _readings(hass, DANGER_READINGS, RUNNING_AWAY)

    await later(11, step=10)

    assert _titles(notified) == [RUNAWAY]


async def test_a_runaway_alert_names_what_is_past_its_limit(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(RUNNING_AWAY)
    await _readings(hass, DANGER_READINGS, RUNNING_AWAY)

    await later(1.1)

    assert _messages(notified) == [
        (
            "The guide star has been running away from its lock for 1 minute:"
            " total 1.80″ (1.16 imaging px) is past the danger limit of 1.55″"
            " (1.00 imaging px). Total 1.80″ (1.16 imaging px), RA 1.60″ (1.03"
            " imaging px), Dec 0.83″ (0.54 imaging px)."
        )
    ]


async def test_a_runaway_alert_clears_once_rms_has_stayed_low(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(RUNNING_AWAY)
    await _readings(hass, DANGER_READINGS, RUNNING_AWAY)
    await later(1.1)
    await _readings(hass, SETTLED, RUNNING_AWAY | {"runaway": False})

    await later(10.1, step=10)

    assert _titles(notified) == [RUNAWAY, CLEARED]


@pytest.mark.parametrize(
    ("readings", "message"),
    [
        (
            DANGER_READINGS,
            (
                "Guiding has been in danger for 5 minutes: total 1.80″ (1.16 imaging"
                " px) is past the danger limit of 1.55″ (1.00 imaging px). Total"
                " 1.80″ (1.16 imaging px), RA 1.60″ (1.03 imaging px), Dec 0.83″"
                " (0.54 imaging px)."
            ),
        ),
        (
            RA_DANGER,
            (
                "Guiding has been in danger for 5 minutes: RA 1.20″ (0.77 imaging"
                " px) is past the per-axis limit of 1.10″ (0.71 imaging px). Total"
                " 1.40″ (0.90 imaging px), RA 1.20″ (0.77 imaging px), Dec 0.72″"
                " (0.46 imaging px)."
            ),
        ),
    ],
    ids=["total", "one axis"],
)
async def test_danger_names_what_is_past_its_limit(
    hass: HomeAssistant, guiding, notified, later, readings, message: str
) -> None:
    await guiding()
    await _readings(hass, readings)

    await later(5.1)

    assert _messages(notified) == [message]


async def test_rms_not_judged_is_given_in_guide_pixels(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding(NOT_JUDGED, rms_threshold=2.0)
    await _readings(hass, ("2.10", "1.80", "1.08"), NOT_JUDGED)

    await later(5.1)

    assert _messages(notified) == [
        (
            "Guiding has been in danger for 5 minutes: total 2.10 guide px is past"
            " the fixed danger limit of 2.00 guide px. Total 2.10 guide px, RA 1.80"
            " guide px, Dec 1.08 guide px."
        )
    ]


async def test_star_losses_alert_at_the_count(
    hass: HomeAssistant, guiding, notified
) -> None:
    await guiding()
    for count in (1, 2):
        await _lose_stars(hass, count, "LostLock")
        await _lose_stars(hass, count)
    quiet = len(notified)

    await _lose_stars(hass, 3, "LostLock")

    assert (quiet, _messages(notified)) == (
        0,
        ["The guide star has been lost 3 times in 30 minutes while guiding."],
    )


async def test_a_star_loss_held_back_by_the_cooldown_goes_out_at_the_next_loss(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding()
    await _lose_stars(hass, 3, "LostLock")
    await later(5, step=10)
    await _lose_stars(hass, 4, "LostLock")
    await later(11, step=10)
    quiet = len(notified)

    await _lose_stars(hass, 5, "LostLock")

    assert (quiet, _titles(notified)) == (1, [STAR_LOSS, STAR_LOSS])


async def test_the_guider_status_coming_back_from_unavailable_is_no_new_loss(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    """An unavailable state carries no attributes, so the count seems to rise
    from nothing when the rig comes back.
    """
    await guiding()
    await _lose_stars(hass, 3, "LostLock")
    await later(16, step=10)
    hass.states.async_set(STATUS, "unavailable")
    await _settle()

    await _lose_stars(hass, 3)

    assert _titles(notified) == [STAR_LOSS]


async def test_a_star_loss_count_falling_does_not_alert(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    """Losses leave the 30-minute window one by one."""
    await guiding()
    await _lose_stars(hass, 4)
    await later(16, step=10)

    await _lose_stars(hass, 3)

    assert _titles(notified) == [STAR_LOSS]


async def test_a_cleared_alert_says_so_once_rms_has_stayed_low(
    hass: HomeAssistant, guiding, notified, later
) -> None:
    await guiding()
    await _readings(hass, WARNING)
    await later(10.1)
    await _readings(hass, SETTLED)

    await later(10.1)

    assert [(call.data["title"], call.data["message"]) for call in notified][1:] == [
        (CLEARED, _cleared_message())
    ]


def _cleared_message() -> str:
    return (
        "Guide RMS has stayed under 1.05″ (0.67 imaging px) for 10 minutes:"
        " total 0.95″ (0.61 imaging px), RA 0.85″ (0.55 imaging px), Dec 0.42″"
        " (0.27 imaging px)."
    )


@pytest.mark.parametrize(
    ("cooldown", "alerts"),
    [(30, [EARLY_WARNING, CLEARED]), (5, [EARLY_WARNING, STAR_LOSS, CLEARED])],
    ids=["a held-back star loss", "a star-loss alert"],
)
async def test_a_star_loss_during_the_wait_still_ends_in_cleared(
    hass: HomeAssistant, guiding, notified, later, cooldown: int, alerts: list[str]
) -> None:
    """A star-loss alert replaces the run waiting for "cleared", and carries
    the wait on; one held back leaves it alone.
    """
    await guiding(cooldown_minutes=cooldown)
    await _readings(hass, WARNING)
    await later(10.1)
    await later(6)
    await _lose_stars(hass, 3, "LostLock")
    await _lose_stars(hass, 3)
    await _readings(hass, SETTLED)

    await later(10.1)

    assert _titles(notified) == alerts


@pytest.mark.parametrize(
    ("status", "minutes", "alerts"),
    [
        ("Guiding", 180, [EARLY_WARNING]),
        ("LostLock", 30, [EARLY_WARNING]),
        ("LostLock", 20, [EARLY_WARNING, CLEARED]),
    ],
    ids=["after 3 hours", "off guide for 30 minutes", "back inside 30 minutes"],
)
async def test_the_wait_for_cleared_gives_up_past_its_limits(
    hass: HomeAssistant,
    guiding,
    notified,
    later,
    status: str,
    minutes: int,
    alerts: list[str],
) -> None:
    """20 minutes off guide is as long as an autofocus run or a flip takes."""
    await guiding()
    await _readings(hass, WARNING)
    await later(10.1)
    await _lose_stars(hass, 0, status)
    await later(minutes + 1, step=60)
    await _lose_stars(hass, 0)
    await _readings(hass, SETTLED)

    await later(11, step=60)

    assert _titles(notified) == alerts


@pytest.mark.parametrize(
    ("rigs", "alerts"), [(2, []), (1, [DANGER])], ids=["two rigs", "one rig"]
)
async def test_only_entities_of_one_rig_alert(
    hass: HomeAssistant,
    guiding,
    notified,
    later,
    entity_registry: er.EntityRegistry,
    rigs: int,
    alerts: list[str],
) -> None:
    entries = [MockConfigEntry(domain=DOMAIN, title=f"rig {n}") for n in range(rigs)]
    for entry in entries:
        entry.add_to_hass(hass)
    for n, entity_id in enumerate((RMS, STATUS)):
        entity_registry.async_get_or_create(
            "sensor",
            DOMAIN,
            entity_id,
            config_entry=entries[n % rigs],
            suggested_object_id=entity_id.split(".")[1],
        )
    await guiding()
    await _readings(hass, DANGER_READINGS)

    await later(5.1)

    assert _titles(notified) == alerts


def _light(target: str, stars: int, hfr: float) -> dict:
    return {"target": target, "filter": "Ha", "stars": stars, "hfr": hfr}


@pytest.mark.synthetic
async def test_a_star_loss_alert_compares_stars_with_the_same_target_only(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    installed,
    notified,
) -> None:
    """Star counts differ several-fold between fields, so a night that changes
    target must not make the new one look clouded over.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    status = "sensor.n_i_n_a_guider_status"
    await installed(
        BLUEPRINT,
        {
            "rms_sensor": "sensor.n_i_n_a_guider_rms_total",
            "guider_status": status,
            "notify_target": ["notify.phone"],
        },
    )
    lights = [
        _light("M 31", 3000, 1.40),
        _light("M 31", 3200, 1.42),
        _light("NGC 7000", 900, 1.46),
        _light("NGC 7000", 940, 1.44),
    ]
    hass.states.async_set(
        "sensor.n_i_n_a_last_image_hfr", "1.44", {"recent_lights": lights}
    )
    hass.states.async_set(status, "Guiding", {"star_losses_30m": 2})
    await _settle()

    hass.states.async_set(status, "Guiding", {"star_losses_30m": 3})
    await _settle()

    assert _messages(notified) == [
        (
            "The guide star has been lost 3 times in 30 minutes while guiding."
            " The newest light has 940 stars (typical 920 on Ha), HFR 1.44 px"
            " (typical 1.45)."
        )
    ]


# The attributes the blueprint reads, by the entity that carries them.
READS = {
    "sensor.n_i_n_a_guider_rms_total": {
        "image_scale",
        "guider_pixel_scale",
        "rms_early_warning",
        "rms_danger",
        "rms_ra",
        "rms_dec",
        "window_s",
        "runaway",
    },
    "sensor.n_i_n_a_guider_status": {"star_losses_30m"},
    "sensor.n_i_n_a_last_image_hfr": {"recent_lights"},
}


def test_every_attribute_the_blueprint_reads_is_listed() -> None:
    text = (SHIPPED_DIR / BLUEPRINT).read_text(encoding="utf-8")
    read = set(re.findall(r"state_attr\(\w+, '(\w+)'\)", text)) | set(
        re.findall(r"attributes\.(\w+)", text)
    )

    assert read - {"last_triggered", "current"} == set().union(*READS.values())


async def test_the_entities_carry_every_attribute_the_blueprint_reads(
    hass: HomeAssistant, inside_the_guiding_session, config_entry, rig, set_up_at
) -> None:
    await set_up_at(hass, config_entry, rig, "imaging_guiding")

    missing = {
        entity_id: names - set(state_of(hass, entity_id).attributes)
        for entity_id, names in READS.items()
    }

    assert missing == {key: set() for key in READS}


@pytest.mark.synthetic
async def test_a_star_loss_alert_compares_the_newest_light_with_its_filter(
    hass: HomeAssistant,
    inside_the_guiding_session,
    config_entry,
    rig,
    set_up_at,
    installed,
    notified,
    socket_state,
) -> None:
    """The rig's own `recent_lights`, found without an input. A bare star count
    means nothing across filters.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")
    await installed(
        BLUEPRINT,
        {
            "rms_sensor": "sensor.n_i_n_a_guider_rms_total",
            "guider_status": "sensor.n_i_n_a_guider_status",
            "notify_target": ["notify.phone"],
        },
    )
    socket_state(config_entry, True)
    coordinator = config_entry.runtime_data.coordinator
    for state in ("imaging_guiding", "guider_lost_lock") * 3:
        rig.goto(state)
        await coordinator.async_refresh()
        await _settle()

    assert _messages(notified) == [
        (
            "The guide star has been lost 3 times in 30 minutes while guiding."
            " The newest light has 4,026 stars (typical 4,008 on H), HFR 1.44 px"
            " (typical 1.44)."
        )
    ]
