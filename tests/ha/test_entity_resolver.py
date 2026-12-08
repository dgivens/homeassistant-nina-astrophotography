"""`www/nina-entity-resolver.js` against real registries from the fake rig.

The module runs in a browser, so `resolve_entities.mjs` runs the shipped file
under node over a snapshot of what Home Assistant would send one. A Python
reimplementation would only prove itself right.

The snapshot's entity half comes from core's own
`config/entity_registry/list_for_display`, so the trimming and the `disabled_by`
filter are core's rather than this file's, so a disabled entity is absent from
what the resolver reads exactly as it is from a dashboard's.
"""

from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest

from cards import INSTANCE, lookups, resolving_cards
from custom_components.nina_astrophotography.const import DOMAIN
from custom_components.nina_astrophotography.device import device_identifiers
from helpers import needs_node, run_node

DRIVER = Path(__file__).parent / "resolve_entities.mjs"


async def _snapshot(hass: HomeAssistant, hass_ws_client) -> dict:
    """The registries as the frontend holds them, in `hass.entities`/`.devices`.

    Only the three entity fields the resolver reads are expanded from core's
    compact keys, with the long names `frontend`'s `connection-mixin.ts` gives
    them: `ei` -> `entity_id`, `di` -> `device_id`, `tk` -> `translation_key`.
    Devices are sent whole and keyed by id, so they need no expansion.
    """
    assert await async_setup_component(hass, "config", {})
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": "config/entity_registry/list_for_display"})
    entities = (await client.receive_json())["result"]["entities"]
    await client.send_json_auto_id({"type": "config/device_registry/list"})
    devices = (await client.receive_json())["result"]

    return {
        "entities": {
            entity["ei"]: {
                "entity_id": entity["ei"],
                "device_id": entity.get("di"),
                "translation_key": entity.get("tk"),
            }
            for entity in entities
        },
        "devices": {device["id"]: device for device in devices},
    }


async def _resolve(
    hass: HomeAssistant, snapshot: dict, device_id: str | None = None
) -> dict[str, str]:
    """`resolveEntities(hass, device_id)`, as the shipped module computes it."""
    return await hass.async_add_executor_job(
        run_node, DRIVER, snapshot, device_id or ""
    )


async def _link(hass: HomeAssistant, hass_ws_client) -> dict:
    """`linkState` as a card computes it: `since` in epoch ms, and `lost`."""
    snapshot = await _snapshot(hass, hass_ws_client)
    snapshot["states"] = {
        state.entity_id: {
            "state": state.state,
            "attributes": {"restored": bool(state.attributes.get("restored"))},
            "last_changed": state.last_changed.isoformat(),
        }
        for state in hass.states.async_all()
        if state.entity_id in snapshot["entities"]
    }
    return await hass.async_add_executor_job(
        run_node, DRIVER, snapshot, "", "linkState"
    )


def _ms() -> int:
    return int(dt_util.utcnow().timestamp() * 1000)


async def _miss_a_poll(advance) -> int:
    """N.I.N.A. stops answering; returns that moment, in ms."""
    await advance("nina_unreachable")
    return _ms()


# Per card, the lookups that cannot resolve and why. Asserted as an exact set so
# that nothing joins one unnoticed; a card whose every lookup resolves has an
# empty entry rather than none, so a newly converted card has to be listed.
CANNOT_RESOLVE: dict[str, dict[tuple[str, str], str]] = {
    "nina-observatory-card.js": {
        # No dome on the reference rig, so the device is never observed and its
        # entities never created; they resolve on the simulator's (below).
        ("sensor", "dome_shutter_status"): "no dome on this rig",
        ("button", "dome_open"): "no dome on this rig",
        ("button", "dome_close"): "no dome on this rig",
        # Nor a flat panel connected; the simulator's resolve (below).
        ("sensor", "flat_panel_cover_state"): "no flat panel on this rig",
        ("switch", "flat_panel_cover"): "no flat panel on this rig",
        ("light", "flat_panel_light"): "no flat panel on this rig",
        ("number", "flat_panel_brightness"): "no flat panel on this rig",
        ("binary_sensor", "flat_panel_light_frames_behind_closed_cover"): (
            "no flat panel on this rig"
        ),
        # Present and disabled, which is the case the test below pins.
        ("sensor", "sequence_progress"): "ships disabled",
    },
    "nina-sky-map-card.js": {},
    "nina-autofocus-card.js": {
        # Diagnostic and disabled by default, and the card only reads it when a
        # report carried no fits to take the worst R² from.
        ("sensor", "autofocus_r_squared"): "ships disabled",
    },
    "nina-weather-card.js": {
        # A channel the station reports as "NaN" gets no entity at all, so
        # neither path names one — the cell reads `—` either way.
        ("sensor", "cloud_cover"): "channel is NaN on this station",
        ("sensor", "sky_quality"): "channel is NaN on this station",
        ("sensor", "star_fwhm"): "channel is NaN on this station",
    },
    "nina-frame-stats-card.js": {},
    "nina-image-panel-card.js": {},
    "nina-livestack-card.js": {},
}

