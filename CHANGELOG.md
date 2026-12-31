# Changelog

All notable changes to the N.I.N.A. Astrophotography Home Assistant integration are documented here.

---

## [Unreleased]

### Added

- **The Night Ended Early blueprint** (#456). It notifies when the sequence
  reaches its End area, or stops without one, while it is dark at the site and
  dawn is an hour or more away, a tidy shutdown included, and before dark when
  Target Scheduler ended its own loop. The message says how long was left until
  dawn, how many lights were taken, and whether Target Scheduler ended its
  loop. It stays quiet for an ending seen in unsafe conditions and for a
  sequence that starts again within 5 minutes.
- **`binary_sensor.<instance>_sequencer_running` has a `scheduler_finished`
  attribute** (#456): whether Target Scheduler ended its own loop, with nothing
  left to image or on a planner error, or none for a sequence without a Target
  Scheduler Condition.
- **`sensor.<instance>_integration_time_for_statistics` lets Home Assistant add
  up integration hours over weeks, months and years** (#460). It reads the same
  as `sensor.<instance>_session_integration_time` and goes back to 0 with it,
  but Home Assistant's long-term statistics add up its hours across sessions
  and N.I.N.A. restarts. The reference has an example statistics graph card.
- **The Night Ended Early blueprint reports a N.I.N.A. restart that cut the
  sequence short** (#461). It notifies once N.I.N.A. answers again, however long
  the outage, if the sequence has not started again within 5 minutes and dawn is
  still far enough off. The message says what to check, since the shutdown steps
  have probably not run. It stays quiet when no sequence was running or its End
  area was. It can't tell a crash from N.I.N.A. closed and reopened on purpose.
- **`sensor.<instance>_application_started`** (#461) is when N.I.N.A. started.
- **`binary_sensor.<instance>_sequencer_running` has `restart_seen_at`,
  `restart_cut_area` and `restart_cut_unsafe` attributes** (#461): when Home
  Assistant first saw N.I.N.A. back after a restart that cut a sequence short,
  the area that was running, and whether the safety monitor last read unsafe
  before it, or none without a reading.

### Changed

- **The Rig Not Put to Bed blueprint accepts a mount resting at home and
  checks the guider** (#458). *The mount should rest* takes parked, at home or
  either, the default, judged by the mount's *At park* and *At home* sensors.
  A guider still running is a warning. Pick the *At home* sensor and the
  guider's switch in an automation built before these inputs to use them.

### Fixed

- **The session rolls over at the rig's own noon when Home Assistant starts
  with the mount disconnected** (#460). The rig's time zone comes from its
  newest frame until the mount's clock gives it.
- **The stall alert reports "imaging resumed" only when a frame lands**
  (#459). When the sequencer stops first, the message is titled "sequencer
  stopped". An alert for N.I.N.A. being unreachable closes about a minute after
  it returns with the sequence running, titled "back in reach", so a later
  stall raises its own alert. If N.I.N.A. returns with no sequence running, the
  title says so. Both messages for a sequence that is not running say to check
  the mount, roof and cooler, and take the alert's place in Home Assistant's
  notifications, so a night that ended in a stall leaves a trace without a
  notify entity. An old frame's time read again after an outage does not count
  as a frame landing.

## [2.16.0] - 2026-12-19

### Added

- **The `imaging_session` fixtures capture the real rig mid-session on every
  endpoint the integration polls** (#452): Target Scheduler imaging, guiding,
  cooling, live stacking and an autofocus run, the guide graph and a profile
  carrying the site included, on Advanced API 2.2.15.4.
- **An equipment disconnected alert blueprint** (#445). It notifies when a
  device drops out of N.I.N.A. while the sequence runs, from N.I.N.A.'s own
  disconnect events and, for a drop those missed, from entities you pick
  going unavailable for a minute. It stays quiet in the sequence's End area,
  once the sequence has stopped, while N.I.N.A. is unreachable, when the
  device comes back within a minute, and for the flat panel unless you add
  it.
- **The Camera Off Its Setpoint blueprint** (#444). It notifies when the
  camera stays more than 1.5 °C from its setpoint for 10 minutes while lights
  are taken with the cooler on, outside the sequence's Start and End areas
  and 15 minutes or more after the setpoint last changed or the cooler turned
  on, so cooling and warming ramps don't fire it. The message names the
  cooler power, and says when the cooler is saturated or the air is colder
  than the setpoint. A cooler at full power that holds its setpoint doesn't
  fire it.
- **The Rig Not Put to Bed blueprint checks the rig's end state** (#446).
  10 minutes after the sequencer stops, unless it starts again first, and at
  civil dawn at the site, it notifies when the mount is still tracking, the
  alarm, or when the mount is not parked or reads parked but still tracking,
  the camera cooler is on or the dome shutter is not closed. Each check has
  its own switch, so a rig that ends at home or a site that keeps cooling on
  turns that check off. A sequence stopped by hand mid-night is checked too.
  The README counts thirteen blueprints.
- **The mount's tracking-rate select has a `tracking` attribute** (#446),
  `true` while the mount tracks, from N.I.N.A.'s `TrackingEnabled`. The state
  reads `unknown` both for a rate outside the mount's options and for
  tracking off on a mount that lists no `Stopped`; the attribute tells them
  apart.
- **`binary_sensor.<instance>_frames_degraded` turns on when the lights fall
  well short of earlier ones of the same target, filter, exposure, gain and
  offset, and the Frames Degraded blueprint notifies on it** (#448). Its
  `reasons` attribute lists each that holds: `stars_low` (under half the
  stars: cloud or dew), `background_high` (the sky over three times as bright
  above the bias pedestal: the moon, dawn or lit cloud) and `hfr_high` (HFR
  over 1.3 times: focus or seeing), each with its reading in `degradations`.
  A reason holds after two worse lights in a row, three for HFR, and clears
  after two clean ones. Baselines start again on a new target, and HFR's after
  each autofocus; an autofocus that lands off focus holds `hfr_high`. The
  blueprint's *Alert on* input picks the reasons; it alerts on each that began
  since its last alert, a cooldown apart.

### Changed

- **A device dropping makes the integration read the sequence again** (#445),
  so `binary_sensor.<instance>_sequencer_running`'s `area` shows an End area
  that disconnects within about half a minute, rather than five minutes on
  an idle rig.
- **The README's dashboard and card screenshots come from a real Home
  Assistant dashboard watching a live rig** (#453). They show M 45
  mid-sequence, a fresh autofocus run, and the sky map's meridian flip
  warning. The stuck flat cover, unsafe weather, rejected autofocus and
  collapsed cards keep their earlier screenshots: the rig wasn't in those
  states.

### Fixed

- **A blueprint you have edited is never overwritten** (#454). Each start updates
  only the files in `config/blueprints/automation/nina_astrophotography/` that
  the integration installed and nobody has changed since. An edited file stays
  as it is, and a repair says when it misses an update and how to go back to
  the shipped version. Untouched copies from 2.7.0 to 2.15.0 are recognised
  and keep updating.
- **`docs/2.0-renames.md` describes `TargetTemp` as N.I.N.A.'s own Cool
  Camera target** (#452), which does not track the driver's setpoint; the
  setpoint entity reads `TemperatureSetPoint`.

## [2.15.0] - 2026-12-15

### Added

- **The Observatory card's Cool Camera and Warm Camera take their setpoint and
  ramps from card options** (#436). `cool_temperature` (default −10 °C, −50 to
  50), `cool_minutes` (default 15) and `warm_minutes` (default 20) are in the
  card's visual editor, so a rig whose darks are taken at another temperature
  cools to it from the card.

### Changed

- **The weather card's seeing limits default to 4″ to warn and 6″ for danger**
  (#435). Median seeing at a typical amateur site is 2.5–3.5″ FWHM, so an
  ordinary night there reads plain. A card with `seeing_warn` or
  `seeing_danger` set keeps its own limits; at a good site, set them lower.

### Fixed

- **The stall alert's quiet case waits out a meridian flip** (#434). Its new
  optional *Meridian flip* input takes
  `binary_sensor.<instance>_mount_meridian_flip`. While the flip runs, the
  quiet case doesn't fire, up to 30 minutes past the slew the sensor
  expects; a flip still running after that is reported. The quiet clock
  restarts when the flip ends, from the sensor's new `ended_at` attribute,
  which only an event that ends the flip sets. Installed automations pick
  this up on the next start through blueprint sync; wire the input to use
  it.
- **The stall alert's parked case skips a shutdown, a wait, flats or darks
  taken behind a parked mount and safety handling** (#433). It fires when the
  mount goes from unparked to parked and stays parked for 2 minutes while the
  sequencer runs on outside its End area, the sequence isn't waiting, no flat,
  dark, bias or dark flat has been saved since the park, and the safety
  monitor, if wired, reads safe and has not changed since 5 minutes before
  the park. Lights taken behind the parked mount still fire it, and the
  message says so. `sensor.<instance>_last_frame_at` gains an `image_type`
  attribute. A park that is the sequence's last instruction is followed by the
  sequencer stopping inside the 2 minutes, and does not fire. A park the
  safety monitor does not explain, such as one by a loop keyed on weather
  readings, still fires. *Mount at park* is optional; leave it empty to turn
  the case off.
- **The stall alert's quiet case waits out a shutdown** (#433). It is silent
  for the first 60 minutes of the sequence's End area (*Shutdown takes at
  most*), so a camera warm-up longer than the quiet period does not fire it,
  and a shutdown stuck past that still does, in daylight and sun-based quiet
  hours too. A wait inside the End area does not count toward the limit.
  `binary_sensor.<instance>_sequencer_running` gains `area` (`start`,
  `targets` or `end`) and `area_since` attributes, and the sequence is read
  when the mount parks and a minute after. Installed automations pick this up
  on the next start through blueprint sync.
- **The README and the reference are accurate against the code and N.I.N.A.**
  (#437)
  - The README counts nine blueprints.
  - It lists every Observatory card control, with what Cool Camera and Warm
    Camera send.
  - It names the imported-blueprint repair.
  - The reference documents the meridian flip warning and flat cover closed
    on lights blueprints.
  - The stall alert's parked case is documented as ignoring the safety
    monitor. So are the false stalls it can raise from an End block that
    parks before the warm-up, or from a long meridian flip wait.
  - The session boundary is tied to N.I.N.A.'s `$$DATEMINUS12$$` token, not
    its image history.
  - The flats sensors miss the sequencer's own flat instructions too.
  - The docs add caveats for roll-off roofs over an unparked mount, for safety
    handling that needs a safety trigger in the sequence, for guide limits on
    undersampled rigs and for the default seeing limits.
  - The autofocus guidance is corrected: "within noise", best measured, blank
    points at the sweep's ends, error bars and the causes of rejected runs.
  - So are the Dec RMS diagnosis and Open-Meteo's update rate.

## [2.14.0] - 2026-12-14

### Added

- **A repair offers to delete a retired blueprint no automation uses** (#429).
  Retired blueprints, such as session startup, session shutdown and the
  unsafe-conditions abort, stay installed after the release that retires them.
  When no automation uses a copy in
  `blueprints/automation/nina_astrophotography/`, or one imported from this
  repository, a repair offers to delete it and does so once you confirm. Home
  Assistant refuses the delete while an automation it has loaded uses the copy.
  It cannot tell which blueprint an automation uses if that automation is
  disabled in its entity settings or shows as unavailable, so the confirmation
  asks you to delete any such automation first.

## [2.13.0] - 2026-12-13

### Added

- **`scripts/capture_fixtures.py` records `/equipment/guider/graph`** (#416),
  the guide steps N.I.N.A. holds.
- **The guiding alert raises danger when the guide star runs away** (#425). It
  fires after 1 minute (*Runaway danger after*, 0 turns it off) while RMS is
  past the danger limit and the RMS sensor's new `runaway` attribute is true:
  the guide star ran away from its lock and its newest step is at least as far
  off as the step that completed the runaway. It skips
  the twice-the-window floor the other holds keep, since a runaway is no
  single bad step. `runaway` is recorded. Installed automations pick it up on
  the next start through blueprint sync.

### Fixed

- **Guide RMS covers the current guiding run** (#416). N.I.N.A.'s own RMS is
  over its last 100 guide steps whichever run took them, so for a few minutes
  after every restart, after an autofocus run say, it carried the run before
  and could set the guiding alert off on guiding that was fine. The RMS
  sensors compute the RMS from N.I.N.A.'s guide graph, over the steps since
  guiding resumed after a stop, and read `unknown` until N.I.N.A. reports the
  start settled and the run has 20 steps. A run whose guide star runs away,
  three steps in a row each more than 5 guide pixels from the lock and each
  farther than the last, reads as soon as it has three such steps, settled or
  not (#423), and the `GUIDER-START` N.I.N.A. raises when its settle times out
  does not restart it while the star is still off the lock. Such a run ends
  where PHD2 locks afresh, at a step back within 5 px straight after the
  runaway has carried the star more than 60″ and 20 guide pixels off, and a
  new run begins there. A dither continues the run.
  `sensor.<instance>_guider_rms_total` carries `run_steps`, the steps the RMS
  is over, and N.I.N.A.'s own figure as `nina_rms_total`, with
  `window_steps`, `guide_cycle_s` and `window_s` describing the full window.
  Where the guide graph cannot be read, the sensors read N.I.N.A.'s figure
  once the run has lasted twice that window.
- **The guiding alert's early warning and danger holds last at least twice
  N.I.N.A.'s RMS window** (#418), the `window_s` the RMS sensor reports,
  whatever *Early warning after* and *Danger after* are set to, so a single
  dither or other short event cannot raise one on its own. While the window is
  unknown, the hold set applies alone. The danger message gives the time
  actually held.
- **Guide RMS leaves out one-frame jolts** (#417). A filter change between
  exposures can leave one guide frame reading 10–15 px off, and that one frame
  holds the RMS over the danger limit for a whole window while each sub's own
  guiding is fine. The RMS sensors leave out a step more than ten times the
  window's median error, at least 3 guide pixels, when the step before it is
  normal and guiding is back within three times the median or 1.5 px,
  whichever is larger, in at most five steps. PHD2's over-correction in those
  steps still counts. A longer excursion counts in full, and more than two jolts
  per hundred steps leave nothing out. The first step of any isolated
  excursion that settles within five steps, a single gust included, is left
  out too, and a runaway's first step can count up to six steps late.
  `sensor.<instance>_guider_rms_total` carries `outlier_steps`, the steps left
  out, which is recorded. `nina_rms_total` keeps N.I.N.A.'s own figure.

## [2.12.0] - 2026-12-07

### Added

- **The observatory card warns when the camera is not holding its setpoint**
  (#345). While a sequence runs with the cooler on, a sensor more than 1 °C off
  its setpoint for two minutes turns the Camera chip orange, pulses the Temp
  and Setpoint readings amber, and cues the collapsed Camera heading and card,
  which says how far off the camera is.
  Lights taken that far off no longer match darks taken at the setpoint. It
  waits 15 minutes after the setpoint changes or the cooler turns on, so a
  camera cooling down is not warned of, and clears back within 0.7 °C.
- **The card harness's `render.html` shows the image cards with a picture
  loaded** (#405). `node tools/card-harness/serve.mjs` serves it, and answers
  every picture a card asks Home Assistant for with a synthetic 3:2 star field,
  so the image panel, live stack and site camera draw their overlays over an
  image. `&images=fail` renders each card's failed state instead.
- **The guiding alert judges guide RMS in two tiers from the imaging scale,
  and alerts when the guide star keeps dropping out** (#403). The early warning
  fires after 10 minutes above max(0.75 px, 0.75″). Danger fires after 5
  minutes above max(1 px, 1″), or with either axis above 1/√2 of that. Nothing
  is judged when the guider reports no pixel scale. A third alert fires when 3
  guide stars are lost mid-guiding within 30 minutes, which catches patchy
  cloud; stops N.I.N.A. makes itself do not count. RMS messages give the total
  and per-axis RMS in arcseconds and imaging pixels, and the star-loss message
  compares the newest light's stars and HFR with recent lights of the
  same target and filter. After an RMS
  alert, a "cleared" message follows once the RMS has stayed under 0.9 of the
  early warning for 10 minutes. Danger always alerts, and the cooldown holds
  back the other two. It adds two settings, *Early warning after* and *Star
  losses*, and no entity inputs.
- **The guide RMS total sensor publishes `rms_early_warning`, `rms_danger`,
  `rms_ra` and `rms_dec`** (#403). The observatory card grades against
  `rms_danger`. The guider status sensor publishes `star_losses_30m`, a lower
  bound that starts again at 0 when Home Assistant restarts or the entry is
  reloaded. Each entry in the last image HFR sensor's `recent_lights` carries
  its guide RMS as `rms`.
- **The observatory card judges guide RMS against the imaging scale** (#340).
  The total RMS warns past half a pixel of the main camera and is in danger
  past a whole one, never under 0.5″ and 1″, where seeing dominates; RA and
  Dec are judged against 1/√2 of those, and the total is printed in
  imaging-camera pixels too. The imaging scale comes from the new
  `image_scale` attribute of the guide RMS total sensor, in arcseconds per
  pixel. Without one, the card judges as for a 2″ per pixel rig. The sensor's
  new `guider_pixel_scale` attribute is the guide camera's; while the guider
  reports none, its RMS is not in arcseconds and the card grades none of it.
- **The card harness's scenarios take `reconfigure`**, later configs handed to
  a card it has already rendered, as the card editor does. `ops.mjs` logs and
  draws each, and `render.html` applies them too, so a config change can be
  looked at in a browser (#330).
- **The unit suite checks every attribute name a card reads** against the
  attributes the integration's entities publish in `card_states.json` (#347),
  so a misspelt name in a card, or an attribute renamed in Python, fails a
  test rather than showing as no data. A read in a form the check cannot parse
  fails too.
- **The card harness's scenarios take `attached`**, for a card that paints
  only on an element attached to a page, as the sky map does (#338). The
  `draw` hook, which no card needs, is gone: `ops.mjs` logs the paints a
  card's own frames make.

### Changed

- **The frame statistics card's avg / best HFR box reads the newest light's
  filter** (#343), labelled with its name, as it does for a pressed filter:
  filters differ by tenths of a pixel and binning moves HFR by whole factors,
  so a figure over every filter says more about the night's mix of filters
  than about its focus. A night whose lights carry no filter name, as a
  one-shot-colour camera's do, shows the session's figures. A table of the
  session's filters, in wheel order, lists each one's lights, hours, and
  average and best HFR, one line per filter with a long name cut short; its
  coloured dots are the charts' legend. Pressing a row shows that filter's
  statistics, and pressing it again goes back to the newest light. The table
  folds like the charts, and the fold is remembered per browser.
- **The frame statistics card keeps a long filter name to one line** (#400).
  On the narrowest 320 px column the name is cut short rather than wrapped,
  and hovering shows it whole: a box label that names a filter starts with its
  coloured dot, and the header and the Exposure box keep to one line.
- **The card harness renders each card 320 px wide** (#343), the narrowest
  column a Sections view lays out, and `&width=500` renders at the widest,
  however many scenarios the page lays out side by side (#405).
- **The README is shorter.** Each card has its own section with its type,
  a one-line description and a screenshot, and the blueprints are grouped by
  what they watch. The actions and their fields, the events, the data updates
  and the list of things to know before writing automations are in
  [docs/reference.md](docs/reference.md), along with a table of every card's
  options for YAML. The observatory, weather and autofocus cards are shown
  beside one of their warnings, and the collapsed cards with what they keep
  on screen (#378).
- **The cards' version is defined once**, in `nina-card-config.js`, and a
  unit test holds it to `manifest.json`'s, so a release bumps it in one place
  and CI fails if it is forgotten (#353). Every card registers itself through
  `registerCard()`, which logs the card's version to the browser console.
- **The image panel card keeps one field for whether a frame is on screen** (#356).
  `_shown` holds the frame on screen, and the refresh check and the click
  handler test it against `null`; there is no separate `_hasImage` flag to
  keep in step with it. Behaviour is unchanged.
- **Every card draws its frame from one shared stylesheet** (#352): the
  background, border, corners and font come from the theme the same way on
  all eight. On a page whose theme sets no card background, every card falls
  back to the same dark one, `#1c1c2e`.
- **The image panel, live stack and site camera load a picture the same way**
  (#351), through one shared module, `nina-image.js`, and draw the same
  spinner, overlay, pills and empty state over it. The image panel's overlay
  matches the live stack's: each pill keeps its text on one line, an overlay
  with nothing in it draws no shade, and the target name is the same muted
  white, cut short at 45% of the overlay's width.
- **Every open dashboard showing a frame costs N.I.N.A. one render of it**
  (#350). The image proxy rounds a card's width up to the next of a few fixed
  widths, keeps each rig's recent renders in memory, keyed on the frame's
  date or the live stack's last update, and lets requests that arrive while
  a render is on its way share it. A render that fails is asked for again.
  A request for a frame by age alone, with no date, is rendered every time.
  The browser caches nothing.

### Removed

- **The cards' `prefix` option** (#349). Every card finds its entities in the
  registry, the guider switch included, whatever the instance or its entities
  are named. With more than one N.I.N.A. instance set up, a card with no
  `device_id` shows no rig's readings and says "Choose an N.I.N.A. instance"
  until one is picked under *N.I.N.A. instance* in its settings. A `prefix:`
  saved in a card's config is ignored.
- **The guiding alert only notifies and runs no autofocus** (#403). An
  autofocus outside the sequencer shares the camera with the running sequence,
  and under patchy cloud it fails anyway. The `run_autofocus` and `nina_rig`
  inputs are withdrawn, and an automation that set them still loads. An
  existing guiding alert takes the new default for every input it left alone.
  If `rms_threshold` (*Fixed danger limit*) was never set, the danger limit
  follows the imaging scale, and an untouched *Danger after* becomes 5
  minutes. Such an automation gets no RMS alerts while its guider reports no
  pixel scale; set *Fixed danger limit* to keep them. If it was set, even to
  2.0, it stays a fixed danger limit, with the early warning at 75% of it. Both
  gain the early warning and the star-loss alert.
- **The session startup, session shutdown and unsafe conditions abort
  blueprints are no longer shipped** (#382). Starting a night, ending it and closing
  up for unsafe conditions are best left to N.I.N.A.'s sequencer and its dome
  settings, which react to the safety monitor without depending on Home
  Assistant; the integration's blueprints only notify. A copy already
  installed stays where it is, so an automation built on one keeps running,
  but it gets no further fixes. A repair names each automation still using
  one, and clears once none does.

### Fixed

- **The observatory, weather, frame statistics and autofocus cards redraw in
  the card editor's preview as soon as an option changes** (#349), rather than
  at the next state change anywhere in Home Assistant.
- **The autofocus card calls a run better or worse only when the change
  clears the sweep's noise** (#342). The best measured HFR is the lowest of
  the sweep's points, and on a run that started in focus it differs from the
  starting HFR by a few hundredths either way by chance. The Best measured box
  compares the two only when they differ by more than the sweep's median error
  bar, and reads "Start 1.52 · within noise" otherwise, or only the start when
  the sweep has no error bars.
- **The image panel and live stack show a short target name in full beside a
  full row of pills** (#409). At 320 px, the overlay's pills wrap onto a
  second line before the target name gives way, so a light with filter, HFR,
  stars and RMS pills reads "NGC 281", not "NGC …". A long name still ends in
  an ellipsis at 45% of the row.
- **The folded observatory card flags a camera or mount whose state reads
  `unknown` mid-sequence, as its equipment chip does** (#396). A row with no
  reading, `unknown` or `unavailable`, puts "Camera disconnected" or "Mount
  disconnected" on the folded card and the danger cue on the section's
  heading. A disabled entity is never a fault. The Mount chip, its heading and
  the fault line all read the mount's park row, so disabling its right
  ascension sensor leaves the chip connected.
- **The frame statistics card's ADU chart plots each light's median ADU, the
  sky background** (#344). The mean is pulled up by stars, hot pixels and
  bright cores and moves with star count, so passing cirrus, which dims the
  stars as it brightens the sky, can leave it flat while the median rises. The
  chart is headed "Median ADU (sky background)", and a light without a median
  is left out of it rather than drawn at its mean. Each light in
  `recent_lights` on `sensor.<instance>_last_image_hfr` carries its `median`.
- **Every card reads its numeric options the same way** (#328). A number
  given as text counts, a number outside the option's range is taken as the
  nearest end of it, and an empty value or one that is not a number is the
  default, as [docs/reference.md](docs/reference.md#card-options) says. The
  image panel's main frame loads at any `quality` rather than showing "No
  image captured yet" outside 1 to 100, and its `strip_count` stays within 1
  to 20 rather than dropping the oldest frames below 1. Out of range, the live
  stack's `quality` and the site camera's `refresh_interval` take the nearest
  end of 1 to 100 and 2 to 3600, the autofocus card's `temperature_delta` of
  0.1 to 10, and the weather card's limits of the ranges its editor offers. A
  `temperature_delta` of 0 or less uses the sequence's trigger, as an empty
  one does. A sky map `latitude` left empty projects the star field from
  N.I.N.A.'s site, then Home Assistant's location, rather than the equator,
  and so does one outside -90 to 90.
- **The weather card grades wind gusts** (#341), against the new `gust_warn`
  and `gust_danger` options, 10 and 15 m/s by default, which the visual
  editor offers beside the wind limits. Each wind row is coloured by its own
  grade, and the Wind heading, the wind rose's arrow and a folded card's
  banner take the worse of the speed's and the gust's, so a modest mean with
  strong gusts is flagged. A station with no gust reading
  is graded by its speed alone.
- **The sky map, autofocus and frame statistics cards tell a lost link to
  N.I.N.A. from a mount that is off or a rig with nothing to report** (#329).
  As the other cards do, they dim their last readings from the first missed
  poll and keep showing them after the entities go `unavailable`, for as long
  as the page stays open, under "N.I.N.A. not answering" or "N.I.N.A.
  unreachable". The sky map keeps the scope's last pointing and the star
  field, the autofocus card the last run and any banner saying it was
  rejected, and the frame statistics card its session totals beside the
  charts. A page opened during the outage reads "N.I.N.A. unreachable" rather
  than "Mount disconnected" or "No autofocus run reported yet".
- **The README names the site camera card as the exception** where it
  generalises about the cards: it has no N.I.N.A. instance field, and it
  collapses only as a whole (#357).
- **The card harness's before-and-after recipe runs.** It extracts the old
  commit's whole `www/` with `git archive`, so the old card imports its own
  shared modules rather than dying with `ERR_MODULE_NOT_FOUND` (#358).
- **The weather card's Temperature, Dew Point, Rain rate, Sky temp, Cloud
  cover and Seeing icons draw as colour emoji on every device**, as do its dew
  alert's ⚠️ and the observatory card's Warm Camera 🌡️. Each carries the
  emoji variation selector its character needs; without it, a browser whose
  text fonts lack 🌡, 🌫, 🌧 or 👁 shows an empty box (#377).
- **The autofocus card takes whether a run measured HFR from the
  integration** rather than keeping its own list of methods, so the two cannot
  disagree (#334). `sensor.<instance>_focuser_last_autofocus` carries an
  `is_hfr` attribute, true for a `STARHFR` run; a method value the
  integration does not recognise is charted as a score sought at its maximum,
  never as HFR in pixels beside HFR readings left `unknown`.
- **The sky map paints only when what it shows changes** (#338): when the
  mount reports, the card is unfolded or its options change, rather than at the
  display's frame rate for as long as it is on a dashboard. The meridian's
  flip warning pulses at about ten frames a second while it shows, and not at
  all on a folded, detached or hidden card. Where the viewer asks for reduced
  motion it holds steady.
- **The sky map's Milky Way is the galactic equator** (#346), projected from
  the mount's sidereal time and the site latitude as the stars are, so it
  turns with them through the night and passes through Cygnus, Cassiopeia,
  Auriga, Gemini and Monoceros beside Orion, and the tail of Scorpius into
  Sagittarius where they are up. It is wider and brighter across the galactic
  centre, is cut along the horizon, and is drawn only while the mount reports
  a sidereal time, like the stars.
- **The cards' charts read a theme's text colour in any CSS colour syntax.**
  A theme whose `--primary-text-color` is written as `color-mix()`,
  `oklch()`, `lab()` or `color()` draws the ADU range, autofocus curve,
  sparklines and wind rose in its own text colour, and a dark theme keeps the
  cards' pale accents, rather than near-black ink on a dark card (#335).
- **The autofocus, frame statistics, image panel, observatory, weather and
  sky map cards tint in the light theme's darker accents** (#336). Their
  header washes, badges, alert boxes, status borders and buttons mix the
  card's accent variables, as the live stack and site camera do, so a light
  theme draws them in the same darker blue, teal, orange, red and green as the
  text they frame; a dark theme draws them unchanged. The unit suite fails a
  card that spells an accent as an `rgb()` or `rgba()` literal, outside the
  sky map's drawing of its sky.
- **The frame statistics card's exposure box shows a sub-second or
  fractional exposure as it was taken** (#333), to three significant figures:
  a 0.5 s light reads `0.5`, a 2.5 s one `2.5` and a 600 s one `600`.
- **The weather and frame statistics cards redraw only when something they
  show changes** (#337). A state change elsewhere in Home Assistant leaves
  them as they are, so the UNSAFE banner pulses without stuttering, a hovered
  chip stays highlighted, text can be selected, and a wall tablet stops
  repainting unchanged charts. A change they do show is applied in place, and
  the frame statistics charts redraw when the card is resized.
- **The autofocus card's "ago" text keeps time** (#331). The run's age in the
  subtitle, and in a hung run's banner, is rewritten every 30 seconds while
  the card is on screen, and at once when a dashboard shows it again, however
  long the rig has reported nothing new.
- **The cards agree on what a reading means and how long ago something
  was** (#354). The cards read their rows through one set of helpers, which
  count a device reading `unknown` as not connected, as they do one reading
  `unavailable`: the image panel's badge reads Disconnected for a camera
  whose state is `unknown`, as the observatory and sky map do. Every age is in
  whole units counted down, the autofocus card's included: "just now",
  "40 min ago", "1 h 30 min ago", "4 d ago".
- **The cards run the installed release on the first load after an upgrade**
  where Home Assistant is opened over HTTPS, whose service worker answers from
  its own cache first whatever the cache headers say (#327). Each card and the
  modules it imports are served under the integration's version,
  `/nina_astrophotography_static/<version>/`, and the dashboard resources the
  integration registered move to it on start. Resources managed in YAML at the
  unversioned URL keep working, but can still run the previous release on the
  first load after an upgrade; a refresh picks up the new one.
- **The image panel, live stack and sky map cards apply an option changed
  after they have rendered**, as the card editor's preview does on every edit
  (#330). Turning the ADU range, the recent frames strip or start/stop on or
  off shows or hides it at once. A new strip length redraws the strip, a new
  JPEG quality or stretch fetches the frame or stack on screen again, and the
  stretch the thumbnails too, and a stack picked on the live stack stays
  picked. A new map size resizes the sky map's canvas rather than drawing the
  new size onto the old one, a shorter trail drops its oldest positions, and
  another rig's mount starts a fresh trail. Readings held through a lost link
  stay held through any edit but a change of rig.
- **The image panel colours a light's HFR against the lights before it, and
  the same way in the overlay and the stats row** (#339), never against a
  fixed number of pixels, so a long focal length and a short refractor are
  graded alike. A light is green up to 5% above the median HFR of up to ten
  lights before it of the same target, filter and exposure, unless it found
  under half their stars. It is amber more than 15% above that median, or
  more than 25% above the first three lights of the run, which catches focus
  drifting slowly. It is uncoloured between those, and until three such
  lights have been taken. Hovering the HFR says what it was held against.
- **The observatory card's filter and the weather card's station name print
  exactly as the rig reports them** (#326). A filter named in the profile, or
  a weather driver's own name, that holds `<`, `>`, `&` or `"` reads as typed,
  and markup in either shows as text rather than running in the dashboard.
- **The sky map shows the ordinary pointer over the map** (#355), which
  answers neither a click nor a hover. The trail length's editor help and
  `docs/reference.md` say the trail gains a point per change in position: a
  parked or stopped mount adds none, and nor does one below the horizon.

## [2.11.0] - 2026-12-04

### Added

- **Pressing a filter's chip on the frame statistics card shows that filter's
  statistics.** Its newest light fills the last HFR, stars and exposure boxes,
  the HFR trend and every graph's scale follow that light's run, and the
  session box reads the filter's average and best HFR, light count and hours.
  The exposure box names the light's target, and the time it was taken when
  it is not the newest light; a filter with no light among the recent lights
  shows its session totals and dashes. Pressing the chip again goes back to
  the newest light. The pick is not remembered, so a reload shows the newest
  light (#361).
- **Each row of `by_filter` and `by_target` on
  `sensor.<instance>_session_avg_hfr` carries `hfr_best`**, the lowest HFR
  among that group's lights (#361).
- **A Flat Panel Lit With Cover Open blueprint** (#360) notifies when the flat panel
  reads lit with its cover open or part-way for 20 seconds, which you can
  change, shining into the observatory. Home Assistant already refuses to
  light an uncovered panel; this catches N.I.N.A., the driver, or someone at
  the rig doing it. A panel with no cover, or a cover reading unknown or in
  error, never alerts.

## [2.10.0] - 2026-12-04

### Added

- **The frame statistics card's HFR, star count and mean ADU graphs print the
  high and low of their line** on the left (#271), each level with its own
  value, and the newest light's value on the right: HFR to two decimals, stars
  and ADU as whole numbers, and ADU to one decimal from a camera whose counts
  are too small for whole numbers to tell apart. A newest light that measured
  nothing reads `—`. The line is the newest run the graph is scaled to, or
  the whole night while that run has fewer than two readings.
- **An autofocus in progress is shown.**
  `binary_sensor.<instance>_focuser_autofocus_running` is `on` from the
  start of an autofocus run to its finish, with its start as `started_at`.
  The observatory card's header reads `Autofocus` and its session banner
  `Running autofocus`, where it would read `Imaging`. The image panel reads
  `Autofocus…` in place of the countdown it would show for each of the run's
  exposures, a few seconds each (#324).

### Fixed

- **`imaging` stays on between subs longer than five minutes**, holding for
  two minutes after the camera was last seen exposing. It turned off for about
  15 seconds at the end of every such sub, between the end of the exposure and
  the frame's save, so the observatory card's banner flickered to
  `Running, not imaging` and an automation on `imaging` turning off saw one
  false edge per sub (#315).
- **The stall alert's quiet clock starts when a wait ends**, as it does when
  the sun sets or conditions turn safe. The first sub after a long Target
  Scheduler or Wait for Time wait can still be exposing when the 15-minute
  settle runs out, and a clock counted from the sequence's start raised
  `No frames in the … minutes since the sequence started` on that tick,
  followed a minute later by `imaging resumed`. A rig that stalls after a wait
  is reported once the quiet thresholds have passed since the wait's end
  (#317).
- **`autofocus_failed` judges a run by whether N.I.N.A. accepted it**, which
  only the `AUTOFOCUS-FINISHED` event says (#221). A run that wrote a report
  but never got that event reads `rejected`, including one rejected on a
  check its report doesn't carry: a Hocus Focus fit judged on χ², too few
  stars, or a final HFR worse than where it started. An accepted run stays
  `off` whatever its R², and the autofocus card marks its fit accepted. A
  rejected run stays `rejected` rather than turning `hung`, and
  `autofocus_timeout` fires only for a run that wrote no report.
- **A run is over once its focus points stop**: five minutes after the last,
  or three of the run's own longest gaps between them where its exposures are
  long. A slow run, or one N.I.N.A. retries, is still running past ten
  minutes, and a failed attempt that is then retried is not reported.
  `AutoFocusTimeoutSeconds` is not read: N.I.N.A. never applies it, and its
  own autofocus has no run timeout.
- **While the event connection is down, and after N.I.N.A. restarts,** the
  report's R² and focus range judge a run reported in that time alone. A
  verdict reached before the connection dropped stands, and a failed replay
  of the missed events is retried once a minute rather than on every poll.
- **`switch.guider` reads off once a stop N.I.N.A. did not make has held**
  (#314). A stop that interrupts a guide exposure leaves N.I.N.A. reporting
  `LostLock` until PHD2 next loops or guides, and only a stop N.I.N.A. makes
  raises `GUIDER-STOP`. Through looping stopped by hand, PHD2's own Stop or a
  guide camera lost mid-guide, the switch read on, for a whole day where
  looping was stopped by hand, and the observatory card warned "Guide star
  lost". A `LostLock` that holds for ten minutes with no `GUIDER-START` reads
  off. The ten minutes begin again when an autofocus run ends, and after a gap
  of more than a minute between polls or a Home Assistant restart. A star lost
  to cloud for longer reads off too, so the card names a `LostLock` the switch
  reads off "Guide star lost, or guiding stopped", and a tap on the switch
  under cloud that has not cleared leaves PHD2 looping with no star.
- **The observatory card keeps timing guiding stopped when the guider switch
  turns off partway through.** Only the switch turning on, a restart, starts
  the not-guiding stretch again.
- **Turning `switch.guider` off is refused while PHD2 loops, holds a
  selected star or is paused on N.I.N.A. 3.2.0 or earlier** (#319). Those
  builds send PHD2 no stop in those states but answer that they did, so the
  switch stayed on with no error. The error says to press Stop in PHD2. The
  `guider_stop` action sends the stop and logs a warning, without raising,
  so a shutdown automation still goes on to park and close. N.I.N.A. 3.2.1 and the 3.3 nightlies from
  3.3.0.1005 pass the stop on, and are not refused; nor is a
  guider other than PHD2. N.I.N.A.'s version is read again when it
  restarts, so an update takes effect without reloading the integration, and
  the hub device's version follows it.

## [2.9.0] - 2026-11-24

### Added

- **The observatory card counts down a sequence wait** (#310). While the
  sequence waits, the header reads `Waiting · 20:41` and the session banner
  says what it waits for and until when, in the browser's time zone:
  `Waiting for next target · until 21:05` for Target Scheduler, or Wait for
  Time. A Wait for Time Span counts down to the latest it can end,
  `Waiting · ≤ 4:00`, since the sequence is read only every few minutes while
  nothing is imaging.
- **A wait for an altitude has an end** (#309): Wait for Altitude, Wait if
  Sun Altitude, Wait if Moon Altitude and Wait until Above horizon publish
  the time N.I.N.A. expects them to end on `sensor.<instance>_wait_ends_at`
  and the `ends_at` attribute of `binary_sensor.<instance>_sequence_waiting`.
  It is N.I.N.A.'s estimate, shown to the minute, so the observatory card
  counts it down in minutes and marks it approximate: `Waiting · ≈ 24 min`,
  and `Waiting for an altitude · until about 20:22`. A wait that runs past
  its estimate still reads as waiting, keeping that end, until an hour past
  it or twelve hours after it began, whichever is later. One N.I.N.A. cannot
  place (`--`) has no end, and none has an end until the mount has connected
  since Home Assistant started. The estimate carries no date, so a wait first
  seen more than six hours past it, or expected 18 to 24 hours ahead, is
  misread; the reference says how.
- **The guider not guiding blueprint** (#311) notifies when a light begun
  after guiding stopped is saved, once the guider has not guided for three
  minutes: the guide star lost,
  PHD2 looping, paused or calibrating, or guiding stopped, as when the guide
  camera drops out. Not during a meridian flip or a sequence wait, and not for
  an autofocus run or a plate solve, which save no light. The guiding alert
  cannot see this, since guide RMS reads unknown whenever PHD2 is not
  guiding.

### Fixed

- **The observatory card warns of a guider not guiding while lights are
  saved** (#311). Guiding stopped, the guide star lost, or a guider looping,
  paused or calibrating, for three minutes with a light begun since, turns the
  Guider chip orange and reads `Guiding stopped`, `Guide star lost` or
  `Guider looping, not guiding` on a collapsed card. An autofocus run, which
  stops guiding and saves no light, does not warn. The
  Guiding heading names the status, such as `Lost lock` or `Looping`.
- **The observatory card does not warn of guiding stopped during a wait**
  (#310), which stops guiding on purpose: Target Scheduler stops it while it
  waits for its next target, and a collapsed card would show it as a fault.
- **The observatory card shows a dash for the target while Target Scheduler
  waits for its next one** (#310), instead of the target before it, or
  `unknown` before the night's first.

## [2.8.0] - 2026-11-22

### Added

- **`binary_sensor.<instance>_weather_readings_frozen`** (#305) turns `on`
  when every reading of a connected weather source has held exactly the same
  value for an hour on a station, two hours on one of N.I.N.A.'s web sources,
  or fifteen minutes when a daytime sky brightness is still reported after
  dusk. A station, feed or driver that stops updating looks like this:
  N.I.N.A. keeps reporting it connected, and every channel stays available at
  its last value. Its `frozen_since` attribute is the first poll that read
  those values. The weather card shows the freeze in place of a safe verdict,
  with what to do about it, and dims the readings. Both the station and the
  web source windows are options, under **Configure**.
- **The weather readings frozen blueprint** (#305) notifies when the sensor
  turns on.
- **The unsafe conditions abort holds its resume while the weather readings are
  frozen** (#305), and says so, once you pick the sensor in its new optional
  input: a safety monitor fed by a frozen station reads safe whatever the sky.
- **The imaging stall alert is not muted by an unsafe verdict over frozen
  weather readings** (#305), once you pick the sensor in its new optional
  input, and names the freeze in its detail.

### Changed

- **The frame statistics card's HFR chart is scaled to the newest run**
  (#173), as the star count and mean ADU charts are, with the rest of the
  night faded behind it, and its dashed line is the run's average, labelled
  `run avg` and drawn from the run's first light. HFR is in pixels, so
  luminance at 1×1 and colour at 2×2 sit roughly a factor of two apart: a
  chart scaled to both would flatten each, with the night's average between
  them. The newest run is also keyed on gain and offset, which move the mean
  ADU, so a plan that switches gain within one filter does not read as a
  trend; on a night that changes gain the trend box names the run's, and a
  change of gain or offset is marked on the charts as a new target or
  exposure is. `recent_lights` on `sensor.<instance>_last_image_hfr` carries
  each light's `gain` and `offset`. N.I.N.A. reports no binning per frame, so
  a change of binning within one filter is not told apart.

### Fixed

- **The weather card prints sky brightness to three significant figures**
  (#117), keeping the whole part and dropping trailing zeros: `0 lx` and
  `5692 lx` from a station that measures whole lux, `0.00123 lx` from one that
  resolves a dark sky. A display precision set on the entity takes precedence.

## [2.7.0] - 2026-11-15

### Added

- **`rotator_move` and `rotator_move_mechanical` actions** (#267) turn the
  rotator to a sky position angle or to a mechanical angle. A mechanical angle
  outside the half or quarter range set in N.I.N.A.'s profile is refused, as N.I.N.A.
  would turn to another angle instead, and a sky angle is refused until a
  plate solve syncs the rotator, as N.I.N.A. would leave the rotator where it
  is. `number.<instance>_rotator_position` and
  `_rotator_mechanical_position` refuse the same moves.
- **Flat panel control and monitoring** (#268, #269, #288, #289, #294):
  - **Actions:** `flat_panel_set_cover` opens or closes the cover,
    `flat_panel_set_light` switches the light, at an optional `brightness`,
    and `flat_panel_set_brightness` sets a `level`. Levels are in the panel's
    own units and held to the range it reports. The light comes on at the
    brightness given, else at the level it is already lit at, else at its
    dimmest, and is lit as `light.<instance>_flat_panel_light` is: the
    brightness alone first, then a light-on only if the panel reports that
    level and still reads off. Switching on or setting a level on a panel
    reporting no range is refused, since N.I.N.A. could light it at full
    output, and a panel reporting no cover or no light has that action
    refused. On a panel with a cover, lighting it is refused unless the cover
    reads `Closed`, and opening the cover is refused while it is lit. Closing
    the cover while a sequence runs, which blanks every light after it, is
    refused unless the call sets `force: true`.
  - **The observatory card shows the flat panel:** a Flat Panel chip and a
    section with the cover, the light and the brightness in the panel's own
    units, and Open or Close Flat Cover under Controls, each asking for
    confirmation. A cover at rest offers the one button that moves it, and
    the button pressed stays, greyed out, until the cover arrives. A cover
    stuck, in error or not read offers both. Open is greyed out while the
    panel is lit, and a close confirmed over a running sequence is forced.
  - **A cover stuck part-way is a fault.** N.I.N.A. reports a cover still
    moving and one stuck the same way, and some drivers never turn a stuck
    cover into an error. Part-way for longer than the observatory card's
    `cover_stuck_after` option (20–600 seconds, default 60), or in error, the
    cover turns the Flat Panel chip red and stays on a collapsed card. The
    **Flat cover fault** blueprint notifies when the cover stays part-way past
    its own threshold, or reports an error; its **Only after a move** option
    quiets a driver that reads part-way while idle. A cover stuck part-way can
    vignette or block lights, or spoil flats.
  - **A warning for light frames taken behind the closed cover:**
    `binary_sensor.<instance>_flat_panel_light_frames_behind_closed_cover`
    turns `on` when the newest frame is a light exposed after the cover was
    seen closed. Flats and darks behind the cover, and a cover closed after
    the night's last light, leave it `off`. The observatory card turns the
    Flat Panel chip red and keeps the warning on a collapsed card, and the
    **Flat cover closed on lights** blueprint sends a notification.
  - **Both alerts hold through a panel disconnect.** A sequence that
    disconnects the panel once its cover has moved leaves the warning holding
    until N.I.N.A. reports the cover opened, and the cover state holding a
    part-way or error reading until N.I.N.A. reports a finished move, so a
    cover that jams on the way still alerts, and the observatory card keeps
    the red Flat Panel chip, marked disconnected. What is held is forgotten
    when Home Assistant restarts.
  - **The Flat panel left lit blueprint** notifies when the panel's light has
    been on for 30 minutes (adjustable) with no flat saved, after an aborted
    flat run or a panel switched on and forgotten.
- **The image panel has a Lights only button** beside the recent frames (#270). It
  limits the main image and the strip to lights, so the last sub stays on
  screen through a flat run of any length. The card's `lights_only` option
  sets it, and a browser that presses the button away from that setting
  remembers its own choice per rig. A card with `show_strip` off has no
  button, and follows the option alone. `sensor.<instance>_last_image_mean_adu`'s
  `recent_frames` also holds the 20 newest lights however many frames
  followed them, and gives every entry its `age`.
- **`custom:nina-site-camera-card`** shows a pier, all-sky or observatory
  camera in the same frame as the other cards (#264), from any camera or image
  entities. Two or more get chips to choose between them, a tap opens the
  entity's more-info dialog, and a camera's `url` shows as an **Open** link.

### Changed

- **The integration installs and updates its blueprints** (#256). They ship
  inside `custom_components/nina_astrophotography/blueprints/`, and each start
  of Home Assistant writes any that differ to
  `config/blueprints/automation/nina_astrophotography/` and reloads the
  automations, so every automation built from one runs the installed release's
  version. That folder belongs to the integration: an edit there is
  overwritten, and **Take control** on an automation is how to customise one.
  A copy imported from GitHub is never updated, so an automation still using
  one raises a repair that says how to move it onto the installed copy, then
  restart before deleting the old one. A
  released input is never removed or renamed, and a new one comes with a
  default. The blueprints carry no `source_url`, so Home Assistant offers no
  **Re-import**, and there is no `just deploy-blueprints`.
- **The weather card leaves out the dew alert while the safety monitor reads
  unsafe** (#295), or last read unsafe before N.I.N.A. stopped answering: the
  safety banner already calls for closing up. The Dew Point cell keeps its
  warning colour.
- **The observatory card shows both rotator angles out of the box** (#266).
  `number.<instance>_rotator_mechanical_position` ships enabled, as a control
  beside the sky position, and `binary_sensor.<instance>_rotator_synced` is a
  sensor rather than a diagnostic. An upgraded install has both rows enabled
  for it, unless you disabled them yourself.
- **The README's dashboard and card samples are current**, taken from a live
  rig, and the gallery gains the site camera card.
- **The card harness logs each image a card asks for** (#264) and each
  action it calls, and `Rig.add` gives a scenario a row from another
  integration.
- **A release's notes credit its contributors.** The GitHub release carries
  the CHANGELOG section, then a *Contributors* section thanking everyone
  outside the maintainers whose pull request, review or issue shaped it, and
  GitHub's compare link to the previous release.
- **The test VM's stable channel installs Advanced API 2.2.15.3** (#276), and the
  AMD64 ASTAP pin matches the archive SourceForge serves.
- **CI runs the current major of each action** (#275) — checkout v7, setup-uv
  v10.3.3, upload-artifact v7, download-artifact v8 — and the Lovelace
  module tests under Node 26, the active LTS.
- **The development tooling and test libraries are current** (#272): ruff 0.17.5,
  datamodel-code-generator 0.84.0 — the newest that resolves beside the
  pydantic Home Assistant pins — pre-commit 4.7.0, and the test suite's
  Home Assistant 2026.9.4 with the rest of the lock at the newest its pins
  allow.
- **The Home Assistant suite and pyright run against Home Assistant
  2026.10.4** (#273), whose core validates with probatio in voluptuous's place.
  `nina-units.js` converts `atm`, the pressure unit that release offers.
- **The fake rig's disconnected flat panel is the captured one** (#282), from
  `imaging_guiding`, which reports no on/off or cover support and a
  `MaxBrightness` of 0. The camera, safety monitor and switch hub are the
  three derived down-blocks, as `tests/scenarios/README.md` says.

### Fixed

- **The observatory card's buttons hold still after a press** (#294). An
  update changes only what changed on the card, so the button under the
  pointer is kept rather than replaced and faded back into its hover colour.
- **The flat panel's light, brightness, cover and cover state** (#283,
  #284, #285, #289, #290):
  - **`light.<instance>_flat_panel_light` comes on at the brightness asked
    for, never at full output.** N.I.N.A. runs a brightness and a light-on
    concurrently, and a light-on that runs first lights an ASCOM or Alpaca
    panel at `MaxBrightness` the first time after N.I.N.A. connects it. So the
    light sends the brightness alone and waits for the panel to report it,
    within one Home Assistant step: an ASCOM or Alpaca panel is lit by it, and
    a native one is switched on after it. A panel that does not report it
    within 30 seconds is refused, with the level it reports if it is lit at
    another. Every level also scales to at least one step above the panel's
    minimum, so a panel whose range is under 128, such as N.I.N.A.'s simulator
    panel at 0–100, comes on dim: the minimum leaves an ASCOM panel dark, and
    the light-on after it lights the panel at `MaxBrightness`.
  - **The panel stays dark behind an open cover.** On a panel with a cover,
    the light refuses to come on, and
    `number.<instance>_flat_panel_brightness` refuses a level above the
    minimum, unless the cover reads `Closed`: a lit panel with its cover open
    shines at the sky and across the site. `switch.<instance>_flat_panel_cover`
    refuses to open while the panel is lit. The brightness number is a box
    rather than a slider, so a stray drag cannot light the panel.
  - **`number.<instance>_flat_panel_brightness` is unavailable on a panel
    reporting no brightness range**, such as a cover-only panel, rather than
    offering Home Assistant's default 0–100 slider and refusing every value.
    `number.<instance>_camera_usb_limit` does the same on a camera reporting
    no USB limit range. As for any unavailable entity, Home Assistant skips a
    `number.set_value` on it rather than raising an error.
  - **`sensor.<instance>_flat_panel_cover_state` reads `NotPresent` on a
    panel that reports it cannot open or close a cover**, whatever cover
    state its driver reports, so a panel with no cover never reads as stuck
    part-way.
  - **The reference says what `number.<instance>_flat_panel_brightness` does
    to the panel's light.** The number sends only the brightness, but
    N.I.N.A.'s ASCOM driver sets one by switching the calibrator on at it, so
    an ASCOM or Alpaca panel lights at any level above 0 and goes dark at 0.
    A panel on one of N.I.N.A.'s native drivers, such as Alnitak's or
    Pegasus's, keeps its light as it is. The reference also says when an ASCOM
    or Alpaca panel's next bare light-on, N.I.N.A.'s own toggle included,
    comes on at full brightness. `light.<instance>_flat_panel_light` turns any
    panel on or off.
- **The observatory card shows the last frame's mean ADU as a whole number**,
  as the latest image card does, rather than every decimal the sensor holds.
- **A screen reader reaches the live stack card's Start/Stop as a control of
  its own** (#262). The button sits beside the header that collapses the
  card, not inside it, and stays in place on a collapsed card.

## [2.6.0] - 2026-11-12

### Added

- **`sensor.<instance>_camera_exposure_end`** is when the sub being exposed
  finishes (#258), and `unknown` while the camera is idle. The image panel's
  header counts down to it each second (`Exposing · 5:59 left`), and the bar
  over the image fills as the sub runs.
- **The observatory card shows the rotator's sky angle** (#239) once a plate
  solve syncs the rotator, and its mechanical angle once
  `number.<instance>_rotator_mechanical_position` is enabled.
- **The cards collapse from the dashboard**, with no dashboard edit (#259). Tap or
  click a card's header to collapse the card, or a section's heading, such as
  the image panel's ADU range or the weather card's Wind, to collapse that
  section; Enter and Space do the same from the keyboard. The sky map
  collapses only as a whole. Each browser remembers what it collapsed.
  - A collapsed card says so under its header, and a collapsed heading shows
    a coloured dot while what it hides is in a warning or danger state.
  - A collapsed weather card keeps its safety status and dew alert.
  - A collapsed observatory card keeps a lost or unresponsive link, a
    meridian flip, a dome shutter error, and, during a sequence, a camera or
    mount disconnected or guiding stopped. It keeps Stop Sequence, Park and
    Close Dome wherever each applies, as does a collapsed Controls section.
  - A collapsed autofocus card keeps a failed run's warning.
  - A collapsed section draws nothing. A collapsed image panel asks N.I.N.A.
    for no frames, and on expanding loads only a frame saved meanwhile.
- **A live stack card, `custom:nina-livestack-card`** (#261). It shows the
  Livestack plugin's stacks for the session. Chips pick the target and filter
  and show each stack's frame count, or its red, green and blue counts for a
  colour stack. The card follows whichever stack updated last unless you pick
  one, starts and stops stacking, and opens a stack full screen to zoom and
  pan. It reloads the stack on screen only when that stack updates, and at the
  width it is drawn. It collapses from its header as the other cards do,
  keeping its status and Start/Stop, and asks for no stack while collapsed.
- **`image.<instance>_livestack` lists every stack updated this session**
  (#261), in a `stacks` attribute, with each stack's frame count and update
  time. The stack images are served to dashboards through Home Assistant, at
  `/api/nina_astrophotography/livestack/{entity_id}`.

### Changed

- **The waiting sensor is named *Sequence waiting*** (#255). A fresh install
  creates `binary_sensor.<instance>_sequence_waiting`, and an existing install
  keeps `binary_sensor.<instance>_scheduler_waiting`. The imaging stall
  alert's input is labelled *Sequence waiting* and keeps its key, `scheduler_waiting`,
  so an automation built from it needs no change.
- **`binary_sensor.<instance>_rotator_synced` ships enabled** (#239). On an
  upgraded install, enable it.

### Fixed

- **A wait instruction of the sequence's own counts as waiting** (#255).
  The waiting sensor turns on for a Wait for Time, a Wait for Time Span or a
  wait for an altitude that the sequence is running, as well as for Target
  Scheduler's waits, and `sensor.<instance>_wait_ends_at` carries a Wait for
  Time's end. Its attributes name the wait's kind, start, end and span, and
  keep the last ten that ended. A wait still shown running past the point it
  can have ended is over.
- **The imaging stall alert stays quiet while a sequence waits for dusk, and
  alerts on a retry loop** (#255). A Wait for Time Span shorter than the quiet
  period neither mutes it nor restarts its settle period, which runs from the
  end of the latest longer wait.
- **The card harness's `rotator_mechanical` dump names the waiting sensor
  *Sequence waiting***, as every other dump does, so the suite's dump check
  passes on `main` (#260).

## [2.5.1] - 2026-11-08

### Added

- **The integration names its category in the Marketplace** (#250):
  `computers_network`. `hacs.json` carries only the keys the
  Marketplace reads, `name` and `homeassistant`.

### Changed

- **The README covers installing from Home Assistant's Marketplace**, with a
  link that adds the repository (#249). It documents every setup field and
  option, each action's fields with their defaults and ranges, how data
  updates and how to poll at another cadence, the known limitations, and the
  order to remove the integration in. It states the license as
  GPL-3.0-or-later. The upgrade guide covers the sky brightness sensor's
  long-term statistics.
- **The quality-scale register matches Home Assistant's current rules**
  (#244). `dependency-transparency` is exempt, since the integration has no
  external dependencies. `reauthentication-flow`'s exemption holds for the
  supported 2.2.x Advanced API plugin. The design doc's §10 lists the same
  rules as `quality_scale.yaml`, and `CLAUDE.md` and the contributor docs
  match the code they describe.
- **N.I.N.A. is polled every 10 seconds, and the poll interval is not a
  setting** (#232), so saving **Configure** cannot reset one. An interval an
  entry was set up or configured with is dropped when Home Assistant starts.
  For another cadence, turn off **Enable polling for changes** in the
  integration entry's system options and call `homeassistant.update_entity`
  from an automation. An entry added before 2.0 takes its title as its
  instance name at the same time, so renaming the entry afterwards leaves its
  devices' names alone, as for an entry added since.
- **A rig already added is recognised by its host and port, and its entry has
  no unique ID** (#242), since an address is not a stable identity. Hosts are
  compared case-insensitively and without a trailing dot, so `NINA.local.` and
  `nina.local` are the same rig, and a disabled rig added before 2.0 counts
  too. An entry's host is stored in that form, converted for an existing entry
  when Home Assistant starts.
- **Every action picks its rig with a target picker** (#235), filtered to
  this integration: one of its devices or entities, or an area, floor or
  label holding one. A `device_id` sent under `data` binds the same as one
  under `target`, and an untargeted call reaches the only configured rig.

### Fixed

- **A rig that is down logs one line when it goes and one when it returns**
  (#251). Both are at `info`, as are a device's disconnection and
  reconnection. The event socket logs its reconnect attempts at `debug`, so a
  rig PC switched off for the day does not fill the log with retries. An
  unexpected socket error logs its traceback once per outage, at `warning`.
  A socket that stays down for two minutes while the rig answers polls logs
  one `warning` naming the host, since entities then update only by polling,
  and one `info` when it reconnects.
- **The entity reference matches the integration** (#240): a dome adds up to
  eleven entities, the per-device table lists the meridian flip, dome
  synchronized, reachable and site entities, and the disabled-by-default list
  is complete.
  It covers which dome entities a driver's capabilities give, the shutter's
  states and interlock attributes, `image.<instance>_livestack`, the switch
  device's channel entity ids, and `last_autofocus`'s `autofocuser` and
  `star_detector`. `autofocus_failed` ignores a report older than the session
  start, and its `reason` is `null` when nothing failed. The 2.0 renames list
  gives the `out_of_range` reason, `refocus_temperature_delta`, each fit's
  `hyperbola`, `gaussian` and `judged`, and each minimum's `used`, and an
  untargeted action resolves against configured entries, not loaded ones.
- **`sensor.<instance>_focuser_autofocus_duration` is documented as the
  whole run's duration** (#234). N.I.N.A. and Hocus Focus both time a run
  from its start, so a retried run's duration includes its failed attempts,
  while the curve and focus position in the report are the last attempt's.
- **`nina_websocket_connected` and `nina_websocket_disconnected` say which rig
  they came from** (#236): both carry `instance` and `entry_id`, as every
  other `nina_*` event does, so an automation with two rigs can tell which one
  lost or regained its event connection.
- **Home Assistant shows the integration's icon** on the integrations page,
  the add-integration dialog and the device pages (#230). The icon and logo
  ship in the integration's own `brand/` directory, which HACS validates.
- **The cards load after an upgrade** (#253). Their files are served with
  `Cache-Control: no-cache`, so the browser checks each one for changes
  rather than running a new card with an old cached module, which shows as
  "Custom element doesn't exist".
- **A card removed in an upgrade takes its dashboard resource with it** (#253).
  The integration deletes the resource at startup, so dashboards don't request
  a file that is gone. With YAML-managed resources, a warning names the ones
  to remove.
- **The action editor shows each action's whole text** (#247): the ramp
  time's profile default, the sequence name's lack of an extension, and the
  rest of what `services.yaml` documents. A unit test holds the translations
  to `services.yaml`, field for field.
- **An action value outside its range is refused before it reaches N.I.N.A.**
  (#231), which would clamp it silently and report success.
  `camera_capture`'s `duration` is held to the camera's own maximum, with 0
  allowed for a bias frame, and its `gain` to the camera's own range and to 1
  or more, since the API applies no gain below 1.
  `filterwheel_change_filter`'s `filter_index` must be a slot the wheel
  reports. `camera_cool`'s `temperature` is −50 to 50 °C, and `minutes` on
  `camera_cool` and `camera_warm`, and `focuser_move`'s `position`, are 0 or
  more. A device that is disconnected or reports no range leaves the value to
  N.I.N.A.
- **The README's `nina_image_save` example works on flat, dark and bias
  frames** (#249), whose `hfr` is `null`.

---

## [2.5.0] - 2026-11-08

### Added

- **A weather source without a dew point gets one from temperature and
  humidity** (#218). `sensor.<instance>_weather_dew_point` is computed with
  the Magnus formula when the source reports both but its own dew point is
  `NaN`, so the weather card's dew alert can fire. The source's own reading is
  used whenever it has one.
- **The autofocus card draws a hyperbolic or gaussian fit** (#226), so a
  `HYPERBOLIC` or `TRENDHYPERBOLIC` run shows the curve its focus point came
  from, and a contrast-detection run its gaussian. Each fit in
  `sensor.<instance>_focuser_last_autofocus`'s `fits` carries the parsed
  `hyperbola` or `gaussian` beside `coefficients`. Built-in N.I.N.A.'s forms
  and every Hocus Focus 4 hyperbolic model are read; a fit in any other form
  keeps `equation` alone and the card marks it `not plotted`.
- **The weather card can leave out the sky brightness cell** (#212), with
  `show_sky_brightness: false` or the switch in its editor. A station that
  measures only whole lux reads `0 lx` all night, since a dark sky is about
  0.001 lx (#117).

### Changed

- **The weather card leaves out a reading it has no entity for** (#212): one
  disabled in Home Assistant, or a channel the station never reports, such as
  cloud cover on a station without a cloud sensor. The wind section is left
  out when none of speed, gust or direction has an entity, and a station with
  nothing to show says so. A reading that is only `unknown` or `unavailable`
  still shows `—`.
- **The reference covers a contrast-detection autofocus run** (#208):
  `autofocus_r2` reads `unknown` and every fit is `judged: false`, since no
  R² threshold applies to one. The synthetic `HYPERBOLIC` test run carries a
  hyperbolic curve beside its R².

### Fixed

- **The autofocus card circles a contrast-detection run's highest reading as
  its best point** (#225). A contrast score peaks at focus, so the sweep's
  lowest reading is its worst; an HFR run circles its smallest stars.
  The legend says `above the axis` of a minimum past the chart's top, as it
  says `below the axis` of one under its floor.
- **An autofocus run whose focus position falls outside its sweep fails**
  (#215). N.I.N.A. rejects such a run whatever its R² and returns the
  focuser to where it started, so
  `binary_sensor.<instance>_focuser_autofocus_failed` turns `on` with
  `reason: out_of_range`. The sweep's first and last positions are inside
  it, and Hocus Focus checks only `STARHFR` runs. A run failing the R² check
  too reads `rejected`. The autofocus card says to start the run nearer
  focus or widen the sweep.
- **`sensor.<instance>_focuser_autofocus_position` reads the step the
  focuser moved to** (#215). Hocus Focus writes a hyperbolic fit's focus
  point unrounded, and the sensor rounds it half to even, as Hocus Focus
  does before moving there: 2341.5 reads 2342, not 2341. A fit's minima in
  the `minima` attribute of `sensor.<instance>_focuser_last_autofocus` are
  rounded the same way.
- **The image panel's ADU bar runs to the camera's full scale** (#213), read
  from the frames' max ADU as the frame statistics card reads it. A 12-bit
  camera's flat at half its full scale draws where a 16-bit camera's does,
  and a gridline past full scale is left off. The full scale is 12, 14 or
  16 bits, so dim 16-bit flats do not read as a 15-bit camera's.
- **The autofocus card marks no fit judged when the profile's R² check is
  off** (#217). Where `binary_sensor.<instance>_focuser_autofocus_failed`
  has `r_squared_threshold: null`, which a profile not yet read also gives,
  every fit reads `not judged`. Each minimum's `used` marking is
  unaffected. A disabled or unavailable verdict entity leaves each fit as
  its `judged` says.
- **The autofocus card marks the minima the focus point was not built
  from** (#216). Each entry in the `minima` attribute of
  `sensor.<instance>_focuser_last_autofocus` carries `used`, true where
  N.I.N.A.'s final focus point comes from that minimum. The card draws an
  unused minimum faded and labels it `not used`: the trend-line intersection
  on a `HYPERBOLIC` run, or the minima built-in N.I.N.A. reports beyond
  those its fitting uses. A contrast-detection run uses its gaussian
  maximum.
- **The frame statistics card's mean ADU chart shows a background climb on a
  camera that does not scale to 16 bits** (#174). The chart's 10 ADU minimum
  span is scaled to the camera's full scale, read from the frames' max ADU,
  so a 12-bit camera's 1.5 ADU climb fills the chart as a 16-bit camera's
  24 ADU one does. Each light in `recent_lights` on
  `sensor.<instance>_last_image_hfr` carries its `max`.
- **An R² threshold of 0 or below leaves an autofocus unjudged** (#203).
  N.I.N.A. checks R² only against a threshold above 0, so
  `binary_sensor.<instance>_focuser_autofocus_failed` rejects no run on its
  R² on a profile with the check off, even one whose fit scored below 0. Its
  `r_squared_threshold` attribute is `null` there, and the autofocus card
  shows no pass or fail on the fit.
- **An autofocus run is judged only on the curves its fitting uses** (#201).
  `binary_sensor.<instance>_focuser_autofocus_failed` compares the profile's
  R² threshold with those curves alone, so a trend line beside a
  `HYPERBOLIC` fit does not fail the run, and a contrast-detection run is not
  gated on R². The autofocus card marks the other curves `not judged`.
- **The autofocus card shows the fitted HFR N.I.N.A. chose** (#202): the
  trend-line intersection under `TRENDLINES`, the curve's minimum under
  `PARABOLIC` or `HYPERBOLIC`, and the mean of the two under
  `TRENDPARABOLIC` or `TRENDHYPERBOLIC`.
  `sensor.<instance>_focuser_last_autofocus` carries it as its `fitted_hfr`
  attribute, which the card reads.

## [2.4.1] - 2026-11-05

### Fixed

- **The integration sets up on Home Assistant 2026.11.** Setup failed on
  that release with
  `TypeError: unsupported operand type(s) for |: 'DeviceInfo' and 'dict'`.

## [2.4.0] - 2026-11-05

### Added

- **`sensor.<instance>_site_longitude`** reports the longitude N.I.N.A. is
  configured for, beside the site latitude, so a rig hosted away from Home
  Assistant can have its own sun placed.
- **The imaging stall alert has quiet hours,** for a rig that is shut down
  by day. `mute_mode` mutes new alerts, the unreachable one included,
  between two fixed times or while the sun is up: from when the rising sun
  passes `mute_morning_altitude` until the setting sun drops below
  `mute_evening_altitude`. A rig still unreachable when the window closes
  is reported then. The default is off.
- **The imaging stall alert can place the sun at the rig.** Wire its
  optional site latitude and longitude inputs, and both `night_only` and the
  sun quiet hours follow the rig's sky instead of Home Assistant's.
- **`binary_sensor.<instance>_mount_meridian_flip`** is `on` while N.I.N.A.
  is in a meridian flip, including the wait before the slew, when it turns
  tracking off and the countdown reads `unknown`. Its `slews_at` attribute
  estimates when the slew starts (#164).

### Changed

- **Test names say what each test proves** (#168), and a test's docstring
  says only what its name and body do not. The scenarios README and the
  image-history docstring describe the one-element list the bare
  `/image-history` answers.
- **The test suite loses its redundant tests and the assertions another unit
  owns** (#196): the session fold, the v2 client, the scenario catalogue, setup,
  the dome and the entity resolver first, then the rest of the suite. Near-
  duplicate tests became tables (polling, redaction, the cards' source checks,
  the stall alert's gates, the tiers' event reads, the switch commands, the
  autofocus verdict, the derive maths), a test that another already covered was
  dropped, and four scenario states no test used were removed.

### Fixed

- **The imaging stall alert waits for the rig to be let work.** Its quiet
  clock starts at the latest of the sequencer starting, conditions turning
  safe, the sun setting and the quiet hours ending. A rig started before
  dusk that waited out the twilight under a closed roof was reported stalled
  the minute its safety monitor turned safe.
- **The imaging stall alert names only tonight's error.** An error from
  before the sequence started is left out of the message.
- **A profile whose site was never set reports no site.** Latitude and
  longitude of exactly 0°, 0° read `unknown` rather than a point in the Gulf
  of Guinea, so the sky map falls back to Home Assistant's latitude and the
  stall alert's sun gates to Home Assistant's location.
- **The sky map's compass letters match the sky it draws.** The map drew north
  at the bottom under the N at the top, so the scope, the stars and the flip
  label all sat under the opposite letter. It is now a sky chart held
  overhead: north up and east on the left, with the E and W letters to match
  (#163).
- **The cards show a meridian flip while N.I.N.A. waits for it.** The
  observatory card's banner and the sky map's header used to show no flip at
  all during the wait. They now read "Waiting to flip · slews in N min",
  then "Flipping" (#164).
- **The cards are readable on a light theme** (#175). Their text, washes and
  chart lines now take the theme's text colour rather than white, and on a
  light theme the accents darken to keep 4.5:1 against white. The sky map's
  sky and anything drawn over an image stay dark whatever the theme.
- **The upgrade harness upgrades from 1.4.5 to the current release** (#167).
  `tools/upgrade-harness/` now installs the `v1.4.5` tag and upgrades to
  `origin/main`, instead of the retired `v2` branch. `up` takes the rig's
  address as a required `--host`; the README shows the test VM's.
- **The frame statistics card's filter colours hold up on a light theme**
  (#191). On white, G, OIII and four of the spare colours fell well below 3:1,
  and two spares all but vanished. A light theme now draws each filter in a
  darker counterpart of its colour, at least 3:1 on white, so R still reads
  as red and Ha as rose. A filter keeps its slot's colour whichever theme is
  showing, and the dark colours are unchanged.

---

## [2.3.0] - 2026-10-26

### Added

- **`binary_sensor.<instance>_reachable`** says whether N.I.N.A. answered the
  last poll. It turns `off` on the first missed poll, while the other entities
  still show their last readings, and stays available through the outage.
- **The stall alert and abort blueprints take the rig's Reachable sensor** as
  a new, optional *Rig reachable* input. Their unreachable arms then fire two
  minutes after N.I.N.A. stops answering, rather than two minutes after the
  outage grace runs out. Edit existing automations to pick it.

### Changed

- **A brief outage no longer makes every entity unavailable** (#134). When
  N.I.N.A. misses a poll, the integration keeps the last readings for 30
  seconds before marking the rig's entities `unavailable`, whatever the poll
  interval. The period is a new option, Outage Grace Period, from 0 to 300
  seconds. One dropped poll over a remote link no longer leaves a gap in
  history and long-term statistics, or fires automations that trigger on
  `unavailable`. The observatory, weather and image panel cards drop their own
  30-second hold, which this replaces.
- **The cards keep the last readings through an outage, marked stale.** The
  observatory, weather and image panel cards dim them under "No answer since
  HH:MM" from the first missed poll, and keep showing them after the entities
  go `unavailable`, for as long as the page stays open. The weather card says
  the safety state is unknown and names the last reading, rather than showing
  a verdict nobody has confirmed. The image panel keeps its strip and ADU
  range without asking N.I.N.A. for a thumbnail (#136), and stops its
  exposing bar, since the exposure may have ended. A page opened during the
  outage shows the lost link, as before.

### Fixed

- **The cards keep the last readings through a Home Assistant restart.** A
  dashboard left open while Home Assistant restarts briefly sees none of the
  rig's entities, as it does while the integration retries its setup. The
  observatory, weather and image panel cards no longer take that for N.I.N.A.
  answering, so they no longer swap the readings they held for an empty view
  once the entities come back `unavailable` (#185).

---

## [2.2.0] - 2026-10-25

### Added

- **The weather card's limits are card options** (#113), under Limits in its
  visual editor: the dew margin, the warm and cold temperatures, and the
  warning and danger levels for humidity, wind, cloud cover and seeing. Each
  defaults to the limit the card used before. Temperatures and the dew margin
  are in °C and wind in m/s whatever unit Home Assistant shows the reading in,
  so a limit does not move when the display unit changes.
- **The autofocus card takes its drift threshold from the sequence** (#119).
  With no `temperature_delta` set, it flags the focuser temperature against
  the sequence's "AF After Temperature Change" trigger rather than a fixed
  2 °C, and says so: "past the trigger's 2.0 °C". A sequence without the
  trigger keeps 2 °C, and an explicit option still wins. The threshold is
  published as `refocus_temperature_delta` on
  `binary_sensor.<instance>_focuser_autofocus_failed`.

### Changed

- **The cards show the meridian flip as a range, "Flip in 12–22 min".** The
  time-to-flip sensor counts down to the latest flip, meridian plus the
  profile's Max minutes, but N.I.N.A. can slew as early as meridian plus Min.
  The observatory card's banner and mount metric and the sky map's header and
  canvas now print both ends instead of the latest alone, and "≤ 6 min" once
  the window is open. The sensor itself is unchanged.
- The `recent_frames` attribute of `sensor.<instance>_last_image_mean_adu`
  carries each frame's target, exposure, HFR, star count and guide RMS beside
  its ADU statistics.
- The image panel card reloads from `recent_frames` rather than from the
  `nina_image_save` event. With two rigs, a panel therefore follows only its
  own rig's frames, whether or not its rig can be resolved. Thumbnails ignore
  `stretch: false` where they are N.I.N.A.'s own, which it always stretches.

### Fixed

- **The image panel's ADU bar is drawn from the frame's statistics** (#114).
  It used to draw a made-up bell curve around the mean, the same shape for a
  good frame as for a bad one. It now marks the frame's median, its mean and
  a whisker from min to max on a logarithmic axis from 0 to 65535, with
  gridlines at 100, 1k and 10k, so a light's background and a flat's level
  can both be read. The card has no pixel data, so this is a range, not a
  histogram, and it cannot show how much of a frame is clipped. A max of
  65535 is normal: star cores and hot pixels saturate. A camera whose driver
  does not scale to 16 bits saturates lower, so its whisker stops short of
  the right edge until #213 scales the axis to it. The `show_histogram`
  option still turns it on and off.
- **The frame statistics card reads the newest run, not the whole night**
  (#105). A run is the lights since the last target change that share the
  newest light's filter and exposure, interleaved filters and all. The star
  count and mean ADU charts are scaled to it, with the rest of the night faded
  behind, so a sky background climbing towards dawn fills the chart instead of
  a pixel and a half under the luminance frames. The HFR trend and rolling
  average compare that run's lights only, so moving to another target or
  exposure in the same filter no longer reads as seeing improving or
  degrading. The trend box names the run's filter and target.
- **The sky map's "Flip in" warning is drawn inside the map**, where it can be
  seen, on the side away from the telescope. It used to be placed below the
  bottom edge of the canvas.
- **The image panel card describes the frame it shows.** Pick an older frame
  from the strip and the overlay, the stats row, the header and the ADU range
  are that frame's, not the newest light's. A flat on screen shows its own ADU
  and exposure, and no HFR or star count, where it used to show the last
  light's behind a "Last light" tag.
- **The image panel card asks N.I.N.A. for far fewer renders** (#110). A saved
  frame used to cost seven JPEG renders on the imaging PC for every open
  dashboard: the frame, then all six thumbnails again. Now it costs one for the
  frame and one for its thumbnail, while the older thumbnails stay as they
  were. A save arriving while the main frame loads waits for that load and
  replaces any save already waiting, so a run of dawn flats never queues main
  renders faster than N.I.N.A. finishes them.
- **Thumbnails are N.I.N.A.'s own** when the Advanced API plugin keeps them
  (its "Create Thumbnails" setting, on by default), so they cost no render.
  They look like N.I.N.A.'s own preview, star annotations included where it
  draws them. Where the plugin has none, they are rendered small. The main
  preview is rendered no wider than the card draws it, and the full-size frame
  is fetched only for the zoomed view.
- **The image panel never shows one frame under another's readings.** The card
  asks for each frame by when it was saved, so a frame saved in the meantime
  cannot take its place.

---

## [2.1.0] - 2026-10-24

### Breaking

- **`sensor.<instance>_dome_shutter_status` reads `open`, `closed`,
  `opening`, `closing` or `error`**, an enum with translated states, rather
  than N.I.N.A.'s `ShutterOpen`, `ShutterClosed` and so on. An automation
  comparing against the old values has to use the new ones. A driver with no
  shutter reads `unknown`.

### Added

- **The shutter status carries N.I.N.A.'s own dome interlocks** as attributes —
  whether it closes on unsafe, refuses an unsafe open or one with no safety
  monitor, refuses an unpark with the shutter shut, parks the mount or the dome
  before moving the shutter, and homes before parking — so you can see what
  N.I.N.A. does on its own, whatever Home Assistant does.
- **The shutdown and abort blueprints can wait for the roof to close.** Give
  them the dome's shutter status (`dome_shutter`) and they wait for it to read
  `closed` after closing, up to `close_timeout_minutes` (5 by default for the
  shutdown, 3 for the abort). A shutter error ends the wait at once. Either way
  they notify "Roof not closed yet" and send the close once more — many
  drivers clear an error on a new command — and if the roof still has not
  closed, they notify "Roof did not close". A
  close is only sent: N.I.N.A. answers it before the roof moves, and not every
  close raises an event.

### Changed

- **The dome is verified against a simulated dome, and its entities ship
  enabled**: shutter status, open, close, park, at park, slewing, following and
  the new `binary_sensor.<instance>_dome_synchronized`. Updating re-enables
  those rows where 2.0.0 had disabled them — once N.I.N.A. reports the dome
  connected, and only for what its driver supports — unless you disabled one
  yourself or the entry's system options disable new entities. Home Assistant
  reloads the entry once, 30 seconds later, to create them.
  At home, home and the azimuth number stay disabled: N.I.N.A. slaves the dome
  to the mount, and a hand move fights it.
- **A dome gets only the controls its driver supports.** A roll-off roof with
  no azimuth, park or home gets the shutter status, open and close. Slewing
  needs azimuth: on the simulator it ignores the shutter, so on a roof it
  would read still while the roof rolls. A 2.0.0 install on a roll-off roof
  keeps the unsupported rows it registered, disabled.
- **Homing the dome or setting its azimuth is refused while it follows the
  mount.** N.I.N.A. answers either by quietly turning following off, which
  takes the slit off the scope.
- **Opening the dome is refused while the safety monitor reports unsafe**,
  from the button and the `dome_open` action alike. N.I.N.A.'s own refusal is
  a profile option, off by default; open from N.I.N.A. to override.
- **A dome event refreshes the dome at once**, as a safety or connection event
  already did, rather than waiting up to a poll. N.I.N.A. does not raise one
  for every move, so the poll still catches the rest.
- **Camera USB limit, rotator mechanical position and rotator reverse move
  from the device page's Diagnostic section to Configuration.** Each changes
  the device rather than only reporting it. They still ship disabled, and
  their entity ids are unchanged.
- **Mount side of pier is a primary sensor**, no longer under Diagnostic: it is
  the mount's state an imager reads, beside the time to meridian flip.

### Fixed

- **The observatory card shows a dome again** (#93). It probed for the dome on
  an entity that ships disabled, so a dome owner never saw the Dome chip or its
  buttons; and it compared the shutter against `Open`, so it never offered
  Close Dome. It now probes the shutter status, offers Open Dome only with the
  shutter closed and Close Dome otherwise, shows a shutter error on the chip,
  and asks before opening as well as closing — warning when the mount is not
  parked. Open Dome is disabled unless the safety monitor reads safe.
- **Guider RMS total, RA and declination read `unknown` while PHD2 is not
  guiding.** N.I.N.A. keeps reporting the last run's RMS after guiding stops,
  through a lost lock and while PHD2 loops or calibrates, and reports 0 for a
  guider that has not guided since it connected — so long-term statistics
  recorded guiding that never happened. N.I.N.A. does not clear the figure on a
  start, so a run's first 100 guide steps (its guide graph's history size)
  still average in the run before, a meridian flip's included. The guiding
  alert blueprint's sustained window now restarts on a lost star.

---

## [2.0.1] - 2026-09-28

### Changed

- The brand icon follows the HACS standard.
- Python dependencies updated.

---

## [2.0.0] - 2026-09-27

### Breaking

- **Home Assistant 2026.9.0 or later is required**; 1.4.5 declared 2024.1.0.
- **The config entry is now titled by an instance name you choose**, not
  `N.I.N.A. <version> @ <host>`: a version in a title goes stale on the rig's
  next update, and the title is what names the hub device. Existing entries keep
  their title, and it becomes their instance name.
- **`instance_name` is a new, required field in the add form** (default
  `N.I.N.A.`). It prefixes every device name, so two rigs can coexist; a blank
  name, or one another entry already uses, is refused.
- **The `api_version` dropdown is gone from the add form.** It only ever offered
  one value. The key is still read from existing entry data by the client that
  serves the unmigrated services.
- **`switch.<instance>_flat_panel_light` is removed.** The flat panel's light
  was both a `light` and a `switch` for one device function; the `light`
  survives. Nothing in 2.0 claims the switch's `unique_id`, so an upgraded
  install keeps the row as an unavailable leftover until it is deleted.
- New installs get device-scoped entity ids: entities now hang off a device
  per equipment type rather than one device per integration, and the device
  name is part of the id. `docs/2.0-renames.md` is the mapping. An **existing**
  install is not renamed — Home Assistant keys the registry on `unique_id`, so
  an entity whose `unique_id` is unchanged keeps the id it already has and only
  moves to its new device.
- The poll interval is now capped at **60 s** in both the add and the options
  form; 1.4.5 accepted 5–300. The tiering design assumes a fast tier near 10 s.
  An entry already storing a longer interval keeps polling at that rate, and
  has to be lowered to 60 or less the next time the options form is submitted.
- Home Assistant bus events keep their names (`nina_<event>` and the catch-all
  `nina_event`) but the payload is now `event` / `time` / `instance` /
  `entry_id` / `data` / `frame`
  instead of the raw `response` dict: the event socket emits models, and a wire
  dict must not cross the API seam. Only the wrapper changed — `data` carries
  the event's own scalar fields under the wire's own key names (`IsSafe` on
  `SAFETY-CHANGED`, `Previous`/`New` on `FLAT-BRIGHTNESS-CHANGED`, …), so
  `trigger.event.data.response.IsSafe` becomes `trigger.event.data.data.IsSafe`.
  Nested objects and arrays are not carried: the only ones the API sends are
  `FILTERWHEEL-CHANGED`'s `Previous`/`New` and the `TS-*` coordinates, both of
  which put empty arrays where scalars belong. `IMAGE-SAVE`'s statistics move
  to `frame` as a mapped frame — sentinels already normalised, keys in
  snake_case (`frame.hfr`, `frame.stars`). `trigger.event.data.event` is
  unchanged.

- **Long-term statistics restart for two session sensors, and stop for sky
  brightness until you fix it.**
  `sensor.<instance>_session_integration_time` moves from `min` to `h` and from
  `state_class: total_increasing` to `measurement`, gaining
  `device_class: duration`; `sensor.<instance>_session_image_count` likewise
  becomes `measurement`. Both keep their `unique_id`, so an upgraded install
  keeps the entity and loses the recorded series: a `total_increasing` and a
  `measurement` statistic are different types and are not migrated between.
  `sensor.<instance>_mount_time_to_meridian_flip` gains `device_class: duration`
  and is unit-converted on display.
  `sensor.<instance>_weather_sky_brightness` moves from `lux`, which Home
  Assistant does not accept for `device_class: illuminance`, to `lx`. Seeing two
  units, the recorder stops compiling its long-term statistics until the old
  unit's are fixed or deleted under **Developer tools → Statistics**.
- **Gain, offset and binning are no longer settable.** `number.<instance>_camera_gain`,
  `_camera_offset` and `_camera_binning` are removed; gain and offset are
  read-only `sensor` entities of the same names, and binning has none. The
  API's capture endpoint binds no binning, and the profile owns gain and
  offset.
- **Three actions changed their parameters**, because in 1.4.5 each silently
  did nothing. `camera_capture` takes `duration`, not `exposure` — the API
  reads `duration`, so the exposure length was ignored and defaulted — and no
  longer offers `binning` or `filter_index`, which bind nothing on the wire.
  `sequence_load` takes `sequence_name`, the name N.I.N.A. lists, not `path`.
  `mount_slew` takes `ra_degrees` and `dec_degrees` in **J2000 degrees**, where
  1.4.5 took RA in hours and converted.
- **All five blueprints were rewritten** and their inputs renamed, so an
  automation built from one has to be rebuilt. Every one of them hardcoded
  entity ids this release renames or removes, so all five were inert on 2.0
  either way. Two input changes to know about:
  - Notifications go to a **notify entity** (`notify_target`), not a service
    name (`notify_device`). A notify service that did not exist raised an
    error that stopped the automation before it acted, so a typo cancelled the
    whole abort.
  - `weather_abort.yaml` **no longer triggers on weather sensors**. It aborts on
    the safety monitor reporting unsafe or dropping out; weather conditions are
    only used to hold back a resume.
- **The Lovelace cards find their entities in the registry**, so one rig needs
  no configuration. With two or more, each card takes `device_id:` naming its
  rig. `prefix:`, the slugified instance name (`n_i_n_a` by default), is only a
  fallback for the few entities the registry cannot supply.
- **The Lovelace cards are no longer copied into `/config/www/`.** They ship
  inside the integration and register themselves as dashboard resources on
  load. An existing install that copied 1.4.5's cards manually **must** delete
  those files and, more importantly, the `/local/<file>.js` resource entries
  that pointed at them: left in place, they shadow the integration's own,
  freshly-registered ones, and which copy a dashboard actually gets is a race
  each page load — not consistently the old one, so this can look like it
  "mostly works." Each card logs `NINA-…-CARD vX.Y.Z` to the browser console;
  `v1.0.0` there means a stale 1.4.5 resource is winning. Hard-reload after
  removing it. A YAML-managed dashboard (`lovelace: resource_mode: yaml`, or
  the older `mode: yaml`) can't be written to automatically — the six
  entries are logged for you to add by hand, or switch to
  `resource_mode: storage` to keep YAML dashboards with automatic resources.
  Removing the last configured instance also removes the resources it
  registered; a YAML-managed dashboard is the exception, since those entries
  are yours to edit, and a multi-rig install keeps its cards until the last
  instance goes.
- **`binary_sensor.<instance>_sequence_running` is removed**, replaced by
  `_sequencer_running` and `_imaging`. It reported frames arriving under a name
  that promised the sequencer, so it read `off` through every Target Scheduler
  wait. Neither replacement claims its `unique_id`: the old row goes unavailable,
  and each automation using it has to be pointed at the one it meant. The
  session shutdown blueprint wants `_sequencer_running`.

### Added

- **Whether the rig is working**, as five hub entities:
  - `binary_sensor.<instance>_sequencer_running` — the sequencer is executing,
    including through a wait for darkness, a target window or a safety loop.
  - `binary_sensor.<instance>_imaging` — frames are arriving: a rising image
    count, the camera exposing, or a frame saved in the last five minutes.
  - `binary_sensor.<instance>_scheduler_waiting` and
    `sensor.<instance>_wait_ends_at` — Target Scheduler is waiting, and until
    when.
  - `sensor.<instance>_last_frame_at` — when the newest frame of any type was
    saved, flats included.
- `binary_sensor.<instance>_focuser_autofocus_failed`, `on` when an autofocus
  run hangs (a start with no finish past the profile's timeout) or is rejected
  (its R² below the profile's threshold). An interrupted run is not a failure.
- **The N.I.N.A. switch device's channels**, one entity each by shape: a
  read-only channel is a `sensor`, an on/off channel a `switch`, and a wider
  range a `number`.
- **Controls and readings 1.4.5 did not have:** camera dew heater, flat panel
  cover and rotator reverse (`switch`); flat panel brightness, camera USB limit
  and rotator mechanical position (`number`); guider clear calibration
  (`button`, in the configuration section); mount side of pier and flat panel
  cover state (`sensor`); filter wheel moving, rotator moving and rotator synced
  (`binary_sensor`). The livestack `switch` is new too.
- **Dome entities** — shutter status, azimuth, following, at park, at home,
  slewing, and open, close, park and home buttons. They are derived from the API
  specification and untested against hardware, and ship disabled.
- `image.<instance>_livestack` carries `target` and `filter` attributes naming
  the stack it shows.
- The hub device links to the rig's web UI (`configuration_url`).
- `sensor.<instance>_session_start`, the boundary the session statistics count
  from. A disabled diagnostic: it reads your rollover hour every day, and any
  other hour means the rig's clock offset is not being picked up.
- **A session rollover hour**, under **Configure**: `rollover_hour`, 0–23,
  default 12. It is read in the RIG's local hours, so a rig whose Windows clock
  runs UTC can put the boundary at a real midday on site rather than in the
  middle of its dawn flats.
- **One device per piece of equipment**, each linked to a hub device, with the
  driver name and version in the device registry rather than in entity
  attributes. Equipment a rig has never reported creates no device, and one you
  have sold can be deleted from its device page.
- **Every action takes a device target**, so a second rig is reachable. 1.4.5
  resolved "the first configured entry", which made the second unreachable from
  every action however it was targeted. An untargeted call still works while one
  instance is loaded, and is refused rather than guessed at once two are.
- **Actions are registered at startup** rather than per config entry, so an
  automation referencing one validates even when the entry is unloaded.
- **An imaging stall alert blueprint**, `imaging_stall_alert.yaml`. It is
  notify-only and covers three cases: the rig unreachable, the mount parked
  under a running sequencer, and frames stopped. The last is gated on scheduler
  waits, unsafe conditions and daylight. It reminds up to twice and clears
  itself when frames resume.
- `event.<instance>_error` for plate-solve, download-timeout and autofocus-
  timeout failures. Best-effort: N.I.N.A.'s `ERROR-*` events are log scrapes and
  `ERROR-PLATESOLVE` matches ASTAP only.
- `image.<instance>_livestack`, and the three `flats_*` sensors — the latter
  disabled by default, since `/flats/status` observes only flats started
  through the API.
- Session statistics carry a `by_target` and `by_filter` breakdown as attributes
  on `sensor.<instance>_session_avg_hfr`.
- **Ten sensors off the last autofocus report**, on the Focuser device: the
  run's time (carrying method, fitting, autofocuser, star detector and point
  count as attributes), starting and final position, the HFR before and during
  the sweep, the focuser temperature at the run, its duration and the filter it
  was measured through, plus R² and the fitted HFR as diagnostics disabled by
  default. The run's time also carries the whole chart: `curve`, the sweep
  itself, one `position`/`value`/`error` row per position visited with
  `value` null where that frame measured nothing; `fits`, each curve
  N.I.N.A. fitted through it, parsed from its equation string into
  coefficients and carrying its own R²; and `minima`, the markers behind
  the final position, which is their componentwise mean.
  The integration already downloaded the report for
  `binary_sensor.<instance>_focuser_autofocus_failed`; separate sensors rather
  than attributes, because a statistic is only ever computed over a state, and
  focus drift against temperature is a chart over months.
  `autofocus_hfr` is the lowest HFR the
  sweep MEASURED rather than `CalculatedFocusPoint.Value`, which under a
  `TREND*` fitting is the mean of the trendline intersection and the quadratic
  minimum and reads far below anything the camera saw; that value is the
  disabled `autofocus_fitted_hfr`. Both HFR sensors read `unknown` on a
  `CONTRASTDETECTION` run, whose focus points are a contrast score rather than
  pixels.
- **A sixth Lovelace card, `www/nina-autofocus-card.js`**, which draws that
  chart: the measured V with its error bars, the fitted curves over it, each
  minimum marked in the colour of the fit that found it, and where the focuser
  was actually left. A position that measured nothing breaks the line rather
  than being drawn through, and is marked on the axis. The card reads the
  fitted HFR and R² out of the attributes rather than from
  `autofocus_fitted_hfr` and `autofocus_r2`, which ship disabled — so it works
  on a default install — and it names which fit the R² belongs to, since it is
  the worst of several. It reports the starting HFR against the best measured
  — the only honest "was this run worth it", since both are measured exposures
  and the fitted value is not — and flags a fit that landed in the outermost
  step of the sweep, a frame that reported no spread at all, and how far the
  temperature and the focuser have moved since. A `CONTRASTDETECTION` run is
  labelled as a contrast score throughout rather than in pixels.
- **`binary_sensor.<instance>_focuser_autofocus_failed` carries what it judged**
  — `reason` (`hung` or `rejected`), `r_squared` and `r_squared_threshold`.
  `on` alone is not actionable: the two failures want different things looked
  at, and only a hung run means every other autofocus sensor is showing a
  different run's report, because a hung run writes none. The threshold reached
  no entity before this, so the R² could be read but never judged.
- `sensor.<instance>_mount_time_to_meridian_flip` carries
  `flip_fires_at_minutes`: the reading at which N.I.N.A. actually flips, which
  is `(Max − Min)` from the profile rather than zero.
- Home Assistant bus events name the instance they came from (`instance` and
  `entry_id`). The event types are shared, so an unfiltered automation fired for
  every configured rig.
- `sensor.<instance>_last_image_mean_adu` carries a `recent_frames` attribute
  — the newest frames of any type, bounded, newest first, with the image type,
  filter name and ADU statistics each carries. What the image panel card's
  strip and histogram read, without a fetch of their own. The card tags each
  thumbnail that is not a light, and over any frame but the newest light — a
  dawn flat, or an older light picked from the strip — dims the overlay pills,
  target and stats row, which are the newest light's, behind a "Last light"
  tag. A strip click that fails to load no longer retitles the panel. Each
  thumbnail is a button a keyboard reaches and Enter or Space opens, named by
  its frame, type and filter.
- `sensor.<instance>_last_image_hfr` carries a `recent_lights` attribute — the
  session's newest 60 lights, oldest first, with target, filter, exposure, HFR,
  star count and mean ADU. The frame statistics card draws its sparklines and HFR trend from
  it, so they survive a page reload instead of starting empty. Like the
  session sensors beside it, the series restarts at the local-noon rollover
  and when N.I.N.A. restarts. A dashed line marks each change of target or
  exposure length, which moves star count and ADU by whole factors.
  The card's HFR trend and rolling average compare the newest frame's filter
  only, so a filter rotation no longer reads as improving or degrading.
- **A visual editor for every card.** **Add card** lists all six, the rig is
  a device picker showing only N.I.N.A.'s devices, and only the fields you
  change are saved. The observatory card's editor, which never opened, works.

### Changed

- **Polling costs about an eighth of what it did**: a measured ~297 MB a night
  becomes ~37 MB. Six tiers behind one coordinator replace polling everything
  every ten seconds — the full equipment snapshot stays fast, the sequence tree
  drops to 30 s while imaging and 5 minutes otherwise, and the rest is fetched
  when an event says it changed.
- **The event socket is the primary source**, with polling as the backstop:
  the manifest declares `local_push`.
- `nina_websocket_connected` and `nina_websocket_disconnected` now fire on
  connection **transitions** only; 1.4.x re-fired `disconnected` on every failed
  reconnect attempt, so an automation counting them will see far fewer.
  `disconnected` also fires when the integration is unloaded or reloaded while
  the socket was connected.
- Out-of-range input to an action is refused with a validation error naming the
  limits. N.I.N.A. clamps silently and reports success, so nothing downstream
  ever reported it.
- A refused command now reads as a refusal — a disconnected mount is not a
  defect in this integration, and was being reported as one, with a traceback
  and an offer to file a bug.
- Ranges come from the driver: flat panel brightness scales to the panel's own
  `MinBrightness`–`MaxBrightness`, and the tracking select offers the modes the
  mount reports.
- **Weather channels appear on their first real reading** rather than all at
  setup, so a station that never reports a channel creates no permanently
  `unknown` sensor for it. A channel reads `unknown` while its source sends
  `"NaN"`, and `unavailable` when a different source is active that cannot
  provide it.
- `image.<instance>_last_frame`'s timestamp is when the newest frame was saved.
- A device dropping out is logged once when it disconnects and once when it
  reconnects.
- The host is trimmed and lower-cased when an entry is added, so the same rig
  typed two ways is recognised as a duplicate.
- **The blueprints act in a safer order.** The dome closes only after the mount
  has confirmed it is parked, and before the camera warms. A resume waits for
  conditions to stay safe for the configured time and checks again before
  restarting. Session startup checks safety before opening anything and does not
  enable tracking at the park position. The meridian warning reports time to
  the flip itself.
- **The observatory card confirms** before stopping a sequence, parking the
  mount or closing the dome, and takes `device_id:` to say which rig its
  buttons act on.
- `info.md` is gone; HACS shows the README.
- **`switch.<instance>_camera_cooler` cools to the camera's own setpoint** over
  the profile's ramp, where 1.4.5 hardcoded −10 °C over 15 minutes. A camera
  reporting no setpoint is refused. After a warm-up the setpoint is the
  warm-up's final value, so switching on resumes there; set
  `number.<instance>_camera_target_temperature` to cool to a chosen value.
- **The frame statistics card gives each filter the same colour every night.**
  1.4.5 coloured the chips in the order the night first used each filter and
  the lines in their order on screen, so R could take any colour, and a chip
  and its line could disagree. L is neutral, R, G and B their own hues, Ha
  rose, OIII cyan and SII violet, whatever the wheel calls them (`Lum`, `Red`,
  `Ha 3nm`, `Ha7`, `Chroma OIII 3nm`, `L-2`, `Deep-Sky R`). `Clear`, `Empty`
  and `UV/IR Cut` read as L on a wheel with no L of its own. Any other
  filter — `HaOiii`, `LPro`, whatever its owner typed — takes a colour by its
  slot in the filter wheel, as does a second slot for a passband already
  taken: up to eight such slots, a whole 8-position wheel, never share one,
  and a colour that could pass for a passband already on the wheel, with or
  without a colour-vision deficiency, is used last. A colour follows the slot
  rather than the glass in it and, once Home Assistant has seen the wheel,
  changes only when the wheel is reconfigured. The chips run in wheel order.
  A night with no filter names — a one-shot-colour camera with no wheel —
  draws each chart in its own colour; beside named filters, a light with no
  name is a hollow grey point.

### Fixed

- **`switch.<instance>_guider` reads off once guiding has been stopped**, even
  while N.I.N.A. still reports the guider `LostLock`. A stop that interrupts a
  guide exposure — Target Scheduler stopping guiding for a wait, say — can
  leave N.I.N.A. reporting `LostLock` until guiding next starts, and the switch
  read on for the whole wait. That `LostLock` now reads off; one while guiding,
  or while guiding restarts after the wait, still reads on.
  `sensor.<instance>_guider_status` still reports N.I.N.A.'s state as it is.
- **`Last Image HFR` no longer reads `0` after a flat run.** Calibration frames
  report `HFR 0` and `Stars -1` as sentinels; those, and a calibration
  frame's guide RMS, are `unknown` now, the
  session aggregates exclude them instead of averaging zeros into the night,
  and the last-image sensors report the last **light** — so a flat run leaves
  your imaging readouts where they were rather than blanking them.
- **The filter select sends the wheel's own slot id**, not the option's
  position in the list. A wheel whose slots are not numbered in list order
  changed to the wrong filter while reporting success.
- **`select.<instance>_mount_tracking_rate` shows the mount's actual mode.**
  1.4.5 read a field the API does not send and always showed `Sidereal`.
- **`sensor.<instance>_sequence_target` and `_sequence_progress` report
  values.** 1.4.5 looked for them in the wrong place and read nothing. Progress
  is `unknown` on a Target Scheduler rig, which publishes no count, and ships
  disabled.
- **The cards no longer report good news they do not have.** An unknown safety
  state read as "Conditions safe", missing guiding RMS as perfect guiding, and
  an empty image history broke the image panel.
- **The cards tell a lost link to N.I.N.A. from equipment that is off.** The
  observatory, weather and image panel cards read "N.I.N.A. unreachable"
  rather than a disconnected camera, station or rig on standby, and hold their
  last view through one failed poll, for up to 30 seconds. While the link is
  down, the observatory card keeps Stop Sequence, Park and Close Dome live
  behind their confirmations and disables the controls that need a state it
  cannot read. The weather card no longer reports a live station as missing
  when its diagnostic `weather_source` sensor is disabled.
- **`number.<instance>_camera_target_temperature` reads the camera's real
  setpoint.** It read `TargetTemp`, which is 0 whatever the camera is cooling
  to; the driver's setpoint is `TemperatureSetPoint`.
- **The flat panel no longer jumps to full output** when switched on. 1.4.5 sent
  Home Assistant's 0–255 brightness straight to a driver whose scale is its own.
- `"NaN"` — which .NET writes as a JSON *string* — is mapped to `unknown` on
  every numeric field rather than corrupting long-term statistics.
- The 24-hour "time to meridian flip" a mount reports when tracking is off is
  no longer published as a real countdown.
- Session integration time sums actual exposures. Multiplying a frame count by a
  nominal length was out by 2.25× on one observed night.
- An empty image history — which the API answers with `Index out of range` —
  no longer surfaces as an error.
- **Equipment first observed after the hub has an area now lands in that area
  too**, rather than showing as a subordinate "Hub → Rig" location. `via_device`
  grants no area inheritance of its own — only true Home Assistant child
  devices get that — so without this, equipment that connects for the first
  time after you organise the hub into an area stayed arealess forever. This
  only helps equipment observed for the first time from here on; anything
  already registered keeps its current area. See the entity-id-prefix caveat
  this can produce in [Troubleshooting](README.md#troubleshooting).
- **The image panel card shows images again on an HTTPS dashboard.** It used
  to fetch straight from N.I.N.A.'s (HTTP-only) Advanced API from the
  browser, which an HTTPS-served Home Assistant blocks as mixed content — the
  stats overlay kept working regardless, since those come from Home
  Assistant's own entities, which made the failure easy to mistake for a
  configuration mistake rather than a browser policy. The integration now
  proxies the bytes itself, same origin as the dashboard. The card's `host`
  and `port` options are gone; nothing replaces them.
- **`image.<instance>_last_frame` renders the newest frame, not the oldest.**
  N.I.N.A. counts `/image/{index}` oldest-first; the entity asked for index 0
  believing that meant newest, so it rendered the first frame the rig ever
  saved instead of the latest one.

### Removed

- **`*_connected` binary sensors for equipment.** A disconnected device makes
  its entities `unavailable` instead. The safety monitor keeps its connected
  sensor: availability cannot distinguish a monitor that has stopped reporting
  from Home Assistant restarting, and a roof-close automation must.
- Entities that mirrored another entity's state, and the per-frame trend and
  sparkline sensors — the frame-statistics family. The cards compute what they
  need from the last-frame sensors and `/image-history`.
- `number.*_filter_wheel_slot`: `select.<instance>_filter_wheel_filter` makes
  the same choice by name.
- Controls with a survivor elsewhere: `button.*_start_guiding` and
  `*_stop_guiding` (now `switch.<instance>_guider`), `switch.*_mount_tracking`
  (now `select.<instance>_mount_tracking_rate`), and
  `binary_sensor.*_dome_shutter_open` (now `sensor.<instance>_dome_shutter_status`,
  which reports five states rather than two).
- `sensor.*_sequence_status`, and the `*_camera_name` / `*_mount_name` /
  `*_safety_monitor_name` metadata sensors — the driver's identity is in the
  device registry now. An automation or dashboard row pointing at one of these
  breaks silently.
- `binary_sensor.n_i_n_a_astrophotography_mount_slewing`.

---

## [1.4.5] - 2026-09-03

Endpoint corrections. Seven commands in `api.py` asked for paths the Advanced
API does not serve, so they returned a 404 page and the equipment never moved,
and the image entity asked for its stretch under a parameter name that does not
exist. Every path here is checked against the 2.2.15 specification and the
fixes are pinned by tests; the rig they were confirmed against runs Advanced
API 2.2.15.2 on N.I.N.A. 3.2.0.9001.

### Behaviour changes to be aware of

- **The dither service and button are gone.** The API has no dither route
  anywhere in its 156 paths — dithering is driven from inside a sequence and
  only reported back. `nina_astrophotography.guider_dither` and
  `button.guider_dither` never worked and could not be made to, so they are
  removed rather than left in the service picker to be written into an
  automation. Delete the orphaned button entity from the entity registry, and
  remove any script or dashboard row that calls the service. The
  `nina_guider_dither` event still fires when a sequence dithers, so an
  automation that *reacts* to dithering is unaffected.
- **Commands that silently did nothing now actually run.** Abort Capture, Slew
  Mount, Find Home, Start/Stop Guiding and the flat panel light all reached a
  path that does not exist. An automation written around one of them has been
  running with that step doing nothing; it will now move equipment.

### Fixed

- **Slew Mount pointed the mount at the wrong part of the sky.** Beyond the
  wrong path, `/equipment/mount/slew` reads `ra` in degrees while the service
  takes decimal hours — as its documentation says, and as `sensor.mount_ra`
  reports, because every RA N.I.N.A. hands out is in hours. Unconverted, a
  slew to 22h04m would have gone to RA 22.07 degrees: 1h28m, eight hours away,
  with no error, because that is a valid RA either way. The service contract is
  unchanged, so nothing written against it needs revisiting.
- Abort Capture requested `/equipment/camera/abort`; the API serves
  `/equipment/camera/abort-exposure`. The exposure ran to completion.
- Start Guiding requested `/equipment/guider/start-guiding` and sent the
  calibration flag as `forceCalibration`. The path is `/equipment/guider/start`
  and the flag is `calibrate` — an unbound flag falls back to the API default,
  so `force_calibration: true` would have reused the stale calibration a caller
  asks to discard after a meridian flip.
- Stop Guiding requested `/equipment/guider/stop-guiding`; the API serves
  `/equipment/guider/stop`. The shutdown blueprint went on to park the mount
  with PHD2 still guiding.
- Mount Find Home requested `/equipment/mount/find-home`; the API serves
  `/equipment/mount/home`.
- The flat panel light requested `/equipment/flatdevice/toggle-light`; the API
  serves `/equipment/flatdevice/set-light`. Brightness worked, so a flat run
  driven from Home Assistant shot its flats against a dark panel.
- `image.nina_latest_image` showed an unstretched frame. The stretch was asked
  for as `useAutoStretch`, which is not a parameter on `/image/{index}`; the
  API's is `autoPrepare`. An unknown query parameter binds nothing and is not
  rejected, so the request succeeded and returned the linear frame — very
  nearly black for a single sub-exposure, with nothing in the log to explain it.
- `nina-image-panel-card.js` requested `/image?index=N`. `/image` is not a
  route, so the main frame and every strip thumbnail came back 404. This is the
  same bug fixed in the integration in 1.4.3; the card builds its own URL in
  the browser and was missed. Its stretch parameter is corrected too, and both
  are now pinned by a test.

### Known remaining

Two endpoints are still wrong and are deliberately not touched here, because
neither is a path swap:

- `get_latest_image()` calls `/image/latest` and `get_sequence()` calls
  `/sequence`. The real path for the latter is `/sequence/state`, which returns
  a nested container tree rather than the flat object every sensor reads.
- `camera_capture` sends the exposure time as `time`, but the API reads
  `duration`; `binning` and `filter_index` bind nothing at all, having no
  equivalent parameters on the capture endpoint. `sequence_load` sends `path`
  where the API reads `sequenceName`, which is a name from
  `/sequence/list-available` and not a file path, so the service field is
  wrong as well as the parameter.

---

## [1.4.4] - 2026-09-03

Published from this fork, which is now the maintained line — the original
repository has had no commits since 2026-03-20. Every fix in 1.4.3 and 1.4.4 is
also open as an individual pull request there, and will stay open.

### Fixed

- `Time to Meridian Flip` returned hours while the sensor declared minutes, so
  every reading was 60x too small. A flip 45 minutes away read `0.75`. The
  meridian-flip warning blueprint triggers `below: warning_minutes`, so a
  15-minute threshold fired when the flip was 15 *hours* away.
- `Last Image Star Count` read the field `DetectedStars`, which does not exist
  on a frame — the API renames it to `Stars` on the way out. That sensor had
  always been `unknown`.
- `Latest Captured Frame` reported the moment the integration loaded as though
  it were a capture time. It now reports nothing until a frame arrives.
- `nina-image-panel-card.js` requested the same broken image-history endpoint
  the integration did, and swallowed the failure, leaving its filmstrip filter
  labels permanently blank.

### Changed

- Documentation and issue links in `manifest.json`, `hacs.json` and the five
  blueprint `source_url` fields now point at this fork, so "Report an issue"
  and Home Assistant's blueprint re-import check reach a maintained repository.
- Adds the modification notice GPL-3.0 section 5(a) requires, naming the
  upstream original and the date this line diverged.

### Note on statistics

`Time to Meridian Flip` keeps its `min` unit string, so Home Assistant will not
treat this as a unit change. Existing long-term statistics show a 60x
discontinuity at this version rather than being rescaled. The mount also
reports 24 hours when no flip is pending, which now records as `1440`.

---

## [1.4.3] - 2026-09-02

Bug-fix rollup. Every change here is also open as an individual pull request
upstream; this release exists so the fixes can be installed together.

### Behaviour changes to be aware of

- **Failed commands now raise.** Button presses and number sets previously
  logged a failure and returned normally, which Home Assistant reads as
  success. They now raise `HomeAssistantError`, so an automation that silently
  depended on a failing call carrying on will now stop at that step. This is
  the point of the change, but it can surface automations that were quietly
  broken.
- **The mount tracking switch worked backwards.** Turning it *off* sent the
  wrong parameter and started sidereal tracking. If any automation compensated
  for that, it needs revisiting.

### Fixed

- API failures are no longer reported as success. The Advanced API answers HTTP
  200 for everything and carries the outcome in the response envelope, which
  was never checked.
- N.I.N.A. being unreachable now marks entities unavailable instead of
  publishing zeros. A crashed instance raises `ServerDisconnectedError`, which
  was previously classified as an API error rather than a lost connection.
- A wrong endpoint is distinguished from a refused command, so a permanently
  missing path fails the config entry instead of retrying forever, while a 5xx
  still retries.
- The image entity works at all. `/image` was requested with the index as a
  query parameter; the API serves `/image/{index}`, so every fetch returned
  404. A refusal also arrives as HTTP 200 carrying JSON, which was handed to
  the frontend as image data.
- The image platform no longer fails to set up, and its WebSocket listener is
  released on reload rather than leaking one per config entry reload.
- Image history reads `/image-history`; `count` is a boolean, not a limit, and
  the response is oldest-first, so the "latest frame" sensors read the wrong
  end of the list.
- Calibration frames no longer poison the session statistics. FLAT/DARK/BIAS
  report `HFR 0` and `Stars -1`, which were being averaged in.
- All 25 frame-statistics sensors update again — the callback called a method
  that does not exist — and the twelve last-frame sensors survive a restart.
- Blueprint inputs take effect. `!input` cannot be read from a template unless
  it is bound in `variables:` first, so notifications went nowhere and weather
  aborts never fired.
- Filter selection handles unnamed filter slots, which were offered in the
  dropdown but could not be selected.
- `manifest.json` points at this integration rather than the N.I.N.A. plugin.

---

## [1.4.2] - 2026-03-20

### Fixed

#### WebSocket URL corrected from /v2 to /v2/socket (websocket.py)
The WebSocket client was connecting to ws://HOST:1888/v2, which is the HTTP REST
API prefix — not a valid WebSocket endpoint. The correct URL per the ninaAPI v2
documentation is ws://HOST:1888/v2/socket.
EmbedIO (the web server used by the Advanced API plugin) returns a 404 HTTP response
when a WebSocket upgrade is attempted at an unregistered path, causing the client to
retry every 5 seconds with exponential backoff. This produced the repeated log entry:
N.I.N.A. WebSocket: unexpected error: 404, message='Invalid response status',
url='ws://10.0.20.96:1888/v2'
With this fix the WebSocket connects successfully on the first attempt, enabling
all push-driven features that depend on it:

IMAGE-SAVE events → per-frame statistics sensors update instantly on capture
SEQUENCE-STARTING events → session frame stats reset for each new sequence
MOUNT-BEFORE-FLIP / MOUNT-AFTER-FLIP events → meridian flip automations
All other ninaAPI WebSocket events fire correctly as native HA events

Impact: Every installation running v1.0.0–v1.4.1 has had non-functional
WebSocket push events. Polling-based sensors (all REST endpoint sensors) were
unaffected and continued to work normally.

## [1.4.1] - 2026-03-20

### Fixed

#### Mount endpoint corrected in `api.py`
All mount/telescope API calls were targeting `/equipment/telescope/...` but the
N.I.N.A. Advanced API v2.2.x routes these under `/equipment/mount/...`. This caused
all mount sensors (RA, Dec, altitude, azimuth, time to meridian flip, sidereal time)
and all mount control services (park, unpark, slew, tracking, find home) to return
404 errors.

Affected methods updated:

| Method | Old path | Corrected path |
|---|---|---|
| `get_mount()` | `/equipment/telescope/info` | `/equipment/mount/info` |
| `connect_mount()` | `/equipment/telescope/connect` | `/equipment/mount/connect` |
| `disconnect_mount()` | `/equipment/telescope/disconnect` | `/equipment/mount/disconnect` |
| `slew_mount()` | `/equipment/telescope/slew-to-coordinates-j2000` | `/equipment/mount/slew-to-coordinates-j2000` |
| `park_mount()` | `/equipment/telescope/park` | `/equipment/mount/park` |
| `unpark_mount()` | `/equipment/telescope/unpark` | `/equipment/mount/unpark` |
| `set_tracking()` | `/equipment/telescope/tracking` | `/equipment/mount/tracking` |
| `find_home()` | `/equipment/telescope/find-home` | `/equipment/mount/find-home` |


## [1.4.0] - 2026-03-20

### Added

#### Weather station sensors — 14 new sensor entities (`sensor.py`)
Full ASCOM ObservingConditions standard mapped to HA sensors. Works with any weather driver connected in N.I.N.A.: OpenWeatherMap, Pegasus UPB, AAG CloudWatcher, ASCOM Alpaca weather stations, and others.

| Entity | Description | Unit |
|---|---|---|
| `sensor.weather_temperature` | Ambient air temperature | °C |
| `sensor.weather_humidity` | Relative humidity | % |
| `sensor.dew_point` | Dew point temperature | °C |
| `sensor.wind_speed` | Wind speed | m/s |
| `sensor.wind_direction` | Wind direction | ° |
| `sensor.wind_gust` | Wind gust speed | m/s |
| `sensor.barometric_pressure` | Atmospheric pressure | hPa |
| `sensor.cloud_cover` | Cloud cover percentage | % |
| `sensor.rain_rate` | Rain rate | mm/h |
| `sensor.sky_quality` | Sky quality (SQM) | mag/arcsec² |
| `sensor.sky_brightness` | Sky brightness | lux |
| `sensor.sky_temperature` | Sky temperature (IR) | °C |
| `sensor.atmospheric_seeing` | Atmospheric seeing (FWHM) | arcsec |
| `sensor.weather_station_name` | Weather driver name | — |

#### Safety monitor — 3 new entities (`binary_sensor.py`)
| Entity | Description |
|---|---|
| `binary_sensor.safety_monitor_connected` | Safety monitor device connectivity |
| `binary_sensor.observatory_safe` | Safety state using HA SAFETY device class (`on` = **unsafe**, per HA convention) |
| `sensor.safety_monitor_name` | Safety monitor device name |

#### Weather abort blueprint (`blueprints/automation/nina_astrophotography/weather_abort.yaml`)
The most critical observatory automation — a full safe-shutdown triggered by unsafe conditions. Supports:
- Safety monitor going unsafe (immediate trigger, no delay)
- Wind speed threshold with configurable sustained duration
- Rain rate threshold
- Cloud cover threshold
- Optional auto-resume when conditions clear
- Configurable shutdown steps: stop sequence → park mount → warm camera → close dome
- Pre- and post-shutdown mobile notifications with frame count

#### Weather & Safety Lovelace Card (`www/nina-weather-card.js`)
- Safety banner at top: green `Conditions safe` / pulsing red `UNSAFE — conditions exceeded` / grey if disconnected
- Dew point proximity warning: fires when temperature is within 3°C of dew point
- Atmosphere grid: temperature, humidity, dew point, pressure with colour-coded warning thresholds
- Wind panel with animated compass rose (arrow colour changes red at dangerous speeds)
- Sky conditions grid: cloud cover, rain rate, sky temperature, atmospheric seeing
- Sky quality (SQM) progress bar mapped to Bortle scale with qualitative label (Excellent/Good/Moderate/Poor)
- Graceful empty state when no weather station is connected in N.I.N.A.

Add to a dashboard:
```yaml
type: custom:nina-weather-card
```

---

## [1.3.0] - 2026-03-20

### Added

#### Image streaming via Advanced API (`api.py`)
Added `get_image_bytes()` and `get_image_stream_url()` methods to `NinaApiClient`. The Advanced API serves JPEG frames at `GET /v2/api/image?index=0&stream=true&useAutoStretch=true`, enabling direct image retrieval without a separate plugin.

#### HA Image entity (`image.py`)
New `image.nina_latest_captured_frame` entity using HA's native `ImageEntity` platform. Updates automatically when an `IMAGE-SAVE` WebSocket event fires. Compatible with the built-in Picture Entity Card and any HA integration that consumes image entities.

#### Image Panel Lovelace Card (`www/nina-image-panel-card.js`)
Full-featured image viewer card with:
- Live image fetched directly from the N.I.N.A. PC streaming endpoint
- Stats overlay: filter, HFR, star count, guide RMS, target name
- ADU histogram derived from frame statistics sensors (min/max/mean/median visualisation)
- Recent frames strip: last 6 thumbnails with filter labels, click to browse back through history
- Stats row below image: HFR (colour-coded), star count, mean ADU, exposure time
- Click-to-fullscreen (loads full-quality version in modal)
- Auto-refreshes on `nina_image_save` HA event — no manual reload needed
- Exposing indicator bar animates while camera is actively integrating

Card requires `host` config pointing to the N.I.N.A. PC:
```yaml
type: custom:nina-image-panel-card
host: 192.168.1.100
port: 1888
```

---

## [1.2.0] - 2026-03-20

### Added

#### Per-frame image statistics (`frame_statistics.py`, `frame_stats_sensor.py`)
The integration now maintains a live in-memory ring buffer of every frame saved by N.I.N.A. during the current session, populated in real time from `IMAGE-SAVE` WebSocket events. This is entirely push-driven — sensors update the instant a frame lands, with no polling delay.

**23 new sensor entities:**

| Entity | Description |
|---|---|
| `sensor.last_frame_hfr` | Half-flux radius of the most recent frame |
| `sensor.last_frame_hfr_std_dev` | HFR standard deviation across detected stars |
| `sensor.last_frame_stars` | Star count detected in the most recent frame |
| `sensor.last_frame_mean_adu` | Mean ADU of the most recent frame |
| `sensor.last_frame_median_adu` | Median ADU of the most recent frame |
| `sensor.last_frame_min_adu` | Minimum ADU (sky background indicator) |
| `sensor.last_frame_max_adu` | Maximum ADU (saturation indicator) |
| `sensor.last_frame_adu_std_dev` | ADU standard deviation |
| `sensor.last_frame_filter` | Filter used for the most recent frame |
| `sensor.last_frame_exposure` | Exposure duration of the most recent frame |
| `sensor.last_frame_guide_rms` | Guide RMS string at the time of capture |
| `sensor.last_frame_target` | Target name from the most recent frame |
| `sensor.rolling_avg_hfr_10` | Rolling average HFR over the last 10 frames |
| `sensor.rolling_avg_stars_10` | Rolling average star count over the last 10 frames |
| `sensor.rolling_avg_adu_10` | Rolling average mean ADU over the last 10 frames |
| `sensor.frame_session_count` | Total frames captured this session |
| `sensor.session_integration_time` | Total integration time in minutes |
| `sensor.session_avg_hfr` | Session-wide average HFR |
| `sensor.session_best_hfr` | Best (lowest) HFR recorded this session |
| `sensor.session_worst_hfr` | Worst (highest) HFR recorded this session |
| `sensor.session_avg_stars` | Session-wide average star count |
| `sensor.hfr_trend` | Focus quality trend: `improving`, `degrading`, or `stable` |
| `sensor.hfr_trend_delta` | Numeric HFR delta (last 5 vs previous 5 frames; negative = improving) |
| `sensor.frames_per_filter` | Total frame count with per-filter breakdown in extra attributes |
| `sensor.frame_sparkline_data` | 30-point sparkline arrays in extra attributes (used by the card) |

**New behaviour:**
- Session stats automatically reset when a `SEQUENCE-STARTING` WebSocket event is received
- All frame sensors use `RestoreEntity` — last known values survive HA restarts
- Ring buffer holds up to 500 frames before oldest are dropped

#### Frame Statistics Lovelace Card (`www/nina-frame-stats-card.js`)
A new custom card providing a live per-session imaging dashboard:
- KPI row: last HFR vs rolling average, star count, exposure and filter
- HFR trend chip with numeric delta and colour-coded border (green = improving, red = degrading)
- Session average and best HFR summary
- Three canvas sparkline charts: HFR (with dashed average line), star count, mean ADU — each point colour-coded by the filter used
- Per-filter frame count chips with matching colours
- Graceful empty state before the first frame arrives

Add to a dashboard with:
```yaml
type: custom:nina-frame-stats-card
```

---

## [1.1.0] - 2026-03-20

### Fixed

#### Endpoint paths corrected for N.I.N.A. Advanced API v2.2.x (`api.py`)
All equipment info endpoints were returning 404. The v2.2.x plugin requires an `/info` suffix on every equipment path. Updated all endpoints:

| Old path | Corrected path |
|---|---|
| `/equipment/camera` | `/equipment/camera/info` |
| `/equipment/telescope` | `/equipment/telescope/info` |
| `/equipment/focuser` | `/equipment/focuser/info` |
| `/equipment/filterwheel` | `/equipment/filterwheel/info` |
| `/equipment/guider` | `/equipment/guider/info` |
| `/equipment/rotator` | `/equipment/rotator/info` |
| `/equipment/dome` | `/equipment/dome/info` |
| `/equipment/flatdevice` | `/equipment/flatdevice/info` |

#### Response key names corrected (`sensor.py`, `number.py`)
Several sensor key paths did not match the actual API response structure:

- `TemperatureSetPoint` → `TargetTemp` (camera cooling setpoint sensor and number entity)
- `Temperature` and `CoolerPower` now handle `"NaN"` string values returned when the sensor is unavailable — these correctly resolve to `unknown` rather than surfacing `NaN`
- `Gain` and `Offset` values of `-1` (returned when camera is not connected) now resolve to `unknown` rather than `-1`

#### JSON content-type handling (`api.py`)
Added `content_type=None` to all `resp.json()` calls to prevent parse failures when the API returns `text/plain` or omits the content-type header.

### Added

#### New binary sensors (`binary_sensor.py`)
- `binary_sensor.camera_exposing` — true while a capture is in progress (`IsExposing` key)
- `binary_sensor.mount_at_home` — true when mount is at home position (`AtHome` key)
- `binary_sensor.flatdevice_connected` — flat device connectivity

#### New diagnostic sensors (`sensor.py`)
- `sensor.camera_name` — connected camera device name
- `sensor.focuser_step_size` — focuser step size in micrometres

---

## [1.0.0] - 2026-03-20

### Added
- Initial release
- Full N.I.N.A. Advanced API v2 support via REST polling and WebSocket push events
- 22 measurement and status sensors (camera temperature, guiding RMS, mount coordinates, sequence progress, image statistics)
- 14 binary sensors (equipment connectivity, mount state, guider state, dome shutter, sequence running)
- 7 controllable number entities (camera gain, offset, binning, cooling setpoint, focuser position, filter slot, rotator position)
- 4 switches (camera cooler, mount tracking, autoguiding, flat panel light)
- 2 select entities (active filter by name, mount tracking rate)
- 1 light entity (flat panel with HA brightness control)
- 13 button entities for one-tap actions (park, unpark, auto focus, dither, sequence start/stop, dome open/close, etc.)
- 20 registered HA services for full rig control
- Persistent WebSocket connection with automatic reconnect and exponential backoff
- Every N.I.N.A. event fires a native HA event for automation triggers
- UI config flow with connection validation
- Options flow for adjustable poll interval (5–300 seconds)
- 4 automation blueprints: session startup, session shutdown, guiding quality alert, meridian flip warning
- Custom `nina-observatory-card.js` Lovelace card with equipment status, mount coordinates, guiding RMS bars, image stats, and one-tap control buttons
