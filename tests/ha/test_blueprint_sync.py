"""The integration installs its blueprints, keeps current the ones nobody has
edited, flags an edited one that misses an update and an automation still on a
copy imported from GitHub or on a retired blueprint, and offers to delete a
retired blueprint nothing uses.
"""

import hashlib
from pathlib import Path
from typing import Any

from homeassistant.components.automation import EVENT_AUTOMATION_RELOADED
from homeassistant.components.automation.const import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import SERVICE_RELOAD
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator
import yaml

from custom_components.nina_astrophotography.blueprint_sync import (
    MANAGED_FOLDER,
    SHIPPED,
    SHIPPED_DIR,
    STORAGE_KEY,
    UNUSED,
    async_install_blueprints,
)
from custom_components.nina_astrophotography.const import DOMAIN
from helpers import state_of
from tests.ha.conftest import MANAGED

FLIP = "meridian_flip_warning.yaml"
RETIRED_ABORT = "weather_abort.yaml"
MANAGED_FLIP = f"{MANAGED_FOLDER}/{FLIP}"
MANAGED_ABORT = f"{MANAGED_FOLDER}/{RETIRED_ABORT}"
IMPORTED_FLIP = f"dgivens/{FLIP}"
OURS = (
    "https://github.com/dgivens/homeassistant-nina-astrophotography/blob/"
    "bd800b2/blueprints/automation/nina_astrophotography/meridian_flip_warning.yaml"
)


def _repairs(hass: HomeAssistant, kind: str = "imported_blueprint") -> list[str]:
    """The blueprint paths the open repairs of `kind` name."""
    placeholder = "imported" if kind == "imported_blueprint" else "blueprint"
    return [
        issue.translation_placeholders[placeholder]
        for issue in ir.async_get(hass).issues.values()
        if issue.domain == DOMAIN
        and issue.translation_key == kind
        and issue.translation_placeholders
    ]


def _shipped(name: str) -> str:
    return (SHIPPED_DIR / name).read_text(encoding="utf-8")


def _stale(name: str) -> str:
    """An earlier version of a blueprint: the same inputs, another mode."""
    return _shipped(name).replace("mode: parallel", "mode: single")


def _imported(source_url: str) -> str:
    """An earlier flip warning, as Home Assistant saves an import from
    `source_url`.
    """
    return _stale(FLIP).replace(
        "  domain: automation\n", f"  domain: automation\n  source_url: {source_url}\n"
    )


def _retired(source_url: str | None = None) -> str:
    """A retired blueprint, as it was last installed or imported."""
    source = f"  source_url: {source_url}\n" if source_url else ""
    return (
        "blueprint:\n"
        "  name: Retired\n"
        "  domain: automation\n"
        f"{source}"
        "  input:\n"
        "    watched: {}\n"
        "triggers:\n"
        "  - trigger: state\n"
        "    entity_id: !input watched\n"
        "actions: []\n"
    )


