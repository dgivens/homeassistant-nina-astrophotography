/**
 * Rig states for `nina-frame-stats-card`, composed out of the committed dump.
 *
 * `dawn_flats` is the one state dumped from inside its own night, so it is the
 * one with a session: 55 lights over four targets and five filters, the newest
 * 24 of them through S, and the dawn flats after them. That reaches the target
 * boundaries, a colour per filter and the HFR trend, which needs ten frames in
 * the run; it reads Stable. The flats never reach `recent_lights`, so
 * the charts hold lights alone, and the header counts lights rather than the
 * 122 frames the count sensor reports.
 *
 * Every captured light has a filter from one wheel of single letters, so the
 * filter scenarios relabel that night rather than invent one. Every captured
 * camera delivers 16-bit data, so the bit-depth scenarios divide that night's
 * ADU by a power of two, which is exact, rather than invent a camera.
 *
 * The newest run — the lights since the last target change sharing the newest
 * light's filter, exposure, gain and offset — scales every chart and bounds
 * the trend. The night truncated at earlier lights reaches a run of one and a
 * run read across interleaved filters; every captured light shares one gain,
 * so a run split by gain relabels some.
 *
 * With nothing pinned, the avg / best box reads the newest light's filter's
 * breakdown row. A pressed row of the filter table pins its filter: the boxes
 * read that filter's newest light and its breakdown row, and the run ending at
 * that light scales the charts and bounds the trend. The `pinned_` scenarios
 * press rows, each followed by a `frame` step that draws what the press
 * queued. Pinning L reaches an earlier run read across interleaved filters,
 * and pinning O a run of one. A filter with a breakdown row but no light in
 * the series is reached by taking the night's oldest light, its only O, out of
 * the series: a night longer than the series loses its first filters' lights
 * that way while their rows stay. A pin outlives a later update and a lost
 * link, and goes with a breakdown that no longer holds its filter.
 *
 * No captured light lacks a reading or repeats one across a run, so those
 * scenarios edit the lights. None is shorter than 180 s either, so the short
 * exposure scenarios give the newest light the 0.5 s of the night's R, G and L
 * flats. Not reached: a trend that reads Improving or Degrading, since the
 * newest ten S frames hold steady.
 *
 * `site_configured` holds no session, because it is dumped on a later day than
 * its night. That is the empty card, and it is also what a new night shows
 * before its first light.
 */

import { safe } from "../../../custom_components/nina_astrophotography/www/nina-units.js";
import { linkScenarios, rig, unscaled } from "../hass.mjs";

const NIGHT = "dawn_flats";
const EXPOSURE = "sensor.n_i_n_a_last_image_exposure";
const INTEGRATION = "sensor.n_i_n_a_session_integration_time";
const HFR = "sensor.n_i_n_a_last_image_hfr";
const AVG_HFR = "sensor.n_i_n_a_session_avg_hfr";
const FILTER = "sensor.n_i_n_a_last_image_filter";
const WHEEL = "select.n_i_n_a_filter_wheel_filter";
const STARS = "sensor.n_i_n_a_last_image_star_count";
const TARGET = "sensor.n_i_n_a_last_image_target";
const MEAN = "sensor.n_i_n_a_last_image_mean_adu";
const COUNT = "sensor.n_i_n_a_session_image_count";
const BEST_HFR = "sensor.n_i_n_a_session_best_hfr";
const REACHABLE = "binary_sensor.n_i_n_a_reachable";

