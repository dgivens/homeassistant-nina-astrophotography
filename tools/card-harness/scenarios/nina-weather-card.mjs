/**
 * Rig states for `nina-weather-card`, composed out of the committed dump.
 *
 * `site_configured` carries a real ObservingConditions station — ten of its
 * thirteen channels and the source naming it, a connected safety monitor and a
 * safe verdict — so the atmosphere cells, the wind rose and the banner all
 * render off captured data. `equipment_disconnected` has no weather device and
 * no monitor; its one weather entity is the hub's source, reading `unknown`,
 * which is what drives the not-connected panel. `nina_unreachable` is
 * `site_configured` once N.I.N.A. stops answering, where that same source
 * reads `unavailable`.
 *
 * Three channels this source reports as `"NaN"` have no entity on the reference
 * rig: cloud cover, sky quality and star FWHM. Only `simulator`, the ASCOM
 * simulator's dump, and `simulator_seeing_limits` render their cells and the
 * sky-quality section — a bar, a label and a scale — and its readings are
 * synthetic; a live rig with an SQM is what `render.html` cannot stand in for.
 */

import { linkScenarios, rig } from "../hass.mjs";

const UP = "site_configured";
const US = "site_configured_us_customary";
const FROZEN = "weather_frozen";
const SAFETY = "binary_sensor.n_i_n_a_safety_monitor_unsafe";
const LINK = "binary_sensor.n_i_n_a_safety_monitor_connected";
const TEMPERATURE = "sensor.n_i_n_a_weather_temperature";
const HUMIDITY = "sensor.n_i_n_a_weather_humidity";
const DEW_POINT = "sensor.n_i_n_a_weather_dew_point";
const SOURCE = "sensor.n_i_n_a_weather_source";
const SPEED = "sensor.n_i_n_a_weather_wind_speed";
const GUST = "sensor.n_i_n_a_weather_wind_gust";

// Limits the captured station crosses as it stands, so the scenarios using them
// invent no reading. It reads 27.1 °C over a 20.5 °C dew point, a 6.6 °C
// margin, at 67.3% and 0.7 m/s: a dew alert, humidity and wind in danger, and
// the temperature no longer warm.
const TIGHT = {
  dew_margin: 7,
  temperature_high: 30,
  humidity_warn: 60,
  humidity_danger: 65,
  wind_warn: 0.5,
  wind_danger: 0.6,
};

// `state`'s station with its mean wind and gust replaced, each row's own
// attributes kept, both in the unit that state shows them in.
function gusty(dump, state, speed, gust) {
  const states = dump[state].states;
  return rig(dump, state)
    .override(SPEED, speed, { ...states[SPEED].attributes })
    .override(GUST, gust, { ...states[GUST].attributes });
}

// No `draw` hook: the wind rose is painted from the frame the render queues,
// which the runner fires. `_drawWindRose` takes the direction and the speed as
// arguments, so a hook would have to pass them in by hand, and the log would
// no longer show the readings the card resolved.

