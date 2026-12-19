"""Install the shipped automation blueprints, and keep them current.

Home Assistant never updates a blueprint once it is in the config directory,
so an automation would otherwise run the version from the day it was added,
whatever the integration has since fixed. Only a file the integration wrote is
updated: the hash of each is stored as it is installed, and a file that no
longer matches its hash is the user's, so it is left alone and a repair says
what it misses.
"""

import asyncio
import hashlib
import logging
from pathlib import Path
import posixpath
from typing import TYPE_CHECKING

from homeassistant.components.automation import (
    EVENT_AUTOMATION_RELOADED,
    blueprint_in_automation,
)
from homeassistant.components.automation.const import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.automation.helpers import async_get_blueprints
from homeassistant.const import SERVICE_RELOAD
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util.file import write_utf8_file

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.components.blueprint.models import Blueprint

_LOGGER = logging.getLogger(__name__)

SHIPPED_DIR = Path(__file__).parent / "blueprints"
# Home Assistant imports an integration in the executor, so this glob does not
# block the event loop.
SHIPPED = frozenset(path.name for path in SHIPPED_DIR.glob("*.yaml"))
# The folder under `<config>/blueprints/automation/`, and so the prefix of
# every managed blueprint's path.
MANAGED_FOLDER = DOMAIN

# Blueprints no longer shipped. An installed copy is never deleted on its own:
# Home Assistant counts only the automations it has loaded as using one, so a
# disabled automation, or one that failed to load, would lose its blueprint.
# A repair names each copy instead, and offers to delete one nothing uses.
RETIRED = frozenset(
    {"session_shutdown.yaml", "session_startup.yaml", "weather_abort.yaml"}
)

# The SHA-256 of each blueprint last installed, by file name.
STORAGE_KEY = f"{DOMAIN}.blueprints"
STORAGE_VERSION = 1

# The SHA-256 of every version of these blueprints that 2.7.0 to 2.15.0
# installed. Those releases stored no hash, so this is how a file of theirs is
# told from one the user edited. Complete as it stands: later releases store
# the hash.
INSTALLED_UNRECORDED = frozenset(
    {
        # cover_closed_alert.yaml
        "8ceed0bce11fdec89d79d5638a334f0fc93229d82140792127b18c91165e858d",
        # cover_fault_alert.yaml
        "2b488b5c3f62fce89b6dc0c9f1a63725e551194d6d09a37093bde1aac812ee63",
        # flat_panel_left_lit_alert.yaml
        "01aeeb4393d6f26ba5b5bf227a88dfbcb83c5ad9d22a27652aec7f806b7c8729",
        # flat_panel_lit_open_alert.yaml
        "ec2017df025a9f570311754a7d5bbe9b4d470a855026ddd56b4da3919c86196d",
        # guider_not_guiding_alert.yaml
        "483d4c68ad2ddb64ed80ac46c2b842e9a1b98386a56d7c2f6e3dfc28962c05d5",
        # guiding_alert.yaml
        "d2a620490a248fc1edeb95fa188271bf60aff9f2a2a8bf22c510a4d490af07be",
        "187bff7916c13c16155b51a3429ffd54b49131a5cf73b642dfc39de965db7123",
        "2d72650a57929d0a9248e70cca4229c886347b6a775665a66ee6f69bfaa8fd9b",
        # imaging_stall_alert.yaml
        "736fd647f88788d95834feb3e5844cfdf5553c1e7c871b57d916e8c636cca282",
        "45d72216dbad2ce2748506717fcde1527dab53042b18a1e76ba36f4c40e94cc6",
        "7728e1d40da0484b20bc6d091316177c396b8371e46bf5350f3c11dea6132458",
        "18965e83d019ac14267ba47b6529d0f1616b7a1b5b227295a0ee73fb201767ba",
        "9e5abec94409916b5a3d26f0505f7d20f3f331b0faa747a1fb5d46eaa3163fb4",
        # meridian_flip_warning.yaml
        "b1c8ca7855dd3c05bc0a3f1461a422ee00b0dbaa6cd9550a79cea2cacd61cb90",
        # weather_frozen_alert.yaml
        "1d5d8a171edc367cc0f0b6baf2ec83185056ac9ecd566d8dbe64ca0f02aa8f2c",
    }
)

