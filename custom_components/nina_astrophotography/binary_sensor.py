"""Binary sensors.

A disconnected device makes its entities unavailable, so equipment has no
`*_connected` sensor — except the safety monitor. `unavailable` cannot tell a
dropped monitor from N.I.N.A. unreachable or Home Assistant restarting, and a
roof-close automation must act on the first.

`reachable` is the same idea for N.I.N.A. itself: it turns `off` on the first
failed poll and stays available through the outage, while every other entity
keeps its last value for the grace period and then goes unavailable.

**`safety_unsafe` is `on` when conditions are unsafe**, as Home Assistant's
`SAFETY` device class means it.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any

# The package root is the one path that holds across 2026.9 and 2026.10.
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,  # pyright: ignore[reportPrivateImportUsage]
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import NinaConfigEntry, NinaData
from .device import read_field, supports
from .entity import (
    NinaDescribedEntity,
    NinaEntityDescription,
    async_add_observed,
    usable,
)
from .sequence import refocus_temperature, scheduler_finished

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class NinaBinarySensorDescription(NinaEntityDescription, BinarySensorEntityDescription):
    """A binary sensor, plus how to read it out of the snapshot.

    `survives_outage` keeps an entity available while N.I.N.A. is
    unreachable, as `survives_disconnect` does while its device is down.
    """

    value: Callable[[NinaData], bool | None]
    survives_outage: bool = False


def _unsafe(data: NinaData) -> bool | None:
    """`on` means unsafe."""
    monitor = data.snapshot.safety_monitor
    if monitor is None or monitor.is_safe is None:
        return None
    return not monitor.is_safe


def _autofocus_failed(data: NinaData) -> bool | None:
    """`on` for any way an autofocus fails; `reason` says which."""
    return data.session.autofocus.failure is not None


def _autofocus_verdict(data: NinaData) -> Mapping[str, Any]:
    """Why the verdict was reached, and the R² and threshold behind it.

    Each reason needs a different fix: a hung run the sequence, a rejected
    one the fit or the autofocuser's other checks, and an out-of-range one a
    sweep that starts nearer focus or reaches further. The R² sensor ships disabled, so the value judged is
    carried here. The sequence's refocus threshold rides along for the
    autofocus card's drift flag.
    """
    return {
        "reason": data.session.autofocus.failure,
        "r_squared": None
        if (report := data.autofocus_report) is None
        else report.r_squared,
        "r_squared_threshold": data.profile.r_squared_threshold,
        "refocus_temperature_delta": refocus_temperature(data.sequence),
    }


def _interruption(data: NinaData) -> Mapping[str, datetime | str | bool | None]:
    """The sequence the last N.I.N.A. restart cut short, if it did."""
    cut = data.interruption
    return {
        "interrupted_at": None if cut is None else cut.at,
        "interrupted_area": None if cut is None else cut.area,
        "interrupted_unsafe": None if cut is None else cut.unsafe,
    }


def _degradation(data: NinaData) -> Mapping[str, Any]:
    """Every reason that holds, in order of precedence, and each one's reading:
    the newest worse light's star count, HFR in pixels, or median ADU above the
    pedestal, against its setting's baseline.
    """
    degraded = data.session.degraded
    return {
        "reasons": [d.reason for d in degraded],
        "degradations": [
            {
                "reason": d.reason,
                "target": d.target_name,
                "filter": d.filter_name,
                "since": d.since,
                "confirmed": d.confirmed,
                "value": d.value,
                "baseline": d.baseline,
                "ratio": None if d.ratio is None else round(d.ratio, 2),
            }
            for d in degraded
        ],
    }


def _flip_slew(data: NinaData) -> Mapping[str, Any]:
    """`slews_at`: when the flip's wait ends, estimated from the last tracked
    countdown; `None` outside a flip, or where nothing places it.

    `ended_at`: when the newest flip ended, by an event that ends one; `None`
    during a flip and after one that lapsed. Unlike the state's
    `last_changed`, a reconnect or a restart does not move it.
    """
    flip = data.meridian_flip
    return {
        "slews_at": None if flip is None else flip.slews_at,
        "ended_at": data.meridian_flip_ended,
    }


def _waits(data: NinaData) -> Mapping[str, Any]:
    """The wait in progress and the ones that have ended, newest first.

    A read shows only that a wait was running, so a short one is caught on some
    reads and missed on others, and the history is a sample, not a record.
    `span_seconds` is a Wait for Time Span's length, which is how a consumer
    tells a pacing step in a retry loop from a wait that explains hours. An
    altitude wait's `ends_at` is N.I.N.A.'s estimate, printed to the minute,
    and the wait can end a few minutes either side of it.
    """
    wait = data.wait
    return {
        "kind": None if wait is None else wait.kind,
        "started_at": None if wait is None else wait.started,
        "ends_at": None if wait is None else wait.ends,
        "span_seconds": None if wait is None else wait.span_seconds,
        "recent_waits": [
            {
                "kind": ended.kind,
                "started_at": ended.started,
                "ended_at": ended.ended,
                "span_seconds": ended.span_seconds,
            }
            for ended in data.recent_waits
        ],
    }


DESCRIPTIONS: tuple[NinaBinarySensorDescription, ...] = (
    NinaBinarySensorDescription(
        key="reachable",
        translation_key="reachable",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        kind=None,
        survives_outage=True,
        value=lambda data: data.reachable,
    ),
    NinaBinarySensorDescription(
        key="safety_unsafe",
        translation_key="safety_unsafe",
        unique_id_suffix="safetymonitor_is_safe",
        device_class=BinarySensorDeviceClass.SAFETY,
        kind="safety_monitor",
        value=_unsafe,
    ),
    NinaBinarySensorDescription(
        key="safety_monitor_connected",
        translation_key="safety_monitor_connected",
        unique_id_suffix="safetymonitor_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        kind="safety_monitor",
        survives_disconnect=lambda _data: True,
        value=read_field("safety_monitor", "connected"),
    ),
    NinaBinarySensorDescription(
        key="camera_is_exposing",
        translation_key="camera_is_exposing",
        unique_id_suffix="camera_exposing",
        kind="camera",
        value=read_field("camera", "is_exposing"),
    ),
    NinaBinarySensorDescription(
        key="mount_at_park",
        translation_key="mount_at_park",
        unique_id_suffix="mount_parked",
        kind="mount",
        value=read_field("mount", "at_park"),
    ),
    NinaBinarySensorDescription(
        key="mount_at_home",
        translation_key="mount_at_home",
        kind="mount",
        value=read_field("mount", "at_home"),
    ),
    NinaBinarySensorDescription(
        key="mount_meridian_flip",
        translation_key="mount_meridian_flip",
        device_class=BinarySensorDeviceClass.RUNNING,
        kind="mount",
        # On through the wait before the slew, while the countdown sensor
        # reads `unknown` because N.I.N.A. has turned tracking off.
        value=lambda data: data.meridian_flip is not None,
        attributes=_flip_slew,
    ),
    NinaBinarySensorDescription(
        key="autofocus_failed",
        translation_key="autofocus_failed",
        device_class=BinarySensorDeviceClass.PROBLEM,
        kind="focuser",
        value=_autofocus_failed,
        attributes=_autofocus_verdict,
    ),
    NinaBinarySensorDescription(
        key="autofocus_running",
        translation_key="autofocus_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        kind="focuser",
        value=lambda data: data.session.autofocus.running_since is not None,
        attributes=lambda data: {"started_at": data.session.autofocus.running_since},
    ),
    NinaBinarySensorDescription(
        key="flat_panel_light_frames_behind_closed_cover",
        translation_key="flat_panel_light_frames_behind_closed_cover",
        device_class=BinarySensorDeviceClass.PROBLEM,
        kind="flat_device",
        supported=supports("flat_device", "supports_open_close"),
        # A panel powered off after a move keeps its cover where it was, and
        # the lights behind it stay blank.
        survives_disconnect=lambda _data: True,
        # A light is blank behind a closed cover; flats and darks are not.
        value=lambda data: data.light_behind_cover,
    ),
    NinaBinarySensorDescription(
        key="weather_frozen",
        translation_key="weather_frozen",
        device_class=BinarySensorDeviceClass.PROBLEM,
        kind="weather",
        # A frozen source stays connected and keeps every channel available
        # with its last value, so nothing else shows it.
        value=lambda data: data.weather_frozen_since is not None,
        attributes=lambda data: {"frozen_since": data.weather_frozen_since},
    ),
    NinaBinarySensorDescription(
        key="sequencer_running",
        translation_key="sequencer_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        kind=None,
        # The sequencer, not the camera: waiting out a target's start window is
        # running and not imaging. Not 1.4.5's `sequence_running` `unique_id`,
        # which meant `imaging`.
        value=lambda data: data.running,
        # `end` through the shutdown a sequence's End area runs, where a park
        # and a camera warming up are the plan rather than a stall, for as
        # long as `area_since` says is reasonable. The interruption is here
        # so that one state change carries both the stop and its cause.
        attributes=lambda data: {
            "area": data.area,
            "area_since": data.area_since,
            "scheduler_finished": scheduler_finished(data.sequence),
            **_interruption(data),
        },
    ),
    NinaBinarySensorDescription(
        key="frames_degraded",
        translation_key="frames_degraded",
        device_class=BinarySensorDeviceClass.PROBLEM,
        kind=None,
        # The lights against earlier ones of their own target, filter,
        # exposure, gain and offset; see `degradation.py`.
        value=lambda data: bool(data.session.degraded),
        attributes=_degradation,
    ),
    NinaBinarySensorDescription(
        key="scheduler_waiting",
        translation_key="scheduler_waiting",
        kind=None,
        value=lambda data: data.wait is not None,
        attributes=_waits,
    ),
    NinaBinarySensorDescription(
        key="imaging",
        translation_key="imaging",
        device_class=BinarySensorDeviceClass.RUNNING,
        kind=None,
        # A rising frame count, a camera exposing, or an IMAGE-SAVE within five
        # minutes, whatever the sequencer says.
        value=lambda data: data.imaging,
    ),
    NinaBinarySensorDescription(
        key="focuser_is_moving",
        translation_key="focuser_is_moving",
        device_class=BinarySensorDeviceClass.MOVING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        kind="focuser",
        value=read_field("focuser", "is_moving"),
    ),
    NinaBinarySensorDescription(
        key="filterwheel_is_moving",
        translation_key="filterwheel_is_moving",
        device_class=BinarySensorDeviceClass.MOVING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        kind="filter_wheel",
        value=read_field("filter_wheel", "is_moving"),
    ),
    NinaBinarySensorDescription(
        key="rotator_is_moving",
        translation_key="rotator_is_moving",
        device_class=BinarySensorDeviceClass.MOVING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        kind="rotator",
        value=read_field("rotator", "is_moving"),
    ),
    NinaBinarySensorDescription(
        key="rotator_synced",
        translation_key="rotator_synced",
        kind="rotator",
        # The sky position angle means nothing until the rotator is synced.
        value=read_field("rotator", "synced"),
    ),
    NinaBinarySensorDescription(
        key="dome_at_park",
        translation_key="dome_at_park",
        kind="dome",
        supported=supports("dome", "can_park"),
        value=read_field("dome", "at_park"),
    ),
    NinaBinarySensorDescription(
        key="dome_at_home",
        translation_key="dome_at_home",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        kind="dome",
        supported=supports("dome", "can_find_home"),
        value=read_field("dome", "at_home"),
    ),
    NinaBinarySensorDescription(
        key="dome_slewing",
        translation_key="dome_slewing",
        device_class=BinarySensorDeviceClass.MOVING,
        kind="dome",
        # The azimuth: a simulated dome's shutter moves with it off, and a
        # roll-off roof has no azimuth to slew.
        supported=supports("dome", "can_set_azimuth"),
        value=read_field("dome", "slewing"),
    ),
    NinaBinarySensorDescription(
        key="dome_synchronized",
        translation_key="dome_synchronized",
        entity_category=EntityCategory.DIAGNOSTIC,
        kind="dome",
        supported=supports("dome", "can_set_azimuth"),
        # Unknown unless following; false for a moment after every mount slew.
        value=read_field("dome", "synchronized"),
    ),
)


class NinaBinarySensor(NinaDescribedEntity, BinarySensorEntity):
    """One descriptor, read out of the published snapshot."""

    entity_description: NinaBinarySensorDescription
    # Read live by the stall alert; recorded, each wait would write the history.
    _unrecorded_attributes = frozenset({"recent_waits"})

    @property
    def available(self) -> bool:
        return self.entity_description.survives_outage or super().available

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self.coordinator.data)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NinaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_observed(
        entry,
        async_add_entities,
        lambda data: (
            (d.key, partial(NinaBinarySensor, coordinator, entry, d))
            for d in DESCRIPTIONS
            if usable(data, d)
        ),
    )
