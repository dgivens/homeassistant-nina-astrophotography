// Run `nina-sky-map-card` under the card harness's stub DOM, for
// `test_sky_map_paints.py`, and count its paints: one `clearRect` each.
//
// Usage: node sky_map_paints.mjs <payload.json>, `{"reduced": bool}`: whether
// the viewer asks for reduced motion, which the card reads once on import.
//
// Prints `{reads, pulse}` without reduced motion: per rig, the rows a paint
// read and the rows whose replacement repainted, and per step of the pulse's
// lifecycle `[paints, timers]`. With it, `{reduced}`: per step
// `[paints, timers, listeners]`.
import { readFile } from "node:fs/promises";

import { install } from "../../tools/card-harness/dom.mjs";
import { rig } from "../../tools/card-harness/hass.mjs";

const FLIP = "sensor.n_i_n_a_mount_time_to_meridian_flip";

const { reduced } = JSON.parse(await readFile(process.argv[2], "utf8"));
const dump = JSON.parse(
  await readFile(new URL("../ha/snapshots/card_states.json", import.meta.url), "utf8"),
);

const { log, element, frame } = install();

// Held like the stub's animation frames: a pulse fires only when a step ticks.
const timers = new Map();
let handle = 0;
globalThis.setTimeout = (callback) => {
  timers.set(++handle, callback);
  return handle;
};
globalThis.clearTimeout = (id) => timers.delete(id);
const tick = () => {
  const pending = [...timers.values()];
  timers.clear();
  for (const callback of pending) callback();
};

const listeners = new Set();
const motion = {
  matches: true,
  addEventListener: (_type, listener) => listeners.add(listener),
  removeEventListener: (_type, listener) => listeners.delete(listener),
};
if (reduced) window.matchMedia = () => motion;

// The card logs its version banner on import, and stdout is the result.
const banner = console.info;
console.info = () => {};
await import("../../custom_components/nina_astrophotography/www/nina-sky-map-card.js");
console.info = banner;
const Card = element();

const RIGS = {
  site_configured: () => rig(dump, "site_configured").build(),
  // Inside the warning window; the corpus never caught a mount this close.
  flip_soon: () => rig(dump, "site_configured").override(FLIP, 20).build(),
  home_latitude: () => rig(dump, "site_configured").without("site_latitude").build(),
};

/** Paints `run` set off, counted in the log it grew. */
function paints(run) {
  const from = log.length;
  run();
  return log.slice(from).filter((line) => line.startsWith("clearRect")).length;
}

function attach(card) {
  card.isConnected = true;
  card.connectedCallback();
}

function detach(card) {
  card.isConnected = false;
  card.disconnectedCallback();
}

function mount(hass) {
  const card = new Card();
  card.setConfig({});
  attach(card);
  card.hass = hass;
  return card;
}

/**
 * The rows the first paint read, recorded through the `hass` it was handed,
 * then every row of the rig replaced by a copy in turn: those that repaint.
 */
function reads(base) {
  const read = new Set();
  let config = false;
  let recording = false;
  const states = new Proxy(base.states, {
    get(target, key, receiver) {
      if (recording && typeof key === "string" && key in target) read.add(key);
      return Reflect.get(target, key, receiver);
    },
  });
  const home = new Proxy(base.config, {
    get(target, key, receiver) {
      if (recording && key === "latitude") config = true;
      return Reflect.get(target, key, receiver);
    },
  });
  const card = mount({ ...base, states, config: home });
  recording = true;
  const first = paints(frame);
  recording = false;

  const handed = (change) => {
    card.hass = { ...base, ...change };
    const count = paints(frame);
    card.hass = base;
    frame();
    return count > 0;
  };
  const repainted = Object.keys(base.states).filter((id) =>
    handed({ states: { ...base.states, [id]: { ...base.states[id] } } }));
  const moved = handed({ config: { ...base.config, latitude: base.config.latitude + 1 } });
  detach(card);
  return {
    first,
    read: [...read].sort(),
    repainted: repainted.sort(),
    home: config ? (moved ? "repaints" : "stale") : "unread",
  };
}

/** Runs each step and records what it leaves: `[paints, timers, ...extra]`. */
function steps(card, script, extra = () => []) {
  return Object.fromEntries(
    Object.entries(script).map(([name, run]) => [
      name,
      [paints(() => run(card)), timers.size, ...extra()],
    ]),
  );
}

const fold = (card, open) => {
  card._collapse.set("card", open);
  card._applyFolds();
  frame();
};

let result;
if (reduced) {
  const card = mount(RIGS.flip_soon());
  result = {
    reduced: steps(card, {
      "warning attached": () => frame(),
      "reduced motion turned off": () => {
        motion.matches = false;
        for (const listener of listeners) listener();
        frame();
      },
      "detached": (c) => {
        detach(c);
        frame();
      },
    }, () => [listeners.size]),
  };
} else {
  result = {
    reads: Object.fromEntries(
      Object.entries(RIGS).map(([name, build]) => [name, reads(build())]),
    ),
  };
  const card = mount(RIGS.flip_soon());
  result.pulse = steps(card, {
    "warning attached": () => frame(),
    "pulse": () => {
      tick();
      frame();
    },
    "detached": (c) => {
      detach(c);
      frame();
    },
    "reported to while detached": (c) => {
      c.hass = RIGS.flip_soon();
      frame();
    },
    "reattached after five cycles": (c) => {
      for (let i = 0; i < 5; i++) {
        attach(c);
        detach(c);
      }
      attach(c);
      frame();
    },
    "five configs": (c) => {
      for (let i = 0; i < 5; i++) c.setConfig({});
      frame();
    },
    "folded": (c) => fold(c, false),
    "unfolded": (c) => fold(c, true),
    "warning cleared": (c) => {
      c.hass = RIGS.site_configured();
      frame();
    },
  });
}

process.stdout.write(JSON.stringify(result));