RESOLVING = resolving_cards()


def test_every_resolving_card_is_accounted_for() -> None:
    """The test below is only as wide as this table. A card converted to the
    registry without an entry here would not be covered.
    """
    assert {card.name for card in RESOLVING} == set(CANNOT_RESOLVE)


@needs_node
@pytest.mark.parametrize("card", RESOLVING, ids=lambda p: p.name)
async def test_only_the_entities_listed_cannot_resolve(
    hass: HomeAssistant,
    config_entry,
    rig,
    hass_ws_client,
    card: Path,
    set_up_at,
) -> None:
    """A lookup that does not resolve reads nothing, and says nothing: one
    more entity shipped disabled, or a dropped `translation_key`, blanks a
    reading silently.
    """
    await set_up_at(hass, config_entry, rig, "imaging_guiding")

    resolved = await _resolve(hass, await _snapshot(hass, hass_ws_client))

    unresolved = {
        (domain, key)
        for domain, key in lookups(card)
        if f"{domain}.{key}" not in resolved
    }

    assert unresolved == set(CANNOT_RESOLVE[card.name])


@needs_node
@pytest.mark.parametrize("device", ["dome", "flat_panel"])
async def test_every_dome_and_flat_panel_read_resolves_on_the_simulator(
    hass: HomeAssistant, config_entry, rig, hass_ws_client, set_up_at, device: str
) -> None:
    """Each dome and flat panel entity the observatory card reads ships
    enabled, so none is left out of what a dashboard receives.
    """
    await set_up_at(hass, config_entry, rig, "simulator_dome_parked")

    resolved = await _resolve(hass, await _snapshot(hass, hass_ws_client))

    card = next(card for card in RESOLVING if card.name == "nina-observatory-card.js")
    reads = {f"{domain}.{key}" for domain, key in lookups(card) if device in key}
    assert reads
    assert reads <= resolved.keys()


@needs_node
async def test_two_rigs_resolve_nothing_until_one_is_named(
    hass: HomeAssistant, two_rigs, hass_ws_client
) -> None:
    """Discovery is only unambiguous for one rig. Guessing between two would
    give a dashboard the wrong rig's readings, so the map is empty instead.
    """
    resolved = await _resolve(hass, await _snapshot(hass, hass_ws_client))

    assert resolved == {}


async def _unchosen(hass: HomeAssistant, hass_ws_client, device_id: str) -> bool:
    """`rigUnchosen(hass, device_id)`: whether a card asks for its rig."""
    snapshot = await _snapshot(hass, hass_ws_client)
    return await hass.async_add_executor_job(
        run_node, DRIVER, snapshot, device_id, "rigUnchosen"
    )


@needs_node
@pytest.mark.parametrize(
    ("named", "unchosen"),
    [
        ("nothing", True),
        ("its hub", False),
        ("its camera", False),
        ("a deleted device", True),
    ],
)
async def test_two_rigs_leave_a_card_to_ask_for_its_rig_until_one_is_named(
    hass: HomeAssistant, two_rigs, hass_ws_client, named: str, unchosen: bool
) -> None:
    registry = dr.async_get(hass)
    entry_id = two_rigs.entries[0].entry_id

    def device_id(kind: str | None) -> str:
        (identifier,) = device_identifiers(entry_id, kind)
        device = registry.async_get_device_by_identifier(identifier, entry_id)
        assert device is not None
        return device.id

    device_ids = {
        "nothing": lambda: "",
        "its hub": lambda: device_id(None),
        "its camera": lambda: device_id("camera"),
        "a deleted device": lambda: "0" * 32,
    }

    assert await _unchosen(hass, hass_ws_client, device_ids[named]()) is unchosen


