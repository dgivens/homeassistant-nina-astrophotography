"""Push, poll and `/event-history` replay are one idempotent fold.

Asserted through `coordinator.data`, the published snapshot every entity reads,
and the light.
"""

from datetime import datetime

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.nina_astrophotography.api.errors import (
    NinaConnectionError,
    NinaEndpointError,
)
from custom_components.nina_astrophotography.api.v2.client import NinaClientV2
from helpers import load_fixture, state_of
from scenarios.fake_rig import FakeRig

LIGHT = "light.n_i_n_a_flat_panel_light"
AT = "2026-09-05T01:41:53.9-05:00"

pytestmark = pytest.mark.usefixtures("inside_the_dawn_session")


def _count(entry: MockConfigEntry) -> int:
    return entry.runtime_data.coordinator.data.session.image_count


@pytest.mark.parametrize("deliveries", [1, 2], ids=["once", "redelivered"])
async def test_a_pushed_frame_is_published_at_once_and_folded_once(
    hass: HomeAssistant, loaded_entry, push, rig, deliveries: int
) -> None:
    """`async_set_updated_data`, not `async_request_refresh` — that single line
    is what makes the design push-first rather than socket-as-a-hint. Frame
    identity is `(Date, Filename)`, identical on the push and poll paths, so a
    redelivery must not move the count.
    """
    before = _count(loaded_entry)
    for _ in range(deliveries):
        push(load_fixture("live_image_save_push.json"))
        await hass.async_block_till_done()
    assert _count(loaded_entry) == before + 1


@pytest.mark.synthetic
async def test_a_disconnect_event_refetches_the_snapshot_before_the_next_tick(
    hass: HomeAssistant, loaded_entry, push, rig: FakeRig
) -> None:
    """§6.4: a device dropping out must not sit until the next 10 s poll.

    The flat panel's down block is captured, but `equipment_disconnected` also
    carries the derived camera, safety monitor and switch hub blocks.
    """
    rig.requests.clear()
    rig.goto("equipment_disconnected")
    push({"Event": "FLAT-DISCONNECTED", "Time": AT})
    await hass.async_block_till_done()
    assert rig.reads("/equipment/info") == 1
    assert state_of(hass, LIGHT).state == "unavailable"


async def test_a_push_cannot_resurrect_a_failed_poll(
    hass: HomeAssistant, outage, loaded_entry, push, advance
) -> None:
    """`async_set_updated_data` sets `last_update_success`, so an ungated push
    would report eleven devices available on a rig that is still unreachable.
    The fold still takes the frame — it appears once the rig answers again.
    """
    before = _count(loaded_entry)
    await outage()
    push(load_fixture("live_image_save_push.json"))
    await hass.async_block_till_done()
    assert state_of(hass, LIGHT).state == "unavailable"

    await advance("imaging")
    assert _count(loaded_entry) == before + 1


async def test_setup_replays_the_event_history(loaded_entry, rig) -> None:
    """What the socket could not deliver, because it was not connected yet: the
    entry knows about an autofocus that finished before Home Assistant started.
    """
    autofocus = loaded_entry.runtime_data.coordinator.data.session.autofocus
    assert autofocus.last_finished_at == datetime.fromisoformat(
        # The newest AUTOFOCUS-FINISHED of the dawn history, to the microsecond
        # the mapper truncates the wire's 100 ns to.
        "2026-09-04T03:21:11.414439-05:00"
    )


async def test_a_replayed_event_pushed_live_is_not_folded_again(
    hass: HomeAssistant, loaded_entry, push, rig
) -> None:
    """One ledger covers both paths, so an event the replay already took is
    dropped rather than appended a second time.

    `is`, not `==`: a duplicate fold publishes an equal snapshot, so only the
    identity of the published object shows that nothing was folded at all.
    """
    coordinator = loaded_entry.runtime_data.coordinator
    history = load_fixture("dawn_event_history.json")
    replayed = next(
        event for event in reversed(history) if event["Event"] == "AUTOFOCUS-FINISHED"
    )

    before = coordinator.data
    push({"Event": "AUTOFOCUS-FINISHED", "Time": AT})  # not in the history
    await hass.async_block_till_done()
    published = coordinator.data
    push(replayed)
    await hass.async_block_till_done()

    assert published is not before  # the unseen event was folded
    assert coordinator.data is published  # the replayed one never reached it


