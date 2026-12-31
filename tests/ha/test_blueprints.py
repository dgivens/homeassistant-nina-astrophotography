"""Every shipped blueprint builds a real automation, on its defaults and fully
configured, and keeps the inputs a release has shipped.

The unit suite checks the parts of a blueprint Home Assistant cannot: an input
bound to nothing, a hardcoded entity id. This checks the part only Home
Assistant can — that the triggers, conditions and actions are ones it accepts.
Both input sets are exercised because the defaults are what a user actually
gets, and an `enabled: !input` branch that is off by default is otherwise never
built. A blueprint that fails this is inert on the rig: an alert that never
fires.
"""

from pathlib import Path

from homeassistant.components.automation.const import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.blueprint.models import Blueprint
from homeassistant.core import HomeAssistant
from homeassistant.util.yaml import load_yaml_dict
import pytest

from custom_components.nina_astrophotography.blueprint_sync import SHIPPED_DIR
from helpers import state_of

BLUEPRINTS = sorted(SHIPPED_DIR.glob("*.yaml"))

# The inputs with no default, which a user must supply. The entity ids need not
# exist: what is under test is the schema, not the rig.
REQUIRED: dict[str, dict[str, object]] = {
    "camera_setpoint_alert.yaml": {
        "camera_temperature": "sensor.rig_camera_temperature",
        "camera_target_temperature": "number.rig_camera_target_temperature",
        "camera_cooler": "switch.rig_camera_cooler",
        "camera_cooler_power": "sensor.rig_camera_cooler_power",
        "sequencer_running": "binary_sensor.rig_sequencer_running",
        "imaging": "binary_sensor.rig_imaging",
        "notify_target": ["notify.phone"],
    },
    "cover_closed_alert.yaml": {
        "behind_cover": (
            "binary_sensor.rig_flat_panel_light_frames_behind_closed_cover"
        ),
        "notify_target": ["notify.phone"],
    },
    "cover_fault_alert.yaml": {
        "cover_state": "sensor.rig_flat_panel_cover_state",
        "notify_target": ["notify.phone"],
    },
    "equipment_disconnected_alert.yaml": {
        "sequencer_running": "binary_sensor.rig_sequencer_running",
        "rig_reachable": "binary_sensor.rig_reachable",
        "notify_target": ["notify.phone"],
    },
    "flat_panel_left_lit_alert.yaml": {
        "flat_panel_light": "light.rig_flat_panel_light",
        "notify_target": ["notify.phone"],
    },
    "flat_panel_lit_open_alert.yaml": {
        "flat_panel_light": "light.rig_flat_panel_light",
        "cover_state": "sensor.rig_flat_panel_cover_state",
        "notify_target": ["notify.phone"],
    },
    "frames_degraded_alert.yaml": {
        "frames_degraded": "binary_sensor.rig_frames_degraded",
        "notify_target": ["notify.phone"],
    },
    "guider_not_guiding_alert.yaml": {
        "guider_status": "sensor.rig_guider_status",
        "guider_rms": "sensor.rig_guider_rms_total",
        "last_image_hfr": "sensor.rig_last_image_hfr",
        "sequencer_running": "binary_sensor.rig_sequencer_running",
        "meridian_flip": "binary_sensor.rig_mount_meridian_flip",
        "sequence_waiting": "binary_sensor.rig_sequence_waiting",
        "notify_target": ["notify.phone"],
    },
    "guiding_alert.yaml": {
        "rms_sensor": "sensor.rig_guider_rms_total",
        "guider_status": "sensor.rig_guider_status",
        "notify_target": ["notify.phone"],
    },
    "imaging_stall_alert.yaml": {
        "nina_rig": "device-id",
        "sequencer_running": "binary_sensor.rig_sequencer_running",
        "imaging": "binary_sensor.rig_imaging",
        "scheduler_waiting": "binary_sensor.rig_scheduler_waiting",
        "last_frame_at": "sensor.rig_last_frame_at",
        "camera_state": "sensor.rig_camera_state",
        "last_image_target": "sensor.rig_last_image_target",
        "sequence_target": "sensor.rig_sequence_target",
        "camera_temperature": "sensor.rig_camera_temperature",
        "camera_cooler_power": "sensor.rig_camera_cooler_power",
    },
    "meridian_flip_warning.yaml": {
        "flip_sensor": "sensor.rig_mount_time_to_meridian_flip",
        "notify_target": ["notify.phone"],
    },
    "night_ended_early_alert.yaml": {
        "sequencer_running": "binary_sensor.rig_sequencer_running",
        "notify_target": ["notify.phone"],
    },
    "rig_not_put_to_bed_alert.yaml": {
        "sequencer_running": "binary_sensor.rig_sequencer_running",
        "mount_tracking": "select.rig_mount_tracking_rate",
        "notify_target": ["notify.phone"],
    },
    "weather_frozen_alert.yaml": {
        "weather_frozen": "binary_sensor.rig_weather_readings_frozen",
        "notify_target": ["notify.phone"],
    },
}

