"""The image proxy's kept renders and their single fetch per key.

Through the proxy, `tests/ha/test_views.py` holds which requests share a render;
this holds what a request racing a fetch gets.
"""

import asyncio
import contextlib
import gc

from nina_astrophotography.render_cache import RenderCache, width_bucket
import pytest


class _Renders:
    """Fetches that record which keys reached the rig."""

    def __init__(self) -> None:
        self.fetched: list[str] = []

    def of(self, key: str, size: int = 1):
        async def fetch() -> bytes:
            self.fetched.append(key)
            return bytes(size)

        return fetch


async def test_a_failed_fetch_reaches_every_request_waiting_on_it() -> None:
    cache = RenderCache()
    release = asyncio.Event()
    fetches = 0

    async def unreachable() -> bytes:
        nonlocal fetches
        fetches += 1
        await release.wait()
        raise ConnectionError("rig unreachable")

    waiting = [asyncio.create_task(cache.get("frame", unreachable)) for _ in range(2)]
    await asyncio.sleep(0)
    release.set()
    results = await asyncio.gather(*waiting, return_exceptions=True)
    assert fetches == 1
    assert all(isinstance(result, ConnectionError) for result in results)


async def test_a_request_cancelled_leaves_the_fetch_to_the_others() -> None:
    """The first request starts the fetch, and its client may leave first."""
    cache = RenderCache()
    release = asyncio.Event()

    async def held() -> bytes:
        await release.wait()
        return b"frame"

    first = asyncio.create_task(cache.get("frame", held))
    second = asyncio.create_task(cache.get("frame", held))
    await asyncio.sleep(0)
    first.cancel()
    release.set()
    assert await second == b"frame"


async def test_a_fetch_failing_after_every_request_left_is_not_reported() -> None:
    """A rig off the network fails each fetch only at the timeout, often after
    the card asking has gone; asyncio reports an exception nothing retrieved.
    """
    cache = RenderCache()
    release = asyncio.Event()
    reported: list[dict] = []
    asyncio.get_running_loop().set_exception_handler(
        lambda _loop, context: reported.append(context)
    )

    async def unreachable() -> bytes:
        await release.wait()
        raise ConnectionError("rig unreachable")

    waiting = asyncio.create_task(cache.get("frame", unreachable))
    await asyncio.sleep(0)
    waiting.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await waiting
    release.set()
    for _ in range(3):
        await asyncio.sleep(0)
    gc.collect()
    assert reported == []


@pytest.mark.parametrize(
    ("limits", "gets", "kept", "dropped"),
    [
        ({"max_renders": 2}, [("a", 1), ("b", 1), ("a", 1), ("c", 1)], "a", "b"),
        ({"max_bytes": 10}, [("a", 4), ("b", 4), ("a", 4), ("c", 4)], "a", "b"),
        ({"max_bytes": 10}, [("b", 4), ("a", 11)], "b", "a"),
    ],
    ids=["least recent past the count", "least recent past the bytes", "too large"],
)
async def test_which_render_the_limits_drop(
    limits: dict[str, int], gets: list[tuple[str, int]], kept: str, dropped: str
) -> None:
    cache = RenderCache(**limits)
    renders = _Renders()
    for key, size in gets:
        await cache.get(key, renders.of(key, size))
    renders.fetched.clear()
    await cache.get(kept, renders.of(kept))
    await cache.get(dropped, renders.of(dropped))
    assert renders.fetched == [dropped]


@pytest.mark.parametrize(
    ("width", "bucket"),
    [
        (1, 128),
        (128, 128),
        (129, 192),
        (640, 768),
        (1000, 1024),
        (1290, 1536),
        (1600, 2048),
        (4096, 4096),
        (4097, 5120),
    ],
)
def test_a_width_rounds_up_to_its_bucket(width: int, bucket: int) -> None:
    assert width_bucket(width) == bucket
