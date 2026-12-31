# Reference

The actions, events, card options and entity behaviour, for anyone writing
automations or configuring cards. The [README](../README.md) covers
installation and setup.

Entity ids below are written `<domain>.<instance>_<name>`. With the default
instance name `N.I.N.A.` the prefix is `n_i_n_a`, so
`binary_sensor.<instance>_imaging` is `binary_sensor.n_i_n_a_imaging`.

## Contents

- [Read this before writing automations](#read-this-before-writing-automations)
- [Devices](#devices)
- [Availability](#availability)
- [Entities by device](#entities-by-device)
- [Actions](#actions)
  - [Fields](#fields)
  - [Two rigs](#two-rigs)
- [Events](#events)
- [Data updates](#data-updates)
- [Card options](#card-options)
  - [Options every card takes](#options-every-card-takes)
  - [Observatory card](#observatory-card)
  - [Image Panel card](#image-panel-card)
  - [Live Stack card](#live-stack-card)
  - [Site Camera card](#site-camera-card)
  - [Weather & Safety card](#weather--safety-card)
  - [Autofocus card](#autofocus-card)
  - [Frame Statistics card](#frame-statistics-card)
  - [Sky Map card](#sky-map-card)
  - [Dashboard resources in YAML](#dashboard-resources-in-yaml)
- [Sessions](#sessions)
  - [Hours per month](#hours-per-month)
- [Is the rig working?](#is-the-rig-working)
  - [Writing your own stall check](#writing-your-own-stall-check)
- [The imaging stall alert blueprint](#the-imaging-stall-alert-blueprint)
- [The guiding alert blueprint](#the-guiding-alert-blueprint)
- [The guider not guiding blueprint](#the-guider-not-guiding-blueprint)
- [The camera off its setpoint blueprint](#the-camera-off-its-setpoint-blueprint)
- [The meridian flip warning blueprint](#the-meridian-flip-warning-blueprint)
- [The equipment disconnected alert blueprint](#the-equipment-disconnected-alert-blueprint)
- [The rig not put to bed blueprint](#the-rig-not-put-to-bed-blueprint)
- [The night ended early blueprint](#the-night-ended-early-blueprint)
- [Degraded frames](#degraded-frames)
  - [Attributes](#attributes)
  - [Baselines](#baselines)
  - [Sky background and the pedestal](#sky-background-and-the-pedestal)
  - [What it can't tell apart](#what-it-cant-tell-apart)
  - [The frames degraded blueprint](#the-frames-degraded-blueprint)
- [Weather](#weather)
- [Flats](#flats)
  - [Flat panel cover and light](#flat-panel-cover-and-light)
    - [The flat cover closed on lights blueprint](#the-flat-cover-closed-on-lights-blueprint)
    - [The flat panel left lit blueprint](#the-flat-panel-left-lit-blueprint)
    - [The flat panel lit with cover open blueprint](#the-flat-panel-lit-with-cover-open-blueprint)
- [Autofocus](#autofocus)
- [The autofocus curve attributes](#the-autofocus-curve-attributes)
- [Other attributes](#other-attributes)
- [Error events](#error-events)
- [Dome](#dome)
- [Livestack](#livestack)
- [Known limitations](#known-limitations)

## Read this before writing automations

- **`binary_sensor.<instance>_safety_monitor_unsafe` is `on` when it is
  unsafe.** Trigger on `to: "on"`. An automation triggering on
  `"off"` fires when the sky clears.
- **Don't use weather sensors as a safety source.** Forecast-based sources can
  report clear skies under cloud. Rely on the safety monitor.
- **A disconnected device's entities become `unavailable`, not `off`.**
- **`mount_slew` takes J2000 coordinates in degrees.** Catalogues give RA in
  hours: multiply by 15. Don't feed it the mount RA sensor, which reports hours
  in the mount's own epoch.
- **Actions return when N.I.N.A. accepts the command,** not when the equipment
  finishes. Wait on the entities if you need to know it's done.
- **`sequencer_running` and `imaging` are different.** The sequencer stays
  running while it waits for darkness or safe conditions; `imaging` is only on
  while frames are being taken.
- **Sessions roll over at noon on the imaging PC's clock.** If that clock runs
  UTC, change the hour under **Configure** on the integration, or nights will
  be split in two.

## Devices

Each config entry creates one hub device and one child device per type of
equipment: Camera, Mount, Focuser, Filter Wheel, Guider, Rotator, Dome, Flat
Panel, Weather, Safety Monitor and Switch. The driver's name and version are on
the device page, not in entity attributes.

A device is created the first time N.I.N.A. reports that equipment, and is not
removed when the equipment disconnects. To get rid of equipment you no longer
own, delete its device from the device page.

The integration remembers which devices it has seen only while it is running.
After a Home Assistant restart, a device that is disconnected shows its
entities as `unavailable` until N.I.N.A. reports it again.

## Availability

When equipment disconnects in N.I.N.A., its entities become `unavailable`.
There are no per-device `*_connected` sensors. To trigger on a disconnect, use
`to: "unavailable"` on any of that device's entities.

The safety monitor is the exception: it keeps
`binary_sensor.<instance>_safety_monitor_connected`. Availability can't tell
"the monitor stopped reporting" apart from "Home Assistant is restarting", and
a roof-close automation, kept as a backup to N.I.N.A.'s own safety handling,
needs to know the difference.

`binary_sensor.<instance>_safety_monitor_unsafe` is `on` when conditions are
unsafe. This follows Home Assistant's `safety` device class, where `on` means
there is a problem. Trigger an abort on `to: "on"`.

If N.I.N.A. itself stops answering for 30 seconds, every entity of that rig
goes `unavailable`. A shorter drop, such as one missed poll over a remote link,
keeps the last readings, so it leaves no gap in history and fires no
`unavailable` trigger. Change the 30 seconds under **Settings → Devices &
Services → N.I.N.A. Astrophotography → Configure → Outage Grace Period**, from
0 (unavailable on the first missed poll) to 300.

While those readings are held they are not current. `binary_sensor.<instance>_reachable`
says so: it turns `off` on the first missed poll and stays available through
the whole outage. Trigger on it, with a `for:` delay of your choosing, rather
than on another entity going `unavailable`, which waits out the grace period
first.

## Entities by device

A typical rig has about 100 entities. A dome adds up to eleven, depending on
what its driver supports (see [Dome](#dome)). Weather channels appear only for
the readings your source actually provides.

| Device | Entities |
|---|---|
| Camera | temperature, cooler power, gain, offset, state, exposure end; target temperature and USB limit (`number`); cooler and dew heater (`switch`); exposing (`binary_sensor`); abort exposure (`button`) |
| Mount | RA, declination, altitude, azimuth, sidereal time, side of pier, time to meridian flip; at park, at home, meridian flip (`binary_sensor`); tracking rate (`select`); park, unpark, find home (`button`) |
| Focuser | position, temperature, step size; the last autofocus run (see [Autofocus](#autofocus)); position (`number`); moving, autofocus running, autofocus failed (`binary_sensor`); autofocus (`button`) |
| Filter Wheel | filter (`select`); moving (`binary_sensor`) |
| Guider | RMS total, RA and declination, status; guider (`switch`); clear calibration (`button`) |
| Rotator | position, mechanical position (`number`); reverse (`switch`); moving, synced (`binary_sensor`) |
| Flat Panel | cover state; brightness (`number`); light (`light`); and on a panel whose driver reports a cover, cover (`switch`) and light frames behind closed cover (`binary_sensor`) |
| Weather | temperature, humidity, dew point, pressure, wind speed/direction/gust, rain rate, sky brightness, sky temperature, cloud cover, sky quality, star FWHM (`weather_seeing`); readings frozen (`binary_sensor`) |
| Safety Monitor | unsafe, connected (`binary_sensor`) |
| Dome | shutter status; azimuth (`number`); following (`switch`); at park, at home, slewing, synchronized (`binary_sensor`); open, close, park, home (`button`) |
| Switch | one entity per channel the driver reports: a read-only channel is a `sensor`, an on/off channel a `switch`, a range a `number` |
| Hub | weather source, site latitude and longitude; session image count, integration time, average/best/worst HFR, average stars, session start; integration time for statistics; last image HFR, star count, mean ADU, exposure, RMS, target, filter; sequence target and progress; flats state and iterations; last frame and livestack (`image`); errors (`event`); reachable, sequencer running, imaging, sequence waiting, frames degraded (`binary_sensor`); wait ends at, last frame at; sequence start/stop (`button`); livestack (`switch`) |

The switch device's channels are named by its driver, so their entity ids are
`<domain>.<instance>_switch_<channel name>`: a channel called `OTA` is
`switch.<instance>_switch_ota`, and a read-only one called `Voltage` is
`sensor.<instance>_switch_voltage`. A channel with no name is
`Channel <Id>`, giving `<domain>.<instance>_switch_channel_<Id>`. A writable
channel that is neither on/off nor has a range gets no entity, and a channel
the driver stops reporting reads `unavailable`.

These are disabled by default; enable them from the entity's settings page:

- the three `flats_*` sensors (see [Flats](#flats))
- `sequence_progress` (see [Is the rig working?](#is-the-rig-working))
- `session_start` (see [Sessions](#sessions))
- `focuser_autofocus_r2` and `focuser_autofocus_fitted_hfr` (see
  [Autofocus](#autofocus))
- `sensor.<instance>_focuser_position`, which repeats
  `number.<instance>_focuser_position` with a state class, for charting
  position against temperature
- `focuser_step_size`
- the moving sensors of the focuser, filter wheel and rotator
- the configuration controls `number.<instance>_camera_usb_limit` and
  `switch.<instance>_rotator_reverse`
- the dome's `binary_sensor.<instance>_dome_at_home`,
  `button.<instance>_dome_home` and `number.<instance>_dome_azimuth`:
  while dome following is on, N.I.N.A. slaves the dome to the mount, and
  moving it by hand fights that

## Actions

Call these from automations, scripts, or **Developer Tools → Actions**. All are
in the `nina_astrophotography` domain. Each returns when N.I.N.A. accepts the
command, not when the equipment finishes.

| Action | Does |
|---|---|
| `camera_cool` | Cool the camera sensor to a target temperature |
| `camera_warm` | Warm the camera sensor back to ambient |
| `camera_capture` | Take one exposure |
| `camera_abort_capture` | Abort the current exposure |
| `mount_slew` | Slew to J2000 coordinates |
| `mount_park` / `mount_unpark` | Park / unpark the mount |
| `mount_set_tracking` | Turn sidereal tracking on, or stop tracking |
| `focuser_move` | Move the focuser to an absolute position |
| `focuser_auto_focus` | Run an autofocus with N.I.N.A.'s configured method, outside the sequence |
| `filterwheel_change_filter` | Change filter |
| `flat_panel_set_cover` | Open or close the flat panel's cover. Opening is refused while the panel is lit, and closing while a sequence runs unless forced, since closing mid-exposure ruins the frame |
| `flat_panel_set_light` | Switch the flat panel's light on or off. A panel with a cover is lit only while the cover reads `Closed`. It comes on at the brightness given, else at the level it is already lit at, else at its dimmest, and never at full output. The light is switched on only once the panel reports that brightness; a panel that does not within 30 seconds, or reports no brightness range, is refused |
| `flat_panel_set_brightness` | Set the flat panel's brightness. An ASCOM panel lights at any level above 0 and goes dark at 0; a native Alnitak or Pegasus driver leaves the light as it is. On a panel with a cover, any level above the minimum is refused unless the cover reads `Closed`. A panel reporting no brightness range is refused. [What a level does to the light](#flat-panel-cover-and-light) |
| `guider_start` / `guider_stop` | Start / stop guiding |
| `rotator_move` | Rotate to a sky position angle; refused until a plate solve syncs the rotator |
| `rotator_move_mechanical` | Rotate to a mechanical angle within the rotator's range |
| `dome_open` | Open the dome shutter; refused while the safety monitor reports unsafe |
| `dome_close` / `dome_park` | Close the shutter / park the dome. Whether parking also closes the shutter is up to the dome's driver |
| `sequence_load` | Load a sequence, without starting it |
| `sequence_start` / `sequence_stop` | Start the loaded sequence / stop the running one |

### Fields

Actions not listed here take no fields.

| Action | Field | Required | Default | Range | Meaning |
|---|---|---|---|---|---|
| `camera_cool` | `temperature` | yes | — | −50 to 50 °C | Target sensor temperature. |
| `camera_cool` | `minutes` | no | the profile's ramp | 0 or more, in minutes | The shortest time to ramp to the target over. Omitted, N.I.N.A. uses the ramp its profile sets for the camera. |
| `camera_warm` | `minutes` | no | the profile's ramp | 0 or more, in minutes | The shortest time to ramp back to ambient over. Omitted, as for `camera_cool`. |
| `camera_capture` | `duration` | yes | — | 0 up to the camera's maximum exposure | Exposure length, in seconds. Nothing raises a short value to the camera's minimum, so what `0` does is up to the camera's driver. |
| `camera_capture` | `gain` | no | the camera's default | 1 or more, within the camera's gain range | Gain for this exposure. `0` is refused, since the plugin would ignore it and capture at the default. |
| `camera_capture` | `save` | no | `false` | — | Save the frame to disk on the imaging PC. |
| `mount_slew` | `ra_degrees` | yes | — | 0–360° | J2000 right ascension, in **degrees**. A catalogue RA in hours × 15. |
| `mount_slew` | `dec_degrees` | yes | — | −90 to 90° | J2000 declination. |
| `mount_set_tracking` | `enabled` | yes | — | — | `true` tracks at the sidereal rate; `false` stops tracking. |
| `focuser_move` | `position` | yes | — | 0 or more steps | Absolute focuser position. The API reports no maximum, so travel beyond the focuser's is left to N.I.N.A. and its driver. |
| `filterwheel_change_filter` | `filter_index` | yes | — | one of the wheel's slots | **Zero-based** slot: the first filter is `0`. |
| `flat_panel_set_cover` | `open` | yes | — | — | `true` opens the cover; `false` closes it. |
| `flat_panel_set_cover` | `force` | no | `false` | — | Close the cover even while a sequence runs. Only when closing. |
| `flat_panel_set_light` | `light_on` | yes | — | — | `true` lights the panel; `false` switches it off. |
| `flat_panel_set_light` | `brightness` | no | the lit level, else the dimmest | above the panel's minimum, up to its maximum | The level to light the panel at, in the panel's own units. Only with `light_on: true`. |
| `flat_panel_set_brightness` | `level` | yes | — | the panel's own minimum to maximum | In the panel's own units, not Home Assistant's 0–255: an Alnitak reports 0–255, a Pegasus FlatMaster 20–220, a DeepSkyDad FP 0–4096. Use `flat_panel_set_light` to switch off: what `0` does depends on the driver. |
| `guider_start` | `force_calibration` | no | `false` | — | Calibrate before guiding starts. |
| `rotator_move` | `position` | yes | — | 0–360° | Sky position angle. On a rotator kept to a half or quarter range, N.I.N.A. turns to the equivalent angle within it: a half range can land 180° away, the same framing upside down. |
| `rotator_move_mechanical` | `position` | yes | — | 0–360°, within the rotator's range | The rotator's own angle, whatever the sky angle. |
| `sequence_load` | `sequence_name` | yes | — | — | The sequence's name as N.I.N.A. lists it, without the `.ninasequence` extension. Not a path. |

Out-of-range values are rejected with an error rather than sent to N.I.N.A.,
which would silently clamp them. That holds for the fixed limits above and for
the ranges the connected equipment reports: the camera's maximum exposure and
its gain range, the filter wheel's slots, and the flat panel's brightness
range. A panel reporting no cover or no light has that action refused.
Other equipment that reports no range, or is disconnected, leaves the value to
N.I.N.A., as does the focuser's upper limit; a flat panel reporting no
brightness range, which a disconnected one does too, has a brightness or a
switch on refused, since N.I.N.A. could light it at full output.

The rotator's range is N.I.N.A.'s, from its profile: a full, half or quarter
turn from a start angle, set in the rotator's settings in N.I.N.A., and it can
wrap past 0°. A mechanical angle outside it is refused, since N.I.N.A. would
turn to a different angle instead. `rotator_move` is refused until a plate
solve syncs the rotator (`binary_sensor.<instance>_rotator_synced`), since
N.I.N.A. would accept the move and leave the rotator where it is. Reversing the
rotator in N.I.N.A., or with `switch.<instance>_rotator_reverse`, leaves it
reported as synced, but the sky angle can be wrong until the next plate solve
with sync. The two rotator numbers are held to the same rules.

```yaml
- alias: "Cool the camera before sunset"
  triggers:
    - trigger: sun
      event: sunset
      offset: "-00:30:00"
  actions:
    - action: nina_astrophotography.camera_cool
      data:
        temperature: -10
        minutes: 15
```

### Two rigs

Every action takes a target: an entity, device, area, floor or label of this
integration. **The target is optional while one rig is configured, and
required once a second is**: an untargeted call is then refused. Any device of
the rig works (its hub or any of its equipment), as does one of its entities
or an area, floor or label holding one. The visual action editor gives you a
picker; in YAML, use `target: {device_id: …}` or `data: {device_id: …}`, where
the device id is the last part of the device page's URL.

```yaml
actions:
  - action: nina_astrophotography.mount_park
    target:
      device_id: 0123456789abcdef0123456789abcdef   # the east rig's hub
  - action: nina_astrophotography.mount_park
    target:
      device_id: fedcba9876543210fedcba9876543210   # the west rig's hub
```

## Events

Every event N.I.N.A. sends while the connection is up becomes a Home Assistant
event: `IMAGE-SAVE` fires `nina_image_save`, `MOUNT-AFTER-FLIP` fires
`nina_mount_after_flip`, and so on. Every one also fires as `nina_event`.
Events N.I.N.A. sent while the connection was down still update the entities
once it reconnects, but are not fired as Home Assistant events.

| Field | Contains |
|---|---|
| `event` | the N.I.N.A. event name, e.g. `IMAGE-SAVE` |
| `time` | when it happened (ISO 8601) |
| `instance` | the instance name |
| `entry_id` | the config entry id, to tell two rigs apart |
| `data` | the event's plain fields, using N.I.N.A.'s names. Nested objects and lists are left out, so `nina_filterwheel_changed` carries no `Previous` or `New` filter: read the filter sensor instead |
| `frame` | frame statistics on `IMAGE-SAVE`, otherwise `null` |

`frame` holds `date` (a `datetime` in a template, not a string like
`time`), `filename`, `target_name`, `filter_name`, `image_type`
(`LIGHT`, `FLAT`, `DARK`, `BIAS`, …), `exposure_time` (s), `hfr`, `stars`,
`mean`, `median`, `std_dev`, `min`, `max`, `rms_arcsec`, `temperature`,
`gain`, `offset`, `focal_length` and `generation` (when the N.I.N.A. process
that saved it started). `hfr` and `stars` are `null` on flat,
dark and bias frames, and on a light frame with no stars measured, so give
them a default in a template:

```yaml
- alias: "Report each saved light frame"
  triggers:
    - trigger: event
      event_type: nina_image_save
  conditions:
    - condition: template
      value_template: "{{ trigger.event.data.frame.image_type == 'LIGHT' }}"
  actions:
    - action: notify.mobile_app_myphone
      data:
        message: >
          HFR {{ trigger.event.data.frame.hfr | round(2, default='–') }},
          {{ trigger.event.data.frame.stars | default('no', true) }} stars
```

`nina_websocket_connected` and `nina_websocket_disconnected` fire when the
event connection to N.I.N.A. comes up or drops. They carry only `instance` and
`entry_id` from the table above, and do not fire as `nina_event`. `connected`
also fires on the first connect after setup, and `disconnected` also fires
when the instance is unloaded while connected.

`event.<instance>_error` records plate-solve failures, camera download timeouts
and autofocus timeouts. It misses some errors; see
[Known limitations](#known-limitations).

## Data updates

- **Push.** The integration holds a WebSocket open to the Advanced API, and
  most changes reach the entities as soon as N.I.N.A. reports them.
- **Poll.** Equipment state is also read every 10 seconds, as a backstop for
  anything the event stream doesn't carry. The interval is fixed. For a
  different cadence, turn off **Enable polling for changes** under the entry's
  **⋮ → System options**, and call `homeassistant.update_entity` on one of the
  rig's entities from an automation; each call requests one poll. Pushed changes
  keep arriving either way.
- **Slower reads.** The loaded sequence is read every 30 s while the rig is
  imaging and every 5 minutes otherwise, and when a sequence starts or
  finishes.
  Flat-run status, Livestack status, the N.I.N.A. profile and the last
  autofocus run are read every 5 minutes. These ride on the poll, so with
  polling turned off they are read only when a poll runs.
- **Reconnects.** When the WebSocket drops, the integration reconnects,
  re-reads the image history so a frame saved during the drop still counts,
  and replays N.I.N.A.'s event history into the entities. The replayed events
  are not fired again as Home Assistant events.
- **Outages.** If N.I.N.A. stops answering, entities keep their last values for
  the **Outage Grace Period** (default 30 s), then go `unavailable`.
  [Availability](#availability) has the detail.

## Card options

Every option below is in the card's visual editor, with its default. In YAML,
set only the ones you want to change. A number outside an option's range is
taken as the nearest end of it, and a value that is not a number, such as an
empty one, as the default. The sky map's `latitude` is the exception: outside
-90 to 90 it is ignored.

### Options every card takes

All but the site camera card, which shows no rig:

| Option | Default | Meaning |
|---|---|---|
| `device_id` | the only rig | Which rig to show, when you have more than one: its hub or any of its equipment. With more than one and none chosen, the card asks you to choose. Use the visual editor's picker rather than typing an id. |

A card finds its entities by itself, whatever the instance and its entities are
named. A `prefix:` saved in a card's config is ignored.

### Observatory card

| Option | Default | Meaning |
|---|---|---|
| `cover_stuck_after` | `60` | Seconds, 20 to 600, the flat panel's cover may read part-way before the card shows it as stuck. Set it a little longer than your cover takes to open or close, plus 10 s: the cover is read every 10 s. |
| `cool_temperature` | `-10` | The setpoint **Cool Camera** sends `camera_cool`, in °C whatever unit system Home Assistant uses, -50 to 50. Set it to the temperature your darks are taken at. |
| `cool_minutes` | `15` | The ramp **Cool Camera** sends `camera_cool`: the shortest time, in minutes, 0 or more, to cool to the setpoint over. |
| `warm_minutes` | `20` | The ramp **Warm Camera** sends `camera_warm`: the shortest time, in minutes, 0 or more, to warm back to ambient over. |

Guide RMS is judged against your imaging scale, the arcseconds each pixel of
the main camera covers, worked out from its pixel size, its binning and the
telescope's focal length. The total RMS turns orange past half an
imaging-camera pixel and red past a whole one, and the card prints it in
imaging-camera pixels too, as "px imaging". That is not the guide-camera
pixels PHD2 and N.I.N.A. show RMS in. RA or Dec turns orange or red past 1/√2
of those, since one axis that bad on its own stretches stars. Below 1″ per
pixel, seeing already makes stars several pixels wide, so a pixel of guide
error matters less, and the limits never drop under 0.5″ and 1″. With the
camera disconnected, or no focal length in the profile, the card uses the limits of a 2″ per pixel rig. While the guider
reports no pixel scale for its own camera, its RMS is not in arcseconds, and
the card grades none of it. The bars fill up at the red limit for the total.
The red limit is the total RMS sensor's `rms_danger`, the one the guiding
alert blueprint uses; the orange is the card's own, below the blueprint's early
warning, since a glance can take more than a notification.

While a sequence runs with the cooler on, the card warns when the camera is
more than 1 °C (1.8 °F) from its setpoint either way, where darks taken at the
setpoint no longer match the lights. Below the setpoint, the air is colder
than it: a cooler only cools. The drift has to last two minutes, and the
setpoint has to have been set, and the cooler on, for 15 minutes, so a camera
still cooling down is left alone. The warning clears once the camera is back
within 0.7 °C. The Camera chip turns orange, the open Camera section's Temp
and Setpoint pulse amber (they hold steady where the browser is set to reduce
motion), a collapsed Camera heading shows a warning dot, and a collapsed card
says how far off the camera is, such as
"Camera 7.0 °C above its setpoint". A cooler at 100% that still holds its
setpoint is not warned of: the lights are fine, and changing the setpoint
mid-session would spoil the darks more.

### Image Panel card

| Option | Default | Meaning |
|---|---|---|
| `refresh_on_save` | `true` | Load each frame as N.I.N.A. saves it. `false` keeps the frame shown until you pick one from the strip. |
| `stretch` | `true` | Use N.I.N.A.'s auto-stretch. `false` shows the linear frame, which looks almost black. |
| `show_histogram` | `true` | Show the frame's min, median, mean and max ADU. |
| `show_strip` | `true` | Show a strip of recent frames. |
| `strip_count` | `6` | Thumbnails in the strip, 1 to 20. |
| `lights_only` | `false` | Start with the image and the strip showing lights only. Pressing the card's **Lights only** button overrides this in that browser, unless `show_strip` is `false`. |
| `quality` | `85` | JPEG quality of the main frame, 1 to 100. |

### Live Stack card

| Option | Default | Meaning |
|---|---|---|
| `follow_latest` | `true` | Show whichever stack updated last. `false` keeps the stack shown until you pick another. |
| `show_controls` | `true` | Show the start/stop button. |
| `quality` | `85` | JPEG quality, 1 to 100. |

### Site Camera card

| Option | Default | Meaning |
|---|---|---|
| `cameras` | — (required) | A list of cameras, each with an `entity` (a camera or image entity), and optionally a `name` for its chip and caption, and a `url` shown as an **Open** link over the picture. |
| `title` | `Site Cameras` | The card's title. |
| `refresh_interval` | `10` | Seconds between a camera's pictures, 2 to 3600. An image entity updates when its picture does. |

### Weather & Safety card

The limits a reading is coloured by are in °C, m/s, % and arcsec, whatever unit
Home Assistant shows the reading in. Every limit but the temperatures is 0 or
more, and humidity and cloud are at most 100.

| Option | Default | Meaning |
|---|---|---|
| `dew_margin` | `3` | Show the dew alert while the air is within this many °C of its dew point. |
| `temperature_high` / `temperature_low` | `25` / `-10` | Warm and cold limits, in °C. |
| `wind_warn` / `wind_danger` | `8` / `12` | Mean wind speed limits, in m/s. |
| `gust_warn` / `gust_danger` | `10` / `15` | Wind gust limits, in m/s: about 36 / 54 km/h or 22 / 34 mph. The Wind heading, the wind rose's arrow and the folded card's banner take the worse of the speed and gust grades, or the speed's alone with no gust reading; each row is coloured by its own. |
| `humidity_warn` / `humidity_danger` | `85` / `95` | Humidity limits, in %. |
| `cloud_warn` / `cloud_danger` | `60` / `85` | Cloud cover limits, in %. |
| `seeing_warn` / `seeing_danger` | `4` / `6` | Seeing limits, as star FWHM in arcsec. Median seeing at a typical amateur site is 2.5–3.5″, so an ordinary night there stays below the warning. At a good site, lower them to flag a night that is poor for it. |
| `show_sky_brightness` | `true` | Show the sky brightness reading. Set it to `false` for a station that measures only whole lux and reads 0 all night. |

A reading whose entity is disabled, or that the station never reports, has no
cell.

### Autofocus card

| Option | Default | Meaning |
|---|---|---|
| `temperature_delta` | your sequence's **AF After Temperature Change** trigger, else `2` | How many °C, 0.1 to 10, the focuser may drift from the last run's temperature before the card flags it. 0 or less is the default, like an empty value. |

### Frame Statistics card

No options of its own.

### Sky Map card

| Option | Default | Meaning |
|---|---|---|
| `trail_length` | `60` | Past pointing positions to draw, one per change in position, 0 or more: 60 is about 10 minutes of tracking. |
| `map_size` | `320` | The map's width and height in px, 200 to 800. |
| `latitude` | the site N.I.N.A. reports, else Home Assistant's location | Override the site latitude, north positive. Moves only the star field. A value outside -90 to 90 is ignored, like an empty one. |

### Dashboard resources in YAML

If your dashboard resources are managed in YAML (`resource_mode: yaml`, or
`mode: yaml` without `resource_mode`), the integration can't register the
cards. It logs the eight entries to add; each looks like this:

```yaml
lovelace:
  resources:
    - url: /nina_astrophotography_static/nina-observatory-card.js
      type: module
```

That URL keeps working across updates, though the browser can run the previous
release's cards until the page is refreshed. A URL carrying the integration's
version, `/nina_astrophotography_static/<version>/nina-observatory-card.js`, is
never stale, but stops loading at the next update until you edit it; the log
names each one that has.

## Sessions

A session is everything since the most recent noon on the rig's clock. That
matches N.I.N.A.'s `$$DATEMINUS12$$` file-name token, which dates a night's
frames by the evening it began. N.I.N.A.'s image history has no day boundary:
it lasts until N.I.N.A. restarts. Session
statistics cover all targets, filters and exposure lengths in that window, and
integration time adds up the actual exposure lengths.

You can change the boundary hour under **Settings → Devices & Services →
N.I.N.A. Astrophotography → Configure → Session Rollover Hour**. You need to if
the imaging PC's clock is set to UTC, which is common on hosted rigs. N.I.N.A.
timestamps are in the PC's local time, so a UTC clock at a site five hours
behind UTC puts "noon" at 07:00 site time, in the middle of the dawn flats, and
splits the night in two. Set the hour to midday at the site.

After each Home Assistant start, the integration takes the rig's time zone from
the mount's clock once the mount connects, or until then from the newest frame
N.I.N.A. has saved. With neither, it uses your rollover hour in Home Assistant's
time zone.

`sensor.<instance>_session_start` (disabled by default) shows the boundary the
statistics are counting from. It is not when N.I.N.A. started, and it doesn't
move when N.I.N.A. or the PC restarts. If it shows an hour other than your
rollover hour, the rig's clock offset isn't being picked up.

### Hours per month

Two sensors show the session's integration time in hours. Both add up the
exposure of every light N.I.N.A. saved, including any you later reject. They
always read the same, and both go back to 0 at each rollover and when N.I.N.A.
restarts. They differ in what Home Assistant's long-term statistics keep:

- **`sensor.<instance>_session_integration_time`** is for showing the current
  session's hours. Its statistics are the mean, minimum and maximum of the
  reading, which can't be added up.
- **`sensor.<instance>_integration_time_for_statistics`** is for charting hours
  over weeks, months and years. Its statistics add up the hours across sessions
  and N.I.N.A. restarts. That running total is only in the statistics: the
  sensor itself never shows it.

A statistics graph card with `change` charts the hours added in each period:

```yaml
type: statistics-graph
title: Integration time per month
entities:
  - sensor.n_i_n_a_integration_time_for_statistics
stat_types:
  - change
period: month
chart_type: bar
days_to_show: 365
```

`period` also takes `day`, `week` and `year`. For `year`, raise `days_to_show`
to cover the years you want. A day runs from midnight to midnight in Home
Assistant's time zone, so with `day` a night that spans midnight is split
between two bars.

The statistics start when Home Assistant first records the sensor: lights
already taken in that session are not counted. After a gap, when Home Assistant
was off or couldn't reach N.I.N.A., the next reading catches up on the lights
taken meanwhile. If the sensor went back to 0 during the gap, some hours can be
missed:

- Lights taken after the last reading and before the return to 0 are not
  counted.
- If the next reading is at least 90% of the last one, Home Assistant takes it
  for the same session, and the total also falls short by the hours of the last
  reading.

Changing the session rollover hour can count some lights twice, if either the
old or the new session holds any.

## Is the rig working?

Two sensors answer different questions, and on a Target Scheduler rig they can
disagree for hours:

- **`binary_sensor.<instance>_sequencer_running`**: the sequencer is running.
  It stays `on` while the sequence waits for darkness, for a target to rise,
  for the moon to move away, or for unsafe conditions to clear. Its `area`
  attribute says which of the sequence's areas is running: `start`, `targets`
  or `end`, or none. `area_since` is when a read first showed that area. Both
  come from the sequence, which is read every 30 seconds while imaging, every
  5 minutes otherwise, when the mount parks and a minute after, and when a
  device disconnects, so
  `area_since` can be up to one read late. A Home Assistant restart resets
  `area_since` to the first read after it. `scheduler_finished` is `true`
  once the sequence's outermost Target Scheduler Condition has ended its loop
  and the targets area is done: with nothing left to image tonight, or on a
  Target Scheduler planner error. It is `false` before that and after a skip or
  a stop by hand, and none for a sequence without that condition. A loop that
  the Target Scheduler Background Condition interrupted may also read `false`.
- **`binary_sensor.<instance>_imaging`**: frames are being taken. It is `on`
  when the image count is rising, the camera is exposing or was in the last
  two minutes, or a frame was saved in the last five minutes. The two minutes
  carry it from the end of an exposure through the download and save, however
  long the sub.

Use *sequencer running* to tell a working night from a stopped one, and
*imaging* to see whether it is taking pictures right now.

Two more entities explain why frames might not be arriving:

- `binary_sensor.<instance>_sequence_waiting` is `on` while Target Scheduler
  waits for a target's start window, or while the sequence runs one of its own
  wait instructions: Wait for Time, Wait for Time Span, or a wait for the
  target, sun or moon to reach an altitude. `sensor.<instance>_wait_ends_at`
  says until when, for a scheduler wait, a Wait for Time, or an altitude wait
  N.I.N.A. has an estimate for; a Wait for Time Span names no end. An altitude
  wait's end is N.I.N.A.'s own estimate, shown to the minute, and the wait runs
  until the altitude is reached, which can be a few minutes either side of it.
  It has no end until the mount has connected since Home Assistant started,
  since the mount's clock gives the rig's time zone.

  N.I.N.A. sends that estimate as a time with no date, so it is read as the
  next one from six hours before the read. Two waits are misread. One first
  seen more than six hours past its estimate, after a restart, shows an end a
  day later. One whose estimate is 18 to 24 hours ahead, which near the
  solstice at a high latitude a wait from dawn to dusk can be, shows no end
  and is taken as over twelve hours after it began.

  The wait doesn't say why: darkness, moon separation, target altitude and a
  meridian window all look the same. An install from 2.5.1 or earlier keeps
  the id `binary_sensor.<instance>_scheduler_waiting`.

  It reads whether a wait was running when the sequence was last read, which
  is every 30 seconds while imaging and every 5 minutes otherwise. A wait of a
  few seconds shows on some reads and not others, so its history is a sample,
  not a record of every wait. Its attributes describe the wait:

  | Attribute | Meaning |
  |---|---|
  | `kind` | `scheduler`, `time`, `time_span` or `altitude` |
  | `started_at` | when a read first showed it, up to one read after it began |
  | `ends_at` | its end, for a scheduler wait or a Wait for Time; N.I.N.A.'s estimate for an altitude wait |
  | `span_seconds` | a Wait for Time Span's length |
  | `recent_waits` | the last ten that ended, newest first, each with `kind`, `started_at`, `ended_at` and `span_seconds`; not recorded, and empty after a restart |

  A wait still showing as running after it must have ended is over: a Wait for
  Time at its end, and an altitude wait an hour past its estimate or twelve
  hours after it began, whichever is later. A span still showing past its
  length plus five minutes is taken as the next pass of a loop.

  A wait for safe conditions is a loop that repeats until the monitor reads
  safe. If the loop holds a Wait for Time Span, this blinks `on` while the span
  runs. Watch `safety_monitor_unsafe` for that.
- `sensor.<instance>_last_frame_at` is when the newest frame of any type was
  saved, flats included. It is `unknown` after every N.I.N.A. restart until the
  first frame, because N.I.N.A.'s image history is cleared on restart. It is
  the time the frame was saved, so it comes one exposure after the exposure
  started. Its `image_type` attribute is that frame's type as N.I.N.A. reports
  it: `LIGHT`, `FLAT`, `DARK`, `BIAS`, `DARKFLAT` or `SNAPSHOT`.

### Writing your own stall check

Gaps between frames vary more than you'd expect. On real nights:

| Gap | Cause |
|---|---|
| 31.5 min between lights | the longest gap on a normal night: an autofocus run, a meridian flip or a target change |
| 116 min with no frames | conditions went unsafe and the sequence waited until dawn |
| 11.6 min from the end of a wait to the first frame | slew, centering, rotation, filter change, autofocus, guider settle |

A reasonable rule is: no frame for your longest exposure plus about 30 minutes,
while the sequencer is running, the scheduler isn't waiting and conditions are
safe, and `last_frame_at` isn't `unknown`. A simpler template will raise false
alarms. The blueprint below already does this.

`sensor.<instance>_sequence_progress` is disabled by default because it reads
`unknown` on a Target Scheduler rig: the scheduler picks targets during the
night and has no total to measure progress against. Enable it only if you run a
plain Advanced Sequencer sequence. The observatory card hides its progress bar
when this sensor has no value.

## The imaging stall alert blueprint

`imaging_stall_alert.yaml` sends a notification when frames stop for a reason
that needs you. It only notifies: it never stops, parks or closes anything.

It fires in three cases:

| Case | Fires when |
|---|---|
| Unreachable | *rig reachable* has been `off` for 2 minutes, meaning N.I.N.A. or its API is down. Without that input, *sequencer running* being `unavailable` for 2 minutes, which starts only after the outage grace period |
| Parked | the mount went from unparked to parked and has stayed parked for 2 minutes, while the sequencer is still running outside its End area, the sequence isn't waiting, no flat, dark, bias or dark flat has been saved since the park, and conditions are safe (see below). Lights taken behind the parked mount don't mute it, and the message says they are still being taken. Leave *mount at park* empty to turn this case off |
| Quiet | *imaging* has been off for 20 minutes, or no frame has been saved for your longest exposure (default 600 s) plus 30 minutes. Checked every minute. |

Pick the rig's *Reachable* sensor for *rig reachable*. It is optional so that automations made from the older
blueprints keep loading, but without it a lost rig is reported one outage grace
period later. Pick `binary_sensor.<instance>_mount_meridian_flip` for
*meridian flip*, which is optional for the same reason.

The quiet case doesn't fire while the sequencer is stopped, while the sequence
is waiting, for 15 minutes after a wait ends, during a meridian flip, for the
first 60 minutes of the sequence's End area, or in daylight. A Wait for Time
Span shorter than the quiet period counts as neither a wait nor a settle: it
paces a retry loop, which is how a stall often looks. The quiet case's timers
start at the latest of the sequencer starting, conditions turning safe, a wait
ending, a meridian flip ending, the sun setting and the quiet hours ending. So
neither the last frame of the previous night nor an hour spent waiting for dark or for a target
triggers an alert the moment the rig is let work: after a wait, frames are due
within the quiet thresholds above, counted from its end. All of these times are
blueprint inputs.

It also stays quiet in these situations you should know about:

- **While conditions are unsafe.** The rig waiting out bad weather is working
  correctly, and N.I.N.A.'s own safety handling covers that case. If your rig
  has a safety monitor, fill in the safety input; if you leave it empty you'll
  get an alert during every weather hold. The parked case also stays quiet
  when the monitor turned safe from 5 minutes before the park on: it can
  recover while the mount slews to park, and the safety loop unparks only when
  it next checks. A monitor reading `unknown` mutes neither case. With
  *weather readings frozen* wired, an unsafe verdict over frozen readings
  mutes neither case either.
- **During a meridian flip,** if you wire *meridian flip*. N.I.N.A. stops
  imaging when the flip starts and waits for the meridian with tracking off.
  With long subs and *Pause before meridian* set, that wait, the slew,
  centering and guider settle can leave more than the quiet period without a
  frame: 600 s subs with a 10-minute pause and Min 5 can leave 25 minutes or
  more. The sensor is on from `MOUNT-BEFORE-FLIP` until `MOUNT-AFTER-FLIP`,
  or until the sequence ends or the mount parks, homes or disconnects first.
  The quiet timers restart from that event, the sensor's `ended_at`
  attribute, so a mount reconnecting does not restart them.
- **In the sequence's End area.** An End area of Park, Warm Camera and
  Disconnect parks the mount and takes no frames while the sequencer runs on
  through the warm-up. The parked case never fires there. The quiet case
  waits *shutdown takes at most* (60 minutes by default) from when the End
  area was first read, then fires: a shutdown stuck that long may have left
  the roof open. A wait inside the End area doesn't count toward it, and a
  Home Assistant restart or reload during the End area starts it over. A
  shutdown stuck past it is reported in daylight too, whatever `night_only`
  and quiet hours set by the sun say; quiet hours between two times still
  mute it.
- **In daylight,** because `night_only` is on by default. Turn it off for solar
  imaging. It uses the sun at the rig if you wire the site inputs (see below),
  and `sun.sun` otherwise; with neither it doesn't suppress anything.
- **During quiet hours,** if you set them, for a rig you shut down by day.
  `mute_mode` picks the window: between two times, which may cross midnight,
  or while the sun is up — from when the rising sun passes one altitude until
  the setting sun drops below another. The defaults are -12° (the start of
  nautical twilight, as the sun rises) and +3° (roughly 20–30 minutes before
  sunset). The window covers the unreachable alert too, and a rig still unreachable when it closes
  is reported then. Fixed times are Home Assistant's local time, which is not
  the rig's if it is hosted in another time zone.

For a hosted rig, wire the optional site latitude and longitude inputs to the
rig's `site_latitude` and `site_longitude` sensors. Both sun gates, night only
and sun quiet hours, then use the sun where the rig is instead of where Home
Assistant is. Until N.I.N.A. reports a site, Home Assistant's location stands
in.

The alert is a persistent notification plus a message to the notify entity you
choose. It includes how long it has been quiet, the last frame's target and
filter, the camera state, temperature and cooler power, the guider, whether the
mount is parked or at home, autofocus, and the latest error if it came after
the sequence started. It repeats every 60 minutes, at most twice (set reminders
to 0 to turn this off).

The alert closes in one of these ways, and the notify entity gets the same words:

- **A frame lands.** The persistent notification is dismissed and the message
  is titled "imaging resumed". The last frame's time coming back after an
  outage doesn't count; the next frame does.
- **N.I.N.A. comes back with the sequence running.** This closes only an alert
  raised because N.I.N.A. was unreachable, once it has been back for about a
  minute. The persistent notification is dismissed and the message is titled
  "back in reach". It doesn't mean frames have resumed: if none arrive, the
  quiet case raises its own alert under its usual conditions.
- **N.I.N.A. comes back with no sequence running.** The persistent notification
  is replaced by one titled "back, no sequence running". If N.I.N.A. restarted
  mid-sequence, the sequence's shutdown steps may not have run, so the message
  says to check the mount, roof and cooler.
- **The sequencer stops.** The persistent notification is replaced by one
  titled "sequencer stopped". The alert doesn't tell a sequence that finished
  from one stopped by hand, aborted by a failed instruction or cut off by a
  quick restart of N.I.N.A., so the message doesn't claim the night completed.

A notification that replaced the alert stays until you dismiss it or the next
stall alert replaces it.

Limitations:

- If Home Assistant restarts while an alert is open, the notification and the
  closing message are both lost.
- While an alert is open, no new stall alert is raised. If the mount parks or
  N.I.N.A. becomes unreachable during a quiet alert, you get only that alert's
  remaining reminders until it closes. A park missed this way is not reported
  later as a park; the quiet case can still report the missing frames.
- Only the End area counts as shutting down. A sequence that parks and warms
  the camera at the end of its Targets area sends the parked alert, and the
  quiet alert too if the warm-up runs past the quiet period; move those
  instructions to the End area.
- A sequence that skips to its End area after an error is not reported: it
  and a scheduled shutdown aren't told apart yet. Only a shutdown that then
  runs past *shutdown takes at most* raises the quiet alert.
- The parked case knows flats and darks from lights only once one is saved.
  A first dark longer than about 2 minutes, after a park in the Targets area,
  outside a wait and with conditions safe, still sends the parked alert.
- A safety loop keyed on weather readings, rather than on the safety monitor
  device, is not recognised as safety handling. A park inside it sends the
  parked alert unless the sequence is waiting two minutes after the park, as
  a loop that waits between checks usually is.
- Only N.I.N.A.'s standard Meridian Flip trigger announces the flip before
  its wait. With the Programmable Meridian Flip trigger in nightly builds, the
  wait before the slew still counts as quiet.
- A flip mutes the quiet case only until 30 minutes past the slew the
  *meridian flip* sensor's `slews_at` expects, so a flip that hangs is
  reported. Where the sensor expects no slew, it mutes until the integration
  lets the flip lapse, up to three hours after it began.
- After a restart the quiet case waits the full quiet period (20 minutes by
  default) before it can fire, because its timers restart with Home Assistant.
- A rig taking bad frames is not stalled; this blueprint won't notice it.
  Guiding problems are covered by `guiding_alert.yaml`, and a lost guide star
  while lights keep arriving by `guider_not_guiding_alert.yaml`. A lost guide
  star that stops frames will show up here as a stall, with the guider state
  in the message.

## The guiding alert blueprint

`guiding_alert.yaml` notifies when guiding is bad enough to hurt the subs, and
when the guide star keeps dropping out. It judges total guide RMS against the
limits `sensor.<instance>_guider_rms_total` publishes from the imaging scale:

| Tier | Total RMS above | Held for | Also |
|---|---|---|---|
| Early warning | `rms_early_warning`, max(0.75 px, 0.75″) | 10 minutes (*Early warning after*) | |
| Danger | `rms_danger`, max(1 px, 1″) | 5 minutes (*Danger after*) | or either axis above the danger limit ÷ √2 |
| Runaway | `rms_danger`, with `runaway` true | 1 minute (*Runaway danger after*), without the 2× window floor | or either axis above the danger limit ÷ √2 |

A 1.55″ per pixel rig gets 1.16″ and 1.55″, and a 3.5″ per pixel rig gets 2.6″
and 3.5″. With no imaging scale known, for example with the camera
disconnected, the limits for a 2″ per pixel rig stand in: 1.5″ and 2″.

Each axis's error adds to star width in quadrature. For stars about 3 px FWHM,
a whole pixel of total RMS widens them by about 15%, and one axis at 1/√2 of a
pixel stretches them to an eccentricity of about 0.5. Both are common points
for rejecting subs. On an undersampled rig, such as a wide field at 3.5″ per
pixel, stars are nearer 1.5–2 px FWHM, and a whole pixel of RMS widens them by
30–50%: the limits are lenient there. Only danger looks at the axes, because
RA running at about twice Dec is normal on many mounts. The axis values are the RMS sensor's
`rms_ra` and `rms_dec` attributes.

The guide RMS sensors cover the current guiding run: the steps since guiding
resumed after a stop, up to the last `HistorySize` guide steps N.I.N.A. keeps
(100 by default), so the RMS spans at most that many guide cycles (exposure
plus download), which the sensor gives in seconds as `window_s`. Each hold
lasts at least twice that span, whatever it is set to, so one bad step or a
dither cannot alert on its own; while `window_s` is unknown, the hold set
applies alone. The RMS reads `unknown` whenever PHD2 is not guiding, which
restarts a hold, and after a restart until N.I.N.A. reports the start settled
and the run has 20 steps of its own, so the run before cannot carry into it.
A run whose guide star runs away, three steps in a row each more than 5 guide
pixels from the lock and each farther than the last, reads as soon as it has
three such steps, settled or not; the `GUIDER-START` N.I.N.A. raises when its
settle times out does not restart it while the star is still off the lock.
Such a run ends where PHD2 locks afresh: a step back within 5 px of the lock
straight after the runaway has carried the star more than 60″ and 20 guide
pixels off. A new run begins at that step and reads once it has 20 steps; a
`GUIDER-START` after it continues it.
A dither, or a sequence starting a guider that is already guiding, continues
the run. A `LostLock` the guider is hunting out of continues it too, unless it has held
for ten minutes, when it reads as a stop. Where N.I.N.A. does not serve its
guide graph, the sensors read N.I.N.A.'s own RMS instead, once the run has
lasted twice its window: after a dither, N.I.N.A.'s figure can cover up to
about twice `HistorySize` steps.

The RMS leaves out one-frame jolts, which N.I.N.A.'s own figure keeps. A filter
change between exposures can leave one guide frame reading 10–15 px off. In a
window of 100 steps, that one frame lifts the total RMS by about 1 guide px for
the whole window, while the subs on either side of it are guided as well as ever. A
jolt is a step more than ten times the window's median distance from the lock
position, and at least 3 guide pixels, while the step before it is not. PHD2
over-corrects it for a few steps, and those steps count, since the mount really
moved, often during the next exposure. Only the jolt is left out, and only if
the guiding is back within three times the median, or within 1.5 px, whichever
is larger, in at most five steps. A longer excursion is real and counts in full.
More than two jolts per hundred steps leave nothing out, since wind, a snagging
cable or a star coming and going behind cloud jolt again and again; the window
is N.I.N.A.'s guider graph history, so a longer one allows proportionally more.

So the first step of any isolated excursion that settles within five steps is
left out whatever caused it, a single gust included, and a runaway's first step
can count up to six steps late while it still looks like a jolt. The 3 px and 1.5 px floors are
in guide pixels; the median sets the limits except at coarse guide scales.
The RMS sensor's `outlier_steps` says how many steps were left out, and it is
recorded.

A guide star running away from its lock usually ends in a lost star within a
few minutes, long before the danger hold, and the lost star sends the RMS
`unknown` and restarts the hold. The runaway tier covers it. The RMS sensor's
`runaway` attribute is true while the run has run away and its newest step is
more than 5 guide pixels from the lock and at least as far off as the step that
completed the runaway, so a star held off the lock nearer than that, as by
backlash, does not count. The tier alerts once `runaway` and an RMS past the
danger limit have held for *Runaway danger after* (1 minute; 0 turns it off).
It skips the twice-the-window floor, which exists so one bad step held in the
window cannot alert: `runaway` needs the newest step that far off, so a single
step cannot hold it true. A star stalled far off keeps `runaway` true, but its
RMS falls toward 0, so it does not alert. A runaway still past the danger
limit at the danger hold alerts a second time, as danger, and a mount that
keeps losing tracking alerts again at each new runaway, since danger has no
cooldown. Where N.I.N.A. does not serve its guide graph, as with an older
Advanced API plugin, `runaway` is `null` and this tier never fires.

When the guider reports no pixel scale of its own, `guider_pixel_scale` is
`null` and the RMS is in guide pixels, so nothing is judged. Setting *Fixed
danger limit* (`rms_threshold`) above 0 replaces the danger limit with that
number, even then, and puts the early warning at 75% of it; messages then give
the RMS in guide pixels. At 0, the default, the limits follow the sensor.
Setting *Early warning after* to 0 turns the early warning off.

The third alert is for patchy cloud, which makes PHD2 lose the star and find it
again, over and over. Neither the RMS tiers nor the guider not guiding
blueprint catch that: each loss sends the RMS `unknown` and restarts the
holds, and each recovery ends the other blueprint's stretch.
`sensor.<instance>_guider_status` counts the losses in its `star_losses_30m`
attribute, and the blueprint alerts when the count reaches 3 in 30 minutes
(*Star losses*; 0 turns it off). After that, each further loss alerts again if
the cooldown has passed since the last alert.

A loss is a poll that reads `Guiding` followed by one that reads `LostLock`. It
does not count during a stop N.I.N.A. made itself, a meridian flip or an
autofocus run, or from when the event socket drops until the events it missed
are replayed, since a stop could then go unseen. Nor does a loss count across a
gap of more than a minute between polls. The count is a lower bound: polls are 10 seconds apart, so a star PHD2
finds again between two of them is never seen. The count lives in memory and
starts again at 0 when Home Assistant restarts or the entry is reloaded.

Each RMS alert and "cleared" gives the total and per-axis RMS in arcseconds,
and in imaging-camera pixels where the imaging scale is known; with no guider
pixel scale, the figures are guide pixels. A danger alert names what is above
its limit. The split points to the cause. High Dec suggests backlash,
stiction, a dragging cable or the Dec guide settings; polar alignment error
shows instead as Dec corrections that keep pushing the same way. RA spikes
suggest wind or a mechanical snag, and RA that stays high suggests periodic error or balance. Both rising together suggests seeing, or thin
cloud weakening the guide star's signal. The star-loss message gives the newest
light's star count and HFR beside the median of the recent lights of the same
target on the same filter, read from `recent_lights` on the same rig's
`sensor.<instance>_last_image_hfr`. A star count well under typical with a
typical HFR suggests cloud; dew or a brightening sky can do the same.

After an RMS alert, the blueprint waits for the RMS to stay under 0.9 × the
early warning for 10 minutes, then sends "cleared". It gives up silently after
3 hours, or once the guider status has held one state other than `Guiding` for
30 minutes, as when the sequence ends. That 30 minutes counts from a change, so
a wait that begins off `Guiding` runs the full 3 hours unless the status
changes again. A new alert replaces
the wait and carries it on, so one "cleared" follows the last alert.

Danger has no cooldown, and nor has the runaway tier. A danger alert after an
early warning is a second notification, and each new stretch above the danger
limit alerts again. An early warning or a star-loss alert waits out the
cooldown (15 minutes by default) after the last alert of any kind. An early warning the cooldown held
back goes out one cooldown later, if the RMS has stayed above the early warning
throughout and nothing has alerted on that stretch. Each RMS tier fires once per
stretch above its limit, and dropping under the limit and rising above it
again starts a new stretch.

Known limits:

- After a Home Assistant restart with the RMS already high, nothing fires
  until the RMS drops under the limit once.
- A Home Assistant restart loses a pending "cleared".
- If the RMS settles between the early warning and the danger limit after a
  danger alert, without dropping under the early warning, no early warning or
  "cleared" follows, and the wait gives up after 3 hours.

## The guider not guiding blueprint

`guider_not_guiding_alert.yaml` notifies when lights are saved while the
guider is not guiding: `sensor.<instance>_guider_status` reads `LostLock`,
`Looping`, `Selected`, `Paused`, `Calibrating` or `Stopped`. A guide camera
that drops out mid-night stops PHD2 while unguided lights keep arriving, so it
alerts too. It leaves the status at `LostLock`, as a lost star does, if PHD2
was guiding, and the guider switch reads off once that `LostLock` has held ten
minutes; if PHD2 was calibrating, or looping with no star, it leaves
`Stopped`. The guiding alert cannot see any of this, since guide RMS reads
`unknown` whenever PHD2 is not guiding.

It alerts once the guider has not guided for three minutes, by default, and a
light begun since it stopped has been saved, while
`binary_sensor.<instance>_sequencer_running` is on and no meridian flip or
sequence wait is under way. Both stop and restart guiding on purpose, a flip's
calibration included. An autofocus run or a plate solve exposes without saving
a light, so autofocus and plate solving never alert on their own, and neither
does a guider N.I.N.A. stopped for one. A light begun while PHD2 calibrates
does alert: N.I.N.A. takes none while it calibrates for its own guider start.
A light begun before guiding stopped is partly guided, and does not count.

The notification names the status. `LostLock` is either a lost guide star or
what a stop leaves behind, such as guiding that never restarted after an
autofocus run: the guider status cannot tell them apart, so the message says
only that the guider has not guided.

The time runs from when guide RMS turned `unknown`, so a lock lost, then
looping, then lost again is one stretch, and guiding again ends it. It is
checked each time a light is saved, and when RMS has read `unknown` for the
time. So it alerts the set time after guiding stopped at the earliest, and at
the latest when the first light begun after guiding stopped is saved, which is
one exposure later.

It alerts again for the same stretch at most once per cooldown, 15 minutes by
default; a stretch that begins after the last alert alerts at once. A Home
Assistant restart, or N.I.N.A. dropping out and coming back, starts the
stretch again, so the same stretch can then alert again inside the cooldown.

Patchy cloud that makes PHD2 alternate between `LostLock` and `Guiding` ends
the stretch each time it guides, so this never fires for it, and neither does
the card. The [guiding alert](#the-guiding-alert-blueprint)'s star-loss alert
covers that case.

The light gate compares when a light began, from N.I.N.A.'s stamp less its
exposure, with when Home Assistant saw guiding stop. N.I.N.A. stops guiding a
few seconds after saving a light, so only a rig clock ahead of Home
Assistant's by more than a whole exposure could make that light count.

To image unguided on purpose, disconnect the guider in N.I.N.A.

Three minutes is longer than PHD2 needed on one Target Scheduler rig over ten
nights. Mid-session, it found a lost star again within 10 to 35 seconds, and
looped for 10 to 20 seconds while guiding restarted, and twice for a minute.

The observatory card warns of the same, by the same light gate, while a
sequence runs, but its three minutes are fixed and it has no cooldown: it warns for as long as it holds. Its
Guider chip turns orange, a collapsed card says "Guiding stopped", "Guide star
lost", "Guide star lost, or guiding stopped", "Guider looping, not guiding",
"Guider paused, not guiding" or "Guider calibrating, not guiding", and a
collapsed Guiding heading shows a warning dot. The Guiding heading names the
status, `Lost lock` or `Looping`, from the moment it changes. The card also
needs the guider switch to tell a guider stopped from one that has lost its
star, since a stop can leave `LostLock` behind; without the switch it warns
only of `Stopped`. A `LostLock` the switch reads off is either a stop's
leftover or a star lost for ten minutes, so the card names both, and its
Guiding heading reads `Not guiding`.

## The camera off its setpoint blueprint

`camera_setpoint_alert.yaml` notifies when the camera's sensor stays more
than 1.5 °C (2.7 °F) from its setpoint, either way, for 10 minutes while lights
are being taken with the cooler on. Darks taken at the setpoint then no longer
calibrate those lights. It reads `sensor.<instance>_camera_temperature`
against `number.<instance>_camera_target_temperature`, N.I.N.A.'s
`TemperatureSetPoint`.

The message says what it can see of the cause:

- above the setpoint with `sensor.<instance>_camera_cooler_power` at 98% or
  more, the cooler cannot cool that far tonight. Some cameras derive their
  power from a PWM duty cycle and never read exactly 100%, hence 98;
- above it with power to spare, it names the power, which points at the
  driver or a passing upset rather than the night;
- below it with the cooler under 5% or unread, the air is colder than the
  setpoint, and a cooler only cools; below it with the cooler working, it
  names the power.

A cooler at full power that still holds its setpoint never alerts: those
lights are fine, and changing the setpoint mid-session would spoil the darks
more.

It counts only while all of these hold, and starts again whenever one stops:

- `switch.<instance>_camera_cooler` is on. A camera warmed up keeps its last
  setpoint, and N.I.N.A. turns the cooler off at the end of a warm-up, so it
  never alerts after one. An uncooled camera or a DSLR never turns it on, and
  reads no temperature;
- `binary_sensor.<instance>_sequencer_running` is on, and its `area` is
  neither `start` nor `end`, where a sequence cools and warms the camera. A
  sequence whose areas the integration has not read yet counts as outside
  them;
- `binary_sensor.<instance>_imaging` is on, so a wait with no lights does not
  count;
- the setpoint has been set, and the cooler on, for 15 minutes. A setpoint
  changed mid-sequence, or a Cool Camera inside the Targets area, is left
  alone while the camera gets there. A CMOS camera cools 30 °C in about five
  minutes; a CCD, or a driver that limits how fast it cools, takes up to 15.
  The drift may start counting before then, so it alerts 15 minutes after the
  change at the earliest. The cooling time counts as at least a minute longer
  than the drift time.

The limit is in °C whatever unit Home Assistant shows. Some drivers report
whole degrees, so a 1 °C limit alerts only at 2 °C there, while a driver
reporting tenths alerts at 1.1 °C. The 1.5 °C default alerts from about
1.5 °C on either kind. Ten minutes spans several
subs, and is longer than the camera takes to recover from a passing upset.
There is no hysteresis: each reading back inside the limit starts the count
again, so a camera hovering at the limit may never alert.

It alerts at most once per cooldown, 60 minutes by default. A drift that
begins inside the cooldown is not alerted while it lasts, even once the
cooldown is over; it alerts only if the reading comes back within the limit
and leaves it again. Running the automation by hand starts the cooldown too.

A drift under way when Home Assistant restarts is counted again from the
restart. One under way when the automation is reloaded, as saving an edit to
it does, is dropped until the reading comes back within the limit and leaves
it again: a reload leaves `last_changed` as it was, and Home Assistant arms a
template trigger only when its first reading is false.

The Observatory card warns of the same on the dashboard, sooner: from 1 °C,
after two minutes.

## The meridian flip warning blueprint

`meridian_flip_warning.yaml` notifies ahead of a meridian flip and when
N.I.N.A. commits to it (`MOUNT-BEFORE-FLIP`). Once it is over
(`MOUNT-AFTER-FLIP`), it checks that the rig went back to work. Pick the rig's
*Time to meridian flip* sensor and leave its display unit as minutes.

The early warning comes *Warning before the flip* minutes (default 10, 1 to 60)
before the earliest flip, read from the sensor's `flip_fires_at_minutes`, so
the same setting means the same on every rig whatever its profile's meridian
settings. It waits until the profile has been read rather than fire late. The
Advanced API doesn't say whether the sequence has a meridian flip trigger, so it
warns whenever the mount tracks toward the meridian.

`MOUNT-AFTER-FLIP` doesn't say whether the flip worked: N.I.N.A. also sends it
for a flip that failed or was cancelled. Each check reads an entity you pick,
and one with no entity picked is skipped:

| Input | Passes when | A failure is reported |
|---|---|---|
| `mount_tracking` | the tracking rate select's `tracking` attribute is `true` | within about two minutes of the flip ending |
| `side_of_pier` | the side differs from the one read when the flip began | within about two minutes of the flip ending |
| `guider_status` | the guider reads `Guiding` or `Locked and Guiding` | after the longest exposure plus the grace |
| `last_image_hfr` | its `recent_lights` hold a light saved since the flip ended | after the longest exposure plus the grace |

- N.I.N.A. can retry a failed flip slew for about 20 minutes, with the mount
  tracking, before it reports the flip over. So with `mount_tracking` and
  `side_of_pier` both picked, an alert is sent during the flip once the mount
  has tracked for 5 minutes on the side it started from. Another says so if the
  mount then changes sides before the flip ends, or within a minute of it. The
  entities under *When not to check* don't silence either.
- The two mount checks share one notification and the two later ones another,
  each naming every check that failed. If none fails, one notification says
  what passed and what was not checked, as soon as the guider is guiding and a
  new light is saved.
- An automation with none of these inputs checks nothing. Its message says that
  the flip is over, not that it worked, and lists all four as not checked.
- *Longest exposure* defaults to 600 s and *Grace on top of one exposure* to 20
  minutes, so the later checks report after 30 minutes. The grace covers what
  else the sequence does before its next light is saved, such as an autofocus
  run. An autofocus run after the new light can stop guiding on purpose, so
  guiding has the whole time to resume.
- A check whose entity could not be read when the flip began, such as a
  disconnected guider's, and still can't be is skipped too. One that stops
  reporting after that is a failed check. A side of pier that reads unknown
  before or after the flip is skipped.
- Leave `guider_status` empty on a rig that images unguided. PHD2 and MetaGuide
  are checked; the Direct Guider, which never reads `Guiding`, is listed as not
  checked.
- Leave `side_of_pier` empty if the driver always reports the same side, or if
  *Use Telescope Side of Pier* is off in N.I.N.A.'s meridian flip settings: a
  good flip could be reported as failed.
- Centring isn't checked. N.I.N.A. carries on when the recentre after a flip
  fails, so every check can pass with the target off-centre.
- Only a light counts as a new light, not a flat, a dark or a snapshot.
- *Sequencer running*, *Sequence waiting*, *Sequence target* and *Unsafe
  conditions* are optional and recommended. With them, the checks stop with no
  further message when the sequence ends, reaches its End area, waits or
  changes target, or when conditions turn unsafe. Without them, each of those
  can be reported as a failed check. A brief unsafe reading ends the checks, as
  a longer one does. A Wait for Time Span shorter than the grace doesn't.
- If the sequence stops within about two minutes of the flip ending, the mount
  isn't checked. The [Rig Not Put to Bed](#the-rig-not-put-to-bed-blueprint)
  blueprint reports one left tracking.
- The checks need **Enable polling for changes** on under the entry's system
  options: with it off, they can act on stale readings.
- A Home Assistant restart after the flip loses that flip's checks, and so does
  reloading the automation, as saving an edit to it does. After either one
  during the flip, the other checks still run when it ends, and the message
  lists the side of pier as not checked.

## The equipment disconnected alert blueprint

`equipment_disconnected_alert.yaml` notifies when a device drops out of N.I.N.A.
while `binary_sensor.<instance>_sequencer_running` is on. N.I.N.A. carries on
without it: a lost focuser lets focus drift, a lost filter wheel leaves every
frame on one filter, and the [stall alert](#the-imaging-stall-alert-blueprint)
notices only if frames stop. The message names the device and what its loss
means. A lost safety monitor reads as unsafe to N.I.N.A.'s safety checks: a
*Loop While Safe* ends, and *Wait Until Safe* waits for it to return.

It hears a drop two ways:

- **N.I.N.A.'s disconnect events**, such as `nina_focuser_disconnected`.
- **An entity going `unavailable`** and staying so for a minute, for the
  entities picked under *Entities that go unavailable*. Events N.I.N.A. sent
  while Home Assistant's connection to it was down are never fired, so this
  catches those drops. Pick one per device, such as
  `sensor.<instance>_camera_state`, `sensor.<instance>_focuser_position` and
  `select.<instance>_filter_wheel_filter`. Entities on the N.I.N.A. hub,
  `binary_sensor.<instance>_safety_monitor_connected` and the flat panel's
  light-frames-behind-closed-cover sensor stay available when their device
  drops, so they never fire. A drop that both fires an event and makes an
  entity unavailable is reported once; entities that drop together are
  reported one by one.

Both report only the equipment ticked under *Equipment to watch*: every
device but the flat panel, which sequences connect and disconnect around
flats.

It needs `binary_sensor.<instance>_reachable` on, so a lost link, which makes
every entity unavailable at once, is not reported as every device dropping.
An entity that went unavailable while N.I.N.A. was unreachable, and is still
unavailable a minute after it is reachable again, is reported then. A drop
while Home Assistant itself was down is not reported.

It stays quiet unless the sequencer sensor is on, and while the sequence is in
its End area (the sensor's `area` attribute reads `end`), which parks, warms
and disconnects on purpose. When the integration sees a device drop, it reads
the sequence again, within the half-minute it allows between reads and one
poll. Until then a sequence that has stopped still reads running, and an End
area just begun reads `targets`. So after an event it waits a minute, then
stays quiet if the device has come back (its `nina_<device>_connected` event),
if N.I.N.A. has become unreachable, as it does after closing, which first
disconnects every device, if the sequence has stopped, or if it is in its End
area.

That costs two cases: a drop that ends the sequence within the minute, as an
error behaviour that aborts does, and one that sends it to its End area, as
one that skips to the end does, are not reported. Neither is a
device already down when the sequence starts.

## The rig not put to bed blueprint

**Rig Not Put to Bed** (`rig_not_put_to_bed_alert.yaml`) checks the rig's end
state *After the sequencer stops by* (`stopped_minutes`, default 10, 1 to 120)
after `binary_sensor.<instance>_sequencer_running` goes from `on` to `off`,
unless it reads `on` again first, and again at dawn. It notifies when
something was left running. A sequence's End area runs before the sequencer
stops, so its shutdown is done by then.

| Check | Switch | Entity | Reports |
|---|---|---|---|
| Mount still tracking | `check_tracking` | `select.<instance>_mount_tracking_rate` (required) | its `tracking` attribute `true`, unless `mount_at_park` reads `on` |
| Mount not at rest | `check_parked` | `binary_sensor.<instance>_mount_at_park` and `binary_sensor.<instance>_mount_at_home` | not where *The mount should rest* says, or parked while still tracking |
| Guider still running | `check_guiding` | `switch.<instance>_guider` | `on` |
| Camera cooler on | `check_cooler` | `switch.<instance>_camera_cooler` | `on` |
| Dome shutter not closed | `check_dome` | `sensor.<instance>_dome_shutter_status` | `open`, `opening`, `closing` or `error` |

Every switch defaults to on, and a check with no entity picked is skipped. A
mount still tracking is the alarm, titled *Mount still tracking*: left alone it
tracks into the pier. The rest are warnings under *Rig not put to bed*,
including a mount that reads parked but still tracking. Turn `check_cooler`
off at a site that keeps the camera cooled all day. The dome check has been
tested against a simulated dome only, and some battery-powered shutter
controllers report `error` once their radio sleeps after a close.

- Every stop is checked, a sequence stopped by hand mid-night included: a
  mount left tracking raises the alarm once *After the sequencer stops by*
  has passed, unless the sequence starts again first. N.I.N.A. going
  unreachable during that time doesn't delay or cancel the check.
- *The mount should rest* (`mount_rest`) is *Parked or at home* (`either`, the
  default), *Parked* (`park`) or *At home* (`home`). A sensor that isn't
  picked is left out, so with `mount_at_home` empty the default checks for
  parked alone, and *At home* checks nothing. A mount tracking at home still
  raises the alarm.
- The guider check reads the switch, not `sensor.<instance>_guider_status`,
  which can read `LostLock` all day after guiding stops. The switch is on for
  every state but `Stopped` and a `LostLock` left by a stop or held ten
  minutes. So PHD2 left looping is reported, one still hunting for a star lost
  that long is not, and guiding stopped in PHD2 rather than by N.I.N.A. can
  be reported for ten minutes after. Leave `guider` empty for N.I.N.A.'s
  Direct Guider, which never reads `Stopped`; other guiders may not either.
- The tracking check reads the select's `tracking` attribute, and its state
  where the attribute is missing: any rate but `Stopped`.
- The dawn check (`check_at_dawn`, default on) runs as the sun rises past
  *Dawn is the sun at* (`dawn_altitude`, default −6°, civil dawn, −18 to 10),
  and only while the sequencer is stopped and no check after a stop is
  pending: a sequence still running then is checked once it stops. Wire
  `site_latitude` and `site_longitude` to the rig's *Site latitude* and *Site
  longitude* sensors to place the sun at the rig; otherwise, and while either
  reads no number, it uses Home Assistant's location. Where the sun never
  sinks below `dawn_altitude` (−6° above about 60.5° latitude, −18° above
  about 48.5°, in midsummer), it runs at solar midnight; where the sun never
  rises above it, never.
- The dawn check runs only as the sun crosses, so it is lost for the day when
  Home Assistant starts after the crossing or N.I.N.A. is unreachable at it.
  A Home Assistant restart while the time after a stop counts down loses that
  check too.
- A device N.I.N.A. has disconnected reads `unavailable` and isn't checked,
  though a mount disconnected while tracking keeps tracking.
- A lit flat panel is left to [Flat Panel Left
  Lit](#the-flat-panel-left-lit-blueprint), which tells a flat run, from the
  sequence or by hand, from a panel left on.

## The night ended early blueprint

**Night Ended Early** (`night_ended_early_alert.yaml`) notifies when the
sequence ends in the dark with dawn still a long way off, however tidy the
shutdown. An ending is `binary_sensor.<instance>_sequencer_running` showing
its `area` attribute turn to `end`, or going from `on` to `off` outside the End
area.

It notifies when all of these hold:

- The sun is below *Dark is the sun below* (`dark_altitude`, default −18°, −18
  to 0) at the ending, and won't rise past it for *Time left before dawn, at
  least* (`dawn_margin_minutes`, default 60, 0 to 600). Keep the margin longer
  than the gap between your sequence's planned end and that dawn. Where the sun
  never sinks that low, nothing is reported: in midsummer that is above about
  48.5° latitude at −18°, and above about 54.5° at −12°. When
  `scheduler_finished` is `true`, an ending between solar noon and dark counts
  too: Target Scheduler with nothing to image can end the night before it
  starts.
- The sequence doesn't go back to work within *Wait for a restart*
  (`hold_minutes`, default 5, 0 to 60).
- Conditions don't read unsafe when the ending is seen, and didn't turn safe
  in the five minutes before. This needs
  `safety_unsafe`, the rig's *Unsafe* sensor; without it, a night that weather
  ended is reported. An unsafe verdict doesn't mute the alert while
  `weather_frozen`, the weather source's *Readings frozen* sensor, is `on`.

Wire `site_latitude` and `site_longitude` to the rig's *Site latitude* and
*Site longitude* sensors to place the sun at the rig; otherwise, and while
either reads no number, it uses Home Assistant's location.

The message says how long was left until dawn. With `session_image_count`
picked, it adds how many lights the session holds, which starts
over when N.I.N.A. restarts. When `scheduler_finished` is `true`, it adds that Target
Scheduler found nothing more to image or its planner failed, and with no lights
taken, to check its projects and targets.

- It doesn't claim a fault. A sequence stopped by hand, or one that used up its
  targets, ends the same way and is reported too.
- The End area and the stop after it are one ending, reported once.
- The End area can be seen up to five minutes late, since the sequence is read
  every 5 minutes while no frames arrive. If the shutdown has disconnected the
  safety monitor by then, a night that weather ended is reported; if it has
  closed a roof that turns the monitor unsafe, an early ending isn't.
- An ending while N.I.N.A. is unreachable isn't reported, which covers most
  crashes and Windows restarts. After a quick restart the stop may still be
  seen, and reported. A Home Assistant restart during *Wait for a restart* loses
  that report too.

## Degraded frames

Cloud, dew, focus drift or a rising moon can spoil hours of subs while frames
keep arriving, so the stall alert stays quiet.
`binary_sensor.<instance>_frames_degraded` turns on when the lights fall well
short of earlier lights taken with the same target, filter, exposure, gain and
offset. Its `reasons` attribute lists every reason that holds, in this order:

| Reason | Holds when | Usually |
|---|---|---|
| `stars_low` | the star count is under half the baseline, for two lights in a row | cloud or dew |
| `background_high` | the sky above the pedestal is over three times the baseline, for two lights in a row | the moon, dawn or lit cloud |
| `hfr_high` | HFR is over 1.3 times the baseline, for three lights in a row | focus or seeing |

A reason clears once each filter that held it has read back within its
threshold for two of its own lights in a row, so patchy cloud doesn't flap the
sensor. Through interleaved filters that can take two full rotations.

### Attributes

- `reasons`: the reasons that hold, in the order above; empty when off.
- `degradations`: one entry per reason in `reasons`, each with `reason`,
  `target`, `filter`, `since`, `confirmed`, `value`, `baseline` and `ratio`.

`since` is when the first light judged worse was saved, and `confirmed` when the
light that made the reason hold was, a light or two later. Both stay put while
the reason holds unbroken. `value` is the newest worse light's reading,
`baseline` its setting's, and `ratio` the one over the other: a star count, HFR
in pixels, or sky in ADU above the [pedestal](#sky-background-and-the-pedestal).

### Baselines

A baseline is the median of a setting's first three lights since the target
last changed. Each filter is judged against its own lights, so filters
interleaved by hand or by Target Scheduler stay apart. For `stars_low` and
`hfr_high`, worse lights count while their filter has a light among the
target's newest eight. `background_high` holds until the filter it was read
through reads clean or the target changes: the moon stays up while the plan is
on narrowband filters that barely show it. If the plan doesn't return to that
filter, the sensor stays on for the rest of the target. A later brightening
through another filter, such as dawn, doesn't alert while it holds.

A star baseline is taken again when a light reads over twice it, since a
baseline that low was usually taken through cloud.

Cloud or seeing reaches every filter at once, so `stars_low` and `hfr_high`
also hold when the target's newest lights, two or three in a row, are each
worse than their own filter's baseline. Each setting must have its baseline
first: three lights, so twelve lights into an LRGB interleave.

The HFR baseline starts again after each autofocus run, from the first light
after it, since autofocus moves focus. The star and sky baselines don't, so an
autofocus run that succeeds in thin cloud doesn't make the cloud the baseline.
If a filter's first two lights after a run both read over 1.3 times its
baseline before it, the run landed off focus, and `hfr_high` holds from the
first of them.

### Sky background and the pedestal

Sky is measured as the median above the bias pedestal: the lowest median of
the session's bias frames, dark flats, and darks of 10 seconds or less or
taken at 0 °C or below, at the light's gain and offset. Only frames saved
before a light count, so darks taken at the end of the night don't judge the
night again.

Without such a frame the raw median must triple, pedestal included, which takes
a far brighter sky, and `value`, `baseline` and `ratio` are of the raw median,
so `ratio` understates the sky. One night's OIII lights under a rising moon reached five
times their first sky above the pedestal, while their raw median rose by a
fifth. For the moon to register, above all through a narrowband filter, take
bias frames or short darks at the lights' gain and offset before the lights.

### What it can't tell apart

- **A baseline taken under cloud, haze or the moon.** A new target, or a
  filter first used once the sky has gone, starts from what its first three
  lights see, so the sensor can turn off under a sky that is still bad, and
  haze that clears without doubling the stars is missed when it returns.
- **A low target.** Below about 30° altitude a clear night's HFR and star
  count can cross their thresholds as the target sinks, and the sky brightens
  as well.
- **Dawn.** A sequence run into dawn turns on `background_high` as the sky
  brightens.
- **Dark-site cloud.** At a dark site cloud can make the sky darker rather
  than brighter. The star count still catches it.
- **A sparse field.** A drop must clear random noise as well as halve, so a
  field of a dozen stars doesn't fire.
- **Binning.** A change of binning within one filter reads as a change in
  focus or sky.

A N.I.N.A. restart starts every baseline again. While events may be missing
after the event socket was down, `hfr_high` is withheld, since a missed
autofocus would leave its baseline on the wrong side of a focus move.

### The frames degraded blueprint

`frames_degraded_alert.yaml` notifies on each reason chosen in *Alert on*
that began after its last alert, naming the target, filter and reading against
its baseline, with the sky as a ratio ("at least 3.4× as bright as at the
start").
Alerts are at least the cooldown apart (30 minutes by default), so cloud that
comes and goes alerts once. A reason that begins inside the cooldown alerts
with the next light after it whose worse reading differs from the last; one
that ends first, or with its target, doesn't alert. One that holds on doesn't
alert twice, nor after a restart or an outage, provided the rig's clock runs no
more than half a minute ahead of Home Assistant's. `hfr_high` starts again with
each autofocus, so lasting bad seeing alerts again after one. Lasting cloud can
alert again when the plan returns to a filter whose baseline was taken in a
clear sky, if the filters between took theirs under the cloud. A reason left out
of *Alert on* doesn't hide a chosen one: cloud arriving while a muted
`background_high` holds still alerts.

## Weather

A weather channel's entity is created the first time the source reports a real
value for it. If you set up the integration in daylight, you may see no weather
entities until the source starts reporting. Once created, they stay.

A channel reads `unknown` while its source has no value for it, and
`unavailable` when you've switched to a different source that doesn't provide
that channel at all.

A source that reports temperature and humidity but no dew point gets
`sensor.<instance>_weather_dew_point` computed from those two with the Magnus
formula, which adds under 0.35 °C to the error of the humidity reading itself.
The weather card's dew alert and any automation on the sensor then work as
they would with a dew point sensor.
The source's own dew point is used whenever it reports one.

A station, feed or driver that stops updating keeps reporting connected, with
every channel still available at its last value, so nothing else shows it.
N.I.N.A. does the same when a driver throws on every read: it serves the last
good value. `binary_sensor.<instance>_weather_readings_frozen` turns `on` once
every channel has held exactly the same value for:

- an hour, on a station: its temperature, humidity, pressure or IR sky
  temperature moves within that;
- two hours, on one of N.I.N.A.'s own web sources (OpenWeatherMap, Open-Meteo,
  The Weather Company, Weather Underground). N.I.N.A. queries them every ten
  minutes, but a provider may refresh its readings less often;
- fifteen minutes, when the sky brightness reads over 10 lx with the sun below
  −12°: a daytime reading held into the night. The sun is placed at the rig's
  site from its N.I.N.A. profile, else at Home Assistant's location.

Change the first two under **Settings → Devices & Services → N.I.N.A.
Astrophotography → Configure → Weather Station Freeze Window** and **Web
Weather Source Freeze Window**, in minutes. Give a station that reports in
coarse steps longer, and set the web window above your provider's refresh
interval, or a working source reads frozen for the last stretch of every
refresh. The fifteen minutes is fixed.

Its `frozen_since` attribute is the first poll that read those values. It
judges only a source that reports at least one of temperature, humidity, dew
point, pressure and sky temperature, since rain, wind, cloud cover and sky
brightness can all hold through a still, clear night. Every channel has to
hold, so one stuck sensor beside working ones is not caught. A source that
comes back from a disconnect, or a N.I.N.A. restart, on the readings it froze
on is still frozen; Home Assistant starting measures afresh.

The channels stay available, so an automation that should not act on frozen
readings has to check this sensor. Reconnecting the weather source in N.I.N.A.
clears a driver that stopped reading, such as N.I.N.A.'s OpenWeatherMap client
after a network error; if the readings still hold, the station or its feed has
stopped. The weather card shows the freeze in place of a safe verdict and dims
the readings. The weather readings frozen blueprint notifies, and the imaging
stall alert stops letting an unsafe verdict mute it once you pick the sensor.

Don't use weather readings to decide it's safe to image. Forecast-based
sources such as Open-Meteo serve gridded model output: N.I.N.A. asks every 10
minutes, but the models behind them run hourly or less often, and they can
report 0% cloud while you're under one. Use
`binary_sensor.<instance>_safety_monitor_unsafe` instead.

## Flats

The `flats_*` sensors only track flats started through the Advanced API's
`/flats` endpoints, and this integration has no action that starts them. Flats
started any other way, by Target Scheduler, the sequencer's own flat
instructions or N.I.N.A.'s flat wizard, leave them reading `Finished` with
unknown iteration counts the whole time, so they ship disabled.
They are polled every 5 minutes. Enable them only if something else starts
flats through the API.

How a flat run shows up elsewhere:

- `sensor.<instance>_session_image_count` includes flats. Its `light_count`
  attribute doesn't. Integration time and the HFR and star statistics count
  lights only.
- The `last_image_*` sensors keep showing the last light frame during a flat
  run.
- `sensor.<instance>_last_frame_at` includes flats, and
  `binary_sensor.<instance>_imaging` is `on` while flats are exposing.
- On many rigs the flat panel is only connected for the flat run, so its
  entities first appear then, and after a Home Assistant restart they are
  `unavailable` until it connects again. While N.I.N.A. is using the panel,
  don't let a scene or automation change its light or brightness; it will
  spoil the flats.
### Flat panel cover and light

The flat panel's cover and light are guarded against lighting a panel that
shines into the observatory, and against closing the cover on a running
sequence's lights.

- **Lighting needs a closed cover.** On a panel with a cover, turning the light
  on (`light.<instance>_flat_panel_light`, `flat_panel_set_light`) and any
  brightness above the panel's minimum (`flat_panel_set_brightness`,
  `number.<instance>_flat_panel_brightness`) are refused unless the cover reads
  `Closed`. That includes a cover whose driver reports `Unknown` or no state,
  as some Alpaca and DIY drivers do until the cover's first move; closing it
  through Home Assistant clears that. The brightness refusal applies on
  N.I.N.A.'s native drivers (Alnitak, Pegasus) too, where a brightness alone
  does not light the panel, because the integration cannot tell which kind
  of driver it has. A panel with no cover is exempt. Switching off and
  setting the minimum are always allowed, and a disconnected panel reports no
  cover, so N.I.N.A. refuses it itself.
- **Opening needs a dark panel.** `flat_panel_set_cover` open and
  `switch.<instance>_flat_panel_cover` on are refused while the light is on.
- **Closing while a sequence runs needs `force`.** `flat_panel_set_cover` with
  `open: false` is refused while the sequencer runs, unless `force: true`: a
  closed cover blanks every light frame the sequence takes after it. The cover
  switch's turn-off is not held back, and the observatory card asks first, then
  sends `force: true`.
- N.I.N.A.'s Advanced API has no endpoint to halt a cover mid-travel; its flat
  device endpoints are info, connect, disconnect, list-devices, rescan,
  set-light, set-cover and set-brightness.
- `binary_sensor.<instance>_flat_panel_light_frames_behind_closed_cover` is
  `on` while the newest frame is a light exposed after the cover was seen
  closed; flats and darks never turn it on, and nor does a light exposed
  before N.I.N.A. reported the cover closed but saved after. It goes `off`
  when the cover opens or a frame of another type follows, and after a Home
  Assistant restart until the next light. It relies on the driver reporting
  the cover `Closed`: a cover reading `Unknown` or `Error` cannot turn it on.
  A sequence that disconnects the panel after closing its cover does not make
  the sensor `unavailable`: it holds its reading through the disconnect until
  N.I.N.A. reports the cover opened. A `FLAT-COVER-OPENED` missed while the
  event socket is down leaves it held after an open-then-disconnect, so lights
  can alert falsely until a connected reading shows the cover not closed. A
  panel switched off or disconnected before the cover was seen closed reports
  no cover and cannot warn; when it reconnects reading closed, the lights
  taken before then do not turn the sensor on, and only a light after that
  does.
- `sensor.<instance>_flat_panel_cover_state` reads `NeitherOpenNorClosed` both
  while the cover travels and when it is stuck part-way; some drivers never
  turn a stuck cover into `Error`. On a panel that reports it cannot open or
  close a cover, it reads `NotPresent` whatever the driver says. A part-way or
  `Error` reading survives a panel disconnect until N.I.N.A. reports the cover
  opened or closed after it was last seen at rest, or since the panel was last
  down; any other reading is `unavailable` while the panel is down. What the
  sensors hold is forgotten when Home Assistant restarts.
- The observatory card shows a cover part-way for longer than its
  `cover_stuck_after` as stuck. The option is 20 to 600 seconds, default 60,
  in YAML and in the editor alike. The card keeps a held cover fault and the
  behind-cover warning through a panel disconnect, and disables Open Flat
  Cover while the panel is lit.
- The **Flat cover fault** blueprint notifies after its own *Stuck after*
  time, default 60 seconds, or at once on `Error`.
- The cover is read every 10 seconds, so a cover can read part-way for up to
  10 seconds longer than it takes to travel: set the card's
  `cover_stuck_after` and the blueprint's *Stuck after* a little longer than
  your cover's travel plus that read. Both count from the sensor's last
  change:
  - an outage that makes it `unavailable` restarts the count, so a link that
    keeps dropping can hold off the alert indefinitely;
  - the card, while N.I.N.A. is not answering, times the last readings to when
    it went quiet, and with the Reachable sensor disabled does not show a
    held reading as stuck.
- The blueprint's optional *Only after a move* input (`after_move_only`,
  default off) alerts on a part-way cover only when it reached it from `Open`
  or `Closed`, for a driver that reads part-way while idle or unhomed. A cover
  first read part-way never alerts, and an `Error` always does. With it on,
  a cover left part-way when a sequence disconnects the panel alerts only if
  it was read `Open` or `Closed` after the panel connected: on a rig whose
  panel is down all day, a first reading already part-way never alerts.
- The blueprint alerts for a cover already at fault when Home Assistant
  starts, once its *Stuck after* time has passed, so each restart repeats the
  alert while the fault lasts. Reloading or editing the automation while the
  cover is already stuck drops the alert until the cover's state next changes.
- A cover without position sensing reports where it was told to go, so a
  jammed one reads `Open` or `Closed`, and neither the card nor the blueprint
  can tell.
- `number.<instance>_flat_panel_brightness` sets only the brightness, in the
  panel's own units, and is a box input rather than a slider. On an ASCOM or
  Alpaca panel a level above 0 also lights it, and 0 darkens it. After the
  number is set to 0, or N.I.N.A. reconnects the panel, the next light-on that
  sends no brightness, N.I.N.A.'s own light toggle included, comes on at full
  brightness. A panel on one of N.I.N.A.'s native drivers, such as Alnitak's
  or Pegasus's, keeps its light as it is. Use
  `light.<instance>_flat_panel_light` to turn the panel on or off.
- Turning the light on, or `flat_panel_set_light`, sends the brightness and
  waits for the panel to report it, which takes a few seconds: N.I.N.A. reads
  the panel once per device polling interval. A reading within one Home
  Assistant step of the level sent, and never less than one of the panel's
  own units, counts as that level, but never one at or below the minimum.
  An ASCOM or Alpaca panel is lit by the brightness itself; a native one is
  then switched on. A panel that does not report the level
  within 30 seconds is refused with an error that names the level it reports
  when it is lit at another one, and is not switched on, though an ASCOM or
  Alpaca panel may still come on at the level sent.

#### The flat cover closed on lights blueprint

**Flat Cover Closed on Lights** (`cover_closed_alert.yaml`) notifies when
`binary_sensor.<instance>_flat_panel_light_frames_behind_closed_cover` turns
`on`: a light saved after the cover was seen closed. Every light after it is
blank until the cover opens, so a sequence that closes the cover for flats and
never reopens it can cost the rest of the night. Its only inputs are that
sensor, which exists only on a panel whose driver reports a cover, and the
notify targets. It inherits the sensor's limits above: a cover reading
`Unknown` or `Error` cannot alert.

#### The flat panel left lit blueprint

**Flat Panel Left Lit** (`flat_panel_left_lit_alert.yaml`) notifies when the
panel's light has been on for *Lit with no flat for* (`lit_minutes`, default
30, 5 to 240) with no FLAT saved by the same rig. Its other inputs are the
`flat_panel_light` and `notify_target`.

- Each FLAT saved restarts the count. It sees flats through the
  `nina_image_save` event, so it relies on the event socket: with the socket
  down, a flat run longer than the threshold alerts. A light or dark does not
  count.
- A light that is `unavailable` never alerts, and the count starts over once
  it reads lit again.
- It alerts once each time the panel is left lit. A panel already lit when
  Home Assistant starts alerts once the time has passed, so a restart while
  lit repeats the alert.

#### The flat panel lit with cover open blueprint

**Flat Panel Lit With Cover Open** (`flat_panel_lit_open_alert.yaml`) notifies
when `light.<instance>_flat_panel_light` reads `on` while
`sensor.<instance>_flat_panel_cover_state` reads `Open` or
`NeitherOpenNorClosed`, for *Lit and uncovered for* (`lit_open_seconds`,
default 20, 0 to 300 seconds). Its other inputs are the `flat_panel_light`,
the `cover_state` and `notify_target`.

- Home Assistant already refuses to light an uncovered panel or uncover a lit
  one (see [Flat panel cover and light](#flat-panel-cover-and-light)), so
  this catches N.I.N.A.'s own controls and sequences, the driver, and changes
  made at the rig.
- The panel is read every 10 seconds, and both readings come from the same
  read. The default 20 seconds keeps a single reading, taken as N.I.N.A.
  switches the light and moves the cover, from alerting.
- A cover going from part-way to open keeps one count running, so opening a
  lit panel alerts *Lit and uncovered for* after the cover leaves `Closed`.
- `Unknown`, `Error` and `NotPresent` never alert; the **Flat cover fault**
  blueprint covers `Error`. A light or sensor that is `unavailable` never
  alerts, and an outage of N.I.N.A. starts the count again, so the alert
  repeats if the panel is still lit and uncovered when it returns.
- It alerts once each time the panel reads lit and uncovered. A panel already
  so when Home Assistant starts alerts once the time has passed, so a restart
  repeats the alert. Reloading or editing the automation while the panel is
  already lit and uncovered drops the alert until one of the two next changes.

## Autofocus

The focuser's `last_autofocus` sensor and the `autofocus_*` sensors next to it
show N.I.N.A.'s report from the most recent autofocus run:

| Sensor | Meaning |
|---|---|
| `last_autofocus` | when the run happened |
| `autofocus_starting_position`, `autofocus_position` | focuser position (steps) before and after |
| `autofocus_starting_hfr` | HFR measured before the sweep |
| `autofocus_hfr` | the best HFR measured during the sweep |
| `autofocus_temperature` | focuser temperature at the run |
| `autofocus_duration` | how long it took |
| `autofocus_filter` | the filter used |
| `autofocus_r2`, `autofocus_fitted_hfr` | diagnostics, disabled by default |

Things to know when reading them:

- **`autofocus_hfr` is a measured value, not N.I.N.A.'s calculated focus
  point.** With a `TREND*` curve fitting, the calculated value extrapolates,
  wholly or partly, from the trend lines and can be smaller than any star
  your optics produce (1.09 px against a best measured 1.55 px on one run). That
  value is `autofocus_fitted_hfr`, and the `fitted_hfr` attribute of
  `sensor.<instance>_focuser_last_autofocus`.
- **The best measured HFR is not the HFR at the new focus, and can be worse
  than the starting HFR on a run that improved focus.** N.I.N.A. moves to a
  fitted position, usually between two sweep steps, and never measures HFR
  there. Seeing and backlash also move each frame's HFR by a few hundredths to
  a few tenths of a pixel. So don't treat the two as a reliable
  before-and-after.
- **A rejected run still replaces the previous report.** The report doesn't
  say whether N.I.N.A. accepted it; only the `AUTOFOCUS-FINISHED` event that
  N.I.N.A. sends for an accepted run does. Use
  `binary_sensor.<instance>_focuser_autofocus_failed`, which turns `on` for a
  run that wrote a report but never got that event.
- **An accepted run can report an R² under your threshold.** Hocus Focus can
  judge a hyperbolic fit on reduced χ² instead of R², and refits an accepted
  run before it writes the report. `autofocus_failed` stays `off` for it, and
  the autofocus card marks the fit accepted under the threshold.
- **A run whose focus position falls outside the positions it measured is
  rejected whatever its R².** A position on the sweep's first or last step is
  inside it. N.I.N.A. checks this under every autofocus method; Hocus Focus
  checks it on `STARHFR` runs only. `autofocus_failed` gives a rejected run
  like this the reason `out_of_range`.
- **An `RSquaredThreshold` of 0 or below turns the R² check off**, in N.I.N.A.
  and in Hocus Focus alike. N.I.N.A.'s own autofocus then measures HFR at the
  new position instead, and rejects a run more than 15% worse than where it
  started. That measurement is not in the report, so a run rejected on it
  reads `rejected` with no R² to explain it.
- **A run that hangs writes no report**, so the sensors keep showing the
  previous run. The failed sensor catches this too, once the run has gone
  five minutes without a new focus point, or three of its own longest gaps
  between points where its exposures are long. N.I.N.A.'s own autofocus has
  no run timeout, and its `AutoFocusTimeoutSeconds` setting is not applied,
  so the points stopping is the only sign. A run that stops on an error,
  such as too few stars or a camera that failed to download, usually writes
  no report either; the sequence then carries on or ends, which reads as an
  aborted run rather than a failed one.
- **The report survives restarts**, so the autofocus sensors can show a run
  days old. `autofocus_failed` ignores a report older than the session start,
  so a previous night's failure doesn't leave it `on`. For the others, check
  `last_autofocus`.
- **A report charts one attempt's sweep.** A failed attempt is retried, and
  the curve, R² and focus position in the report are the last attempt's.
  N.I.N.A. writes a report for every attempt, so with its own autofocus
  `autofocus_failed` waits for the run to end — the next frame saved, the
  next autofocus, or its focus points stopping — before calling a run without
  `AUTOFOCUS-FINISHED` rejected. Cancelling such a run after a failed attempt
  leaves that attempt's report, so it reads `rejected`.
  Hocus Focus writes one for the whole run, so a minute after its report is
  enough. Hocus
  Focus 4 retries once more, centred on the computed position, after an
  attempt whose focus falls outside its sweep or whose final HFR fails its
  HFR improvement threshold. `autofocus_duration` counts
  from the start of the run, earlier attempts included, and
  `autofocus_starting_position` is where the focuser stood before the first.
- Under any method but `STARHFR`, such as `CONTRASTDETECTION`, the HFR
  sensors read `unknown`, because the run measures something the integration
  cannot read as HFR in pixels. On a contrast run, whose fitting is
  `GAUSSIAN`, `autofocus_r2` reads `unknown` too: N.I.N.A. applies no R²
  threshold to a `GAUSSIAN` fitting, so a rejected one never reads under the
  threshold. Positions and duration still work.
- **Hocus Focus's Aberration Inspector and saved-run replay** don't announce
  a start. The Inspector's report and its `AUTOFOCUS-FINISHED` count toward
  the previous run, so a successful inspection can clear that run's
  rejection. A replay announces a start but writes no report, so it reads
  `hung` once it goes quiet.
- **After N.I.N.A. restarts, or while the event connection is down,**
  `autofocus_failed` cannot see whether `AUTOFOCUS-FINISHED` came for a run
  reported in that time. Until the missed events are recovered it judges such
  a run by its report alone, its R² and its focus position against the sweep,
  and can miss a rejection the report doesn't show. A verdict reached before
  the connection dropped stands.

`autofocus_failed` has these attributes:

| Attribute | Meaning |
|---|---|
| `reason` | `hung`, `rejected`, `out_of_range`, or `null` when the last run failed none of those ways. A hung run usually means a sequence problem. A rejected one wasn't accepted by the autofocuser: with `r_squared` under `r_squared_threshold` it failed the R² check, which usually means backlash, too short an exposure or too few stars, cloud or poor seeing during the sweep, or a focus range or star detection that needs adjusting; otherwise it failed a check the report doesn't carry, such as too few stars or a final HFR worse than where it started. An out-of-range one put focus outside the positions it measured: start the run nearer focus, or widen the sweep with a larger step size or more steps. A run failing both the R² and the range check reads `rejected`, the check N.I.N.A. runs first. Only for `hung` do the other autofocus sensors show a different run from the one that failed. |
| `r_squared` | the report's R²: the worst among the judged curves |
| `r_squared_threshold` | your profile's `RSquaredThreshold`, or `null` when it is 0 or below and the check is off, or before the profile has been read |
| `refocus_temperature_delta` | the °C of focuser drift past which your sequence's "AF After Temperature Change" trigger refocuses, or `null` with no such trigger. With several, the smallest: which one is in scope cannot be told. The autofocus card flags drift against it. |

If you check R² yourself, compare against this `r_squared` attribute, not
values from the `fits` attribute below; they can differ slightly.

`binary_sensor.<instance>_focuser_autofocus_running` is `on` from N.I.N.A.'s
`AUTOFOCUS-STARTING` to its `AUTOFOCUS-FINISHED`, and its `started_at`
attribute says when the run began. An autofocus takes exposures, so the
camera's `exposing` and the rig's `imaging` are `on` through it too. A run
interrupted by a saved frame, the sequence finishing, the mount parking or a
device disconnecting reads `off`. So does a run N.I.N.A. rejected, and one
whose focus points have stopped: five minutes after the last, or three of the
run's own longest gaps between them where its exposures are long. N.I.N.A.
sends no event for a run cancelled by hand, so that run reads `on` until its
points have stopped.

`sensor.<instance>_focuser_last_autofocus` says how the run was measured:

| Attribute | Meaning |
|---|---|
| `method` | `STARHFR` or `CONTRASTDETECTION` |
| `is_hfr` | `true` when the curve and the HFR sensors are HFR in pixels: a `STARHFR` run, or a report naming no method. Any other method reads `false`, its HFR sensors `unknown` |
| `fitting` | the curve fitting the run used, such as `TRENDHYPERBOLIC` |
| `autofocuser` | the autofocus routine that ran, such as `Hocus Focus` |
| `star_detector` | the star detection that measured the HFRs |

Compare HFRs between two runs only when their `autofocuser` and
`star_detector` match. Hocus Focus's star detection and N.I.N.A.'s built-in
one measure HFR on different scales.

`sensor.<instance>_focuser_temperature` minus
`sensor.<instance>_focuser_autofocus_temperature` is the temperature change
N.I.N.A.'s "autofocus after temperature change" trigger watches. A template
sensor over the two will show how close you are to the next refocus.

## The autofocus curve attributes

This section is for writing your own chart. `nina-autofocus-card` already draws
all of this.

`sensor.<instance>_focuser_last_autofocus` has a `curve` attribute with one row
per focuser position the sweep visited, sorted by position:

```yaml
curve:
  - position: 2212
    value: 6.767517920907358
    error: 0.3301867392819892
  - position: 2247
    value: 4.851116817456493
    error: 0.2779231723941218
  # …
```

- `value` is HFR in pixels for a `STARHFR` run and a contrast score for
  `CONTRASTDETECTION`. The `is_hfr` attribute says whether it is HFR in
  pixels; read it rather than a list of methods of your own. N.I.N.A.
  focuses every method other than `STARHFR` at the curve's maximum.
- `value` is `null` when that frame measured nothing, usually because the stars
  were too bloated at the end of the sweep. The row is kept so a chart can
  break its line there. Nulls at one end suggest the run started off focus
  toward that end; nulls at both ends, that the sweep is too wide.
  `measured_points` counts the non-null rows.
- `error` is the spread of star sizes in that frame, which N.I.N.A. draws as an
  error bar. It grows with defocus and with few or faint stars,
  so wide bars in the wings are normal. A wide bar near focus points at tilt,
  field curvature or elongation, not at an unreliable point.

Don't assume:

- the sweep is centred on `autofocus_starting_position`
- `autofocus_starting_hfr` equals the curve's value at that position (they're
  separate exposures, so a starting-HFR marker will sit slightly off the curve)
- the final position is on the curve (it usually falls between two steps)

The same sensor carries the fitted curves:

```yaml
fits:
  - name: Quadratic
    equation: "y = 0.0003058854621319121 * x^2 + -1.4293365331583652 * x + 1671.5984427459177"
    coefficients: [0.0003058854621319121, -1.4293365331583652, 1671.5984427459177]
    hyperbola: null
    gaussian: null
    r_squared: 0.9710548595560263
    judged: true
  - name: LeftTrend
    coefficients: [-0.04727009756935714, 111.1161540435258]
    r_squared: 0.9902518159347956
    judged: true
  # …RightTrend

minima:
  - name: TrendLineIntersection
    position: 2344
    value: 0.3330580830396599
    used: true
  - name: QuadraticMinimum
    position: 2336
    value: 1.8534560537596008
    used: true

fitted_hfr: 1.0932570683996303
```

- `coefficients` are highest power first: `[a, b, c]` is `a·x² + b·x + c`.
  A hyperbolic or gaussian fit has `coefficients: null` and its parameters in
  `hyperbola` or `gaussian` instead:

  ```yaml
  - name: Hyperbolic
    equation: "y = 2.8/48 * √((x - 2336)² + 48²) + -1"
    coefficients: null
    hyperbola: {x0: 2336, y0: -1, a: 2.8, b: 48, c: 48, slope: 0, blend: null, blend_width: null}
    gaussian: null
  ```

- `hyperbola` is one form for every autofocuser's model, with `u = x − x0`:
  `y = y0 + slope·u + w·(a/b)·√(u² + b²) + (1 − w)·(a/c)·√(u² + c²)`. The
  weight `w` on the left branch is 1 when `blend` is `null`, and then `c`
  equals `b`. It is `clamp(−u / blend_width, 0, 1)` for `blend: ramp` and
  `1 / (1 + e^(u / blend_width))` for `blend: logistic`. Built-in N.I.N.A.
  writes `a * cosh(asinh((x0 - x) / b))`, which is published with `y0` and
  `slope` at 0. Hocus Focus's Symmetric model sets `y0`, Tilted Hyperbola
  `slope`, and Uneven Blend and Smooth Blend a separate right branch `c` with
  a `ramp` or `logistic` blend.
- `gaussian` is `y = amplitude·e^(−(x − mean)² / (2·sigma²)) + offset`, which
  peaks at `mean`.
- An equation in a form the integration doesn't recognise has all three
  `null`, and `equation` is the only record. The autofocus card lists such a
  fit with its R² and marks it `not plotted`. Fits the run didn't compute are
  left out.
- Each fit's `r_squared` is for that fit alone, which is what a chart legend
  wants. The `autofocus_r2` sensor is the worst fit with `judged: true`, which
  is what a pass/fail threshold wants.
- `judged` says whether that fit's R² counts toward the verdict, which
  depends on `fitting`. A `HYPERBOLIC` run can also report trend lines. They
  have `judged: false`, and a low R² on them doesn't reject the run. A
  contrast-detection run, whose `fitting` is `GAUSSIAN`, has every fit
  `judged: false`.
- `judged` comes from the report alone, so it doesn't know whether the
  profile's R² check is on. When
  `binary_sensor.<instance>_focuser_autofocus_failed` has
  `r_squared_threshold: null`, either the check is off or the profile hasn't
  been read yet. The two look the same, so the autofocus card marks every fit
  `not judged`, whatever `judged` says. The minima keep their `used`, which
  R² doesn't touch.
- `minima` lists the minima the autofocus routine computed, and which ones
  depends on the routine. The example above is a Hocus Focus run. Hocus Focus
  fits trend lines on every run to decide when the sweep ends, so it lists
  `TrendLineIntersection` beside the minimum of the curve your fitting uses,
  if any. Built-in N.I.N.A. lists all four (`TrendLineIntersection`,
  `HyperbolicMinimum`, `QuadraticMinimum`, `GaussianMaximum`) whatever it
  fitted. Read the final focus point from `fitted_hfr` and
  `autofocus_position` rather than working it out from `minima`. N.I.N.A.
  picks it by `fitting`:

  | `fitting` | Final focus point |
  |---|---|
  | `TRENDLINES` | the trend-line intersection |
  | `PARABOLIC` | the quadratic minimum |
  | `HYPERBOLIC` | the hyperbolic minimum |
  | `TRENDPARABOLIC` | the mean of the trend-line intersection and the quadratic minimum |
  | `TRENDHYPERBOLIC` | the mean of the trend-line intersection and the hyperbolic minimum |

  `fitted_hfr` is `null` on a contrast-detection run, whose focus point is
  the gaussian maximum of a contrast score, and wherever the fit put it at
  or below zero.
- A minimum's `used` says whether the final focus point is built from it,
  by the table above. `used: false` marks a minimum the run ignored, such as
  the intersection on a `HYPERBOLIC` run. A contrast-detection run, whose
  `fitting` is `GAUSSIAN`, uses `GaussianMaximum`. `used` has nothing to do
  with R²: that gaussian is used, but its fit is `judged: false`. A
  `fitting` this integration doesn't recognise marks every minimum `used`.
- Don't scale your y-axis to include `TrendLineIntersection`. It is where the
  extrapolated trend lines cross, well below any real star size (0.333 px
  above, against 1.552 px measured). Scale to the measured points.

Home Assistant can't chart an attribute by itself, so a chart needs a custom
card, an ApexCharts `data_generator`, or a template. For history, chart
`sensor.<instance>_focuser_autofocus_hfr`, which records one value per run.

## Other attributes

- `select.<instance>_mount_tracking_rate` has `tracking`, `true` while the
  mount tracks and `false` when it doesn't, or `null` when the mount doesn't
  say. Read it rather than the state to tell whether the mount tracks: the
  state reads `unknown` both for tracking at a rate outside the mount's
  options and for tracking off on a mount that lists no `Stopped`.
- `sensor.<instance>_session_avg_hfr` has `by_target` and `by_filter`
  attributes, keyed by target or filter name. Each row has `count`,
  `integration_hours`, `hfr_mean` and `hfr_best`, the lowest HFR among that
  group's lights; both HFRs are `null` when none of its lights reported one.
  A target's `hfr_mean` and `hfr_best` span its filters and binnings, so they
  are not comparable across filters.
- `sensor.<instance>_guider_rms_total` has `image_scale`, the main camera's
  arcseconds per pixel: 206.265 × pixel size (µm) × binning ÷ focal length
  (mm). Divide the RMS by it for the RMS in imaging-camera pixels, which is
  what decides whether stars stay round; about half a pixel is the usual
  limit. These are not the guide-camera pixels PHD2 and N.I.N.A. show RMS in.
  The focal length is the newest light's, or the profile's before the
  session's first light, and the binning is the camera's current one, since
  frames don't carry theirs. It is `null` while the camera is disconnected or
  no focal length is known. The sensor also has `guider_pixel_scale`, the
  guide camera's arcseconds per pixel, which the guider converts RMS from
  guide pixels with; while it is `null` the RMS is not in arcseconds.
  `rms_early_warning` and `rms_danger` are the total RMS, in arcseconds, above
  which guiding earns an early warning and above which it hurts the subs. They
  are max(0.75 px, 0.75″) and max(1 px, 1″) of the imaging scale, and the
  limits for a 2″ per pixel rig stand in while `image_scale` is `null`. Both
  are `null` while `guider_pixel_scale` is. The
  [guiding alert](#the-guiding-alert-blueprint) alerts on them, and the
  observatory card grades against `rms_danger`. `rms_ra` and `rms_dec` repeat
  the RA and Dec RMS sensors so the alert can read everything from one entity.
  The RMS sensors cover the current guiding run (see
  [the guiding alert](#the-guiding-alert-blueprint)), and `run_steps` is how
  many guide steps the RMS is over now, as few as 3 for a run whose guide star
  runs away. `outlier_steps` is how many steps of the window it leaves out as
  one-frame jolts. `runaway` is true while the run has run away and its newest
  step is more than 5 guide pixels from the lock and at least as far off as
  the step that completed the runaway, false otherwise; it is recorded.
  `nina_rms_total` is N.I.N.A.'s own total RMS, the figure its guider graph
  shows, over its last `window_steps` steps whichever run took them, jolts
  included. `guide_cycle_s` is the seconds between guide
  steps, averaged over the last minute of guiding, and `window_s` is
  `window_steps` × `guide_cycle_s`. `window_steps` and `window_s` are the full
  window the RMS settles to once a run is that long, not the span it is over
  now. Each is `null` while unknown, and `run_steps`, `outlier_steps` and
  `runaway` also while N.I.N.A.'s own RMS stands in. `rms_ra`, `rms_dec`,
  `run_steps`, `nina_rms_total`, `guide_cycle_s` and `window_s` are not
  recorded.
- `sensor.<instance>_guider_status` has `star_losses_30m`, the number of times
  the guide star was lost mid-guiding in the last 30 minutes. A loss is a poll
  that reads `Guiding` followed by one that reads `LostLock`. Losses during a
  stop N.I.N.A. made, a meridian flip or an autofocus run do not count, and
  nothing counts from when the event socket drops until its missed events are
  replayed, or across a gap of more than a minute between polls. A star found again between two
  polls is not seen, so the count is a lower bound. It lives in memory and
  starts again at 0 when Home Assistant restarts or the entry is reloaded.
- `sensor.<instance>_mount_time_to_meridian_flip` has `flip_fires_at_minutes`,
  the reading at which the flip window opens: N.I.N.A. flips at the first item
  boundary from then on. It is `MaxMinutesAfterMeridian − MinutesAfterMeridian`
  from your profile, not zero, so base warning thresholds on it rather than a
  fixed number. The sensor counts down to the latest flip; the cards print both
  ends, so with Min 5 and Max 15 a reading of 22 shows as "Flip in 12–22 min",
  and a reading of 6 as "≤ 6 min".

  The range is when the mount slews, not when imaging stops. With *Pause
  before meridian* set, N.I.N.A. stops imaging Min + Pause minutes before the
  earliest end, at meridian − Pause, and waits; the flip itself still comes at
  the earliest end. Without a pause, N.I.N.A. also stops early when the next
  exposure would not finish by the latest end; with one, the deadline is
  meridian − Pause, so imaging can stop up to one exposure before it.

  While N.I.N.A. waits for meridian + Min it turns tracking off, so the
  countdown reads `unknown` for the whole wait.
  `binary_sensor.<instance>_mount_meridian_flip` covers that. It turns `on` at
  `MOUNT-BEFORE-FLIP`, before the guider stops and the wait begins, and `off`
  at `MOUNT-AFTER-FLIP`. It also turns `off` when the sequence finishes or the
  mount is parked, homed or disconnected. Its `slews_at` attribute estimates
  when the wait ends and the slew starts, from the last countdown read while
  the mount was tracking. It is `null` when no such reading or profile is
  available, as after a Home Assistant restart in mid-wait. A cancelled flip
  also sends `MOUNT-AFTER-FLIP`, so the sensor turning `off` does not prove the
  mount flipped. In N.I.N.A. 3.2, a flip cancelled during its wait also leaves
  tracking off and guiding stopped until you restart them.

- `sensor.<instance>_last_image_mean_adu` has `recent_frames`: the 20 newest
  frames of every type, then whichever of the 20 newest lights are older than
  those, newest first. Each entry has its target, filter, exposure, HFR, star
  count, guide RMS, N.I.N.A.'s min, median, mean and max ADU, and its `age`:
  how many frames N.I.N.A. saved after it, which the image proxy fetches it
  by. Without the older lights, twenty calibration frames in a row would
  leave the image panel's Lights only button no light to show. The image
  panel card draws its ADU range from these, on an axis to the camera's full
  scale, which it also reads from `recent_lights`. They are statistics,
  not a histogram like the one in N.I.N.A.'s Statistics panel: the Advanced
  API publishes none. Building one means fetching the whole raw frame a second
  time, which a remote observatory is already sending elsewhere. Issue #178
  tracks doing it as an option.

- `sensor.<instance>_last_image_hfr` has `recent_lights`: the session's
  newest 60 lights, oldest first, each with when it was taken, its target,
  filter, exposure, gain, offset, HFR, star count, guide RMS in arcseconds, and
  mean, median and max ADU. N.I.N.A. does not report a frame's binning, so it
  is not among them.
  The frame statistics card draws its charts from these, so it cannot tell a
  change of binning within one filter from a change in focus: HFR is in
  pixels, and 2×2 roughly halves it.

  Its ADU chart plots the median, the sky background: stars, hot pixels and
  bright cores pull the mean up, and the median ignores them. Under light
  pollution or moonlight, thin cloud brightens the background and the median
  climbs; at a dark site, cloud can darken it instead. A light
  without a median is left out of the chart, never drawn at its mean or at
  zero.

  The card's avg / best box reads one `by_filter` row: the newest light's
  filter's, or the pressed filter's. With a filter's row in the card's filter
  table pressed, the Last HFR, Stars and Exposure boxes read that filter's
  newest light among these, and its trend and chart scale follow that light's
  run. Where that light is not the newest, the Exposure box gives its target
  and the time it was taken, in Home Assistant's time zone. A night whose
  lights carry no filter name, as on a rig with no filter wheel, which many
  one-shot-colour setups are, has no
  `by_filter` rows, and the box reads the session's average and best HFR.

  Both cards read the camera's full scale from their frames' max: a camera
  that does not scale its data to 16 bits saturates at or below 4095 or 16383.
  N.I.N.A.'s bit depth is no help, since for ASCOM and DSLR cameras it is a
  profile setting the user types in.

## Error events

`event.<instance>_error` fires `platesolve_failed`, `camera_download_timeout`
and `autofocus_timeout`. Coverage is incomplete:

- N.I.N.A. produces its error events by matching log lines. The plate-solve
  match only recognises ASTAP, so failures from other solvers don't appear.
- N.I.N.A.'s own autofocus error event doesn't fire in the current plugin, so
  `autofocus_timeout` is this integration's own check for a run that never
  finished.

## Dome

The dome entities are tested against a simulated dome, not real dome hardware.
If you have a dome, please report what works and what doesn't on the
[issue tracker](https://github.com/dgivens/homeassistant-nina-astrophotography/issues).

A dome gets only the entities its driver supports:

| Driver reports | Entities |
|---|---|
| always | shutter status |
| `CanSetShutter` | open, close |
| `CanPark` | park, at park |
| `CanFindHome` | home, at home |
| `CanSetAzimuth` | azimuth, slewing, synchronized, following |

So a roll-off roof with no azimuth, park or home gets the shutter status, open
and close. Slewing is created only with `CanSetAzimuth`, so a roof has none.

`sensor.<instance>_dome_shutter_status` reads `open`, `closed`, `opening`,
`closing` or `error`. A driver with no shutter reads `unknown`. A roof-close
automation should wait for `closed` rather than trust the close command: N.I.N.A.
answers it before the roof moves. Keep such an automation as a backup: put the
safety handling in the sequence, and enable N.I.N.A.'s *Close on unsafe* dome
setting.

A roll-off roof closing over a telescope that isn't parked can hit it, and
`dome_close` doesn't check the mount; the Observatory card warns before such
a close. Enable N.I.N.A.'s *Park mount before shutter move*
(`park_mount_before_shutter_move` below), and check on your rig that it
applies to a close sent through the API.

The shutter status also carries N.I.N.A.'s own dome interlocks from your
profile, which N.I.N.A. enforces whatever Home Assistant does. Each is `true`
or `false`, or `null` until the profile has been read:

| Attribute | N.I.N.A. setting |
|---|---|
| `close_on_unsafe` | closes the shutter when the safety monitor reports unsafe |
| `refuse_unsafe_shutter_move` | refuses to open the shutter while unsafe |
| `refuse_open_without_safety_monitor` | refuses to open the shutter with no safety monitor connected |
| `refuse_unpark_while_shut` | refuses to unpark the mount with the shutter shut |
| `park_mount_before_shutter_move` | parks the mount before moving the shutter |
| `park_dome_before_shutter_move` | parks the dome before moving the shutter |
| `find_home_before_park` | homes the dome before parking it |

The integration refuses some dome commands itself:

- Opening the dome is refused while the safety monitor reports unsafe, from
  the button and the `dome_open` action alike, whatever
  `refuse_unsafe_shutter_move` says. A monitor that is absent or not
  reporting refuses nothing.
- Homing the dome or setting its azimuth is refused while it follows the
  mount. N.I.N.A. would quietly turn following off, which takes the slit off
  the scope.

## Livestack

`switch.<instance>_livestack` exists whether or not the Livestack plugin is
installed. Without the plugin it reads `off`, and turning it on raises an
error.

`image.<instance>_livestack` is created the first time the plugin reports a
stack update (`STACK-UPDATED`). It shows the stack that updated last, and its
`target` and `filter` attributes say which: a mono rig keeps one stack per
filter, and the image follows whichever updated most recently. Stacks don't
survive a N.I.N.A. restart, so after one the image reads `unknown`, with both
attributes `null`, until the next stack update.

Its `stacks` attribute lists every stack updated this session, newest first,
one per target and filter: `target`, `filter`, `updated`, `monochrome`, and
the frame count — `count` for a mono stack, or `red_count`, `green_count` and
`blue_count` for a colour one, where a channel with no frame yet is `null`.
The list starts with the [session](#sessions), so last night's stacks drop
off it at the rollover hour even though the plugin keeps them until N.I.N.A.
restarts. The attribute is not recorded. `custom:nina-livestack-card` shows
them.

## Known limitations

- **No dither action.** The Advanced API has no dither command.
  `nina_guider_dither` does fire, but N.I.N.A. raises it even for a dither it
  skipped, so it doesn't prove one happened.
- **Error events are partial.** N.I.N.A. finds plate-solve failures by matching
  ASTAP's log lines, so other solvers' failures don't appear, and its own
  autofocus error event doesn't fire; `autofocus_timeout` is this
  integration's own check. [Details](#error-events).
- **The flat sensors see only API-started flats.** The `flats_*` sensors track
  flats started through the Advanced API's `/flats` endpoints. Flats
  started any other way, by Target Scheduler, the sequencer's flat
  instructions or the flat wizard, don't show there, so the sensors ship
  disabled; those flats appear as FLAT frames instead.
  [Details](#flats).
- **The dome is untested on real hardware.** It is tested against a
  simulated dome only. [Details](#dome).
- **`image.<instance>_livestack` needs the Livestack plugin.** It appears once
  a stack first reports. `switch.<instance>_livestack` exists either way, and
  turning it on without the plugin raises an error.
  [Details](#livestack).
- **Bus events carry only plain fields**, and events missed while the
  connection was down are not fired; see [Events](#events).
- **The Advanced API's 3.0 pre-releases are untested**, and their
  authentication and SSL are not supported; see [Requirements](../README.md#requirements).