export const scenarios = {
  // Every id resolved, a connected station and a safe monitor.
  station: { hass: (dump) => rig(dump, UP).build() },

  // The pulsing banner. The verdict is invented for this rig: `site_configured`
  // is imaging, so its monitor has not tripped; the one capture reporting
  // unsafe is `dawn_flats`, at dawn. Nothing else moves, so the conditions
  // beneath still read as the benign ones that were captured — this scenario
  // is for the banner, not for a night that would actually have closed the
  // roof.
  unsafe: { hass: (dump) => rig(dump, UP).override(SAFETY, "on").build() },

  // The same verdict with the monitor's connectivity entity gone, which is what
  // disabling a diagnostic entity looks like to a card: no registry row and no
  // state. The banner must still read UNSAFE — that is the whole ordering of
  // the branches — so this is the one scenario that would catch it silently
  // going grey.
  unsafe_undiagnosed: {
    hass: (dump) =>
      rig(dump, UP).override(SAFETY, "on").without("safety_monitor_connected").build(),
  },

  // Connected, with no reading yet — the third state, and the one the card
  // exists to keep out of the safe branch. Also invented: it is what the
  // monitor reports in the seconds after it connects, which no capture caught.
  unread: { hass: (dump) => rig(dump, UP).override(SAFETY, "unknown").build() },

  // The dew alert, which needs the air within 3 °C of the dew point. The
  // capture is a dawn-flats reading — 27.1 °C over a 20.5 °C dew point, with
  // 67.3% humidity, a self-consistent triple — so it has 6.6 °C of margin.
  //
  // Two fields are invented, not one: cooling the air to 22.0 °C over the same
  // dew point *raises* the relative humidity, and 20.5 °C at 22.0 °C is 91%.
  // Moving the temperature alone would put an impossible pair on screen and
  // leave the humidity cell in its benign colour on the one night it should be
  // flagged.
  dew: {
    hass: (dump) =>
      rig(dump, UP).override(TEMPERATURE, 22.0).override(HUMIDITY, 91.0).build(),
  },

  // `dew` with the monitor reading unsafe: the banner reads UNSAFE and the dew
  // alert is left out, while the dew point cell keeps its warning. The verdict
  // is invented as `unsafe`'s is.
  unsafe_dew: {
    hass: (dump) =>
      rig(dump, UP)
        .override(TEMPERATURE, 22.0)
        .override(HUMIDITY, 91.0)
        .override(SAFETY, "on")
        .build(),
  },

  // `unsafe_dew`, then N.I.N.A. lost past the grace: the banner reads the
  // safety state unknown, its last reading unsafe, and the held readings
  // still leave the dew alert out.
  lost_unsafe_dew: {
    hass: (dump) =>
      rig(dump, UP)
        .override(TEMPERATURE, 22.0)
        .override(HUMIDITY, 91.0)
        .override(SAFETY, "on")
        .build(),
    after: (dump) => [
      rig(dump, "nina_unreachable").changedAt(new Date(Date.now() - 45_000)).build(),
    ],
  },

  // Air at its dew point under the captured clear sky; dew forming, no fog
  // layer; safety verdict left as captured. Invented as `dew` is, as a
  // self-consistent pair: air at its 20.5 °C dew point is saturated, 100%.
  at_dew_point: {
    hass: (dump) =>
      rig(dump, UP).override(TEMPERATURE, 20.5).override(HUMIDITY, 100.0).build(),
  },

  // Air and dew point that print alike, 20.5 °C, over a margin that prints
  // 0.1 °C: 20.54 °C over 20.46 °C. Must read as at the dew point, not as
  // "within 0.1 °C" of an identical number. All three invented, as a
  // self-consistent triple: 20.46 °C of dew point at 20.54 °C is 99.5%.
  printed_at_dew_point: {
    hass: (dump) =>
      rig(dump, UP)
        .override(TEMPERATURE, 20.54)
        .override(DEW_POINT, 20.46)
        .override(HUMIDITY, 99.5)
        .build(),
  },

  // The station on a US customary instance: Home Assistant's own °F, mph, inHg
  // and in/h, each printed in its own unit at its own precision.
  us_customary: { hass: (dump) => rig(dump, US).build() },

  // A dew alert only °C can see. 23.0 °C over the 20.5 °C dew point is a
  // 2.5 °C margin, inside the 3 °C threshold — but 4.5 °F, which a threshold
  // read in °F would pass. Invented as `dew` is, as a self-consistent pair:
  // 73.4 °F is 23.0 °C, and 20.5 °C of dew point at 23.0 °C is 85.8%.
  dew_us_customary: {
    hass: (dump) =>
      rig(dump, US).override(TEMPERATURE, 73.4).override(HUMIDITY, 85.8).build(),
  },

  // `station` against `TIGHT`: every limit the station crosses, each cell and
  // the wind rose's arrow coloured by a configured limit.
  limits: { hass: (dump) => rig(dump, UP).build(), config: TIGHT },

  // `limits` on a US customary instance. The limits stay in °C and m/s, so
  // every cell and the arrow must colour as `limits` does — the 11.9 °F margin
  // is 6.6 °C, inside 7, and 1.57 mph is 0.7 m/s.
  limits_us_customary: { hass: (dump) => rig(dump, US).build(), config: TIGHT },

  // Gusts past their warning under a mean inside its limit: the gust row, the
  // Wind heading and the arrow warn, while the speed row stays plain. Both
  // readings are invented, as a pair: no capture is that windy, and a 13 m/s
  // gust beside the captured 0.7 m/s mean is a gust factor no station reports.
  // A 7.0 m/s mean gusting to 13.0 m/s, 25.2 and 46.8 km/h, is a factor of
  // 1.9: gusty, as over broken terrain. The direction is as captured.
  gusty: {
    hass: (dump) => gusty(dump, UP, 25.2, 46.8).build(),
  },

  // `gusty` on a US customary instance, 15.66 and 29.08 mph: the limits stay
  // in m/s, so it must colour as `gusty` does.
  gusty_us_customary: {
    hass: (dump) => gusty(dump, US, 15.66, 29.08).build(),
  },

  // `gusty` with the gust unread: graded by the mean alone, so nothing warns.
  gusty_gust_unread: {
    hass: (dump) => gusty(dump, UP, 25.2, 46.8).override(GUST, "unknown").build(),
  },

  // `gusty` with the Wind section folded: its heading cues the gust's warning.
  gusty_folded: {
    hass: (dump) => gusty(dump, UP, 25.2, 46.8).build(),
    folded: ["wind"],
  },

  // `gusty` folded to its header, with the captured 27.1 °C no longer warm, so
  // the gust is the only warning the header can be cueing.
  gusty_card_folded: {
    hass: (dump) => gusty(dump, UP, 25.2, 46.8).build(),
    config: { temperature_high: 30 },
    folded: ["card"],
  },

  // The captured station against gust limits it crosses, 1.4 m/s of gust over
  // a 0.7 m/s mean, so nothing is invented: the gust in danger, the speed
  // within its default limits.
  gust_limits: {
    hass: (dump) => rig(dump, UP).build(),
    config: { gust_warn: 1, gust_danger: 1.2 },
  },

  // `TIGHT` as YAML can hand it over, as strings, with two limits cleared the
  // way the editor clears one. Must draw what `limits` does, the cleared
  // two at their defaults.
  limits_as_text: {
    hass: (dump) => rig(dump, UP).build(),
    config: {
      ...Object.fromEntries(Object.entries(TIGHT).map(([key, value]) => [key, String(value)])),
      cloud_warn: undefined,
      seeing_warn: "",
    },
  },

  // The station of `station` with its diagnostic source disabled — no
  // registry row and no state. The channels still say a station is feeding
  // them, so every reading renders; only the name falls back.
  unsourced: { hass: (dump) => rig(dump, UP).without("weather_source").build() },

  // A station naming itself with markup, which must print as named. The name is
  // invented: no driver in the corpus reports one.
  source_named_with_markup: {
    hass: (dump) => rig(dump, UP).override(SOURCE, "<b>Station</b> & Co").build(),
  },

  // The sky brightness cell turned off, as for a station that measures only
  // whole lux and so reads 0 all night. The other four sky cells stay.
  sky_brightness_off: {
    hass: (dump) => rig(dump, UP).build(),
    config: { show_sky_brightness: false },
  },

  // The same station at dawn, reading 5692 lx beside `station`'s 0: sky
  // brightness spans five orders of magnitude, so it prints in significant
  // figures rather than a fixed number of decimals. The monitor reads unsafe,
  // as captured.
  daylight: { hass: (dump) => rig(dump, "dawn_flats").build() },

  // The ASCOM simulator, whose sky brightness has a fractional part.
  simulator: { hass: (dump) => rig(dump, "simulator_dome_following").build() },

  // `simulator` against seeing limits its 1.0″ FWHM crosses, so nothing is
  // invented: the Seeing cell warns. At the defaults, 4″ and 6″, it does not.
  simulator_seeing_limits: {
    hass: (dump) => rig(dump, "simulator_dome_following").build(),
    config: { seeing_warn: 0.5, seeing_danger: 1.5 },
  },

  // The pressure entity disabled: its cell is left out, not dashed, and the
  // other three atmosphere cells close up.
  pressure_disabled: { hass: (dump) => rig(dump, UP).without("weather_pressure").build() },

  // All three wind entities disabled: the whole wind section goes, rose and
  // title included.
  wind_disabled: {
    hass: (dump) =>
      rig(dump, UP)
        .without("weather_wind_speed", "weather_wind_gust", "weather_wind_direction")
        .build(),
  },

  // The source names its station, but no channel has an entity: a station's
  // first poll all `"NaN"`, or every channel disabled. A placeholder stands in
  // for the readings.
  station_unread: {
    hass: (dump) => {
      const channels = Object.keys(dump[UP].states)
        .filter((id) => id.startsWith("sensor.n_i_n_a_weather_") && id !== SOURCE)
        .map((id) => id.slice("sensor.n_i_n_a_".length));
      return rig(dump, UP).without(...channels).build();
    },
  },

  // `unsourced` on a poll where every channel came back `"NaN"`: each reads
  // `unknown`, which an available channel only does while its station is
  // connected. Must still read as connected, with every cell empty.
  // Fabricated: no capture has a station reporting nothing at all.
  unsourced_unread: {
    hass: (dump) => {
      const station = rig(dump, UP).without("weather_source");
      for (const id of Object.keys(dump[UP].states)) {
        if (id.startsWith("sensor.n_i_n_a_weather_") && id !== SOURCE) {
          station.override(id, "unknown");
        }
      }
      return station.build();
    },
  },

  // No station and no monitor, which is what a fresh install shows: the
  // not-connected panel in place of the whole body, under a grey banner.
  disconnected: { hass: (dump) => rig(dump, "equipment_disconnected").build() },

  // The station that served a midday reading — 37.6 °C, 80123 lx — through
  // two nights, still connected, beside a monitor reading safe: the frozen
  // warning in place of the safe banner, over dimmed readings.
  frozen: { hass: (dump) => rig(dump, FROZEN).build() },

  // `frozen` with the monitor reading unsafe, which still takes the banner;
  // the header carries the freeze. The verdict is invented as `unsafe`'s is.
  frozen_unsafe: { hass: (dump) => rig(dump, FROZEN).override(SAFETY, "on").build() },

  // `frozen` folded to its header, which cues the freeze.
  frozen_folded: { hass: (dump) => rig(dump, FROZEN).build(), folded: ["card"] },

  // The lost link: must not read as the unconfigured rig above.
  ...linkScenarios(),

  // `unreachable` with the source and the monitor's connectivity disabled: the
  // hub's rows still tell it from an unconfigured rig.
  unreachable_undiagnosed: {
    hass: (dump) =>
      rig(dump, "nina_unreachable")
        .without("weather_source", "safety_monitor_connected")
        .build(),
  },

  // A live station with the monitor not yet seen since Home Assistant
  // restarted: both monitor rows are Home Assistant's restored placeholder.
  // Must read as a monitor not connected, above live weather.
  restored_monitor: {
    hass: (dump) =>
      rig(dump, UP).restored(LINK).restored(SAFETY).build(),
  },

  // Folded to its header: the safety banner stays, and so does the dew alert,
  // which is `dew`'s. No wind rose is drawn.
  folded: {
    hass: (dump) =>
      rig(dump, UP).override(TEMPERATURE, 22.0).override(HUMIDITY, 91.0).build(),
    folded: ["card"],
  },

  // `unsafe_dew` folded to its header: the UNSAFE banner and no dew alert.
  folded_unsafe_dew: {
    hass: (dump) =>
      rig(dump, UP)
        .override(TEMPERATURE, 22.0)
        .override(HUMIDITY, 91.0)
        .override(SAFETY, "on")
        .build(),
    folded: ["card"],
  },

  // Two sections folded to their headings, and the wind rose not drawn.
  folded_sections: {
    hass: (dump) => rig(dump, UP).build(),
    folded: ["atmosphere", "wind"],
  },

  // `limits` with every section folded: Atmosphere and Wind cue the danger
  // they hide; Sky conditions, which `TIGHT` leaves benign, cues nothing.
  folded_cues: {
    hass: (dump) => rig(dump, UP).build(),
    config: TIGHT,
    folded: ["atmosphere", "wind", "sky"],
  },

  // `limits` folded to its header, which cues the worst of the readings.
  folded_card_cue: { hass: (dump) => rig(dump, UP).build(), config: TIGHT, folded: ["card"] },

  // Home Assistant hands every card a new `hass` when any entity changes. One
  // outside the rig changes nothing the card reads, so nothing after `nothing
  // drawn` is drawn. The added row stands for any other integration's entity.
  unrelated_update: {
    hass: (dump) => rig(dump, UP).build(),
    act: ({ dump, hand, frame }) => ({
      "another integration's entity changes": () =>
        hand(rig(dump, UP).add("sensor.grid_power", 1234, { unit_of_measurement: "W" }).build()),
      "nothing drawn": frame,
    }),
  },

  // The station's dawn reading after `station`'s: the wind has turned and
  // risen, so the rose is drawn again after `drawn again`.
  station_update: {
    hass: (dump) => rig(dump, UP).build(),
    act: ({ dump, hand, frame }) => ({
      "the station reads again": () => hand(rig(dump, "dawn_flats").build()),
      "drawn again": frame,
    }),
  },
};
