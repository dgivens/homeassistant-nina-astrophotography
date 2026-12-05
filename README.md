# N.I.N.A. Astrophotography – Home Assistant Integration

Monitor and control a [N.I.N.A.](https://nighttime-imaging.eu) imaging rig from
Home Assistant. N.I.N.A. (Nighttime Imaging 'N' Astronomy) is free, open-source
astrophotography software for Windows that runs the camera, mount, focuser,
filter wheel and guider, and captures images through automated sequences. This
integration talks to it through N.I.N.A.'s
[Advanced API plugin](https://github.com/christian-photo/ninaAPI).

It provides:

- sensors for the camera, mount, focuser, guider, weather and the current
  session
- buttons and actions to cool, slew, park, focus and run sequences
- Home Assistant events for everything N.I.N.A. reports
- eight dashboard cards
- ten automation blueprints

![The dashboard cards on a live rig imaging Sh2 132: the observatory card above a pier camera, the weather, autofocus and sky map cards, and the live stack, latest image and frame statistics cards](https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/dashboard.png)

This is a maintained fork of
[C3X0Astro/homeassistant-nina-astrophotography](https://github.com/C3X0Astro/homeassistant-nina-astrophotography),
which is no longer updated.

**Upgrading from 1.4.x?** Follow [the upgrade guide](docs/upgrading-to-2.0.md)
first.

## Requirements

- **N.I.N.A. 3.2.0.9001 or later** on the imaging PC, which the plugin below
  requires.
- **The Advanced API plugin 2.2.15.x**, installed from N.I.N.A.'s **Plugins**
  tab and enabled under **Options → Advanced API**. Note its port (default
  `1888`). The integration uses the plugin's v2 API, and is tested with
  N.I.N.A. 3.2.0.9001 and the plugin 2.2.15.2.
- **Home Assistant 2026.9.0 or later.**
- **A network path from Home Assistant to the imaging PC on that port.** Home
  Assistant both polls it over HTTP and holds a WebSocket open on it, so the
  Windows firewall must allow inbound connections on the port.

The Advanced API's 3.0 pre-releases, which need N.I.N.A. 3.3, are untested.
Their optional authentication and SSL are not supported: the integration
connects over plain HTTP and sends no credentials, so leave both off.

> [!WARNING]
> The Advanced API 2.2.15 has no authentication. Anything that can reach the
> port can move your mount. Keep it on your LAN or a VPN, never exposed to the
> internet.

<!-- ha-marketplace:exclude-start -->

## Installation

### From the Marketplace (Home Assistant 2026.11 or later)

[![Open the N.I.N.A. Astrophotography repository in your Home Assistant Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=dgivens&repository=homeassistant-nina-astrophotography&category=integration)

1. Click the badge above. It opens this repository in your Home Assistant's
   **Settings → Marketplace**. If your Marketplace doesn't list the repository
   yet, it offers to add it as a custom repository first; accept. Adding a
   custom repository needs the Marketplace's GitHub connection.
2. Install **N.I.N.A. Astrophotography**. A first install loads straight away,
   with no restart.
3. Continue with [Setup](#setup).

### With HACS (Home Assistant 2026.9 and 2026.10)

1. In HACS, open the **⋮** menu → **Custom repositories**.
2. Enter `https://github.com/dgivens/homeassistant-nina-astrophotography`, choose
   type **Integration**, and click **Add**.
3. Search HACS for **N.I.N.A. Astrophotography** and click **Download**.
4. Restart Home Assistant.
5. Continue with [Setup](#setup).

Upgrading Home Assistant to 2026.11 moves this install into the Marketplace
along with the rest of HACS.

### Manually

1. Download the latest
   [release](https://github.com/dgivens/homeassistant-nina-astrophotography/releases)
   and copy its `custom_components/nina_astrophotography` folder into your Home
   Assistant config directory, so you end up with
   `config/custom_components/nina_astrophotography/`.
2. Restart Home Assistant.
3. Continue with [Setup](#setup).

### Updating

The Marketplace (or HACS) offers each new release as an update. Updating a
loaded integration takes effect after a restart; the Marketplace raises a
repair with a restart button. Update a manual install by replacing the folder
and restarting. The [blueprints](#blueprints) update with the integration.

<!-- ha-marketplace:exclude-end -->

## Setup

[![Add the N.I.N.A. Astrophotography integration to your Home Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=nina_astrophotography)

1. Go to **Settings → Devices & Services → Add Integration** and choose
   **N.I.N.A. Astrophotography**, or click the badge.
2. Enter the [setup fields](#setup-fields). Home Assistant checks that the
   Advanced API answers before it creates the entry.
3. Add one entry per rig.

Equipment shows up as devices the first time N.I.N.A. reports it connected, so
expect devices to appear as your sequence connects things.

## Configuration

### Setup fields

Asked once, when you add the rig. To change the host, port or instance name,
delete the entry and add it again.

| Field | Default | Meaning |
|---|---|---|
| **Host / IP Address** | — (required) | The imaging PC's IP address or hostname. |
| **API Port** | `1888` | The Advanced API plugin's port, as set under **Options → Advanced API** in N.I.N.A. |
| **Instance Name** | `N.I.N.A.` | Names the rig. It titles the entry, names the hub device and prefixes every entity id (`N.I.N.A.` gives `sensor.n_i_n_a_…`), so choose it before you build dashboards. Each rig needs its own name. |

The same host and port can't be added twice, whatever the host's letter case;
the same host on another port is a separate rig.

### Options

Under **Settings → Devices & Services → N.I.N.A. Astrophotography →
Configure**. Saving reloads the entry.

| Option | Default | Range | Meaning |
|---|---|---|---|
| **Session Rollover Hour** | 12 | 0–23 | The hour, on the imaging PC's clock, where one session ends and the next begins. If that clock runs UTC, set it to a real midday on site, or a night's statistics split in two. |
| **Outage Grace Period** | 30 s | 0–300 s | How long N.I.N.A. may stop answering before its entities go `unavailable`. Until then they keep their last values. `0` marks them unavailable on the first failed poll. `binary_sensor.<instance>_reachable` turns `off` at once either way. |
| **Weather Station Freeze Window** | 60 min | 10–720 min | How long every reading of a weather station may hold exactly the same before `binary_sensor.<instance>_weather_readings_frozen` turns `on`. Give a station that reports in coarse steps longer. |
| **Web Weather Source Freeze Window** | 120 min | 20–720 min | The same, for N.I.N.A.'s own web sources. Set it above your provider's refresh interval: N.I.N.A. queries every ten minutes, but the provider may update less often. |


[docs/reference.md](docs/reference.md) has the full behaviour of every entity:
sessions, flats, autofocus, weather, stall detection, and the attributes
available for your own cards.

<a id="lovelace-cards"></a>

## Dashboard cards

The integration installs eight cards and registers them with Home Assistant
automatically. To add one:

1. Open a dashboard and click **Edit dashboard** (the pencil icon).
2. Click **Add card** and search for **N.I.N.A.**.
3. Pick a card. With one rig, it works without any configuration. With two,
   pick the rig in the card's **N.I.N.A. instance** field.

Or, in a card's YAML editor:

```yaml
type: custom:nina-observatory-card
```

### N.I.N.A. Observatory Card

An overview of the state of the devices and current session summary.

Includes controls to stop, park, and opening/closing the dome or flat panel's cover if equipped.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/observatory.png" alt="Observatory card" width="500">

Available options:

`cover_stuck_after`: seconds the flat panel's cover may read part-way before the card shows it as stuck (default 60, 20 to 600); set it a little longer than your cover takes to open or close plus the 10 s between reads

### Latest Image

The latest frame, as well as list of recent frames, along with their statistics, and a countdown for the sub being exposed

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/image-panel.png" alt="Latest image card" width="500">

Options:

- `refresh_on_save` Load each frame as N.I.N.A. saves it (default `true`)
- `stretch` Use N.I.N.A.'s auto-stretch (default `true`)
- `show_histogram` Show the frame's ADU range (default `true`)  
  ([not *technically* a histogram](https://github.com/dgivens/homeassistant-nina-astrophotography/issues/178))
- `show_strip` Display a strip of recent frames (default true)
- `strip_count` Number of thumbnails in the recent strip (default 6, max 20)
- `quality` JPEG quality 1-100 (default 85)
- `lights_only` Show only lights in the image and the strip (default `false`)  
  A browser that presses the card's `Lights only` button away from this keeps its own choice, unless `show_strip` is off

### Livestack

The Livestack plugin's stacks this session: pick a target and filter from chips showing each stack's frame count, start or stop stacking, and open a stack full screen to zoom and pan. Needs the Livestack plugin

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/livestack.png" alt="Live stack card: Sh2 132's R stack at 15 frames, with chips for Latest, G 4 and R 15" width="500">

Options:

- `follow_latest` Show whichever stack updated last, or keep the one shown until you pick another (default true)
- `show_controls` Display the start/stop button (default true)
- `quality` JPEG quality 1-100 (default 85)

### Site Camera

A pier, all-sky or observatory camera in the same frame as the other cards, from any camera or image entity in Home Assistant. With two or more, chips under the picture choose between them. Tap the picture for the entity's more-info dialog, where a camera's live stream plays

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/site-camera.png" alt="Site camera card: a pier camera's all-sky view over the telescope, with an Open link" width="500">

Options:

- `title` (default "Site Cameras")
- `refresh_interval` Seconds between a camera's pictures (default 10, minimum 2)
- `cameras` (required): a list, each with an `entity`
  - `entity` A camera or an image entity
  - `name` The chip and caption (default: the entity's name)
  - `url` A link shown as an **Open** link over the picture

### Weather

Safety status, weather and sky quality. Includes visual warnings for potential dew formation, high/low temperatures, wind speeds, humidity, cloud cover, and seeing. Availability of each will depend on what is available from N.I.N.A.'s weather device.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/weather.png" alt="Weather card" width="500">

Options:

- Warning and danger limits, in °C and m/s whatever unit a reading is shown in: 
  - `dew_margin` (default 3)
  - `temperature_high` and `temperature_low` (25, −10)
  - `wind_warn` and `wind_danger` (8, 12)
  - `humidity_warn`/`_danger` (85, 95) 
  - `cloud_warn`/`_danger` (60, 85) in %
  - `seeing_warn`/`_danger` (3, 5) in arcsec
- `show_sky_brightness` leaves out the sky brightness cell, for a station that measures only whole lux and reads 0 all night. A reading whose entity is disabled, or that the station never reports, has no cell (default `false`)

### Autofocus

Info about the last autofocus run: measured points, fitted curves, final position, and whether it passed your R² threshold.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/autofocus.png" alt="Autofocus card" width="500">

Available options:

`temperature_delta`: A warning will be flagged on the card if the focuser temperature has drifted this many °C since the last autofocus run (default: your sequence's "AF After Temperature Change" trigger, else 2)

### Frame Statistics

HFR, star count and ADU trends for the session's frames, and a per-filter breakdown. Pressing a filter shows that filter's statistics

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/frame-stats.png" alt="Frame statistics card" width="500">

### Sky Map

A star chart showing where the telescope's pointing, recent positions, the meridian, as well as countdown to meridian flip

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/sky-map.png" alt="Sky map card" width="500">

Options:

- `trail_length` How many historical positions to keep (default 60)
- `map_size` The map's width and height in px (default 320)
- `latitude` Override the site latitude N.I.N.A. reports

### Card Usage

Tap or click a card's header to collapse the card, or a section's heading,
such as **ADU range** or **Wind**, to collapse that section. A collapsed
heading points right; tap it again to expand it. A collapsed card says
**Collapsed** under its header. The sky map and the live stack collapse only
as a whole.

What you collapse is remembered by the browser, not by your Home Assistant
user. A phone and a wall tablet can differ, everyone using a shared tablet
sees the same thing, and a private window forgets on reload.

A collapsed card still shows what needs attention, such as if the Weather
card showing that conditions are unsafe or the Observatory card showing a 
sequence wait countdown.

A collapsed heading shows an orange or red dot while what it hides is in a
warning or danger state, such as wind over your limit, and the strip under a
collapsed card's header says so too.

To remove something for everyone instead, the image panel's
`show_histogram` and `show_strip` options drop the ADU range and the recent
frames, and the weather card's `show_sky_brightness` drops the sky
brightness reading from **Sky conditions**.

Every card also accepts:

- `device_id`: which rig to show, when you have more than one. Use the
  visual editor's picker rather than typing an id.
- `prefix`: only needed if you renamed the instance and some readings are
  blank. Set it to the start of your entity ids, e.g. `my_rig` for
  `sensor.my_rig_mount_altitude`.

Cards show readings in the units Home Assistant is set to use. Camera
temperatures are conventionally in °C in astrophotography software, so on a
US customary system you may want to set °C as the display unit for the camera
temperature entities.

If your dashboard resources are managed in YAML (`resource_mode: yaml`, or
`mode: yaml` without `resource_mode`), the integration can't register the
cards. It logs the eight entries to add; each looks like this:

```yaml
lovelace:
  resources:
    - url: /nina_astrophotography_static/nina-observatory-card.js
      type: module
```

## Blueprints

The integration installs a number of blueprints you can find under
**Settings → Automations & Scenes → Blueprints**. Click **Create automation**
on one and pick your rig's entities.

| Blueprint | What it does |
|---|---|
| [Imaging stall alert](custom_components/nina_astrophotography/blueprints/imaging_stall_alert.yaml) | Notifies when frames stop for a bad reason (N.I.N.A. unreachable, mount parked mid-sequence, no frames), and clears when they resume. [Details](docs/reference.md#the-imaging-stall-alert-blueprint). |
| [Weather readings frozen](custom_components/nina_astrophotography/blueprints/weather_frozen_alert.yaml) | Notifies when every reading of the weather source has stopped changing while N.I.N.A. still reports it connected, which leaves a safety monitor fed by the same station reading safe whatever the sky. [Details](docs/reference.md#weather). |
| [Flat cover closed on lights](custom_components/nina_astrophotography/blueprints/cover_closed_alert.yaml) | Notifies when a light frame is saved with the flat panel's cover closed. Flats and darks behind it don't alert, and neither does closing it after the night's last light. A panel switched off for the night stays quiet, and so does its reconnecting for the flats. [Details](docs/reference.md#flat-panel-cover-and-light). |
| [Flat cover fault](custom_components/nina_astrophotography/blueprints/cover_fault_alert.yaml) | Notifies when the flat panel's cover reports an error, or stays part-way longer than it takes to travel (60 seconds by default), since some drivers never report a stuck cover as an error. Optionally alerts only on a cover that reached part-way from open or closed, for drivers that read part-way while idle. [Details](docs/reference.md#flat-panel-cover-and-light). |
| [Flat panel left lit](custom_components/nina_astrophotography/blueprints/flat_panel_left_lit_alert.yaml) | Notifies when the flat panel's light has been on for a set time (30 minutes by default) with no flat saved by the same rig; each flat restarts the count. Relies on the event socket. [Details](docs/reference.md#the-flat-panel-left-lit-blueprint). |
| [Flat panel lit with cover open](custom_components/nina_astrophotography/blueprints/flat_panel_lit_open_alert.yaml) | Notifies when the flat panel reads lit with its cover open or part-way for a set time (20 seconds by default), shining into the observatory: lit by N.I.N.A., the driver or someone at the rig, since Home Assistant itself refuses it. [Details](docs/reference.md#the-flat-panel-lit-with-cover-open-blueprint). |
| [Guiding alert](custom_components/nina_astrophotography/blueprints/guiding_alert.yaml) | Notifies, and optionally runs autofocus, when guiding RMS stays high. |
| [Guider not guiding](custom_components/nina_astrophotography/blueprints/guider_not_guiding_alert.yaml) | Notifies when lights are saved while the guider has not guided for a set time (3 minutes by default): the guide star lost, PHD2 looping, paused or calibrating, or guiding stopped, as when the guide camera drops out. Not during a meridian flip or a sequence wait. [Details](docs/reference.md#the-guider-not-guiding-blueprint). |
| [Meridian flip warning](custom_components/nina_astrophotography/blueprints/meridian_flip_warning.yaml) | Notifies before a meridian flip, when it starts, and when it finishes. |
| [Unsafe conditions abort](custom_components/nina_astrophotography/blueprints/weather_abort.yaml) | When the safety monitor reports unsafe or stops reporting: stop the sequence, park, warm the camera and, if you enable it, close the dome once the mount confirms park — given the shutter status, it alerts if the dome does not close. Can resume when conditions clear. Notifies when N.I.N.A. itself stops answering, soonest with the rig's Reachable sensor. |
| [Session startup](custom_components/nina_astrophotography/blueprints/session_startup.yaml) | At a set time, if the safety monitor reads safe: unpark, optionally open the dome, cool the camera and wait out the ramp, check safety again, then load a named sequence (or keep the loaded one) and start it. It leaves tracking to the sequence's first slew. |
| [Session shutdown](custom_components/nina_astrophotography/blueprints/session_shutdown.yaml) | At a set time, first waits up to two hours for the sequence to finish (on by default), then stops it if it's still running, parks, optionally closes the dome over a parked mount — alerting if it does not close — and warms the camera. |

> [!NOTE]
> Blueprints that live in `config/blueprints/automation/nina_astrophotography/`
> are owned by the integration. With the start of Home Assistant brings them up
> to the installed release, so every automation built from one picks up its
> fixes without you doing anything. An input a release has shipped keeps its
> name, and a new one comes with a default, so an automation keeps working
> across updates.
> 
> That folder belongs to the integration: an edit to a file in it is overwritten
> by the next update. To change what an automation does, open it and choose **⋮
> → Take control**, which turns it into an ordinary automation you can edit and
> which no update touches.

## Troubleshooting

**"Cannot connect" during setup.** From the Home Assistant machine, open
`http://<imaging-pc>:<port>/v2/api/version` in a browser or with `curl`. It
should answer with a small JSON envelope naming the plugin version. If it
doesn't:

- N.I.N.A. isn't running, or the Advanced API plugin isn't installed and
  enabled under **Options → Advanced API**.
- The port doesn't match the one set there.
- The Windows firewall on the imaging PC is blocking inbound connections on
  that port, or the VPN between the two machines is down.

**"Something answered, but not the N.I.N.A. Advanced API".** The port answers
but doesn't serve the Advanced API's v2 routes: either another service owns
the port, or the plugin is too old. Check the port, and update the plugin to
2.2.15.x.

**"This N.I.N.A. instance is already configured".** An entry for that host and
port already exists. To change its instance name, delete it and add it again.

**"Another N.I.N.A. instance already uses this name".** Give the second rig
its own instance name.

**The entry failed to set up and is retrying.** N.I.N.A. wasn't answering
when Home Assistant started. The entry comes up on its own once N.I.N.A. does.
If it failed outright instead, saying N.I.N.A. does not serve the expected
API, see the entry above.

**Entities are `unavailable`.** That equipment isn't connected in N.I.N.A. If
every entity is unavailable, Home Assistant can't reach N.I.N.A.

**No weather entities.** Each weather entity is created on the source's first
real reading, which may not happen until evening.

**An action failed.** The error message includes N.I.N.A.'s reason. More detail
is in **Settings → System → Logs**.

**A card says "Custom element doesn't exist".** Hard-reload the page. If you
manage resources in YAML, add them as shown under
[Dashboard cards](#dashboard-cards). If you upgraded from 1.4.x, delete the old
`/local/nina-*.js` resources.

**A card shows some readings blank.** A few entities are disabled by default;
enable them from the entity's settings. If you renamed the instance, set the
card's `prefix`.

**One device's entity ids have a different prefix from the rest.** Home
Assistant includes the device's area in new entity ids. If you assigned an area
after some equipment had already appeared, only equipment added afterwards
picks it up. Change each affected entity's ID in its settings to match the
others. Cards aren't affected, but your automations are.

**`Last Image HFR` doesn't change during flats.** That's intended: the
`last_image_*` sensors show the last light frame.

**Dome problems.** The dome support has been tested against a simulated dome,
not real hardware. A dome only gets the controls its driver says it supports, so
a roll-off roof gets the shutter status and the open and close buttons. Opening
is refused while the safety monitor reports unsafe. Whether dome park also
closes the shutter is up to the dome's driver, so a dashboard button for it
wants the same `confirmation:` as dome close. Please
[open an issue](https://github.com/dgivens/homeassistant-nina-astrophotography/issues)
with what you see.

## Removal

Remove the integration in this order. Deleting the files first means the
integration never gets to clean up, and its eight dashboard resources stay
behind, pointing at a route nothing serves.

1. **Delete each entry** under **Settings → Devices & Services → N.I.N.A.
   Astrophotography → ⋮ → Delete**. This removes its devices and entities.
   Deleting the last entry also removes the eight card resources it registered.
   If you manage dashboard resources in YAML, remove the eight
   `/nina_astrophotography_static/` entries yourself.
2. **Remove the cards** from your dashboards. A card left behind shows
   "Custom element doesn't exist".
3. **Delete the automations** you built from the blueprints, then delete
   `config/blueprints/automation/nina_astrophotography/`, and any copies you
   imported under `config/blueprints/automation/dgivens/`.
4. **Remove the integration's files**: remove N.I.N.A. Astrophotography in
   **Settings → Marketplace** (or HACS), or delete
   `config/custom_components/nina_astrophotography/` if you installed it by
   hand.
5. **Restart Home Assistant.**

## Development

Looking for something to work on? [`docs/feature-ideas.md`](docs/feature-ideas.md)
lists features written up far enough to start an issue from.

> [!NOTE]
> **AI-Assisted Development**
>  
> [![AI Assisted](https://img.shields.io/badge/built%20with-Claude%20AI-7b8de8?style=flat-square&logo=anthropic)](https://claude.ai) All code has been reviewed, tested against a live N.I.N.A. instance, and is maintained by a human author. AI assistance was used to accelerate development — the design decisions, testing, and ongoing maintenance are my own.

## License

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version (GPL-3.0-or-later). See [LICENSE](LICENSE) for the full text.