# Every optional input, set away from its default so the branches it gates are
# built rather than skipped.
OPTIONAL: dict[str, dict[str, object]] = {
    "camera_setpoint_alert.yaml": {
        "drift_limit": 1,
        "drift_minutes": 15,
        "cooling_minutes": 5,
        "saturated_power": 100,
        "cooldown_minutes": 120,
    },
    "cover_closed_alert.yaml": {},
    "cover_fault_alert.yaml": {"stuck_after": 30, "after_move_only": True},
    "equipment_disconnected_alert.yaml": {
        "equipment": ["camera", "flat_device"],
        "watched": ["sensor.rig_focuser_position"],
    },
    "flat_panel_left_lit_alert.yaml": {"lit_minutes": 45},
    "flat_panel_lit_open_alert.yaml": {"lit_open_seconds": 0},
    "frames_degraded_alert.yaml": {
        "alert_reasons": ["stars_low"],
        "cooldown_minutes": 60,
    },
    "guider_not_guiding_alert.yaml": {
        "not_guiding_minutes": 5,
        "cooldown_minutes": 30,
    },
    "guiding_alert.yaml": {
        "rms_threshold": 2.0,
        "sustained_minutes": 3,
        "runaway_minutes": 0,
        "warn_minutes": 0,
        "star_losses": 0,
        "cooldown_minutes": 30,
    },
    "imaging_stall_alert.yaml": {
        "rig_reachable": ["binary_sensor.rig_reachable"],
        "meridian_flip": ["binary_sensor.rig_mount_meridian_flip"],
        "mount_at_park": "binary_sensor.rig_mount_at_park",
        "site_latitude": ["sensor.rig_site_latitude"],
        "site_longitude": ["sensor.rig_site_longitude"],
        "safety_unsafe": ["binary_sensor.rig_safety_monitor_unsafe"],
        "weather_frozen": ["binary_sensor.rig_weather_readings_frozen"],
        "last_image_filter": ["sensor.rig_last_image_filter"],
        "guider_status": ["sensor.rig_guider_status"],
        "guider_rms": ["sensor.rig_guider_rms_total"],
        "flip_sensor": ["sensor.rig_mount_time_to_meridian_flip"],
        "mount_at_home": ["binary_sensor.rig_mount_at_home"],
        "autofocus_failed": ["binary_sensor.rig_focuser_autofocus_failed"],
        "safety_connected": ["binary_sensor.rig_safety_monitor_connected"],
        "error_event": ["event.rig_error"],
        "imaging_quiet_minutes": 30,
        "longest_exposure_seconds": 300,
        "grace_minutes": 45,
        "settle_minutes": 20,
        "end_area_minutes": 90,
        # This and the mute inputs gate nothing structural: they are read
        # inside condition templates, so every value builds the same
        # automation. These are still the values worth sending — the
        # substitutions the defaults never produce.
        "night_only": False,
        "mute_mode": "sun",
        "mute_from": "21:00:00",
        "mute_until": "06:00:00",
        "mute_morning_altitude": -6,
        "mute_evening_altitude": 0,
        "notify_target": ["notify.phone"],
        "escalate_minutes": 90,
        "escalations": 3,
    },
    "meridian_flip_warning.yaml": {
        "warning_minutes": 20,
        "mount_tracking": "select.rig_mount_tracking_rate",
        "side_of_pier": "sensor.rig_mount_side_of_pier",
        "guider_status": "sensor.rig_guider_status",
        "last_image_hfr": "sensor.rig_last_image_hfr",
        "longest_exposure_seconds": 300,
        "grace_minutes": 30,
        "sequencer_running": "binary_sensor.rig_sequencer_running",
        "sequence_waiting": "binary_sensor.rig_sequence_waiting",
        "sequence_target": "sensor.rig_sequence_target",
        "safety_unsafe": "binary_sensor.rig_safety_monitor_unsafe",
    },
    "night_ended_early_alert.yaml": {
        "session_image_count": "sensor.rig_session_image_count",
        "safety_unsafe": "binary_sensor.rig_safety_monitor_unsafe",
        "weather_frozen": ["binary_sensor.rig_weather_readings_frozen"],
        "site_latitude": "sensor.rig_site_latitude",
        "site_longitude": "sensor.rig_site_longitude",
        "dark_altitude": -12,
        "dawn_margin_minutes": 90,
        "hold_minutes": 0,
    },
    "rig_not_put_to_bed_alert.yaml": {
        "mount_at_park": "binary_sensor.rig_mount_at_park",
        "mount_at_home": "binary_sensor.rig_mount_at_home",
        "guider": "switch.rig_guider",
        "camera_cooler": "switch.rig_camera_cooler",
        "dome_shutter": "sensor.rig_dome_shutter_status",
        "site_latitude": "sensor.rig_site_latitude",
        "site_longitude": "sensor.rig_site_longitude",
        "check_tracking": False,
        "check_parked": False,
        "mount_rest": "home",
        "check_guiding": False,
        "check_cooler": False,
        "check_dome": False,
        "stopped_minutes": 30,
        "check_at_dawn": False,
        "dawn_altitude": -12,
    },
    "weather_frozen_alert.yaml": {},
}


