/**
 * Rig states for `nina-image-panel-card`, composed out of the committed dump.
 *
 * No image bytes are in the corpus. In `ops.mjs` every load fails unless the
 * scenario holds it, and the panel shows its no-image state; `render.html`
 * shows every frame and thumbnail as `serve.mjs`'s sample star field, or with
 * `&images=fail` the no-image state and every thumbnail dimmed. What the
 * scenarios reach is everything around the picture — the overlay pills, the
 * stats row, the header, the ADU range, the strip's labels, all off the newest
 * frame's own `recent_frames` entry — and, in `ops.mjs`, the image paths the
 * card signs: the entity the proxy resolves a rig by, the frame's date, and
 * which frames a new save makes it fetch.
 *
 * `dawn_flats` is dumped from inside its own night, and its newest twenty
 * `recent_frames` are its dawn flats: the strip's six thumbnails are tagged
 * FLAT, and the readings are a flat's — ADU and a short exposure, no HFR, no
 * stars. The twenty lights behind them are what "Lights only" shows.
 *
 * `site_configured` is dumped on a later day than its night, so it has image
 * history but no session: a strip of lights with their own readings, no
 * session totals, and the camera exposing, which is the only capture where it
 * is.
 */

import { linkScenarios, rig, unscaled } from "../hass.mjs";

const NIGHT = "dawn_flats";

// The night one frame earlier: its newest `recent_frames` entry not yet
// saved, which `after` then hands over as the save, and every other entry one
// frame younger. A real `recent_frames` would also hold the flat that is 21st
// after the save; nothing here reads it.
const MEAN_ADU = "sensor.n_i_n_a_last_image_mean_adu";
const CHOICE = "nina-image-panel-card:n_i_n_a:lights-only";
// The sensor between an integration's reload and its first poll: unavailable,
// with no `recent_frames`.
const reloading = (dump) => rig(dump, NIGHT).restored(MEAN_ADU).build();
const before = (dump) => {
  const row = dump[NIGHT].states[MEAN_ADU];
  return rig(dump, NIGHT).override(MEAN_ADU, row.state, {
    ...row.attributes,
    recent_frames: row.attributes.recent_frames
      .slice(1)
      .map((frame) => ({ ...frame, age: frame.age - 1 })),
  });
};

const LAST_HFR = "sensor.n_i_n_a_last_image_hfr";

// A mosaic panel's name, as a sequence or Target Scheduler gives one.
const LONG_TARGET = "NGC 281 Pacman Nebula Mosaic Panel 2";

// `rigState` with every HFR `factor` times as many pixels, as a finer image
// scale — a longer focal length, or smaller pixels — measures the same stars.
// Star counts are kept, which such a scale would move a little; nothing grades
// them.
const magnified = (dump, rigState, factor) => {
  const states = dump[rigState].states;
  const scaled = (frame) => ({ ...frame, hfr: frame.hfr === null ? null : frame.hfr * factor });
  const last = Number(states[LAST_HFR].state);
  return rig(dump, rigState)
    .override(LAST_HFR, Number.isFinite(last) ? last * factor : states[LAST_HFR].state, {
      ...states[LAST_HFR].attributes,
      recent_lights: states[LAST_HFR].attributes.recent_lights.map(scaled),
    })
    .override(MEAN_ADU, states[MEAN_ADU].state, {
      ...states[MEAN_ADU].attributes,
      recent_frames: states[MEAN_ADU].attributes.recent_frames.map(scaled),
    });
};

// No `draw` hook: the ADU range is painted synchronously from `set hass`.