// The night as it stood after its first `n` lights, before the flats: the
// lights after them taken away, and every last-image and session reading the
// card shows put back to what those lights make it. Each value is one a
// captured light carried, or a count, sum or mean of them — unless `edit`
// changes those lights first, for a reading no captured light has, and its
// caller says what it fabricates.
function asOf(dump, n, edit = (lights) => lights) {
  const states = dump[NIGHT].states;
  const lights = edit(states[HFR].attributes.recent_lights.slice(0, n));
  const newest = lights[lights.length - 1];
  const mean = (values) => values.reduce((total, v) => total + v, 0) / values.length;
  const hours = (some) => some.reduce((total, light) => total + light.exposure, 0) / 3600;
  const rows = (key) => Object.fromEntries(
    [...new Set(lights.map((light) => light[key]))].sort().map((name) => {
      const own = lights.filter((light) => light[key] === name);
      return [name, {
        count: own.length,
        hfr_mean: Number(mean(own.map((light) => light.hfr)).toFixed(3)),
        hfr_best: Number(Math.min(...own.map((light) => light.hfr)).toFixed(3)),
        integration_hours: Number(hours(own).toFixed(2)),
      }];
    }));
  const hfrs = lights.map((light) => light.hfr);
  return rig(dump, NIGHT)
    .override(HFR, newest.hfr, { ...states[HFR].attributes, recent_lights: lights })
    .override(STARS, newest.stars)
    .override(FILTER, newest.filter)
    .override(EXPOSURE, newest.exposure.toFixed(1))
    .override(TARGET, newest.target)
    .override(MEAN, newest.mean)
    .override(COUNT, n, { ...states[COUNT].attributes, light_count: n })
    .override(INTEGRATION, hours(lights).toFixed(1))
    .override(AVG_HFR, mean(hfrs),
      { ...states[AVG_HFR].attributes, by_filter: rows("filter"), by_target: rows("target") })
    .override(BEST_HFR, Math.min(...hfrs));
}

// The night with its filters renamed by `names`, captured name to new, where
// null takes the name away. Only labels change: each light, breakdown row and
// the last-filter reading keeps what the integration published, re-sorted by
// name as it sorts them, and a filter named null loses its row as a light
// with no filter has none. The wheel's slots and its current filter are
// renamed with them unless `wheel` is false; a slot whose lights lost their
// name keeps it.
function relabelled(dump, names, { wheel = true } = {}) {
  const states = dump[NIGHT].states;
  const label = (name) => (name in names ? names[name] : name);
  const slots = states[WHEEL].attributes.options.map(
    (slot) => (wheel ? label(slot) ?? slot : slot));
  const lights = states[HFR].attributes.recent_lights.map(
    (light) => ({ ...light, filter: label(light.filter) }));
  const byFilter = Object.fromEntries(
    Object.entries(states[AVG_HFR].attributes.by_filter)
      .map(([name, row]) => [label(name), row])
      .filter(([name]) => name !== null)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
  return rig(dump, NIGHT)
    .override(HFR, states[HFR].state, { ...states[HFR].attributes, recent_lights: lights })
    .override(AVG_HFR, states[AVG_HFR].state, { ...states[AVG_HFR].attributes, by_filter: byFilter })
    .override(FILTER, label(states[FILTER].state) ?? "unknown", states[FILTER].attributes)
    .override(WHEEL, wheel ? label(states[WHEEL].state) ?? states[WHEEL].state : states[WHEEL].state,
      { ...states[WHEEL].attributes, options: slots });
}

// The night with `recent_lights` passed through `edit`, for the readings no
// captured light has; each caller says what it fabricates.
function withLights(dump, edit) {
  const row = dump[NIGHT].states[HFR];
  return rig(dump, NIGHT).override(HFR, row.state,
    { ...row.attributes, recent_lights: edit(row.attributes.recent_lights) });
}

// The whole night with its newest light exposed for 0.5 s, and the readings
// that moves recomputed from the lights. The count sensor's state loses the
// flats, which the card does not show.
function shortNewest(dump) {
  const lights = dump[NIGHT].states[HFR].attributes.recent_lights;
  return asOf(dump, lights.length, (all) => all.map(
    (light, i) => (i === all.length - 1 ? { ...light, exposure: 0.5 } : light)));
}

// A step pressing the filter table's row for `name`, found by the
// `data-focus` key the card gives it, which holds the name as `safe()`
// escapes it. The card numbers each row by its place in the table.
function press(name) {
  return (card) => {
    const rows = card.shadowRoot.innerHTML.matchAll(
      /id="filter-row-(\d+)"[^>]*?data-focus="([^"]*)"/g);
    const index = [...rows].find(([, , key]) => key === `filter:${safe(name)}`)?.[1];
    if (index === undefined) throw new Error(`no row for ${name}`);
    card.shadowRoot.getElementById(`filter-row-${index}`).click();
  };
}