@pytest.mark.parametrize("configured", [False, True], ids=["defaults", "full"])
@pytest.mark.parametrize("path", BLUEPRINTS, ids=lambda p: p.name)
async def test_a_blueprint_builds_an_automation(
    hass: HomeAssistant, installed, path: Path, configured: bool
) -> None:
    inputs = REQUIRED[path.name] | (OPTIONAL[path.name] if configured else {})
    await installed(path.name, inputs)

    # A blueprint Home Assistant rejects still yields an automation entity —
    # an `unavailable` one. `on` is what says the config was accepted.
    states = [
        state_of(hass, entity).state
        for entity in hass.states.async_entity_ids(AUTOMATION_DOMAIN)
    ]
    assert states == ["on"]


# Every input a release has shipped. An automation keeps the values it was
# given under these names, and Home Assistant ignores a value for an input the
# blueprint no longer declares, so a removed or renamed input silently drops
# the user's setting. Add a new input here; never take one out by accident.
# The guiding alert's `run_autofocus` and `nina_rig` were withdrawn on purpose
# with its autofocus action: an automation that set them keeps loading, and
# only its autofocus stops.
RELEASED: dict[str, frozenset[str]] = {
    "camera_setpoint_alert.yaml": frozenset(
        {
            "camera_cooler",
            "camera_cooler_power",
            "camera_target_temperature",
            "camera_temperature",
            "cooldown_minutes",
            "cooling_minutes",
            "drift_limit",
            "drift_minutes",
            "imaging",
            "notify_target",
            "saturated_power",
            "sequencer_running",
        }
    ),
    "cover_closed_alert.yaml": frozenset({"behind_cover", "notify_target"}),
    "cover_fault_alert.yaml": frozenset(
        {"after_move_only", "cover_state", "notify_target", "stuck_after"}
    ),
    "equipment_disconnected_alert.yaml": frozenset(
        {"equipment", "notify_target", "rig_reachable", "sequencer_running", "watched"}
    ),
    "flat_panel_left_lit_alert.yaml": frozenset(
        {"flat_panel_light", "lit_minutes", "notify_target"}
    ),
    "flat_panel_lit_open_alert.yaml": frozenset(
        {"cover_state", "flat_panel_light", "lit_open_seconds", "notify_target"}
    ),
    "frames_degraded_alert.yaml": frozenset(
        {"alert_reasons", "cooldown_minutes", "frames_degraded", "notify_target"}
    ),
    "guider_not_guiding_alert.yaml": frozenset(
        {
            "cooldown_minutes",
            "guider_rms",
            "guider_status",
            "last_image_hfr",
            "meridian_flip",
            "not_guiding_minutes",
            "notify_target",
            "sequence_waiting",
            "sequencer_running",
        }
    ),
    "guiding_alert.yaml": frozenset(
        {
            "cooldown_minutes",
            "guider_status",
            "notify_target",
            "rms_sensor",
            "rms_threshold",
            "runaway_minutes",
            "star_losses",
            "sustained_minutes",
            "warn_minutes",
        }
    ),
    "imaging_stall_alert.yaml": frozenset(
        {
            "autofocus_failed",
            "camera_cooler_power",
            "camera_state",
            "camera_temperature",
            "end_area_minutes",
            "error_event",
            "escalate_minutes",
            "escalations",
            "flip_sensor",
            "grace_minutes",
            "guider_rms",
            "guider_status",
            "imaging",
            "imaging_quiet_minutes",
            "last_frame_at",
            "last_image_filter",
            "last_image_target",
            "longest_exposure_seconds",
            "meridian_flip",
            "mount_at_home",
            "mount_at_park",
            "mute_evening_altitude",
            "mute_from",
            "mute_mode",
            "mute_morning_altitude",
            "mute_until",
            "night_only",
            "nina_rig",
            "notify_target",
            "rig_reachable",
            "safety_connected",
            "safety_unsafe",
            "scheduler_waiting",
            "sequence_target",
            "sequencer_running",
            "settle_minutes",
            "site_latitude",
            "site_longitude",
            "weather_frozen",
        }
    ),
    "meridian_flip_warning.yaml": frozenset(
        {
            "flip_sensor",
            "grace_minutes",
            "guider_status",
            "last_image_hfr",
            "longest_exposure_seconds",
            "mount_tracking",
            "notify_target",
            "safety_unsafe",
            "sequence_target",
            "sequence_waiting",
            "sequencer_running",
            "side_of_pier",
            "warning_minutes",
        }
    ),
    "night_ended_early_alert.yaml": frozenset(
        {
            "dark_altitude",
            "dawn_margin_minutes",
            "hold_minutes",
            "notify_target",
            "safety_unsafe",
            "sequencer_running",
            "session_image_count",
            "site_latitude",
            "site_longitude",
            "weather_frozen",
        }
    ),
    "rig_not_put_to_bed_alert.yaml": frozenset(
        {
            "camera_cooler",
            "check_at_dawn",
            "check_cooler",
            "check_dome",
            "check_guiding",
            "check_parked",
            "check_tracking",
            "dawn_altitude",
            "dome_shutter",
            "guider",
            "mount_at_home",
            "mount_at_park",
            "mount_rest",
            "mount_tracking",
            "notify_target",
            "sequencer_running",
            "site_latitude",
            "site_longitude",
            "stopped_minutes",
        }
    ),
    "weather_frozen_alert.yaml": frozenset({"notify_target", "weather_frozen"}),
}