export const scenarios = {
  // Every id resolved, and a whole night behind the panel.
  night: { hass: (dump) => rig(dump, NIGHT).build() },

  // The same rig with no registry, which is the prefix fallback. Its output
  // must match `night`'s: the same entities, reached the other way. No
  // `prefix:` — the point is the id the card builds unaided.
  templated: { hass: (dump) => rig(dump, NIGHT).unresolvable().build() },

  // The exposure and the integration time shown in minutes, which must render
  // what `night` does.
  in_minutes: {
    hass: (dump) =>
      rig(dump, NIGHT)
        .displayedIn("sensor.n_i_n_a_last_image_exposure", "min", 1 / 60)
        .displayedIn("sensor.n_i_n_a_session_integration_time", "min", 60)
        .build(),
  },

  // No strip and no ADU range, which must still describe the flat: the frame
  // on screen is read from the attribute, not from the strip.
  bare: {
    hass: (dump) => rig(dump, NIGHT).build(),
    config: { show_strip: false, show_histogram: false },
  },

  // Both sections turned off in the card editor after the first render: hidden,
  // and the frame and its readings left as they are.
  turned_bare: {
    hass: (dump) => rig(dump, NIGHT).build(),
    reconfigure: [{ show_strip: false, show_histogram: false }],
  },

  // `bare` turned back on in the editor: the strip fetches its thumbnails and
  // the ADU range is drawn, as `night` does on its first render.
  bare_turned_on: {
    hass: (dump) => rig(dump, NIGHT).build(),
    config: { show_strip: false, show_histogram: false },
    reconfigure: [{}],
  },

  // Past their ranges: the frame is fetched at quality 100, which the proxy
  // serves, and the strip holds one tile.
  past_range: {
    hass: (dump) => rig(dump, NIGHT).build(),
    config: { quality: 150, strip_count: -3 },
  },

  // The strip shortened in the editor: its first three tiles kept, and no
  // thumbnail fetched.
  strip_shortened: {
    hass: (dump) => rig(dump, NIGHT).build(),
    reconfigure: [{ strip_count: 3 }],
  },

  // The quality changed, then the stretch turned off, with a frame on screen:
  // that frame is fetched again each time, and the thumbnails, also stretched
  // by N.I.N.A., with the stretch.
  restretched: {
    hass: (dump) => rig(dump, NIGHT).build(),
    images: "hold",
    act: ({ load, log }) => {
      const look = (card) => log.push(screen(card));
      return {
        "flat loads": load,
        "quality 50": (card) => card.setConfig({ quality: 50 }),
        "on screen": look,
        "flat loads again": load,
        "stretch off": (card) => card.setConfig({ quality: 50, stretch: false }),
        "flat and thumbnails load": load,
        "finally on screen": look,
      };
    },
  },

  // The quality changed while the newest frame is still loading: that frame
  // lands, then is fetched once more at the new quality.
  requality_mid_load: {
    hass: (dump) => rig(dump, NIGHT).build(),
    images: "hold",
    act: ({ load, log }) => {
      const look = (card) => log.push(screen(card));
      return {
        "quality 50": (card) => card.setConfig({ quality: 50 }),
        "flat loads": load,
        "on screen": look,
        "flat loads again": load,
        "finally on screen": look,
      };
    },
  },

  // Exposing, with lights in the history but none this session: the readings
  // are the frame's own, and the session totals empty. Its HFR is green in the
  // overlay and the stats row alike, held against the ten H lights before it.
  exposing: { hass: (dump) => rig(dump, "site_configured").build() },

  // The newest light gone soft, which no capture holds: its HFR a quarter
  // above the H lights before it, and a quarter fewer stars found, as faint
  // ones sink into the noise. Amber in both places, at 1.8 px, which a
  // long-focal-length rig would call sharp.
  soft: {
    hass: (dump) => {
      const row = dump.site_configured.states[MEAN_ADU];
      const [newest, ...older] = row.attributes.recent_frames;
      const soft = { ...newest, hfr: newest.hfr * 1.25, stars: Math.round(newest.stars * 0.75) };
      return rig(dump, "site_configured")
        .override(MEAN_ADU, row.state, { ...row.attributes, recent_frames: [soft, ...older] })
        .build();
    },
  },

  // `exposing` under a target name longer than any the corpus holds: at 320 px
  // the overlay caps it at 45% of the row and ends it in an ellipsis, beside
  // four pills. Renamed across its whole run, as the sequence would name it.
  long_target: {
    hass: (dump) => {
      const row = dump.site_configured.states[MEAN_ADU];
      const [{ target }] = row.attributes.recent_frames;
      const frames = row.attributes.recent_frames.map((frame) =>
        frame.target === target ? { ...frame, target: LONG_TARGET } : frame);
      return rig(dump, "site_configured")
        .override(MEAN_ADU, row.state, { ...row.attributes, recent_frames: frames })
        .build();
    },
  },

  // `exposing` as its third H light was saved: two lights before it in the
  // run are too few to hold it against, so its HFR is uncoloured in both
  // places.
  run_starting: {
    hass: (dump) => {
      const row = dump.site_configured.states[MEAN_ADU];
      const run = row.attributes.recent_frames.filter((frame) => frame.filter === "H");
      const { age } = run.at(-3);
      const frames = row.attributes.recent_frames
        .filter((frame) => frame.age >= age)
        .map((frame) => ({ ...frame, age: frame.age - age }));
      return rig(dump, "site_configured")
        .override(MEAN_ADU, frames[0].mean, { ...row.attributes, recent_frames: frames })
        .build();
    },
  },

  // Focus walking off through the H run, which no capture holds: each light
  // 3% softer than the one before, with fewer stars found to match. No light
  // is 15% over the ten before it, but the newest is over 25% softer than the
  // run's first three, so amber.
  drifting: {
    hass: (dump) => {
      const row = dump.site_configured.states[MEAN_ADU];
      const run = row.attributes.recent_frames.filter((frame) => frame.filter === "H");
      const frames = row.attributes.recent_frames.map((frame) => {
        const k = run.length - 1 - run.indexOf(frame);
        if (k >= run.length) return frame;
        const factor = 1 + 0.03 * k;
        return { ...frame, hfr: frame.hfr * factor, stars: Math.round(frame.stars / factor) };
      });
      return rig(dump, "site_configured")
        .override(MEAN_ADU, row.state, { ...row.attributes, recent_frames: frames })
        .build();
    },
  },

  // Thin cloud over the newest light, which no capture holds: 40% of the
  // stars found, and the bright ones left a little sharper. Not 5% over the
  // run, but too few stars to call it sharp, so uncoloured.
  clouded: {
    hass: (dump) => {
      const row = dump.site_configured.states[MEAN_ADU];
      const [newest, ...older] = row.attributes.recent_frames;
      const clouded = { ...newest, hfr: newest.hfr * 0.95, stars: Math.round(newest.stars * 0.4) };
      return rig(dump, "site_configured")
        .override(MEAN_ADU, row.state, { ...row.attributes, recent_frames: [clouded, ...older] })
        .build();
    },
  },

  // `lights_only`'s night at three times the HFR, as a rig at a third of its
  // image scale would measure it, which no capture is from: every light over
  // 4 px, and graded as `lights_only` grades it.
  long_focal_length: {
    hass: (dump) => magnified(dump, NIGHT, 3).build(),
    config: { lights_only: true },
  },

  // The night's flats from a 12- or 14-bit camera that does not scale to 16
  // bits. The ADU bar runs to that camera's full scale, so the whisker, median
  // and mean sit where `night` draws them, to well under a pixel. Only the
  // gridlines move, being in that camera's ADU: 10k is past a 12-bit camera's
  // full scale and left off, and at 14 bits its label sits left of its line.
  unscaled_12_bit: { hass: (dump) => unscaled(dump, NIGHT, 16).build() },
  unscaled_14_bit: { hass: (dump) => unscaled(dump, NIGHT, 4).build() },

  // `exposing`'s lights from a 12-bit camera: the background sits where
  // `exposing` draws it.
  exposing_12_bit: { hass: (dump) => unscaled(dump, "site_configured", 16).build() },

  // Four minutes into a ten-minute sub, the countdown and the bar. The dump is
  // taken at a later date than its capture, so its end has passed: this moves
  // the one reading a countdown needs to the harness's clock.
  counting_down: {
    hass: (dump) => {
      const end = "sensor.n_i_n_a_camera_exposure_end";
      const built = rig(dump, "site_configured")
        .override(end, new Date(Date.now() + 360_000).toISOString(),
          dump.site_configured.states[end].attributes)
        .build();
      built.states[end].last_changed = new Date(Date.now() - 240_000).toISOString();
      return built;
    },
  },

  // Forty seconds into an autofocus, two seconds into one of its 5 s
  // exposures: the header says so, with no countdown and no bar. No capture
  // holds a run in progress, so the run and the exposure it is taking are
  // moved onto `site_configured`, the one capture exposing.
  autofocus: {
    hass: (dump) => {
      const end = "sensor.n_i_n_a_camera_exposure_end";
      const af = "binary_sensor.n_i_n_a_focuser_autofocus_running";
      const states = dump.site_configured.states;
      const built = rig(dump, "site_configured")
        .override(af, "on", {
          ...states[af].attributes,
          started_at: new Date(Date.now() - 40_000).toISOString(),
        })
        .override(end, new Date(Date.now() + 3_000).toISOString(), states[end].attributes)
        .build();
      built.states[end].last_changed = new Date(Date.now() - 2_000).toISOString();
      return built;
    },
  },

  // The drivers down: no camera entities at all, no frames, and the session
  // totals zero.
  disconnected: { hass: (dump) => rig(dump, "equipment_disconnected").build() },

  // The lost link: the badge names it, not the camera.
  ...linkScenarios(),

  // A frame saved: the panel signs the new frame's path, and a thumbnail for
  // it alone, while the five older tiles move along.
  saved: {
    hass: (dump) => before(dump).build(),
    after: (dump) => [rig(dump, NIGHT).build()],
  },

  // The same with `refresh_on_save` off. With a frame on screen that frame
  // stays; in `ops.mjs` every load fails, so the panel, showing none, takes
  // the new one.
  saved_without_refresh: {
    hass: (dump) => before(dump).build(),
    after: (dump) => [rig(dump, NIGHT).build()],
    config: { refresh_on_save: false },
  },

  // Folded to its header, which still counts the session: no frame, thumbnail
  // or ADU range is asked for, even as `saved` saves another.
  folded: {
    hass: (dump) => before(dump).build(),
    after: (dump) => [rig(dump, NIGHT).build()],
    folded: ["card"],
  },

  // The ADU range folded to its heading: nothing drawn, the frame still loaded.
  folded_adu: { hass: (dump) => rig(dump, NIGHT).build(), folded: ["adu"] },

  // The strip folded to its heading: the frame loads, no thumbnail does.
  folded_strip: { hass: (dump) => rig(dump, NIGHT).build(), folded: ["strip"] },

  // The dawn flats passed over: the newest light on screen, and the strip its
  // lights, each fetched at its age behind the flats.
  lights_only: { hass: (dump) => rig(dump, NIGHT).build(), config: { lights_only: true } },

  // A flat saved while only lights are shown: no frame or thumbnail is fetched.
  lights_only_saved: {
    hass: (dump) => before(dump).build(),
    after: (dump) => [rig(dump, NIGHT).build()],
    config: { lights_only: true },
  },

  // The button pressed over a flat: the newest light is fetched.
  lights_only_pressed: {
    hass: (dump) => rig(dump, NIGHT).build(),
    act: () => ({ press: pressLightsOnly }),
  },

  // Pressed over a flat while a newer flat is still loading: the newer flat
  // never reaches the screen, and the spinner stays until the light does.
  lights_only_pressed_mid_load: {
    hass: (dump) => before(dump).build(),
    after: (dump) => [rig(dump, NIGHT).build()],
    images: "hold",
    act: ({ load, log }) => {
      const look = (card) => log.push(screen(card));
      return {
        "older flat loads": load,
        "Lights only pressed": pressLightsOnly,
        "on screen": look,
        "newer flat loads": load,
        "still on screen": look,
        "light loads": load,
        "finally on screen": look,
      };
    },
  },

  // Pressed while the newest frame, a light, is still loading: that load stands,
  // and nothing is fetched twice.
  lights_only_pressed_mid_light_load: {
    hass: (dump) => rig(dump, "site_configured").build(),
    images: "hold",
    act: ({ load }) => ({ "Lights only pressed": pressLightsOnly, "light loads": load }),
  },

  // The integration reloaded while the newest frame loads: the frame is shown
  // when it lands, and stays as the sensor returns.
  reloaded_mid_load: {
    hass: (dump) => rig(dump, NIGHT).build(),
    images: "hold",
    act: ({ load, log, dump, hand }) => {
      const look = (card) => log.push(screen(card));
      return {
        "sensor unavailable": () => hand(reloading(dump)),
        "flat loads": load,
        "on screen": look,
        "sensor back": () => hand(rig(dump, NIGHT).build()),
        "still on screen": look,
      };
    },
  },

  // Pressed while the sensor is unavailable: the flat stays until the list is
  // back, then gives way to the newest light.
  lights_only_pressed_while_reloading: {
    hass: (dump) => rig(dump, NIGHT).build(),
    images: "hold",
    act: ({ load, log, dump, hand }) => {
      const look = (card) => log.push(screen(card));
      return {
        "flat loads": load,
        "sensor unavailable": () => hand(reloading(dump)),
        "Lights only pressed": pressLightsOnly,
        "on screen": look,
        "sensor back": () => hand(rig(dump, NIGHT).build()),
        "then on screen": look,
        "light loads": load,
        "finally on screen": look,
      };
    },
  },

  // A browser that pressed the button before: lights, with the option unset.
  lights_only_remembered: {
    hass: (dump) => rig(dump, NIGHT).build(),
    storage: { [CHOICE]: "1" },
  },

  // The same browser on a card with no strip, so no button to press again:
  // the card's own setting stands, and the flat is fetched.
  lights_only_remembered_without_strip: {
    hass: (dump) => rig(dump, NIGHT).build(),
    storage: { [CHOICE]: "1" },
    config: { show_strip: false },
  },

  // Pressed on, then off: the choice is stored only while it differs from the
  // card's setting.
  lights_only_pressed_twice: {
    hass: (dump) => rig(dump, NIGHT).build(),
    storage: {},
    act: () => ({ "pressed on": pressLightsOnly, "pressed off": pressLightsOnly }),
  },

  // Storage refused: the press outlasts the card being configured again, so
  // no flat is fetched after it.
  lights_only_storage_refused: {
    hass: (dump) => rig(dump, NIGHT).build(),
    storage: "refused",
    act: () => ({
      "Lights only pressed": pressLightsOnly,
      "configured again": (card) => card.setConfig({}),
    }),
  },

  // Only calibration frames listed: the panel says no light has been taken.
  // `recent_frames` would hold the night's lights; they are removed to reach it.
  lights_only_no_lights: {
    hass: (dump) => {
      const row = dump[NIGHT].states[MEAN_ADU];
      const frames = row.attributes.recent_frames.filter((f) => f.image_type !== "LIGHT");
      return rig(dump, NIGHT)
        .override(MEAN_ADU, row.state, { ...row.attributes, recent_frames: frames })
        .build();
    },
    config: { lights_only: true },
  },
};

function pressLightsOnly(card) {
  card.shadowRoot.getElementById("lights-only").click();
}

// The main image's frame, by the date in its path, and whether the spinner is up.
function screen(card) {
  const node = (id) => card.shadowRoot.getElementById(id);
  const img = node("main-img");
  const date = img.style.display === "none"
    ? null
    : new URL(img.src ?? "", "http://x").searchParams.get("date");
  const spinning = node("spinner").classList.contains("active");
  return `screen ${date ?? "none"}${spinning ? ", spinner" : ""}`;
}