# The repository a copy imported from GitHub names in its `source_url`,
# whichever ref and host the import used.
_IMPORTED_FROM = "dgivens/homeassistant-nina-astrophotography/"
_EDITED = "edited_blueprint"
_IMPORTED = "imported_blueprint"
_RETIRED = "retired_blueprint"
UNUSED = "unused_retired_blueprint"


def _install(
    target: Path, hashes: dict[str, str], written: list[str], withheld: list[str]
) -> None:
    """Copy each shipped blueprint into `target` where it is missing or is an
    earlier version the integration installed, and record its hash in `hashes`.

    Each name written goes in `written`, and each file of the user's that
    misses an update in `withheld`. All three hold what was done even if a
    later file fails.
    """
    target.mkdir(parents=True, exist_ok=True)
    for name in sorted(SHIPPED):
        content = (SHIPPED_DIR / name).read_bytes()
        shipped = _sha256(content)
        installed = target / name
        current = _sha256(installed.read_bytes()) if installed.is_file() else None
        if current != shipped:
            recorded = hashes.get(name)
            ours = {recorded} if recorded else INSTALLED_UNRECORDED
            if current is not None and current not in ours:
                # A downgrade to a release that stored no hash puts back its
                # version and leaves the newer hash.
                if recorded != shipped or current in INSTALLED_UNRECORDED:
                    withheld.append(name)
                continue
            write_utf8_file(str(installed), content, mode="wb")
            written.append(name)
        hashes[name] = shipped


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def async_install_blueprints(hass: HomeAssistant) -> None:
    """Bring the blueprints the integration installed up to the shipped ones,
    reload the automations if any changed, and raise a repair for each file the
    user edited that misses an update.

    A failure is logged, not raised: the rig is still worth setting up.
    """
    target = Path(hass.config.path("blueprints", AUTOMATION_DOMAIN, MANAGED_FOLDER))
    store: Store[dict[str, str]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    written: list[str] = []
    withheld: list[str] = []
    try:
        stored = await store.async_load() or {}
        hashes = dict(stored)
        try:
            await hass.async_add_executor_job(
                _install, target, hashes, written, withheld
            )
        finally:
            if hashes != stored:
                await store.async_save(hashes)
    except (OSError, HomeAssistantError) as err:
        _LOGGER.warning("Could not install the blueprints in %s: %s", target, err)
    else:
        # Only once every file was checked: clearing the repair of one that
        # was not would also forget that the user ignored it.
        _sync_issues(
            hass,
            _EDITED,
            {
                path: {"blueprint": path}
                for path in (f"{MANAGED_FOLDER}/{name}" for name in withheld)
            },
        )
    if not written:
        return
    _LOGGER.info("Updated the blueprints %s in %s", ", ".join(written), target)
    # The reload empties Home Assistant's blueprint cache, so the automations
    # rebuild from the new files; one whose result is unchanged keeps running.
    if hass.services.has_service(AUTOMATION_DOMAIN, SERVICE_RELOAD):
        await hass.services.async_call(AUTOMATION_DOMAIN, SERVICE_RELOAD)


async def async_track_blueprint_users(hass: HomeAssistant) -> None:
    """Raise the blueprint repairs, now and whenever the automations reload,
    which is also when one is saved.
    """

    # Serialised, so a check from an earlier reload cannot finish last.
    lock = asyncio.Lock()

    async def _check(_: Event | None = None) -> None:
        async with lock:
            await _async_raise_blueprint_issues(hass)

    hass.bus.async_listen(EVENT_AUTOMATION_RELOADED, _check)
    await _check()


async def _async_raise_blueprint_issues(hass: HomeAssistant) -> None:
    """Raise a repair for each of our blueprints that should go: an imported
    copy an automation uses, naming the managed copy to move it onto; a
    retired one an automation uses, managed or imported; and a retired one
    nothing uses, which the repair offers to delete.

    The automation is never rewritten: the user changes its blueprint path.
    Home Assistant keeps an automation whose substituted config is unchanged,
    and with it the path it was built from, so moving one onto a copy that
    differs only in metadata or comments clears its repair, and lets the old
    copy be deleted, only at the next restart.
    """
    every = _users(hass)
    users = {
        path: entity_ids
        for path, entity_ids in every.items()
        if Path(path).name in SHIPPED | RETIRED
    }

    blueprints = async_get_blueprints(hass)
    imported: dict[str, dict[str, str]] = {}
    retired: dict[str, dict[str, str]] = {}
    for path, entity_ids in users.items():
        managed = _in_managed_folder(path)
        if not managed:
            try:
                blueprint = await blueprints.async_get_blueprint(path)
            except HomeAssistantError:  # a copy that no longer loads
                continue
            if not _ours(blueprint):
                continue
        automations = _names(hass, entity_ids)
        if Path(path).name in RETIRED:
            retired[path] = {"blueprint": path, "automations": automations}
        elif not managed:
            imported[path] = {
                "imported": path,
                "managed": f"{MANAGED_FOLDER}/{Path(path).name}",
                "automations": automations,
            }

    used = {_key(path) for path in every}
    unused: dict[str, dict[str, str]] = {}
    for path, loaded in (await blueprints.async_get_blueprints()).items():
        if Path(path).name not in RETIRED or _key(path) in used:
            continue
        # A copy in the managed folder is ours wherever it came from, even
        # one that no longer loads; elsewhere only its `source_url` says so.
        if _in_managed_folder(path) or (
            loaded is not None
            and not isinstance(loaded, HomeAssistantError)
            and _ours(loaded)
        ):
            unused[path] = {"blueprint": path}

    _sync_issues(hass, _IMPORTED, imported)
    _sync_issues(hass, _RETIRED, retired)
    _sync_issues(hass, UNUSED, unused, fixable=True)


@callback
def blueprint_in_use(hass: HomeAssistant, path: str) -> bool:
    """Whether a loaded automation uses the blueprint at `path`, however its
    config spells the path.
    """
    key = _key(path)
    return any(_key(used) == key for used in _users(hass))


@callback
def _users(hass: HomeAssistant) -> dict[str, list[str]]:
    """The loaded automations on each blueprint path, as their configs spell it."""
    users: dict[str, list[str]] = {}
    for entity_id in hass.states.async_entity_ids(AUTOMATION_DOMAIN):
        if (path := blueprint_in_automation(hass, entity_id)) is not None:
            users.setdefault(path, []).append(entity_id)
    return users


def _key(path: str) -> str:
    """A blueprint path to compare. Home Assistant joins an automation's path
    to the blueprint folder as written, so `./a.yaml` names `a.yaml`, and on a
    case-insensitive filesystem so does `A.yaml`. Folding case can only make
    two files look like one, which keeps a copy rather than deleting it.
    """
    return posixpath.normpath(path).casefold()


def _in_managed_folder(path: str) -> bool:
    return posixpath.normpath(path).startswith(f"{MANAGED_FOLDER}/")


def _ours(blueprint: Blueprint) -> bool:
    """Whether a copy outside the managed folder was imported from this
    repository.
    """
    return _IMPORTED_FROM in (blueprint.metadata.get("source_url") or "")


def _names(hass: HomeAssistant, entity_ids: list[str]) -> str:
    """The automations' names, sorted, for a repair to list."""
    return ", ".join(
        sorted(
            state.name if (state := hass.states.get(entity_id)) else entity_id
            for entity_id in entity_ids
        )
    )


@callback
def _sync_issues(
    hass: HomeAssistant,
    kind: str,
    found: dict[str, dict[str, str]],
    *,
    fixable: bool = False,
) -> None:
    """Make the open repairs of `kind` exactly the ones for `found`, the
    placeholders of each blueprint path's repair. A fixable repair carries
    its path for the fix flow.
    """
    wanted = {_issue_id(kind, path): path for path in found}
    registry = ir.async_get(hass)
    for domain, issue_id in list(registry.issues):
        if (
            domain == DOMAIN
            and issue_id.startswith(f"{kind}_")
            and issue_id not in wanted
        ):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
    for issue_id, path in wanted.items():
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            data={"path": path} if fixable else None,
            is_fixable=fixable,
            severity=ir.IssueSeverity.WARNING,
            translation_key=kind,
            translation_placeholders=found[path],
        )


def _issue_id(kind: str, path: str) -> str:
    """An id per path; a hash, since paths differing only in case or
    punctuation are distinct files.
    """
    return f"{kind}_" + hashlib.sha256(path.encode()).hexdigest()[:16]