def _inputs(path: Path) -> dict[str, dict | None]:
    """The blueprint's inputs, flattened through sections."""
    return Blueprint(
        load_yaml_dict(path), expected_domain=AUTOMATION_DOMAIN, schema=lambda x: x
    ).inputs


@pytest.mark.parametrize("path", BLUEPRINTS, ids=lambda p: p.name)
def test_every_released_input_is_still_declared(path: Path) -> None:
    assert not RELEASED[path.name] - set(_inputs(path))


@pytest.mark.parametrize("path", BLUEPRINTS, ids=lambda p: p.name)
def test_every_declared_input_is_recorded_as_released(path: Path) -> None:
    """Otherwise a new input is unprotected from the next release."""
    assert not set(_inputs(path)) - RELEASED[path.name]


# The inputs that may still lack a default. Never add one: the integration
# updates the blueprint under every automation already built from it, and an
# automation missing a required input stops loading. An input given a default
# leaves this set for good, since automations built since may omit it. The
# guiding alert's `nina_rig` was withdrawn on purpose, as `RELEASED` says.
RELEASED_REQUIRED: dict[str, frozenset[str]] = {
    "camera_setpoint_alert.yaml": frozenset(
        {
            "camera_cooler",
            "camera_cooler_power",
            "camera_target_temperature",
            "camera_temperature",
            "imaging",
            "notify_target",
            "sequencer_running",
        }
    ),
    "cover_closed_alert.yaml": frozenset({"behind_cover", "notify_target"}),
    "cover_fault_alert.yaml": frozenset({"cover_state", "notify_target"}),
    "equipment_disconnected_alert.yaml": frozenset(
        {"notify_target", "rig_reachable", "sequencer_running"}
    ),
    "flat_panel_left_lit_alert.yaml": frozenset({"flat_panel_light", "notify_target"}),
    "flat_panel_lit_open_alert.yaml": frozenset(
        {"cover_state", "flat_panel_light", "notify_target"}
    ),
    "frames_degraded_alert.yaml": frozenset({"frames_degraded", "notify_target"}),
    "guider_not_guiding_alert.yaml": frozenset(
        {
            "guider_rms",
            "guider_status",
            "last_image_hfr",
            "meridian_flip",
            "notify_target",
            "sequence_waiting",
            "sequencer_running",
        }
    ),
    "guiding_alert.yaml": frozenset({"guider_status", "notify_target", "rms_sensor"}),
    "imaging_stall_alert.yaml": frozenset(
        {
            "camera_cooler_power",
            "camera_state",
            "camera_temperature",
            "imaging",
            "last_frame_at",
            "last_image_target",
            "nina_rig",
            "scheduler_waiting",
            "sequence_target",
            "sequencer_running",
        }
    ),
    "meridian_flip_warning.yaml": frozenset({"flip_sensor", "notify_target"}),
    "night_ended_early_alert.yaml": frozenset({"notify_target", "sequencer_running"}),
    "rig_not_put_to_bed_alert.yaml": frozenset(
        {"mount_tracking", "notify_target", "sequencer_running"}
    ),
    "weather_frozen_alert.yaml": frozenset({"notify_target", "weather_frozen"}),
}


@pytest.mark.parametrize("path", BLUEPRINTS, ids=lambda p: p.name)
def test_only_a_released_required_input_lacks_a_default(path: Path) -> None:
    required = {
        name
        for name, spec in _inputs(path).items()
        if not spec or "default" not in spec
    }

    assert required <= RELEASED_REQUIRED[path.name]