async def _tick(hass: HomeAssistant, freezer, seconds: float) -> None:
    freezer.tick(seconds)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_only_a_socket_reconnect_reseeds_and_replays(
    hass: HomeAssistant, loaded_entry, rig: FakeRig, socket_state
) -> None:
    """A reconnect needs both halves: `/event-history` carries `{Event, Time}`
    only, so the statistics a missed `IMAGE-SAVE` push held come back from
    `?all=true` and nowhere else. The FIRST connection does neither at once:
    setup has just done both, and only the next poll replays, for the moments
    before it connected.
    """
    rig.requests.clear()

    socket_state(loaded_entry, connected=True)
    await hass.async_block_till_done()
    first = (rig.reseeds(), rig.reads("/event-history"))
    socket_state(loaded_entry, connected=False)
    socket_state(loaded_entry, connected=True)
    await hass.async_block_till_done()

    assert (first, (rig.reseeds(), rig.reads("/event-history"))) == ((0, 0), (1, 1))


async def test_a_restart_replays_the_new_processs_event_history(
    loaded_entry, advance, rig: FakeRig
) -> None:
    """A restart resets `/event-history`, so the once-per-entry replay latch is
    scoped to the process it replayed.
    """
    rig.requests.clear()
    await advance("nina_restarted")
    assert rig.reads("/event-history") == 1


async def test_an_event_history_this_build_does_not_serve_is_replayed_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, rig: FakeRig, monkeypatch
) -> None:
    """A 404 cannot start working, and the setup replay would otherwise ask
    again on every 10 s tick.

    Injected rather than served from a rig state: every state serves
    `/event-history`, and dropping the route from one would rewrite a catalogue
    entry other tests read.
    """
    asked = 0

    async def not_served(self, generation=None):
        nonlocal asked
        asked += 1
        raise NinaEndpointError("no /event-history")

    monkeypatch.setattr(NinaClientV2, "get_events", not_served)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await config_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert asked == 1


async def test_a_failed_replay_after_a_reconnect_is_retried_a_minute_later(
    hass: HomeAssistant,
    loaded_entry,
    rig: FakeRig,
    socket_state,
    freezer,
    monkeypatch,
) -> None:
    """`/event-history` sends everything the process has kept, to a rig that
    may be imaging, so a failure is not retried on every tick.
    """
    replay = NinaClientV2.get_events
    failures = 1

    async def flaky(self, generation=None):
        nonlocal failures
        if failures:
            failures -= 1
            raise NinaConnectionError("timed out")
        return await replay(self, generation)

    socket_state(loaded_entry, connected=True)
    await _tick(hass, freezer, 11)
    monkeypatch.setattr(NinaClientV2, "get_events", flaky)
    socket_state(loaded_entry, connected=False)
    socket_state(loaded_entry, connected=True)
    await hass.async_block_till_done()
    rig.requests.clear()

    await _tick(hass, freezer, 11)
    soon = rig.reads("/event-history")
    await _tick(hass, freezer, 61)
    assert (soon, rig.reads("/event-history")) == (0, 1)


async def test_a_build_without_event_history_is_asked_once_per_drop(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    rig: FakeRig,
    socket_state,
    freezer,
    monkeypatch,
) -> None:
    asked = 0

    async def not_served(self, generation=None):
        nonlocal asked
        asked += 1
        raise NinaEndpointError("no /event-history")

    monkeypatch.setattr(NinaClientV2, "get_events", not_served)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    socket_state(config_entry, connected=True)
    socket_state(config_entry, connected=False)
    socket_state(config_entry, connected=True)
    await hass.async_block_till_done()
    for _ in range(3):
        await _tick(hass, freezer, 11)
    assert asked == 2


async def test_events_are_not_replayed_while_the_socket_is_down(
    hass: HomeAssistant, loaded_entry, rig: FakeRig, socket_state, freezer
) -> None:
    socket_state(loaded_entry, connected=True)
    await _tick(hass, freezer, 11)
    socket_state(loaded_entry, connected=False)
    rig.requests.clear()
    for _ in range(2):
        await _tick(hass, freezer, 11)
    assert rig.reads("/event-history") == 0
