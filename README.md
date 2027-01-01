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
- fourteen automation blueprints

![The dashboard cards on a live rig imaging M 45: the observatory card warning of a meridian flip above a pier camera, the weather, autofocus and sky map cards, and the live stack, latest image and frame statistics cards](https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/dashboard.png)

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

<a id="lovelace-cards"></a>

## Dashboard cards

The integration installs eight cards and registers them with Home Assistant
automatically. To add one:

1. Open a dashboard and click **Edit dashboard** (the pencil icon).
2. Click **Add card** and search for **N.I.N.A.**.
3. Pick a card. With one rig, it works without any configuration. With two,
   pick the rig in the card's **N.I.N.A. instance** field. The site camera
   card is the exception: it shows no rig, so it has no such field, and needs
   only the cameras you choose for it.

Every option is in the card's visual editor, with its default. In YAML, a card
needs only its type, such as `type: custom:nina-observatory-card`;
[Card options](docs/reference.md#card-options) lists the rest. If you manage
dashboard resources in YAML,
[add the cards yourself](docs/reference.md#dashboard-resources-in-yaml).

Cards show readings in the units Home Assistant is set to use. Astrophotography
software gives camera temperatures in °C, so on a US customary system you may
want to set °C as the display unit for the camera temperature entities.

### Observatory

`custom:nina-observatory-card`. The equipment's state and a summary of the
current session, with controls to start or stop the sequence, park or unpark
the mount, run autofocus, start or stop guiding, cool or warm the camera, and
open or close the dome or the flat panel's cover. Stopping the sequence,
parking, and moving the dome or the cover ask for confirmation first. **Cool
Camera** cools to −10 °C over 15 minutes, and **Warm Camera** warms over 20
minutes, unless the card's options set another setpoint or ramp. Guide RMS is
graded against your imaging scale;
[the reference](docs/reference.md#observatory-card) explains the limits.

<p>
<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/observatory.png" alt="Observatory card mid-sequence: imaging M 45 at 26 frames with a meridian flip 2 to 7 minutes away, the camera holding −10 °C, the mount tracking, guiding active at 0.43 arcseconds RMS, and the last image's HFR, stars and mean ADU" width="380">
<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/observatory-warning.png" alt="Observatory card with the Flat Panel chip red for a cover stuck part-way, and Open and Close Flat Cover both offered" width="380">
</p>

### Image Panel

`custom:nina-image-panel-card`. The latest frame with its statistics, a strip
of recent frames, and a countdown for the exposure in progress.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/image-panel.png" alt="Image panel card: M 45's latest R frame at HFR 1.51 px and 5085 stars, 0:48 left on the exposure in progress, the ADU range, and a strip of recent frames" width="400">

### Live Stack

`custom:nina-livestack-card`. The Livestack plugin's stacks for this session.
Pick a target and filter from chips showing each stack's frame count, start or
stop stacking, and open a stack full screen to zoom and pan. Needs the
Livestack plugin.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/livestack.png" alt="Live stack card: M 45's R stack at 1 frame, just after the switch from G, with chips for Latest, G 25 and R 1" width="400">

### Site Camera

`custom:nina-site-camera-card`. A pier, all-sky or observatory camera from any
camera or image entity in Home Assistant, styled to match the other cards. With
two or more cameras, chips under the picture switch between them. Tap the
picture for the entity's more-info dialog, where a camera's live stream plays.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/site-camera.png" alt="Site camera card: a pier camera's all-sky view over the telescope, with an Open link" width="400">

### Weather & Safety

`custom:nina-weather-card`. Safety status, weather and sky quality, with
warnings for dew, temperature, wind, humidity, cloud cover and seeing. Which
readings appear depends on what N.I.N.A.'s weather source reports.

<p>
<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/weather.png" alt="Weather card with conditions safe on a 2.5 °C night: temperature, humidity, dew point and pressure, the wind rose, and the sky conditions" width="380">
<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/weather-unsafe.png" alt="Weather card reporting unsafe conditions, with humidity and dew point outlined as warnings" width="380">
</p>

### Autofocus

`custom:nina-autofocus-card`. The last autofocus run: measured points, fitted
curves, the final position, and whether the fit passed your R² threshold. It
flags the focuser's temperature once it drifts far enough from the run's.

**Focus position** is where the run sent the focuser, and how far that is from
where it started. When N.I.N.A. rejects a run, or its fit lands outside the
positions it measured, the box reads **Computed position** instead: the
position the fit chose, which the focuser never moved to. **Focuser now** is
where the focuser is at the moment. After a run that worked, it shows how far
the focuser has moved since, such as for a filter offset or temperature
compensation. After one N.I.N.A. discarded, it shows whether the focuser went
back to where the run started.

**Best measured** is the sharpest HFR among the sweep's points. It reads better
or worse than the starting HFR only when the two differ by more than the
sweep's median error bar; otherwise it reads **within noise**. On a run that
started in focus, the sweep's best point and the starting measurement differ by
a few hundredths either way by chance. A sweep with no error bars gets no
verdict at all. The error bar is the spread of star sizes within one frame,
about a tenth of the in-focus HFR, so a real gain of 0.1–0.2 px can still read
within noise. Best measured is not the HFR at the new focus either: N.I.N.A.
never measures there.

<p>
<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/autofocus.png" alt="Autofocus card after a run that worked: focus position 6181, 48 steps from where it started, and the focuser 54 steps past it since" width="380">
<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/autofocus-rejected.png" alt="Autofocus card warning that the last run was rejected for a fit below the profile's R² threshold" width="380">
</p>

### Frame Statistics

`custom:nina-frame-stats-card`. HFR, star count and median ADU trends for the
session's frames, and a table of each filter's lights, hours, and average and
best HFR. Each chart marks the high and low of the current filter's run, its
average, and the latest frame's value. The average and best HFR box is the
newest light's filter's. Press a filter's row to see its statistics.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/frame-stats.png" alt="Frame statistics card over 24 G lights of M 45: G average and best HFR beside a stable HFR trend; HFR, star count and median ADU charts, each with its high and low, the G run's average, and the latest value; and the filter table's lights, hours, and average and best HFR" width="400">

### Sky Map

`custom:nina-sky-map-card`. A star chart showing where the telescope is
pointing, its recent positions, the meridian, and a countdown to the meridian
flip.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/sky-map.png" alt="Sky map card warning that the meridian flip is 13 to 18 minutes away, with the telescope on M 45 at 82° altitude, just east of the meridian" width="400">

### Collapsing cards and sections

Tap a card's header to collapse the card, or a section's heading, such as
**ADU range** or **Wind**, to collapse just that section. Tap it again to
expand it. The sky map, the live stack and the site camera collapse only as a
whole.

A collapsed card still shows what needs attention, such as an unsafe status on
the Weather & Safety card or a sequence wait's countdown on the Observatory
card. A collapsed section's heading shows an orange or red dot while something
it hides is in a warning or danger state, such as wind over your limit.

<img src="https://raw.githubusercontent.com/dgivens/homeassistant-nina-astrophotography/main/docs/images/cards/collapsed.png" alt="Three collapsed cards: the observatory showing a disconnected camera with Stop Sequence and Park, the weather card's unsafe banner, and the autofocus card's rejected run" width="400">

What you collapse is remembered by the browser, not by your Home Assistant
user: a phone and a wall tablet can differ, and a private window forgets on
reload.

## Blueprints

The integration installs fourteen blueprints, which you'll find under
**Settings → Automations & Scenes → Blueprints**. Click **Create automation**
on one and pick your rig's entities; each describes its inputs there.

The blueprints notify. Starting a night, ending it and closing up for unsafe
conditions are left to N.I.N.A., which keeps working when Home Assistant does
not. Its sequencer reacts to the safety monitor only while the running sequence
has a safety trigger or loop, so put one in yours. With a dome or roof, also
enable N.I.N.A.'s *Close on unsafe* dome setting.

| Blueprint | What it does |
|---|---|
| [Meridian flip warning](custom_components/nina_astrophotography/blueprints/meridian_flip_warning.yaml) | Notifies before a meridian flip, when it starts, and when it finishes. [Details](docs/reference.md#the-meridian-flip-warning-blueprint). |
| [Meridian flip missed](custom_components/nina_astrophotography/blueprints/meridian_flip_missed_alert.yaml) | Notifies when the mount has tracked too far past the meridian (20 minutes by default) without flipping, whether or not N.I.N.A. tried to. [Details](docs/reference.md#the-meridian-flip-missed-blueprint). |
| [Imaging stall alert](custom_components/nina_astrophotography/blueprints/imaging_stall_alert.yaml) | Notifies when frames stop for a bad reason, such as N.I.N.A. unreachable or the mount parked mid-sequence, and how the stall ended. [Details](docs/reference.md#the-imaging-stall-alert-blueprint). |
| [Guiding alert](custom_components/nina_astrophotography/blueprints/guiding_alert.yaml) | Notifies when guide RMS stays above limits derived from your imaging scale, when the guide star keeps dropping out, and when guide RMS is back to normal. [Details](docs/reference.md#the-guiding-alert-blueprint). |
| [Equipment disconnected](custom_components/nina_astrophotography/blueprints/equipment_disconnected_alert.yaml) | Notifies when a device drops out of N.I.N.A. while the sequence runs, outside its End area. [Details](docs/reference.md#the-equipment-disconnected-alert-blueprint). |
| [Guider not guiding](custom_components/nina_astrophotography/blueprints/guider_not_guiding_alert.yaml) | Notifies when lights are saved while the guider hasn't guided for a set time (3 minutes by default). [Details](docs/reference.md#the-guider-not-guiding-blueprint). |
| [Camera off its setpoint](custom_components/nina_astrophotography/blueprints/camera_setpoint_alert.yaml) | Notifies when the camera stays off its cooling setpoint while lights are taken (1.5 °C for 10 minutes by default), and says when the cooler is saturated. [Details](docs/reference.md#the-camera-off-its-setpoint-blueprint). |
| [Flat cover closed on lights](custom_components/nina_astrophotography/blueprints/cover_closed_alert.yaml) | Notifies when a light frame is saved with the flat panel's cover closed. [Details](docs/reference.md#the-flat-cover-closed-on-lights-blueprint). |
| [Flat cover fault](custom_components/nina_astrophotography/blueprints/cover_fault_alert.yaml) | Notifies when the flat panel's cover reports an error or stays part-way too long (60 seconds by default). [Details](docs/reference.md#flat-panel-cover-and-light). |
| [Flat panel left lit](custom_components/nina_astrophotography/blueprints/flat_panel_left_lit_alert.yaml) | Notifies when the flat panel's light has been on for a set time (30 minutes by default) with no flat saved. [Details](docs/reference.md#the-flat-panel-left-lit-blueprint). |
| [Flat panel lit with cover open](custom_components/nina_astrophotography/blueprints/flat_panel_lit_open_alert.yaml) | Notifies when the flat panel is lit with its cover open or part-way for a set time (20 seconds by default). [Details](docs/reference.md#the-flat-panel-lit-with-cover-open-blueprint). |
| [Rig not put to bed](custom_components/nina_astrophotography/blueprints/rig_not_put_to_bed_alert.yaml) | Notifies when the mount is still tracking or not at rest (parked, at home or either), the guider is running, the camera cooler is on or the dome shutter is not closed, a set time (10 minutes by default) after the sequence stops and at dawn. [Details](docs/reference.md#the-rig-not-put-to-bed-blueprint). |
| [Night ended early](custom_components/nina_astrophotography/blueprints/night_ended_early_alert.yaml) | Notifies when the sequence ends in the dark, an hour or more before dawn by default, or before dark when Target Scheduler found nothing to image. [Details](docs/reference.md#the-night-ended-early-blueprint). |
| [Frames degraded](custom_components/nina_astrophotography/blueprints/frames_degraded_alert.yaml) | Notifies when the newest lights fall well short of earlier ones of the same target and filter: stars halved, the sky three times as bright, or HFR up by 30%. [Details](docs/reference.md#degraded-frames). |
| [Weather readings frozen](custom_components/nina_astrophotography/blueprints/weather_frozen_alert.yaml) | Notifies when every reading of the weather source stops changing while N.I.N.A. still reports it connected, which leaves a safety monitor fed by that station reading safe whatever the sky. [Details](docs/reference.md#weather). |

> [!NOTE]
> The blueprints live in `config/blueprints/automation/nina_astrophotography/`,
> and each start of Home Assistant brings them up to the installed release, so
> every automation built from one picks up its fixes. A file you have edited is
> yours and is never overwritten; a repair tells you when it misses an update.
> An input a release has shipped keeps its name, and a new one comes with a
> default, so your automations keep working across updates. A blueprint a
> release retires is left in the folder, so an automation on it keeps running,
> and a repair names each one. Once no automation uses it, the repair offers to
> delete it. An automation still on a copy imported from GitHub, under
> `config/blueprints/automation/dgivens/`, gets a repair too: nothing updates
> that copy, and the repair says how to move the automation to the installed
> one.
>
> To change what one automation does, open it and choose **⋮ → Take control**,
> which turns it into an ordinary automation that no update touches. To go back
> from an edited file to the shipped one, rename or delete it and restart Home
> Assistant.

## Actions and events

The integration's actions cool and warm the camera, slew and park the mount,
move the focuser, filter wheel and rotator, run autofocus, control the flat
panel and the dome, and load, start and stop sequences. Every event N.I.N.A.
sends also fires as a Home Assistant event, such as `nina_image_save` for each
saved frame.

[The reference](docs/reference.md) lists each action's fields and each event's
data, starts with
[what to know before writing automations](docs/reference.md#read-this-before-writing-automations),
and covers how every entity behaves: sessions, flats, autofocus, weather, stall
detection, and the attributes available for your own cards.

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
manage resources in YAML, add them as shown in
[the reference](docs/reference.md#dashboard-resources-in-yaml). If you upgraded from 1.4.x, delete the old
`/local/nina-*.js` resources.

**A card shows some readings blank.** A few entities are disabled by default;
enable them from the entity's settings.

**A card says "Choose an N.I.N.A. instance".** You have more than one set up.
Pick the one the card shows under *N.I.N.A. instance* in its settings
([`device_id`](docs/reference.md#options-every-card-takes)).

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
wants the same `confirmation:` as dome close. A roll-off roof closing over a
telescope that isn't parked can hit it, and `dome_close` doesn't check the
mount: enable N.I.N.A.'s *Park mount before shutter move*. Please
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
> [![AI Assisted](https://img.shields.io/badge/built%20with-Claude%20AI-7b8de8?style=flat-square&logo=anthropic)](https://claude.ai) All code has been reviewed, tested against a live N.I.N.A. instance, and is maintained by me. AI assistance was used to accelerate development — the design decisions, testing, and ongoing maintenance are my own.

## License

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version (GPL-3.0-or-later). See [LICENSE](LICENSE) for the full text.
