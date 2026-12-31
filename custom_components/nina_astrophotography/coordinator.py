"""The DataUpdateCoordinator: the I/O, and the frame and event sets it owns.

`session.py` folds those sets statelessly; the polling decisions live in
`polling.py`. Four writers touch the sets — the poll, the socket, the
/event-history replay and the restart reseed — so `NinaData` is assembled
with no `await` between reading them and freezing it. Otherwise a poll
awaiting /equipment/info while IMAGE-SAVE arrives publishes a read from
before the event, and the frame appears, vanishes and reappears.

The slower tiers run behind the one 10 s tick; `_run_tiers` decides which are
due.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api.errors import NinaEndpointError, NinaError, NinaRequestError
from .api.models import (
    AutoFocusReport,
    EquipmentSnapshot,
    FlatsStatus,
    FlipReading,
    Frame,
    LivestackStatus,
    MeridianFlip,
    NinaEvent,
    ProfileSettings,
    SequenceNode,
    SessionStats,
    StackState,
    VersionInfo,
)
from .api.v2 import NinaClientV2, NinaEventStream
from .api.v2.events import MAX_RECONNECT_DELAY
from .const import (
    CONF_HOST,
    DEFAULT_OUTAGE_GRACE,
    DEFAULT_ROLLOVER_HOUR,
    DEFAULT_WEATHER_FREEZE_STATION,
    DEFAULT_WEATHER_FREEZE_WEB,
    WEATHER_FREEZE_LIT_NIGHT,
)
from .derive import flip_offset_minutes, sun_altitude
from .device import KINDS
from .polling import (
    AreaClock,
    CoverClosedLatch,
    CoverFaultHold,
    EndedWait,
    EventLedger,
    FreezeWindows,
    GuideRms,
    GuiderStopLatch,
    GuideRun,
    OutageGrace,
    ReseedGuard,
    RestartCut,
    RestartDetector,
    StaleLostLockLatch,
    StarLosses,
    TierSchedule,
    Wait,
    WaitLedger,
    WeatherFreeze,
    imaging,
    restart_cut,
)
from .render_cache import RenderCache
from .sequence import SequenceArea, current_wait, running, running_area, target_name
from .session import (
    RecentFrame,
    autofocus_running,
    flip_ended,
    fold,
    last_cover_move,
    latest_guider_start,
    latest_guider_stop,
    latest_stack,
    latest_target,
    meridian_flip,
    pending_guider_stop,
    recent_frames,
    scheduler_wait,
    stacks,
)

_LOGGER = logging.getLogger(__name__)

FAST_INTERVAL = timedelta(seconds=10)

# How long the event socket may stay down while polls succeed before the log
# says so: twice the socket's longest backoff, so a socket that reconnects on
# the attempt after a full capped wait never trips it.
SOCKET_QUIET = 2 * MAX_RECONNECT_DELAY
# How late the socket can notice a silent drop: its 30 s heartbeat, then its
# 60 s receive timeout. Events may be missing from this long before.
_DROP_NOTICED_WITHIN = timedelta(seconds=90)
# Between retries of a failed `/event-history` replay after a drop: it sends
# everything the process has kept, to a rig that may be imaging.
_REPLAY_RETRY_SECONDS = 60.0
# The second tree read after a park: long enough for the next instruction to
# have started, and well inside the stall alert's two-minute hold.
_PARK_REREAD = 60.0

# endpoint -> (the attribute the model is stored on, the client getter).
_TIER_READS: dict[str, tuple[str, str]] = {
    "/sequence/json": ("_sequence", "get_sequence"),
    "/flats/status": ("_flats", "get_flats"),
    "/livestack/status": ("_livestack", "get_livestack"),
    "/profile/show": ("_profile", "get_profile"),
    "/equipment/focuser/last-af": ("_last_autofocus", "get_last_autofocus"),
}

# Read every five minutes whatever the events say. `/flats/status` has no event
# (the FLAT-* events are the panel, not the flat wizard), and a rejected
# autofocus announces nothing, so its report must not go unread.
_FLOOR_ENDPOINTS = (
    "/flats/status",
    "/livestack/status",
    "/profile/show",
    "/equipment/focuser/last-af",
)

# Published until the endpoint first answers, and for good if it is not served.
_NO_FLATS = FlatsStatus(state=None, total_iterations=None, completed_iterations=None)
_NO_LIVESTACK = LivestackStatus(running=False, raw_state="")
_NO_PROFILE = ProfileSettings(
    focal_length=None,
    pixel_size=None,
    r_squared_threshold=None,
    min_minutes_after_meridian=None,
    max_minutes_after_meridian=None,
    use_side_of_pier=None,
    site_latitude=None,
    site_longitude=None,
    site_elevation=None,
    dome_close_on_unsafe=None,
    dome_refuse_unsafe_shutter_move=None,
    dome_refuse_open_without_safety_monitor=None,
    dome_refuse_unpark_while_shut=None,
    dome_park_mount_before_shutter_move=None,
    dome_park_before_shutter_move=None,
    dome_find_home_before_park=None,
    rotator_range=None,
)


def _seconds_since(moment: float | None) -> float:
    """Seconds since a `time.monotonic()` mark; infinite when there is none."""
    if moment is None:
        return float("inf")
    return time.monotonic() - moment


@dataclass(frozen=True, slots=True)
class NinaData:
    """One published snapshot. Frozen, and assembled without awaiting."""

    snapshot: EquipmentSnapshot
    session: SessionStats
    sequence: SequenceNode | None
    flats: FlatsStatus
    livestack: LivestackStatus
    stack: StackState | None
    """What `image.livestack` fetches; None until a stack has updated."""
    stacks: tuple[StackState, ...]
    """Every stack updated this session, newest first."""
    target: str | None
    """What the sequence is shooting: the newest `TS-*TARGETSTART`'s name, else
    the innermost `TargetName` in `/sequence/json`. Unlike
    `session.last_frame.target_name`, it moves before a new target's first
    sub."""
    autofocus_report: AutoFocusReport | None
    """The newest `/equipment/focuser/last-af`, or `None` if none was ever run.
    It survives a restart, so it is dated against the session before use."""
    recent_frames: tuple[RecentFrame, ...]
    """The newest frames of any type, then the newest lights, newest first,
    bounded. See `session.recent_frames`."""
    profile: ProfileSettings
    generation: str | None
    version: VersionInfo
    imaging: bool
    """The activity heuristic, computed once per tick for both the tier
    schedule and `binary_sensor.imaging`."""
    running: bool
    """Whether the sequencer is executing, which it is while Target Scheduler
    waits out a start window and `imaging` is false. See `sequence.running`."""
    wait: Wait | None
    """The deliberate wait the rig is in: Target Scheduler's for a target
    window, or a wait instruction of the sequence's own, however short."""
    recent_waits: tuple[EndedWait, ...]
    """The waits that have ended, newest first, bounded. Empty after a Home
    Assistant restart."""
    guider_stopped: bool
    """Whether a `LostLock` is a stop's leftover rather than a guider hunting
    for its star: a `GUIDER-STOP` still in force, or a `LostLock` held too
    long with no `GUIDER-START` since."""
    guide_rms: GuideRms
    """The current guiding run's RMS. See `GuideRun`."""
    star_losses: int
    """Guide stars lost mid-guiding in the last 30 minutes, with no stop,
    meridian flip or autofocus to explain them. See `StarLosses`."""
    meridian_flip: MeridianFlip | None
    """The flip N.I.N.A. is in, its wait with tracking off included, or None."""
    light_behind_cover: bool
    """Whether the newest frame is a light saved since the flat panel's cover
    was seen closed. See `CoverClosedLatch`."""
    cover_fault_held: str | None
    """A disconnected flat panel's last cover reading, while it is a fault
    N.I.N.A. has not resolved since; `None` while the panel is connected. See
    `CoverFaultHold`."""
    weather_frozen_since: datetime | None = None
    """The first poll that read the weather source's current readings, once
    every one has held for its window; `None` otherwise. See `WeatherFreeze`."""
    reachable: bool = True
    """Whether N.I.N.A. answered the last poll. False while an outage is held
    within its grace, and kept false once the coordinator fails, so the one
    entity that outlives the outage can report it."""
    area: SequenceArea | None = None
    """The sequence area that is running. See `sequence.running_area`."""
    area_since: datetime | None = None
    """When a read first showed `area`; see `AreaClock`."""
    meridian_flip_ended: datetime | None = None
    """When the newest flip ended; see `session.flip_ended`."""
    restart_cut: RestartCut | None = None
    """What the last N.I.N.A. restart cut short; `None` when no sequence area
    was running, or none has been seen since the entry was set up."""

    @property
    def unsafe(self) -> bool | None:
        """Whether the safety monitor reads unsafe; None without a reading."""
        monitor = self.snapshot.safety_monitor
        if monitor is None or monitor.is_safe is None:
            return None
        return not monitor.is_safe

    @property
    def newest_frame(self) -> Frame | None:
        """The newest frame of any type this process saved. `session.last_frame`
        is the newest light inside the session window, so after a flat run or
        the rollover the two differ.
        """
        return self.recent_frames[0].frame if self.recent_frames else None