// No `draw` hook: the three sparklines are painted from the frame a render
// queues. The runner fires the first render's; after a press, the scenario's
// own `frame` step does.

export const scenarios = {
  // Every id resolved, and the whole night charted.
  session: { hass: (dump) => rig(dump, NIGHT).build() },

  // The same rig with no registry, which is the prefix fallback. Its ops must
  // match `session`'s: the same entities, reached the other way. No `prefix:` —
  // the point is the id the card builds unaided.
  templated: { hass: (dump) => rig(dump, NIGHT).unresolvable().build() },

  // The exposure and the integration time shown in minutes, which must render
  // what `session` does.
  in_minutes: {
    hass: (dump) =>
      rig(dump, NIGHT)
        .displayedIn(EXPOSURE, "min", 1 / 60)
        .displayedIn(INTEGRATION, "min", 60)
        .build(),
  },

  // The same wheel under the names other rigs give it — bandwidths, spelled
  // out, any case. Its canvas ops must match `session`'s: a filter's colour is
  // its passband's, not its label's.
  wheel_names: {
    hass: (dump) =>
      relabelled(dump, {
        B: "Blue", L: "Lum", O: "OIII 3nm", R: "red", S: "SII 3nm",
      }).build(),
  },

  // A one-shot-colour rig's wheel of dual-band and broadband filters, named as
  // its owner typed them. Only UV reads as a passband (L); the other four take
  // spares in slot order, those that could pass for the wheel's G or H last,
  // so no two share one.
  dual_band: {
    hass: (dump) =>
      relabelled(dump, {
        L: "UV", R: "LPro", B: "L-eNhance", O: "HaOiii", S: "SiiOiii",
      }).build(),
  },

  // Names the wheel does not list, as renaming a slot mid-session leaves the
  // lights taken before it: each takes a spare in name order, the least like
  // the wheel's own passbands first.
  off_wheel: {
    hass: (dump) =>
      relabelled(dump, { B: "L-eNhance", L: "L-eXtreme" }, { wheel: false }).build(),
  },

  // A second luminance slot, a Clear beside the L: the first takes L's hue and
  // the Clear the first spare colour, so the two rows' dots differ.
  second_luminance: { hass: (dump) => relabelled(dump, { B: "Clear" }).build() },

  // Every R light with no filter name, as a wheel that dropped out for them
  // leaves them: nine lights over two targets, grey and hollow.
  unfiltered: { hass: (dump) => relabelled(dump, { R: null }).build() },

  // Every S light, the newest included, with no filter name: the avg / best
  // box has no filter's row to read, and reads a dash rather than a figure
  // over the other filters.
  unfiltered_newest: { hass: (dump) => relabelled(dump, { S: null }).build() },

  // Names as long as an owner types them: each is cut short in its table row,
  // the avg / best box's label, the Exposure box and the header, and nothing
  // wraps.
  long_names: {
    hass: (dump) =>
      relabelled(dump, {
        S: "Astrodon SII 3nm 36mm unmounted", B: "Baader CMOS-optimized Blue",
      }).build(),
  },

  // `long_names` with the long S pinned: the HFR box's label is cut short too,
  // and no box in the first row grows a line.
  long_names_pinned: {
    hass: (dump) =>
      relabelled(dump, {
        S: "Astrodon SII 3nm 36mm unmounted", B: "Baader CMOS-optimized Blue",
      }).build(),
    act: ({ frame }) => ({
      "S pressed": press("Astrodon SII 3nm 36mm unmounted"), drawn: frame,
    }),
  },

  // A night of one filter, the eight R lights of the frozen-weather capture: a
  // table of one row.
  one_filter: { hass: (dump) => rig(dump, "weather_frozen").build() },

  // The breakdown without the newest light's filter: the avg / best box says
  // it has no S totals rather than reading another filter's. The S row is
  // taken away, as a breakdown that reaches Home Assistant a moment after the
  // series lacks a new filter's row for that moment.
  newest_without_row: {
    hass: (dump) => {
      const row = dump[NIGHT].states[AVG_HFR];
      const others = Object.fromEntries(
        Object.entries(row.attributes.by_filter).filter(([name]) => name !== "S"));
      return rig(dump, NIGHT)
        .override(AVG_HFR, row.state, { ...row.attributes, by_filter: others })
        .build();
    },
  },

  // The same night with the average-HFR sensor disabled, so no breakdown and
  // no filter table, and the avg / best box reads a dash for S. The named
  // lights still say it is no one-shot-colour night: the unnamed ones stay
  // grey rather than taking a chart's colour.
  unfiltered_no_breakdown: {
    hass: (dump) => relabelled(dump, { R: null }).without("session_avg_hfr").build(),
  },

  // No light with a filter name, as a one-shot-colour camera with no wheel
  // reports them: no filter table, each chart in its own colour, and the avg /
  // best box reading the session's figures, as the night's one optical path.
  one_shot_colour: {
    hass: (dump) =>
      relabelled(dump, { B: null, L: null, O: null, R: null, S: null })
        .without("filter_wheel_filter")
        .build(),
  },

  // The first S light, after the Dark Shark's R run: a run of one, so every
  // chart is scaled with the whole night and nothing is faded.
  first_of_run: { hass: (dump) => asOf(dump, 32).build() },

  // Midway through the Dark Shark's L and B pairs, the newest an L: the run is
  // the fourteen L lights since the target changed, read across the B lights
  // between them, so the trend has its ten.
  interleaved: { hass: (dump) => asOf(dump, 27).build() },

  // Earlier in the same pairs, the newest a B: seven B lights, too few for a
  // trend.
  interleaved_short: { hass: (dump) => asOf(dump, 21).build() },

  // Target Scheduler moving one filter between targets: the S run's first
  // sixteen lights relabelled to another of the night's targets, so NGC 281's
  // run is the newest eight. Too few for a trend, and every chart scales to
  // those eight. A label only, as with the filter relabels; the card
  // reads no per-target breakdown.
  target_rotation: {
    hass: (dump) => {
      const states = dump[NIGHT].states;
      const lights = states[HFR].attributes.recent_lights.map((light, i) =>
        (i >= 31 && i < 47 ? { ...light, target: "Wizard Nebula" } : light));
      return rig(dump, NIGHT)
        .override(HFR, states[HFR].state, { ...states[HFR].attributes, recent_lights: lights })
        .build();
    },
  },

  // A plan switching gain within one filter: the S run's first twelve lights
  // relabelled to gain 0, so a boundary marks the switch, the run is the
  // newest twelve at gain 100, the trend has its ten and names the gain. A
  // label only: the readings stay those of the captured lights, and the
  // charts rescale to the twelve.
  gain_switch: {
    hass: (dump) => {
      const states = dump[NIGHT].states;
      const lights = states[HFR].attributes.recent_lights.map((light, i) =>
        (i >= 31 && i < 43 ? { ...light, gain: 0 } : light));
      return rig(dump, NIGHT)
        .override(HFR, states[HFR].state, { ...states[HFR].attributes, recent_lights: lights })
        .build();
    },
  },

  // The night from a 12- or 14-bit camera that does not scale to 16 bits. The
  // chart draws a run by its span about its centre, so the pedestal, scaled
  // with the sky, cannot show: the ops match `session`'s but for the ADU
  // chart's numbers, which the 12-bit night prints to a decimal.
  unscaled_12_bit: { hass: (dump) => unscaled(dump, NIGHT, 16).build() },
  unscaled_14_bit: { hass: (dump) => unscaled(dump, NIGHT, 4).build() },

  // No lights in the session, so no charts: the waiting panel under the
  // header's session totals.
  waiting: { hass: (dump) => rig(dump, "site_configured").build() },

  // The lost link around `site_configured`, which holds no session: the link
  // named where the waiting panel would be.
  ...linkScenarios(),

  // The night one missed poll later, inside the grace: every reading held,
  // dimmed. `nina_not_answering` is `site_configured` with its reachable row
  // `off` and nothing else moved, so that row is all this takes from it.
  session_not_answering: {
    hass: (dump) =>
      rig(dump, NIGHT)
        .override(REACHABLE, "off", dump.nina_not_answering.states[REACHABLE].attributes)
        .changedAt(new Date(Date.now() - 15_000))
        .build(),
  },

  // The night, then the link lost past the grace: the header's totals stay
  // with the charts.
  session_lost: {
    hass: (dump) => rig(dump, NIGHT).build(),
    after: (dump) => [
      rig(dump, "nina_unreachable").changedAt(new Date(Date.now() - 45_000)).build(),
    ],
  },

  // Folded to its header, whose session totals stay: no chart is drawn.
  folded: { hass: (dump) => rig(dump, NIGHT).build(), folded: ["card"] },

  // Two charts folded to their headings; only the HFR chart is drawn.
  folded_charts: { hass: (dump) => rig(dump, NIGHT).build(), folded: ["stars", "adu"] },

  // Synthetic: the newest light with no stars found, which reports no HFR and
  // a count of zero. The HFR chart reads a dash for it, level with the light
  // before, and the star chart scales down to its zero.
  unmeasured_newest: {
    hass: (dump) => {
      const row = dump[NIGHT].states[HFR];
      const lights = row.attributes.recent_lights.map((light, i, all) =>
        (i === all.length - 1 ? { ...light, hfr: null, stars: 0 } : light));
      return rig(dump, NIGHT)
        .override(HFR, "unknown", { ...row.attributes, recent_lights: lights })
        .override(STARS, 0)
        .build();
    },
  },

  // Synthetic: the newest light with no median, which the model allows. The
  // ADU chart reads a dash for it, level with the light before, rather than
  // plotting it at zero or at its mean.
  unmeasured_median: {
    hass: (dump) => withLights(dump, (lights) => lights.map(
      (light, i) => (i === lights.length - 1 ? { ...light, median: null } : light))).build(),
  },

  // Synthetic: no light carrying a median at all, as the card sees while Home
  // Assistant still runs the integration from before it, until the restart:
  // the ADU chart is left empty, and the other two draw as in `session`.
  no_median: {
    hass: (dump) => withLights(dump, (lights) => lights.map(
      ({ median: _, ...light }) => light)).build(),
  },

  // Synthetic: every S light given the newest's star count, so the run is
  // level and the star chart prints its high alone.
  level_run: { hass: (dump) => withLights(dump, (lights) => lights.map(
    (light) => (light.filter === "S" ? { ...light, stars: lights.at(-1).stars } : light))).build() },

  // Synthetic: the newest light exposed for 0.5 s, as a short light on a
  // bright target is. Only the Exposure box is under test, so its HFR, stars
  // and ADU stay the 600 s light's rather than being invented too. A run of
  // one, and the Exposure box reads 0.5 s rather than a rounded 1.
  short_exposure: { hass: (dump) => shortNewest(dump).build() },

  // Synthetic: `short_exposure` with S pinned, so the Exposure box reads
  // 0.5 s off the light in the series rather than off the sensor.
  short_exposure_pinned: {
    hass: (dump) => shortNewest(dump).build(),
    act: ({ frame }) => ({ "S pressed": press("S"), drawn: frame }),
  },

  // L pinned: the fourteen L lights on the Dark Shark, read across the B
  // lights between them, scale every chart, and the newest L is marked; the
  // R and S lights after it are faded. The boxes read that L light, the
  // Exposure box naming its target and when it was taken, the trend its run,
  // and the session box L's row.
  pinned_earlier: {
    hass: (dump) => rig(dump, NIGHT).build(),
    act: ({ frame }) => ({ "L pressed": press("L"), drawn: frame }),
  },

  // O pinned: its one light, the night's first, is a run of one, so the night
  // is scaled whole and joined, with the O light marked and its value printed.
  pinned_run_of_one: {
    hass: (dump) => rig(dump, NIGHT).build(),
    act: ({ frame }) => ({ "O pressed": press("O"), drawn: frame }),
  },

  // S, the newest light's filter, pinned: the ops after `drawn` match
  // `session`'s.
  pinned_newest: {
    hass: (dump) => rig(dump, NIGHT).build(),
    act: ({ frame }) => ({ "S pressed": press("S"), drawn: frame }),
  },

  // Pinned and let go: the ops after `drawn again` match `session`'s.
  pinned_and_released: {
    hass: (dump) => rig(dump, NIGHT).build(),
    act: ({ frame }) => ({
      "L pressed": press("L"), drawn: frame, "L pressed again": press("L"), "drawn again": frame,
    }),
  },

  // O pinned on the night with O's one light gone from the series: its row
  // stays, so the session box holds O's totals, while the other boxes and the
  // trend read a dash and the night is drawn faded, with nothing joined,
  // marked or printed.
  pinned_absent: {
    hass: (dump) => withLights(dump, (lights) => lights.slice(1)).build(),
    act: ({ frame }) => ({ "O pressed": press("O"), drawn: frame }),
  },

  // L pinned, then a day with no session, then the night again: the pin went
  // with the breakdown's L row and does not come back with it, so the ops
  // after `drawn again` match `session`'s.
  pinned_then_new_night: {
    hass: (dump) => rig(dump, NIGHT).build(),
    act: ({ dump, hand, frame }) => ({
      "L pressed": press("L"),
      drawn: frame,
      "no session": () => hand(rig(dump, "site_configured").build()),
      "night back": () => hand(rig(dump, NIGHT).build()),
      "drawn again": frame,
    }),
  },

  // L pinned while it is the newest light, then the rest of the night: the pin
  // holds through the update, so the ops after `drawn again` match
  // `pinned_earlier`'s after `drawn`, not `session`'s.
  pinned_through_update: {
    hass: (dump) => asOf(dump, 27).build(),
    act: ({ dump, hand, frame }) => ({
      "L pressed": press("L"),
      drawn: frame,
      "night goes on": () => hand(rig(dump, NIGHT).build()),
      "drawn again": frame,
    }),
  },

  // L pinned, then the link lost, whose session sensor carries no breakdown,
  // then the night again: the card holds the night through the outage, so
  // the pin holds, and the ops after `drawn again` match `pinned_earlier`'s
  // after `drawn`.
  pinned_through_outage: {
    hass: (dump) => rig(dump, NIGHT).build(),
    act: ({ dump, hand, frame }) => ({
      "L pressed": press("L"),
      drawn: frame,
      "link lost": () => hand(rig(dump, "nina_unreachable").build()),
      "drawn without the link": frame,
      "link back": () => hand(rig(dump, NIGHT).build()),
      "drawn again": frame,
    }),
  },

  // L pinned, then an entity outside the rig changing, which hands every card
  // a new `hass`: nothing the card reads moved, so the pin holds and nothing
  // after `nothing drawn` is drawn. The added row stands for any other
  // integration's entity.
  pinned_through_unrelated_update: {
    hass: (dump) => rig(dump, NIGHT).build(),
    act: ({ dump, hand, frame }) => ({
      "L pressed": press("L"),
      drawn: frame,
      "another integration's entity changes": () =>
        hand(rig(dump, NIGHT).add("sensor.grid_power", 1234, { unit_of_measurement: "W" }).build()),
      "nothing drawn": frame,
    }),
  },

  // The night one light short, then its last light saved: the charts after
  // `drawn again` match `session`'s.
  new_light: {
    hass: (dump) => asOf(dump, 54).build(),
    act: ({ dump, hand, frame }) => ({
      "light saved": () => hand(rig(dump, NIGHT).build()),
      "drawn again": frame,
    }),
  },
};
