/**
 * Print a card's rendered HTML and every canvas op, for one scenario.
 *
 *   node tools/card-harness/ops.mjs <card.js> <scenario> [--card=<name>] [--html]
 *
 * The point is the diff. Record a card before a refactor and after it; an
 * output that has not moved says the change was a refactor, and a diff is the
 * list of what it altered:
 *
 *   WWW=custom_components/nina_astrophotography/www
 *   OLD=$(mktemp -d)
 *   git archive <before> $WWW | tar -x -C $OLD --strip-components=3
 *   node tools/card-harness/ops.mjs $OLD/nina-sky-map-card.js tracking > $OLD/ops.txt
 *   node tools/card-harness/ops.mjs $WWW/nina-sky-map-card.js tracking | diff $OLD/ops.txt -
 *
 * The card is a path, so an older copy of one can be run against the same data.
 * Extract all of `www/`: a card imports the shared modules beside it, and an
 * old card needs its own commit's. Its scenarios come from
 * `scenarios/<card name>.mjs`, the name taken from the file's — hence `--card`
 * for a copy saved under another name.
 */

import { readFile } from "node:fs/promises";
import { basename, dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { install } from "./dom.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const DUMP = join(HERE, "..", "..", "tests", "ha", "snapshots", "card_states.json");

const [card, name, ...flags] = process.argv.slice(2);
if (!card || !name) {
  console.error("usage: node ops.mjs <card.js> <scenario> [--card=<name>] [--html]");
  process.exit(2);
}

const dump = JSON.parse(await readFile(DUMP, "utf8"));

const which =
  flags.find((flag) => flag.startsWith("--card="))?.slice("--card=".length) ??
  basename(card, ".js");
const file = join(HERE, "scenarios", `${which}.mjs`);
let scenarios;
try {
  ({ scenarios } = await import(pathToFileURL(file).href));
} catch {
  console.error(`no scenarios for "${which}" (${file}) — pass --card=<card name>`);
  process.exit(2);
}
const scenario = scenarios[name];
if (!scenario) {
  console.error(`no scenario "${name}" — have: ${Object.keys(scenarios).join(", ")}`);
  process.exit(2);
}

const { log, element, html, nodes, frame, load } = install({
  ...scenario.viewport,
  images: scenario.images,
});

// The card registers its element as a side effect of being imported, and logs
// its version banner doing it. Stdout is the record, so the banner goes aside.
const banner = console.info;
console.info = (...args) => process.stderr.write(`${args.join(" ")}\n`);
await import(pathToFileURL(card).href);
console.info = banner;
const Card = element();
if (!Card) {
  console.error(`${card} defined no custom element`);
  process.exit(1);
}

// Node has no `localStorage`. A scenario's `storage` is what the browser holds
// before the card loads, and every write after that is logged; `"refused"` is
// a browser that blocks site data.
if (scenario.storage) {
  const refused = scenario.storage === "refused";
  const held = new Map(refused ? [] : Object.entries(scenario.storage));
  const guard = (run) => (...args) => {
    if (refused) throw new Error("storage refused");
    return run(...args);
  };
  globalThis.localStorage = {
    getItem: guard((key) => held.get(key) ?? null),
    setItem: guard((key, value) => {
      log.push(`stored ${key}=${value}`);
      held.set(key, value);
    }),
    removeItem: guard((key) => {
      if (held.delete(key)) log.push(`unstored ${key}`);
    }),
  };
}

const instance = new Card();
// Nothing here appends the element to a page; `attached` says it is on one.
if (scenario.attached) instance.isConnected = true;
instance.setConfig(scenario.config ?? {});
instance._collapse?.preset(...(scenario.folded ?? []));
const hass = scenario.hass(dump);
// The image panel signs each image path before loading it. The path names the
// entity the proxy resolves a rig by, so the request is the record; the answer
// is the path unsigned, which nothing serves.
hass.callWS = async (message) => {
  log.push(`callWS ${JSON.stringify(message)}`);
  return { path: message.path };
};
// A command a card sends is the record; nothing carries it out.
hass.callService = async (domain, service, data) => {
  log.push(`callService ${domain}.${service} ${JSON.stringify(data)}`);
};
// Held so a scenario's `events` can be fired at whichever the card subscribed.
const subscribed = [];
hass.connection = {
  subscribeEvents: async (callback, type) => {
    subscribed.push({ callback, type });
    return () => {};
  },
};
instance.hass = hass;
// Node fires no animation frames, so the one the render queued is run here.
frame();

// A load the card started — a signed path, then the image behind it — settles
// on later ticks, and what it leaves on screen is part of the output.
await new Promise((resolve) => setTimeout(resolve));

// Bus events, fired after the first render has settled. Each is logged, so the
// lines that follow it — a signed path, say — are what the event set off.
for (const { type, data } of scenario.events?.(dump) ?? []) {
  log.push(`event ${type} ${JSON.stringify(data)}`);
  for (const sub of subscribed) if (sub.type === type) sub.callback({ event_type: type, data });
  await new Promise((resolve) => setTimeout(resolve));
}

// Later states, handed over in turn; the output is what the last one left.
const hand = (next) => {
  log.push("hass");
  instance.hass = {
    ...next, callWS: hass.callWS, callService: hass.callService, connection: hass.connection,
  };
};
for (const next of scenario.after?.(dump) ?? []) {
  hand(next);
  await new Promise((resolve) => setTimeout(resolve));
}

// Later configs, handed in turn to the card already rendered, as the card
// editor does on every edit; each is drawn as the first render was.
for (const config of scenario.reconfigure ?? []) {
  log.push(`setConfig ${JSON.stringify(config)}`);
  instance.setConfig(config);
  frame();
  for (let tick = 0; tick < 5; tick++) await new Promise((resolve) => setTimeout(resolve));
}

// What a viewer does once the states are in: each step is a function of the
// card, logged by its name, so the lines after it are what it set off. A step
// can start a load that queues another, so each gets a few ticks to settle.
for (const [step, act] of Object.entries(scenario.act?.({ load, log, dump, hand, frame }) ?? {})) {
  log.push(`act ${step}`);
  act(instance);
  for (let tick = 0; tick < 5; tick++) await new Promise((resolve) => setTimeout(resolve));
}

if (flags.includes("--html")) {
  console.log("--- html ---");
  console.log(html().replace(/\s+/g, " ").trim());
  console.log("--- nodes ---");
  console.log(nodes());
  console.log("--- canvas ---");
}
console.log(log.join("\n"));
// Don't wait on a timer the card left pending.
process.exit(0);
