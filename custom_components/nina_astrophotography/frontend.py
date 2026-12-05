"""Serve the bundled Lovelace cards and register them as dashboard resources."""

import logging
from pathlib import Path

from aiohttp import hdrs, web
from homeassistant.components.lovelace.const import CONF_RESOURCE_TYPE_WS, LOVELACE_DATA
from homeassistant.components.lovelace.resources import (
    ResourceStorageCollection,
    ResourceYAMLCollection,
)
from homeassistant.const import CONF_ID, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.loader import async_get_integration

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

URL_PREFIX = "/nina_astrophotography_static"
WWW_DIR = Path(__file__).parent / "www"
# Listed, so no other file in `www/` becomes a Lovelace resource.
CARD_FILENAMES = (
    "nina-autofocus-card.js",
    "nina-frame-stats-card.js",
    "nina-image-panel-card.js",
    "nina-livestack-card.js",
    "nina-observatory-card.js",
    "nina-site-camera-card.js",
    "nina-sky-map-card.js",
    "nina-weather-card.js",
)


async def async_version(hass: HomeAssistant) -> str:
    """The integration's version, the path segment the cards are served under."""
    integration = await async_get_integration(hass, DOMAIN)
    return str(integration.version)


def card_urls(version: str) -> tuple[str, ...]:
    """Each card's resource URL under `version`."""
    return tuple(f"{URL_PREFIX}/{version}/{filename}" for filename in CARD_FILENAMES)


def _unversioned_urls() -> tuple[str, ...]:
    return tuple(f"{URL_PREFIX}/{filename}" for filename in CARD_FILENAMES)


def _ours(url: str) -> bool:
    return url.startswith(f"{URL_PREFIX}/")


def _path(url: str) -> str:
    return url.split("?", maxsplit=1)[0]


# Set when removing the last entry deletes the resources, so the next entry
# set up re-registers them: `async_setup` runs once per process.
_RESOURCES_REMOVED = "nina_astrophotography_frontend_resources_removed"


class CardFilesView(HomeAssistantView):
    """Serve the files in `www/` under the integration's version.

    Home Assistant's service worker answers these files from its own cache and
    revalidates behind it, whatever the cache headers say, so a file at an
    unchanged URL runs the previous release once after an upgrade. Each release's URLs are ones it has never cached, and a
    card's relative imports resolve under the same version, so a page never
    mixes two releases' modules. Another version's path is a 404, not this
    release's files under an old name.

    The unversioned path serves the same files for resources added by hand in
    YAML, which then survive an upgrade but are open to that cache. `no-cache`
    makes a browser without the worker check every file on each load; an
    unchanged file costs only a 304.

    The route needs no login, because browsers fetch modules without a token.
    Nothing private may go in `www/`.
    """

    url = URL_PREFIX + "/{version}/{filename}"
    extra_urls = [URL_PREFIX + "/{filename}"]
    name = "nina_astrophotography:cards"
    requires_auth = False

    def __init__(self, version: str, filenames: frozenset[str]) -> None:
        self._version = version
        self._filenames = filenames

    async def get(
        self, request: web.Request, filename: str, version: str | None = None
    ) -> web.FileResponse:
        if filename not in self._filenames or version not in (None, self._version):
            raise web.HTTPNotFound
        response = web.FileResponse(WWW_DIR / filename)
        response.headers[hdrs.CACHE_CONTROL] = "no-cache"
        return response


async def async_serve_cards(hass: HomeAssistant) -> None:
    """Serve `www/`. Call this once: a view cannot be registered twice."""
    filenames = await hass.async_add_executor_job(
        lambda: frozenset(path.name for path in WWW_DIR.iterdir() if path.is_file())
    )
    hass.http.register_view(CardFilesView(await async_version(hass), filenames))


async def _async_ensure_loaded(resources: ResourceStorageCollection) -> None:
    """Load the collection, which answers `async_items()` empty until then.

    Home Assistant's own ensure-loaded step is private.
    """
    if not resources.loaded:
        await resources.async_load()
        resources.loaded = True


async def async_register_frontend_resources(hass: HomeAssistant) -> None:
    """Register each card as a Lovelace resource.

    Never fails the integration: a broken resource store costs the cards,
    not the entities and actions.
    """
    try:
        await _async_register_frontend_resources(hass)
    except Exception:  # Broad on purpose: see the docstring.
        _LOGGER.exception("Could not register the bundled Lovelace cards")