def _sha256(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


def _recorded(content: str) -> dict[str, Any]:
    """The store, after the integration installed `content` as the flip warning."""
    return {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {FLIP: _sha256(content)},
    }


def _write(hass: HomeAssistant, path: str, content: str) -> None:
    target = Path(hass.config.path("blueprints/automation", path))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _configure(hass: HomeAssistant, path: str) -> dict:
    """Write an automation on the blueprint at `path` into
    `configuration.yaml`, which an automation reload reads.
    """
    inputs: dict[str, object] = (
        {
            "flip_sensor": "sensor.rig_mount_time_to_meridian_flip",
            "notify_target": ["notify.phone"],
        }
        if path.endswith(FLIP)
        else {"watched": "binary_sensor.rig_safety_monitor_unsafe"}
    )
    config = {
        AUTOMATION_DOMAIN: [
            {"alias": "Flip warning", "use_blueprint": {"path": path, "input": inputs}}
        ]
    }
    Path(hass.config.path("configuration.yaml")).write_text(
        yaml.safe_dump(config), encoding="utf-8"
    )
    return config


async def _set_up_automation(hass: HomeAssistant, path: str) -> None:
    assert await async_setup_component(hass, AUTOMATION_DOMAIN, _configure(hass, path))
    await hass.async_block_till_done()


async def _set_up(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _fix(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, path: str
) -> str | None:
    """Confirm the delete repair for `path` as the UI does, and return the
    reason the flow aborted, or None when it completed.
    """
    assert await async_setup_component(hass, "repairs", {})
    (issue_id,) = (
        issue_id
        for (domain, issue_id), issue in ir.async_get(hass).issues.items()
        if domain == DOMAIN
        and issue.translation_key == UNUSED
        and issue.translation_placeholders == {"blueprint": path}
    )
    client = await hass_client()
    started = await client.post(
        "/api/repairs/issues/fix", json={"handler": DOMAIN, "issue_id": issue_id}
    )
    assert started.status == 200, await started.text()
    flow_id = (await started.json())["flow_id"]
    confirmed = await client.post(f"/api/repairs/issues/fix/{flow_id}", json={})
    assert confirmed.status == 200, await confirmed.text()
    return (await confirmed.json()).get("reason")


async def test_setup_installs_every_blueprint(
    hass: HomeAssistant, loaded_entry
) -> None:
    managed = Path(hass.config.path(MANAGED))

    assert {name: (managed / name).read_text(encoding="utf-8") for name in SHIPPED} == {
        name: _shipped(name) for name in SHIPPED
    }


async def test_setup_records_what_it_installed(
    hass: HomeAssistant, hass_storage: dict[str, Any], config_entry, rig
) -> None:
    await _set_up(hass, config_entry)

    assert hass_storage[STORAGE_KEY]["data"] == {
        name: _sha256(_shipped(name)) for name in SHIPPED
    }


async def test_an_untouched_copy_is_updated_under_a_loaded_automation(
    hass: HomeAssistant, hass_storage: dict[str, Any], config_entry, rig
) -> None:
    hass_storage[STORAGE_KEY] = _recorded(_stale(FLIP))
    _write(hass, MANAGED_FLIP, _stale(FLIP))
    await _set_up_automation(hass, MANAGED_FLIP)

    await _set_up(hass, config_entry)

    assert state_of(hass, "automation.flip_warning").attributes["mode"] == "parallel"


async def test_a_copy_from_a_release_that_stored_no_hash_is_updated(
    hass: HomeAssistant, config_entry, rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "custom_components.nina_astrophotography.blueprint_sync.INSTALLED_UNRECORDED",
        frozenset({_sha256(_stale(FLIP))}),
    )
    _write(hass, MANAGED_FLIP, _stale(FLIP))

    await _set_up(hass, config_entry)

    assert Path(hass.config.path(MANAGED, FLIP)).read_text() == _shipped(FLIP)


@pytest.mark.parametrize(
    "installed", [None, "an earlier version"], ids=["no-hash-stored", "hash-stored"]
)
@pytest.mark.parametrize(
    "edited", [_stale(FLIP).encode(), b"\xff\xfe"], ids=["edited", "not-text"]
)
async def test_an_edited_copy_is_kept_and_a_repair_says_it_misses_an_update(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    config_entry,
    rig,
    installed: str | None,
    edited: bytes,
) -> None:
    if installed:
        hass_storage[STORAGE_KEY] = _recorded(installed)
    copy = Path(hass.config.path(MANAGED, FLIP))
    copy.parent.mkdir(parents=True)
    copy.write_bytes(edited)

    await _set_up(hass, config_entry)

    assert copy.read_bytes() == edited
    assert _repairs(hass, "edited_blueprint") == [MANAGED_FLIP]


async def test_an_edit_to_the_shipped_version_raises_no_repair(
    hass: HomeAssistant, hass_storage: dict[str, Any], config_entry, rig
) -> None:
    hass_storage[STORAGE_KEY] = _recorded(_shipped(FLIP))
    _write(hass, MANAGED_FLIP, _stale(FLIP))

    await _set_up(hass, config_entry)

    assert Path(hass.config.path(MANAGED, FLIP)).read_text() == _stale(FLIP)
    assert _repairs(hass, "edited_blueprint") == []


@pytest.mark.parametrize(
    "installed", [None, "an earlier version"], ids=["no-hash-stored", "hash-stored"]
)
async def test_an_edited_copy_survives_the_next_start(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    config_entry,
    rig,
    installed: str | None,
) -> None:
    """Recording the edit's own hash would make the next start overwrite it."""
    if installed:
        hass_storage[STORAGE_KEY] = _recorded(installed)
    _write(hass, MANAGED_FLIP, _stale(FLIP))
    await _set_up(hass, config_entry)

    await async_install_blueprints(hass)

    assert Path(hass.config.path(MANAGED, FLIP)).read_text() == _stale(FLIP)


async def test_a_version_put_back_by_a_downgrade_is_kept_and_raises_a_repair(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    config_entry,
    rig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A release that stored no hash leaves the newer one in the store."""
    monkeypatch.setattr(
        "custom_components.nina_astrophotography.blueprint_sync.INSTALLED_UNRECORDED",
        frozenset({_sha256(_stale(FLIP))}),
    )
    hass_storage[STORAGE_KEY] = _recorded(_shipped(FLIP))
    _write(hass, MANAGED_FLIP, _stale(FLIP))

    await _set_up(hass, config_entry)

    assert Path(hass.config.path(MANAGED, FLIP)).read_text() == _stale(FLIP)
    assert _repairs(hass, "edited_blueprint") == [MANAGED_FLIP]


async def test_a_failed_install_keeps_the_edited_repairs(
    hass: HomeAssistant, config_entry, rig
) -> None:
    _write(hass, MANAGED_FLIP, _stale(FLIP))
    await _set_up(hass, config_entry)
    folder = Path(hass.config.path(MANAGED))
    folder.rename(folder.with_name("moved"))
    folder.write_text("")  # the install cannot create the folder

    await async_install_blueprints(hass)

    assert _repairs(hass, "edited_blueprint") == [MANAGED_FLIP]


async def test_a_current_copy_reloads_nothing(
    hass: HomeAssistant, config_entry, rig
) -> None:
    for name in SHIPPED:
        _write(hass, f"{MANAGED_FOLDER}/{name}", _shipped(name))
    await _set_up_automation(hass, MANAGED_FLIP)
    reloads = async_capture_events(hass, EVENT_AUTOMATION_RELOADED)

    await _set_up(hass, config_entry)

    assert reloads == []


async def test_a_failed_install_still_sets_the_rig_up(
    hass: HomeAssistant, config_entry, rig
) -> None:
    # A file where the folder should be: the install cannot create it.
    _write(hass, MANAGED_FOLDER, "")

    await _set_up(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    ("source_url", "raised"),
    [(OURS, True), ("https://github.com/someone/else/blob/main/flip.yaml", False)],
    ids=["ours", "another-repository"],
)
async def test_an_automation_on_an_imported_copy_raises_a_repair(
    hass: HomeAssistant, config_entry, rig, source_url: str, raised: bool
) -> None:
    _write(hass, IMPORTED_FLIP, _imported(source_url))
    await _set_up_automation(hass, IMPORTED_FLIP)

    await _set_up(hass, config_entry)

    assert _repairs(hass) == ([IMPORTED_FLIP] if raised else [])


async def test_the_repair_clears_once_the_automation_uses_the_managed_copy(
    hass: HomeAssistant, config_entry, rig
) -> None:
    _write(hass, IMPORTED_FLIP, _imported(OURS))
    await _set_up_automation(hass, IMPORTED_FLIP)
    await _set_up(hass, config_entry)

    _configure(hass, MANAGED_FLIP)
    await hass.services.async_call(AUTOMATION_DOMAIN, SERVICE_RELOAD, blocking=True)
    await hass.async_block_till_done()

    assert _repairs(hass) == []


@pytest.mark.parametrize(
    ("path", "content", "raised"),
    [
        (f"{MANAGED_FOLDER}/{RETIRED_ABORT}", _retired(), True),
        (f"dgivens/{RETIRED_ABORT}", _retired(OURS), True),
        (f"someone/{RETIRED_ABORT}", _retired("https://github.com/someone/x"), False),
    ],
    ids=["managed", "imported", "another-repository"],
)
async def test_an_automation_on_a_retired_blueprint_raises_a_repair(
    hass: HomeAssistant, config_entry, rig, path: str, content: str, raised: bool
) -> None:
    _write(hass, path, content)
    await _set_up_automation(hass, path)

    await _set_up(hass, config_entry)

    assert _repairs(hass, "retired_blueprint") == ([path] if raised else [])


async def test_the_retired_repair_clears_once_no_automation_uses_it(
    hass: HomeAssistant, config_entry, rig
) -> None:
    retired = f"{MANAGED_FOLDER}/{RETIRED_ABORT}"
    _write(hass, retired, _retired())
    await _set_up_automation(hass, retired)
    await _set_up(hass, config_entry)

    _configure(hass, MANAGED_FLIP)
    await hass.services.async_call(AUTOMATION_DOMAIN, SERVICE_RELOAD, blocking=True)
    await hass.async_block_till_done()

    assert _repairs(hass, "retired_blueprint") == []


@pytest.mark.parametrize(
    ("path", "content", "raised"),
    [
        (MANAGED_ABORT, _retired(), True),
        (MANAGED_ABORT, "not: a blueprint\n", True),
        (f"dgivens/{RETIRED_ABORT}", _retired(OURS), True),
        (f"someone/{RETIRED_ABORT}", _retired("https://github.com/someone/x"), False),
    ],
    ids=["managed", "managed-that-does-not-load", "imported", "another-repository"],
)
async def test_an_unused_retired_blueprint_of_ours_raises_a_delete_repair(
    hass: HomeAssistant, config_entry, rig, path: str, content: str, raised: bool
) -> None:
    _write(hass, path, content)

    await _set_up(hass, config_entry)

    assert _repairs(hass, UNUSED) == ([path] if raised else [])


@pytest.mark.parametrize("spelling", [MANAGED_ABORT, f"./{MANAGED_ABORT}"])
async def test_a_retired_blueprint_in_use_raises_no_delete_repair(
    hass: HomeAssistant, config_entry, rig, spelling: str
) -> None:
    _write(hass, MANAGED_ABORT, _retired())
    await _set_up_automation(hass, spelling)

    await _set_up(hass, config_entry)

    assert _repairs(hass, UNUSED) == []


async def test_confirming_the_repair_deletes_the_blueprint(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, config_entry, rig
) -> None:
    _write(hass, MANAGED_ABORT, _retired())
    await _set_up(hass, config_entry)

    await _fix(hass, hass_client, MANAGED_ABORT)

    assert not Path(hass.config.path("blueprints/automation", MANAGED_ABORT)).exists()


async def test_confirming_the_repair_after_the_blueprint_was_deleted_clears_it(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, config_entry, rig
) -> None:
    _write(hass, MANAGED_ABORT, _retired())
    await _set_up(hass, config_entry)
    Path(hass.config.path("blueprints/automation", MANAGED_ABORT)).unlink()

    await _fix(hass, hass_client, MANAGED_ABORT)

    assert _repairs(hass, UNUSED) == []


@pytest.mark.parametrize("spelling", [MANAGED_ABORT, f"./{MANAGED_ABORT}"])
async def test_the_repair_keeps_a_blueprint_an_automation_took_up_since(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    config_entry,
    rig,
    spelling: str,
) -> None:
    _write(hass, MANAGED_ABORT, _retired())
    await _set_up(hass, config_entry)
    await _set_up_automation(hass, spelling)

    reason = await _fix(hass, hass_client, MANAGED_ABORT)

    assert reason == "blueprint_in_use"
    assert Path(hass.config.path("blueprints/automation", MANAGED_ABORT)).exists()


async def test_a_blueprint_the_repair_cannot_delete_is_kept(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, config_entry, rig
) -> None:
    _write(hass, MANAGED_ABORT, _retired())
    await _set_up(hass, config_entry)
    folder = Path(hass.config.path(MANAGED))
    folder.chmod(0o555)
    try:
        reason = await _fix(hass, hass_client, MANAGED_ABORT)
    finally:
        folder.chmod(0o755)

    assert reason == "cannot_delete"


async def test_an_automation_taking_up_an_unused_blueprint_swaps_its_repair(
    hass: HomeAssistant, config_entry, rig
) -> None:
    _write(hass, MANAGED_ABORT, _retired())
    await _set_up(hass, config_entry)
    await _set_up_automation(hass, MANAGED_FLIP)

    _configure(hass, MANAGED_ABORT)
    await hass.services.async_call(AUTOMATION_DOMAIN, SERVICE_RELOAD, blocking=True)
    await hass.async_block_till_done()

    assert (_repairs(hass, UNUSED), _repairs(hass, "retired_blueprint")) == (
        [],
        [MANAGED_ABORT],
    )