@needs_node
async def test_one_rig_needs_no_device_id(
    hass: HomeAssistant, loaded_entry, hass_ws_client
) -> None:
    assert await _unchosen(hass, hass_ws_client, "") is False


@needs_node
async def test_naming_a_child_device_resolves_its_whole_rig(
    hass: HomeAssistant, two_rigs, hass_ws_client
) -> None:
    """`device_id` may name any one of a rig's devices, not just its hub — a
    device selector makes a child the likelier pick. Resolution has to cover the
    whole rig from there, including entities hanging off the hub itself.
    """
    config_entry = two_rigs.entries[0]
    registry = dr.async_get(hass)
    camera = registry.async_get_device_by_identifier(
        (DOMAIN, f"{config_entry.entry_id}_camera"), config_entry.entry_id
    )
    assert camera is not None
    snapshot = await _snapshot(hass, hass_ws_client)

    resolved = await _resolve(hass, snapshot, device_id=camera.id)

    rig = {config_entry.entry_id} | {
        device.id
        for device in dr.async_entries_for_config_entry(registry, config_entry.entry_id)
    }
    assert {
        snapshot["entities"][entity_id]["device_id"] for entity_id in resolved.values()
    } <= rig
    # A hub-level entity: it hangs off the hub, not off any equipment.
    assert "sensor.sequence_target" in resolved


@needs_node
async def test_renaming_a_device_does_not_break_resolution(
    hass: HomeAssistant, loaded_entry, hass_ws_client
) -> None:
    """A renamed entity id is what a prefix-built lookup cannot survive. The
    `translation_key` the resolver keys on is untouched by the rename.
    """
    renamed = er.async_get(hass).async_update_entity(
        f"sensor.{INSTANCE}_mount_right_ascension",
        new_entity_id="sensor.pier_two_mount_right_ascension",
    )
    await hass.async_block_till_done()

    resolved = await _resolve(hass, await _snapshot(hass, hass_ws_client))

    assert resolved["sensor.mount_right_ascension"] == renamed.entity_id


@needs_node
async def test_drivers_dropping_after_they_were_seen_is_not_a_lost_link(
    hass: HomeAssistant, advance, hass_ws_client
) -> None:
    """Their rows go `unavailable`; the hub's do not."""
    await advance("equipment_disconnected")

    assert await _link(hass, hass_ws_client) == {"since": None, "lost": False}


@needs_node
@pytest.mark.usefixtures("freezer")
async def test_a_missed_poll_is_quiet_but_not_lost(
    hass: HomeAssistant, advance, hass_ws_client
) -> None:
    """Inside the grace the readings are held: not answering, not yet lost."""
    quiet_at = await _miss_a_poll(advance)

    assert await _link(hass, hass_ws_client) == {"since": quiet_at, "lost": False}


@needs_node
@pytest.mark.parametrize("rig_state", ["imaging", "equipment_disconnected"])
async def test_past_the_grace_the_link_is_lost_since_the_first_missed_poll(
    hass: HomeAssistant,
    config_entry,
    rig,
    set_up_at,
    outage,
    hass_ws_client,
    rig_state: str,
) -> None:
    """With no equipment ever seen too: the rows that tell it are the hub's."""
    await set_up_at(hass, config_entry, rig, rig_state)
    quiet_at = _ms()

    await outage()

    assert await _link(hass, hass_ws_client) == {"since": quiet_at, "lost": True}


@needs_node
@pytest.mark.usefixtures("freezer")
async def test_an_entry_that_is_not_loaded_has_lost_its_link(
    hass: HomeAssistant, loaded_entry, hass_ws_client
) -> None:
    """Its rows restored, `reachable` among them, since the unload."""
    unloaded_at = _ms()
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()

    assert await _link(hass, hass_ws_client) == {"since": unloaded_at, "lost": True}
