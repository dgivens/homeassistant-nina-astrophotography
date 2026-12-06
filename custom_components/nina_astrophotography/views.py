"""Proxy frames from the image history and live stacks, so a card fetches
from Home Assistant's own origin.

N.I.N.A. serves plain HTTP, and a browser refuses an HTTPS dashboard's fetch
of it as mixed content.

A width is rounded up to a `width_bucket`, and each rig's renders are kept on
its entry, keyed on what identifies the frame or stack, so every dashboard
showing it shares one render.
"""

from datetime import datetime
from functools import partial

from aiohttp import web
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView

from .api.errors import NinaCommandError, NinaError, NinaNoImageError
from .api.v2.client import IMAGE_QUALITY
from .const import DOMAIN
from .coordinator import NinaRuntimeData
from .render_cache import width_bucket


def _runtime_for_entity(hass: HomeAssistant, entity_id: str) -> NinaRuntimeData | None:
    """The rig's runtime data behind one of its entities, or `None` if the
    entity or its loaded entry cannot be found.
    """
    entity_entry = er.async_get(hass).async_get(entity_id)
    if entity_entry is None or entity_entry.platform != DOMAIN:
        return None
    if entity_entry.config_entry_id is None:
        return None
    entry = hass.config_entries.async_get_entry(entity_entry.config_entry_id)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        return None
    return entry.runtime_data


def _bad_image_request() -> web.Response:
    return web.Response(
        status=400,
        text=(
            "index must be >= 0, quality between 1 and 100, width >= 1, "
            "date an ISO 8601 time with an offset"
        ),
    )


class NinaImageProxyView(HomeAssistantView):
    """`GET /api/nina_astrophotography/image/{entity_id}/{index}`.

    `index` is a `recent_frames` entry's `age`, 0 the newest frame of any
    type, and `date` that entry's own `date`: with it a render is of that frame
    or none, however many the rig saved since the card's list. `width` scales
    the frame down to at least that many pixels across. `thumbnail=true` asks
    for the rig's own thumbnail before a render, which `get_thumbnail_bytes`
    says is not always that frame's: a preview only, never what a frame's
    readings are shown over.

    Only a request with a `date` is served from the renders kept: without one,
    `index` names whichever frame is that old when the rig is asked.
    """

    url = "/api/nina_astrophotography/image/{entity_id}/{index}"
    name = "api:nina_astrophotography:image"

    async def get(
        self, request: web.Request, entity_id: str, index: str
    ) -> web.Response:
        try:
            frame_index = int(index)
            quality = int(request.query.get("quality", IMAGE_QUALITY))
            width = int(request.query["width"]) if "width" in request.query else None
            date = (
                datetime.fromisoformat(request.query["date"])
                if "date" in request.query
                else None
            )
        except ValueError:
            return _bad_image_request()
        if (
            frame_index < 0
            or not 1 <= quality <= 100
            or (width is not None and width < 1)
            or (date is not None and date.tzinfo is None)
        ):
            return _bad_image_request()

        hass: HomeAssistant = request.app[KEY_HASS]
        runtime = _runtime_for_entity(hass, entity_id)
        if runtime is None:
            return web.Response(status=404)

        client = runtime.coordinator.client
        if width is not None:
            width = width_bucket(width)
        # The card omits the parameter to ask for the linear frame.
        auto_prepare = request.query.get("autoPrepare") == "true"
        thumbnail = request.query.get("thumbnail") == "true"

        fetch = partial(
            client.get_recent_image_bytes,
            frame_index,
            quality=quality,
            auto_prepare=auto_prepare,
            width=width,
            thumbnail=thumbnail,
            date=date,
        )
        try:
            if date is None:
                image_bytes = await fetch()
            else:
                # Not `frame_index`: with a date the frame is the same whatever the
                # age; only whether it is found depends on it.
                key = ("image", date, width, quality, auto_prepare, thumbnail)
                image_bytes = await runtime.renders.get(key, fetch)
        except NinaNoImageError, NinaCommandError:
            # An empty history, or an index no longer held.
            return web.Response(status=404)
        except NinaError:
            return web.Response(status=502)
        return _jpeg(image_bytes)


class NinaLivestackProxyView(HomeAssistantView):
    """`GET /api/nina_astrophotography/livestack/{entity_id}?target=…&filter=…`.

    One target and filter's stack, as `image.livestack`'s `stacks` lists them.
    Both are in the query, since either may hold a `/`. `width` scales the
    stack down to at least that many pixels across. A render serves every
    request for the stack until its next `STACK-UPDATED`.

    Only a pair the rig itself listed is fetched: the two strings become path
    segments on the rig, and an arbitrary one can reach a route that is not an
    image.
    """

    url = "/api/nina_astrophotography/livestack/{entity_id}"
    name = "api:nina_astrophotography:livestack"

    async def get(self, request: web.Request, entity_id: str) -> web.Response:
        target = request.query.get("target", "")
        filter_name = request.query.get("filter", "")
        try:
            quality = int(request.query.get("quality", IMAGE_QUALITY))
            width = int(request.query["width"]) if "width" in request.query else None
        except ValueError:
            return _bad_livestack_request()
        if (
            not target
            or not filter_name
            or not 1 <= quality <= 100
            or (width is not None and width < 1)
        ):
            return _bad_livestack_request()

        hass: HomeAssistant = request.app[KEY_HASS]
        runtime = _runtime_for_entity(hass, entity_id)
        if runtime is None or runtime.coordinator.data is None:
            return web.Response(status=404)
        stack = next(
            (
                stack
                for stack in runtime.coordinator.data.stacks
                if stack.target == target and stack.filter_name == filter_name
            ),
            None,
        )
        if stack is None:
            return web.Response(status=404)

        client = runtime.coordinator.client
        if width is not None:
            width = width_bucket(width)
        key = ("livestack", target, filter_name, stack.updated, width, quality)
        try:
            image_bytes = await runtime.renders.get(
                key,
                partial(
                    client.get_livestack_image_bytes,
                    target,
                    filter_name,
                    quality=quality,
                    width=width,
                ),
            )
        except NinaNoImageError, NinaCommandError:
            # No such stack, or one a N.I.N.A. restart dropped.
            return web.Response(status=404)
        except NinaError:
            return web.Response(status=502)
        return _jpeg(image_bytes)


def _bad_livestack_request() -> web.Response:
    return web.Response(
        status=400,
        text="target and filter are required, quality between 1 and 100, width >= 1",
    )


def _jpeg(image_bytes: bytes) -> web.Response:
    return web.Response(
        body=image_bytes,
        content_type="image/jpeg",
        # Fetched through a signed URL, a short-lived bearer credential.
        headers={"Cache-Control": "no-store"},
    )


def async_register_views(hass: HomeAssistant) -> None:
    """Register the proxies once, regardless of how many entries load."""
    hass.http.register_view(NinaImageProxyView())
    hass.http.register_view(NinaLivestackProxyView())
