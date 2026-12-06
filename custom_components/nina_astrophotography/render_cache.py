"""The image proxy's renders, kept so that every dashboard showing a frame
costs N.I.N.A. one render of it.

Each open card asks for the frame it shows, at its own width, and N.I.N.A.
renders a JPEG per request on the imaging PC.
"""

import asyncio
from collections import OrderedDict
from collections.abc import Callable, Coroutine, Hashable
from functools import partial
from typing import Any

MAX_RENDERS = 32
"""A preview strip's thumbnails, and the previews of a few frames."""

MAX_BYTES = 16 * 1024 * 1024
"""A full-size render of a large sensor's frame is several megabytes."""

# Powers of two and the steps halfway between. N.I.N.A. renders a frame at full
# size before scaling it, so a wider render costs the rig little more: coarse
# steps let cards of nearby widths and pixel ratios share one render.
_WIDTHS = (128, 192, 256, 384, 512, 768, 1024, 1536, 2048, 3072, 4096)
_WIDE_STEP = 1024


def width_bucket(width: int) -> int:
    """The width to render for a card asking for `width`: never narrower."""
    for bucket in _WIDTHS:
        if width <= bucket:
            return bucket
    return -(-width // _WIDE_STEP) * _WIDE_STEP


type Fetch = Callable[[], Coroutine[Any, Any, bytes]]


class RenderCache:
    """Renders by key, the least recently used dropped first past
    `max_renders` or `max_bytes`, with one fetch in flight per key shared by
    every request for it.

    A fetch that fails is not kept, and each request waiting on it gets its
    error. One waiter cancelled, as when its client goes away, leaves the fetch
    running for the rest.
    """

    def __init__(
        self, max_renders: int = MAX_RENDERS, max_bytes: int = MAX_BYTES
    ) -> None:
        self._max_renders = max_renders
        self._max_bytes = max_bytes
        self._kept: OrderedDict[Hashable, bytes] = OrderedDict()
        self._kept_bytes = 0
        self._fetching: dict[Hashable, asyncio.Task[bytes]] = {}

    async def get(self, key: Hashable, fetch: Fetch) -> bytes:
        """The render kept under `key`, else the one `fetch` returns."""
        if (render := self._kept.get(key)) is not None:
            self._kept.move_to_end(key)
            return render
        if (task := self._fetching.get(key)) is None:
            task = asyncio.create_task(fetch())
            self._fetching[key] = task
            # Before any waiter's, so it runs first: the key is free again
            # before a waiter resumes.
            task.add_done_callback(partial(self._settle, key))
        # Not `await task`, nor `shield`: cancelling a waiter must not cancel
        # the fetch, and a shield reports a failure its gone waiter missed.
        await asyncio.wait((task,))
        return task.result()

    def _settle(self, key: Hashable, task: asyncio.Task[bytes]) -> None:
        # `exception()` marks a failure retrieved, so one every waiter left
        # before is not reported.
        del self._fetching[key]
        if not task.cancelled() and task.exception() is None:
            self._keep(key, task.result())

    def _keep(self, key: Hashable, render: bytes) -> None:
        if len(render) > self._max_bytes:
            return
        self._kept[key] = render
        self._kept_bytes += len(render)
        while len(self._kept) > self._max_renders or self._kept_bytes > self._max_bytes:
            _, dropped = self._kept.popitem(last=False)
            self._kept_bytes -= len(dropped)