async def _async_register_frontend_resources(hass: HomeAssistant) -> None:
    """Register each card as a Lovelace resource under this version's URL."""
    # Lovelace is absent from a configuration without `default_config`.
    lovelace_data = hass.data.get(LOVELACE_DATA)
    if lovelace_data is None:
        _LOGGER.warning(
            "Lovelace isn't set up, so the bundled cards can't register "
            "themselves as dashboard resources. Add `default_config:` or "
            "`lovelace:` to configuration.yaml, or add them under "
            "Resources yourself."
        )
        return
    resources = lovelace_data.resources
    version = await async_version(hass)
    current = card_urls(version)

    # A YAML collection cannot be written to.
    if isinstance(resources, ResourceYAMLCollection):
        _warn_about_yaml_resources(resources, current)
        return

    await _async_ensure_loaded(resources)

    # An upgrade leaves each card saved under the previous release's URL, which
    # is moved to this release's in place. A card no longer shipped has nowhere
    # to move, and every dashboard load would request it and get a 404.
    items = resources.async_items()
    registered = {_path(item[CONF_URL]) for item in items}
    for item in items:
        url = item[CONF_URL]
        if not _ours(url) or _path(url) in current:
            continue
        moved = f"{URL_PREFIX}/{version}/{_path(url).rsplit('/', maxsplit=1)[1]}"
        if moved in current and moved not in registered:
            await resources.async_update_item(item[CONF_ID], {CONF_URL: moved})
            registered.add(moved)
            _LOGGER.debug("Moved the Lovelace resource %s to %s", url, moved)
        else:
            await resources.async_delete_item(item[CONF_ID])
            _LOGGER.debug("Removed the stale Lovelace resource %s", url)

    for url in current:
        if url in registered:
            continue
        await resources.async_create_item(
            {CONF_RESOURCE_TYPE_WS: "module", CONF_URL: url}
        )
        _LOGGER.debug("Registered %s as a Lovelace resource", url)


def _warn_about_yaml_resources(
    resources: ResourceYAMLCollection, current: tuple[str, ...]
) -> None:
    """Name the resources an operator managing them in YAML must change.

    A card counts as registered at this version's URL or the unversioned one,
    which survives an upgrade without an edit.
    """
    registered = [item[CONF_URL] for item in resources.async_items()]
    paths = {_path(url) for url in registered}
    served = {*current, *_unversioned_urls()}
    if stale := sorted(
        url for url in registered if _ours(url) and _path(url) not in served
    ):
        _LOGGER.warning(
            "These Lovelace resources point at files this version doesn't "
            "serve. Remove them from the `resources:` key of your "
            "`lovelace:` config:\n%s",
            "\n".join(f"  - {url}" for url in stale),
        )
    if missing := [
        unversioned
        for unversioned, versioned in zip(_unversioned_urls(), current, strict=True)
        if unversioned not in paths and versioned not in paths
    ]:
        _LOGGER.warning(
            "Lovelace resources are managed through YAML "
            "(`lovelace: mode: yaml` in configuration.yaml), so the "
            "bundled cards can't register themselves. Add these under "
            "the `resources:` key of your `lovelace:` config, or switch "
            "to `resource_mode: storage` to keep YAML dashboards while "
            "letting resources register automatically:\n%s",
            "\n".join(f'  - url: "{url}"\n    type: module' for url in missing),
        )


async def async_unregister_frontend_resources(hass: HomeAssistant) -> None:
    """Delete the bundled Lovelace resources. Never fails the entry removal."""
    try:
        await _async_unregister_frontend_resources(hass)
    except Exception:  # Broad on purpose: see the docstring.
        _LOGGER.exception("Could not remove the bundled Lovelace cards")


async def _async_unregister_frontend_resources(hass: HomeAssistant) -> None:
    """Delete each card's Lovelace resource; YAML resources are the user's."""
    lovelace_data = hass.data.get(LOVELACE_DATA)
    if lovelace_data is None:
        return
    resources = lovelace_data.resources
    if isinstance(resources, ResourceYAMLCollection):
        return

    await _async_ensure_loaded(resources)

    for item in resources.async_items():
        if _ours(item[CONF_URL]):
            await resources.async_delete_item(item[CONF_ID])
    hass.data[_RESOURCES_REMOVED] = True


async def async_ensure_frontend_resources(hass: HomeAssistant) -> None:
    """Re-register the bundled cards if removing an entry deleted them."""
    if hass.data.pop(_RESOURCES_REMOVED, False):
        await async_register_frontend_resources(hass)