class NinaCoordinator(DataUpdateCoordinator[NinaData]):
    """Polls, folds pushed events, and publishes `NinaData`.

    `/equipment/info` always carries all eleven device blocks, so a block
    proves nothing. A kind is observed once it has carried a `DeviceId`, and
    that is latched for the coordinator's lifetime, because disconnecting drops
    the `DeviceId`. A never-observed kind publishes as `None`; an observed one
    that is down publishes with `connected=False`.
    """

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        client: NinaClientV2,
        *,
        config_entry: ConfigEntry,
        update_interval: timedelta = FAST_INTERVAL,
        version: VersionInfo = VersionInfo(None, None),
        rollover_hour: int = DEFAULT_ROLLOVER_HOUR,
        outage_grace: timedelta = timedelta(seconds=DEFAULT_OUTAGE_GRACE),
        weather_freeze_station: timedelta = timedelta(
            minutes=DEFAULT_WEATHER_FREEZE_STATION
        ),
        weather_freeze_web: timedelta = timedelta(minutes=DEFAULT_WEATHER_FREEZE_WEB),
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name="N.I.N.A. Astrophotography",
            update_interval=update_interval,
        )
        self.client = client
        self.frames: dict[tuple[datetime, str], Frame] = {}
        self.events: list[NinaEvent] = []
        self.generation: str | None = None
        self._version = version
        self._version_stale = False
        self._rollover_hour = rollover_hour
        self._observed: set[str] = set()
        self._rejection_logged = False
        self._unavailable_logged = False
        self._socket_down = False
        self._socket_connected = False
        # When events may have started going missing: from the setup replay
        # until the socket connects, and from a drop, each time until
        # /event-history has been replayed with the socket up.
        self._events_missing_since: datetime | None = None
        self._replay_not_before = 0.0
        # When the socket-only outage began: the later of the socket's drop and
        # the poll's last recovery. `None` while the poll is failing.
        self._socket_quiet_since: float | None = None
        self._socket_warned = False
        self._grace = OutageGrace(outage_grace.total_seconds())
        self._reachable = True
        self._restart = RestartDetector()
        self._reseed_guard = ReseedGuard()
        self._ledger = EventLedger()
        self._guider_stop = GuiderStopLatch()
        self._stale_lost_lock = StaleLostLockLatch()
        self._star_losses = StarLosses()
        self._guide_run = GuideRun()
        self._cover = CoverClosedLatch()
        self._cover_fault = CoverFaultHold()
        self._weather_freeze = WeatherFreeze(
            FreezeWindows(
                station=weather_freeze_station,
                web=weather_freeze_web,
                lit_night=WEATHER_FREEZE_LIT_NIGHT,
            )
        )
        self._waits = WaitLedger()
        self._area = AreaClock()
        self._seeded = False
        self._replayed = False
        self._mismatch_logged = False
        self._schedule = TierSchedule()
        self._sequence: SequenceNode | None = None
        self._flats = _NO_FLATS
        self._livestack = _NO_LIVESTACK
        self._profile = _NO_PROFILE
        self._last_autofocus: AutoFocusReport | None = None
        self._flip_reading: FlipReading | None = None
        self._mount_parked: bool | None = None
        self._park_reread_at: float | None = None
        self._not_served: set[str] = set()
        self._tier_warned: set[str] = set()
        self._last_image_save: float | None = None
        self._last_exposing: float | None = None
        self._last_finished: float | None = None
        self._last_count: int | None = None
        self._imaging = False
        # The last successful poll's snapshot, which a push publishes against:
        # reading /equipment/info would put an await between fold and publish.
        self._last_snapshot: EquipmentSnapshot | None = None

    async def _async_update_data(self) -> NinaData:
        # Before the fetch — see `GuiderStopLatch` and `StaleLostLockLatch`.
        guider_stop = pending_guider_stop(self.events, self.generation)
        guider_start = latest_guider_start(self.events, self.generation)
        polled_at = self._now()
        try:
            polled = time.monotonic()
            snapshot = await self.client.get_equipment()
            read_at = self._now()
            application_start = await self.client.get_application_start()
            count = await self.client.get_image_history_count()
            await self._track_process(application_start, count)
        except (NinaRequestError, NinaEndpointError) as exc:
            # Retrying will not fix either. Keep the last data if there is any;
            # otherwise fail the entry rather than retry forever.
            if self.data is None:
                raise ConfigEntryError(f"N.I.N.A. rejected a request: {exc}") from exc
            if not self._rejection_logged:
                _LOGGER.error("N.I.N.A. rejected a request: %s", exc)
                self._rejection_logged = True
            # A refusal is an answer: the rig is up.
            self._note_reachable()
            return replace(self.data, reachable=True)
        except NinaError as exc:
            self._reachable = False
            # The whole rig is down, which this branch logs; the socket's
            # silence is measured again from the poll's recovery.
            self._socket_quiet_since = None
            if self.data is not None:
                held = replace(self.data, reachable=False)
                if self._grace.failed():
                    _LOGGER.debug("N.I.N.A. at %s missed a poll: %s", self._host, exc)
                    return held
                # Kept on failure: the reachable sensor reads it while every
                # other entity is unavailable.
                self.data = held
            # Once per outage, not once per tick. The event socket leaves the
            # outage to this message: the poll is what takes entities down.
            if not self._unavailable_logged:
                _LOGGER.info("N.I.N.A. at %s is unavailable: %s", self._host, exc)
                self._unavailable_logged = True
            raise UpdateFailed(str(exc)) from exc

        self._rejection_logged = False
        self._note_reachable()
        self._note_socket_quiet()
        snapshot = self._latch_observed(snapshot)
        guider_state = snapshot.guider.state if snapshot.guider is not None else None
        self._guider_stop.observe(guider_state, guider_stop)
        self._stale_lost_lock.observe(
            guider_state,
            guider_start,
            self.generation,
            polled_at,
            autofocusing=autofocus_running(self.events, self.generation, now=polled_at),
        )
        self._note_connection_changes(snapshot)
        self._hold_flip_reading(snapshot, read_at)
        self._reread_sequence_on_park(snapshot)
        self._weather_freeze.observe(
            snapshot.weather, read_at, self._sun_altitude(read_at)
        )
        await self._run_tiers(snapshot, count, polled)
        self._last_snapshot = snapshot
        if not self._replayed or (
            self._events_missing_since is not None
            and self._socket_connected
            and time.monotonic() >= self._replay_not_before
        ):
            # What happened before the socket connected, or while it was
            # down, folded before `_assemble` so the publish carries it.
            await self._replay()
        # After the replay: a run begins and ends by events, which at setup
        # only the replay holds.
        await self._track_guide_run(
            snapshot,
            start=latest_guider_start(self.events, self.generation),
            stop=latest_guider_stop(self.events, self.generation),
            at=polled_at,
        )
        # After the replay, so a stop it brings in is not read as a lost star.
        self._star_losses.observe(
            guider_state,
            polled_at,
            stopped=self._guider_stopped(),
            flipping=self._meridian_flip(read_at) is not None,
            autofocusing=autofocus_running(self.events, self.generation, now=polled_at),
            events_known=self._events_missing_since is None,
        )
        return self._assemble(snapshot)

    async def _track_process(self, application_start: str | None, count: int) -> None:
        """Detect a N.I.N.A. restart, and keep the frame set whole across it.

        Runs inside the poll's error handling, so a failure here fails the poll
        rather than leaving a gap in the fold.
        """
        restarted = self._restart.observe(application_start, count)
        if restarted:
            _LOGGER.info(
                "N.I.N.A. restarted (%s); reseeding from /image-history?all=true",
                application_start,
            )
            # A new process may serve different routes (a plugin enabled, the
            # API updated), and its /event-history is replayed afresh.
            self._not_served.clear()
            self._tier_warned.clear()
            self._replayed = False
            # An update restarts N.I.N.A., and its version gates a guider stop.
            self._version_stale = True
        if self._version_stale:
            await self._reread_version()
        # Only a restart moves the generation. One unreadable
        # /application-start is not a new process, and adopting its `None`
        # would filter the whole session away for a tick.
        if restarted or self.generation is None:
            self._set_generation(application_start)
        # Seeded from `?all=true`: the bare path answers the newest frame alone.
        # The guard is asked last, so a tick that reseeds anyway spends none of
        # its strikes.
        if (
            restarted
            or not self._seeded
            or self._reseed_guard.check(self._generation_frames(), count)
        ):
            await self._reseed(count)
        self._restart.update(application_start, count)

    async def _reread_version(self) -> None:
        """Read the version again, keeping the last one until a read succeeds.

        A failed read is retried every poll rather than failing it, which
        would hold the restart's reseed back.
        """
        try:
            self._version = await self.client.get_versions()
        except NinaError as exc:
            _LOGGER.debug("N.I.N.A.'s version could not be read: %s", exc)
            return
        self._version_stale = False

    def handle_event(self, event: NinaEvent) -> None:
        """Fold one pushed event into the sets and publish it without a poll.

        `_react_to` handles the events whose payload does not carry the value
        they announce. It runs after the publish, because
        `async_set_updated_data` cancels the debouncer and would swallow the
        refresh `_react_to` requests.
        """
        if not self._take(event):
            return
        self._publish()
        self._react_to(event)

    def _react_to(self, event: NinaEvent) -> None:
        """Queue the reads an event announces but does not carry.

        TS-* queue nothing: their payloads carry everything published.
        """
        name = event.name
        if name == "IMAGE-SAVE":
            self._last_image_save = time.monotonic()
        elif name == "SEQUENCE-FINISHED":
            # Clears the recencies that would hold `imaging`, and the tier at
            # 30 s, for minutes more; live activity still overrides them on
            # the next tick.
            self._last_image_save = None
            self._last_exposing = None
            self._last_finished = time.monotonic()
            self._schedule.sequence_finished()
            self._schedule.add_pending("/sequence/json")
        elif name == "SEQUENCE-STARTING":
            # Queued, not fetched, so it passes the ≤1 per 30 s debounce.
            self._schedule.add_pending("/sequence/json")
        elif name.startswith("PROFILE-"):
            self._schedule.add_pending("/profile/show")
        elif name == "AUTOFOCUS-FINISHED":
            # The accepted run's report: what the autofocus sensors show.
            self._schedule.add_pending("/equipment/focuser/last-af")
        elif name == "STACK-STATUS":
            # `Status` is the transition announced, not whether the stack runs.
            self._schedule.add_pending("/livestack/status")
        elif (
            name == "SAFETY-CHANGED"
            or name.startswith(("FLAT-", "DOME-"))
            or name.endswith(("-CONNECTED", "-DISCONNECTED"))
        ):
            # Safety must not wait for a tier; a connection change moves every
            # device block; FLAT-* payloads are empty or unreliable through a
            # ramp; DOME-* carry none of the readings a move changed, and not
            # every move raises one, so the poll stays the backstop. The
            # debounced refresh coalesces the burst of connection events a
            # N.I.N.A. start emits.
            self.config_entry.async_create_task(
                self.hass, self.async_request_refresh(), "nina_event_refresh"
            )

    def socket_changed(self, connected: bool) -> None:
        """Track the event socket, whose outage the poll can outlive.

        Only a reported drop starts the clock: a socket the server rejects
        outright logs its own warning from the receive loop.
        """
        self._socket_connected = connected
        if connected:
            if self._socket_warned:
                _LOGGER.info("N.I.N.A. event socket at %s is back", self._host)
            self._socket_down = False
            self._socket_quiet_since = None
            self._socket_warned = False
            return
        self._socket_down = True
        if self._events_missing_since is None:
            self._events_missing_since = self._now() - _DROP_NOTICED_WITHIN
        self._socket_quiet_since = time.monotonic()

    def _note_socket_quiet(self) -> None:
        """Warn once when the socket stays down while the rig answers polls."""
        if not self._socket_down or self._socket_warned:
            return
        now = time.monotonic()
        if self._socket_quiet_since is None:
            self._socket_quiet_since = now
            return
        if now - self._socket_quiet_since < SOCKET_QUIET:
            return
        _LOGGER.warning(
            "N.I.N.A. at %s answers polls, but its event socket has been down "
            "for %d s; entities update only by polling until it reconnects",
            self._host,
            now - self._socket_quiet_since,
        )
        self._socket_warned = True

    def schedule_reconnect(self) -> None:
        """Run the reconnect recovery on the entry, so unload cancels it."""
        self.config_entry.async_create_task(
            self.hass, self.async_reconnected(), "nina_reconnect"
        )

    async def async_reconnected(self) -> None:
        """Recover what the socket missed while it was down.

        The poll replays `/event-history` after it has checked for a N.I.N.A.
        restart, since a replay under the old generation would be filtered
        straight out of the fold, and retries it each tick until it succeeds.
        It also reseeds the frames, since `/event-history` carries no
        `IMAGE-SAVE` statistics.
        """
        self._seeded = False
        await self.async_refresh()

    async def _replay(self) -> None:
        """Fold `/event-history`. The caller publishes, once, afterwards.

        An empty history at setup is normal, not a failure: a restart resets it.
        """
        connected = self._socket_connected
        read_at = self._now()
        try:
            replayed = await self.client.get_events(self.generation)
        except NinaEndpointError:
            # Otherwise the setup replay would ask again every tick.
            _LOGGER.info("/event-history is not served by this N.I.N.A.; not replaying")
            self._replayed = True
            # Nothing can recover the gap, so waiting for it would leave
            # every later autofocus unjudged.
            self._events_missing_since = None
            return
        except NinaError as exc:
            # A later poll tries again.
            _LOGGER.debug("Could not replay /event-history: %s", exc)
            self._replay_not_before = time.monotonic() + _REPLAY_RETRY_SECONDS
            return
        for event in replayed:
            self._take(event)
        self._replayed = True
        # Recovered up to the read, and complete past it only if the socket
        # was up throughout.
        self._events_missing_since = (
            None if connected and self._socket_connected else read_at
        )

    def _take(self, event: NinaEvent) -> bool:
        """Accept one event into the sets; False if it was already taken.

        The socket and the replay share one ledger, so an event arriving by
        both is folded once.
        """
        if self._ledger.seen(event):
            return False
        self._ledger.mark(event)
        self.events.append(event)
        if event.frame is not None:
            self.frames[event.frame.identity] = event.frame
        return True

    def _publish(self) -> None:
        """Publish the live sets without a poll.

        Silent until a poll has succeeded, and while the last one failed:
        `async_set_updated_data` sets `last_update_success`, which would mark
        an unreachable rig available. The next successful poll publishes what
        accumulated. Each publish also restarts the tick's interval, which is
        harmless: the event is the fresher news.
        """
        if self._last_snapshot is None or not self.last_update_success:
            return
        self.async_set_updated_data(self._assemble(self._last_snapshot))

    async def _run_tiers(
        self, snapshot: EquipmentSnapshot, count: int, polled: float
    ) -> None:
        """Read the slower tiers that are due. A tier never fails the poll.

        `polled` is when the read of `snapshot` began.
        """
        schedule = self._schedule
        # The first read has no baseline, so it is not a rise.
        baseline = count if self._last_count is None else self._last_count
        self._last_count = count
        camera = snapshot.camera
        # A SEQUENCE-FINISHED pushed while this poll awaited its later reads
        # postdates the snapshot, whose exposure it ended.
        if (
            camera is not None
            and camera.is_exposing
            and (self._last_finished is None or self._last_finished < polled)
        ):
            self._last_exposing = polled
        self._imaging = imaging(
            snapshot,
            count,
            baseline,
            _seconds_since(self._last_image_save),
            _seconds_since(self._last_exposing),
        )
        schedule.set_imaging(self._imaging)
        queued = schedule.take_pending()
        # Every /sequence/json read, scheduled or queued, passes one debounce.
        endpoints = queued - {"/sequence/json"}
        asked_for = "/sequence/json" in queued
        wanted = asked_for or schedule.due("sequence")
        if wanted and schedule.request_sequence_refetch(
            requeue="/sequence/json" if asked_for else None
        ):
            endpoints.add("/sequence/json")
            schedule.mark("sequence")
        if schedule.due("floor"):
            endpoints.update(_FLOOR_ENDPOINTS)
            schedule.mark("floor")
        if self.data is not None and self.data.session.autofocus.running_since:
            # A rejected run announces nothing; its report is the only sign.
            endpoints.add("/equipment/focuser/last-af")
        for endpoint in sorted(endpoints):
            await self._read_tier(endpoint, queued=endpoint in queued)

    async def _read_tier(self, endpoint: str, *, queued: bool) -> None:
        """One tier read, which cannot fail the poll.

        A transient failure of a read an event `queued` re-queues it, rather
        than losing the request until the next five-minute floor.
        """
        if endpoint in self._not_served:
            return
        attribute, getter = _TIER_READS[endpoint]
        try:
            model = await getattr(self.client, getter)()
        except NinaEndpointError:
            # No livestack plugin, say. Stop asking; the entities read the
            # empty model rather than going unavailable.
            self._not_served.add(endpoint)
            _LOGGER.info(
                "%s is not served by this N.I.N.A.; not polling it again", endpoint
            )
            return
        except NinaError as exc:
            # Transient: keep the last read.
            _LOGGER.debug("%s failed this tick: %s", endpoint, exc)
            if queued:
                self._schedule.add_pending(endpoint)
            return
        except Exception:
            # A wire shape the mapper did not anticipate. Broad on purpose: one
            # tier endpoint must not take every device unavailable.
            if endpoint not in self._tier_warned:
                self._tier_warned.add(endpoint)
                _LOGGER.warning(
                    "Could not read %s; keeping the last value", endpoint, exc_info=True
                )
            return
        setattr(self, attribute, model)
        self._tier_warned.discard(endpoint)

    async def _track_guide_run(
        self,
        snapshot: EquipmentSnapshot,
        *,
        start: datetime | None,
        stop: datetime | None,
        at: datetime,
    ) -> None:
        """Track the guiding run, and read its steps while the guider guides.

        Never fails the poll. A transient failure keeps the last read; where
        the graph cannot be read at all, N.I.N.A.'s own RMS stands in.
        """
        guider = snapshot.guider
        guiding = guider is not None and guider.guiding
        self._guide_run.observe(
            guider.state if guider is not None else None,
            guiding,
            start=start,
            stop=stop,
            at=at,
            stale=self._stale_lost_lock.stopped(start),
        )
        endpoint = "/equipment/guider/graph"
        if not guiding or endpoint in self._not_served:
            return
        try:
            graph = await self.client.get_guide_graph()
        except NinaEndpointError:
            self._not_served.add(endpoint)
            _LOGGER.info(
                "%s is not served by this N.I.N.A.; guide RMS is N.I.N.A.'s own",
                endpoint,
            )
        except NinaError as exc:
            # Transient: keep the last read.
            _LOGGER.debug("%s failed this tick: %s", endpoint, exc)
            return
        except Exception:
            # A wire shape the mapper did not anticipate; the poll goes on.
            if endpoint not in self._tier_warned:
                self._tier_warned.add(endpoint)
                _LOGGER.warning(
                    "Could not read %s; guide RMS is N.I.N.A.'s own",
                    endpoint,
                    exc_info=True,
                )
        else:
            self._guide_run.read(graph, self._now())
            self._tier_warned.discard(endpoint)
            return
        self._guide_run.read_failed()

    @property
    def _host(self) -> str:
        """What the logs name this rig by; two entries share a logger."""
        return self.config_entry.data[CONF_HOST]

    def _note_reachable(self) -> None:
        """End the outage, and announce the recovery once if it was announced."""
        self._grace.answered()
        self._reachable = True
        if self._unavailable_logged:
            _LOGGER.info("N.I.N.A. at %s is back online", self._host)
            self._unavailable_logged = False

    def _note_connection_changes(self, snapshot: EquipmentSnapshot) -> None:
        """Log a device dropping and returning, but not its first sighting.

        A drop also queues a `/sequence/json` read: one in the End area is the
        shutdown's, which an idle rig would read only every five minutes.
        """
        previous = self._last_snapshot
        if previous is None:
            return
        for kind, label in KINDS.items():
            before = getattr(previous, kind)
            after = getattr(snapshot, kind)
            if before is None or after is None or before.connected == after.connected:
                continue
            if after.connected:
                _LOGGER.info("%s reconnected on %s", label, self._host)
            else:
                _LOGGER.info("%s disconnected on %s", label, self._host)
                self._schedule.add_pending("/sequence/json")

    def _set_generation(self, generation: str | None) -> None:
        """Set the process tag the fold filters on.

        A change unseeds the frame set: every frame held carries the old tag,
        so the session would read zero until the reseed guard caught up. The old
        process's sequence tree goes too: its re-read can be delayed or fail,
        and one change then publishes both the stop and the restart.
        """
        if generation != self.generation:
            self._seeded = False
            if self.generation is not None:
                self._sequence = None
                self._schedule.add_pending("/sequence/json")
        self.generation = generation

    def _generation_frames(self) -> int:
        """Frames held for the current process, which is what `?count=true` counts.

        The set is therefore never pruned within a process: a pruned set would
        disagree with the count and reseed forever. A week of Target Scheduler
        is a few thousand frames.
        """
        return sum(1 for f in self.frames.values() if f.generation == self.generation)

    async def _reseed(self, count: int) -> None:
        """Union `/image-history?all=true` into the frame set. Never clears.

        Clearing would lose what arrives during the refetch; the fold filters
        out the stale generation instead.
        """
        for frame in await self.client.get_frames(
            include_all=True, generation=self.generation
        ):
            self.frames[frame.identity] = frame
        self._seeded = True
        held = self._generation_frames()
        if not self._reseed_guard.settle(held, count):
            self._mismatch_logged = False
        elif not self._mismatch_logged:
            _LOGGER.info(
                "history count %s differs from %s mapped frames after a reseed; "
                "will re-check when the count changes",
                count,
                held,
            )
            self._mismatch_logged = True

    def _latch_observed(self, snapshot: EquipmentSnapshot) -> EquipmentSnapshot:
        """Record every kind carrying a `DeviceId`; blank the never-observed."""
        for kind in KINDS:
            device = getattr(snapshot, kind)
            if device is not None and device.meta.device_id is not None:
                self._observed.add(kind)
        unseen = {kind: None for kind in KINDS if kind not in self._observed}
        return replace(snapshot, **unseen)

    def _now(self) -> datetime:
        """Now, in the rig's zone, which frame dates and the rollover use.

        The newest frame's offset stands in until the mount's clock gives one,
        and Home Assistant's zone until there is a frame.
        """
        offset = self.client.rig_offset
        if offset is None and self.frames:
            newest, _ = max(self.frames)
            offset = newest.utcoffset()
        if offset is None:
            return dt_util.now()
        return dt_util.utcnow().astimezone(timezone(offset))

    def _assemble(self, snapshot: EquipmentSnapshot) -> NinaData:
        """Freeze the live sets into one snapshot, synchronously, at one moment."""
        moment = self._now()
        self._waits.observe(
            scheduler_wait(self.events, self.generation, now=moment),
            current_wait(self._sequence),
            now=moment,
        )
        self._area.observe(running_area(self._sequence), now=moment)
        session = fold(
            self.frames.values(),
            self.events,
            self.generation,
            autofocus_report=self._last_autofocus,
            r_squared_threshold=self._profile.r_squared_threshold,
            events_missing_since=self._events_missing_since,
            now=moment,
            rollover_hour=self._rollover_hour,
        )
        recent = recent_frames(self.frames.values(), self.generation)
        flat = snapshot.flat_device
        move = last_cover_move(self.events, self.generation)
        return NinaData(
            snapshot=snapshot,
            session=session,
            sequence=self._sequence,
            flats=self._flats,
            livestack=self._livestack,
            stack=latest_stack(self.events, self.generation),
            stacks=stacks(self.events, self.generation, session.session_start),
            target=(
                latest_target(self.events, self.generation)
                or target_name(self._sequence)
            ),
            autofocus_report=self._last_autofocus,
            recent_frames=recent,
            profile=self._profile,
            generation=self.generation,
            version=self._version,
            imaging=self._imaging,
            running=running(self._sequence, self.events, self.generation),
            wait=self._waits.current,
            recent_waits=self._waits.ended,
            guider_stopped=self._guider_stopped(),
            guide_rms=self._guide_run.rms(snapshot.guider, moment),
            star_losses=self._star_losses.count(moment),
            meridian_flip=self._meridian_flip(moment),
            light_behind_cover=self._cover.update(
                flat, recent[0].frame if recent else None, move
            ),
            cover_fault_held=self._cover_fault.update(flat, move),
            weather_frozen_since=self._weather_freeze.frozen_since,
            reachable=self._reachable,
            area=self._area.area,
            area_since=self._area.since,
            meridian_flip_ended=flip_ended(self.events, self.generation),
            restart_cut=self._restart_cut(moment),
        )

    def _restart_cut(self, moment: datetime) -> RestartCut | None:
        """Judged against the last published data, which an outage of any
        length keeps.
        """
        last: NinaData | None = self.data
        if last is None:
            return None
        return restart_cut(
            last.restart_cut,
            published=last.generation,
            generation=self.generation,
            area=last.area,
            unsafe=last.unsafe,
            now=moment,
        )

    def _guider_stopped(self) -> bool:
        return self._guider_stop.stopped(
            pending_guider_stop(self.events, self.generation)
        ) or self._stale_lost_lock.stopped(
            latest_guider_start(self.events, self.generation)
        )

    def _sun_altitude(self, moment: datetime) -> float | None:
        """At the rig's site, or Home Assistant's while the profile names none."""
        latitude = self._profile.site_latitude
        longitude = self._profile.site_longitude
        if latitude is None or longitude is None:
            latitude, longitude = self.hass.config.latitude, self.hass.config.longitude
        if latitude is None or longitude is None:
            return None
        return sun_altitude(latitude, longitude, moment)

    def _hold_flip_reading(
        self, snapshot: EquipmentSnapshot, read_at: datetime
    ) -> None:
        """Keep the newest tracked countdown, frozen while a flip is under way.

        N.I.N.A. waits out the flip with tracking off, when the countdown reads
        nothing, and it is the reading from before that places the slew.
        """
        if self._meridian_flip(read_at) is not None:
            return
        mount = snapshot.mount
        hours = None if mount is None else mount.time_to_meridian_flip
        self._flip_reading = None if hours is None else FlipReading(hours, read_at)

    def _reread_sequence_on_park(self, snapshot: EquipmentSnapshot) -> None:
        """Queue a `/sequence/json` read when the mount parks, and another a
        minute later.

        Whether the park is the End area's shutdown, a wait or a stall is in
        the tree, which an idle rig reads only every five minutes. The first
        read can land before the instruction after the park has started.
        """
        mount = snapshot.mount
        parked = mount is not None and mount.at_park is True
        now = time.monotonic()
        if parked and self._mount_parked is False:
            self._schedule.add_pending("/sequence/json")
            self._park_reread_at = now + _PARK_REREAD
        elif self._park_reread_at is not None and now >= self._park_reread_at:
            self._schedule.add_pending("/sequence/json")
            self._park_reread_at = None
        self._mount_parked = parked

    def _meridian_flip(self, now: datetime) -> MeridianFlip | None:
        return meridian_flip(
            self.events,
            self.generation,
            reading=self._flip_reading,
            window_minutes=self._flip_window_minutes(),
            now=now,
        )

    def _flip_window_minutes(self) -> float | None:
        minimum = self._profile.min_minutes_after_meridian
        maximum = self._profile.max_minutes_after_meridian
        if minimum is None or maximum is None:
            return None
        return flip_offset_minutes(minimum, maximum)


@dataclass
class NinaRuntimeData:
    """Everything setup builds, on `entry.runtime_data`."""

    coordinator: NinaCoordinator
    instance_name: str
    events: NinaEventStream
    renders: RenderCache = field(default_factory=RenderCache)


type NinaConfigEntry = ConfigEntry[NinaRuntimeData]
