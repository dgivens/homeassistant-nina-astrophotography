# Card harness

The eight Lovelace cards run in a browser. Neither test suite renders one, so
everything below `setConfig`/`set hass` — the shadow DOM, the canvases, every
branch that decides what to draw — is reached by nothing in CI. This is how you
reach it by hand.

Two tools, answering different questions:

| | Question | Needs |
|---|---|---|
| `ops.mjs` | did this change alter what the card draws? | node |
| `render.html` | does it look right? | a browser |

Neither is a test. The automated version is issue #95. Some unit tests run on
the harness all the same: `tests/unit/test_observatory_lost.py` runs observatory
scenarios through `ops.mjs` by name and asserts on their markup, so renaming
one or changing its state is a test change; `test_sky_map_paints.py` and
`test_sky_map_galactic.py` drive the sky map on the stub DOM and `rig()`
directly.

## The data is not made up

Both read `tests/ha/snapshots/card_states.json`, which
`tests/ha/test_card_states.py` regenerates from the fake rig: captured wire
data, one mapper and one platform table later. It holds the whole `hass` a card
is handed — `states`, plus the `entities` and `devices` registries a card
resolves ids from.

A scenario therefore composes by **subtracting** from a real rig, never by
inventing one. `Rig.override` exists for what the corpus cannot produce, and a
scenario using it says why at the call site.

Regenerate it with the rest of the snapshots, in its own commit:

```bash
uv run --group test-ha pytest tests/ha/test_card_states.py -q   # writes, then fails
```

The main dumps come from three rig states: `site_configured` (everything up, with an
observing site), `equipment_disconnected` (the drivers down) and `dawn_flats`
(a whole night's session, dumped from inside it). Only the last holds a
session: it is measured against the clock, and the other two are dumped on a
later day than their night, so the image history is all their frames carry.
`site_configured_us_customary` is `site_configured` again on a US customary
instance — Home Assistant's own conversion to °F, mph and inHg, which is what a
card that assumed the integration's units gets wrong. `nina_not_answering` is
`site_configured` one missed poll later, inside the outage grace: every reading
held, and `reachable` `off`. `nina_unreachable` is `site_configured` after
N.I.N.A. stops answering for good — every entity but `reachable`
`unavailable`, hub and equipment alike, which is how a card tells a lost link
from a driver that is merely down. A display unit picked for one entity is `Rig.displayedIn`,
and a scenario using it must draw what the same reading in its own unit does.
Device ids are pseudonyms — Home Assistant mints fresh ones per run — and the
image entities' access tokens read `<per run>`. `hass.config` is the test
instance's own latitude and time zone, `US/Pacific`, so a card prints a clock
time in Pacific time whatever offset the rig stamped it with.

## Did this change alter what the card draws?

`ops.mjs` runs a card under node against stub DOM and a canvas that logs every
call instead of drawing it, then prints the log. The point is the diff: record
before a refactor and after, and output that has not moved says the change was
one.

```bash
WWW=custom_components/nina_astrophotography/www
OLD=$(mktemp -d)
git archive <before> $WWW | tar -x -C $OLD --strip-components=3
node tools/card-harness/ops.mjs $OLD/nina-sky-map-card.js tracking > $OLD/ops.txt
node tools/card-harness/ops.mjs $WWW/nina-sky-map-card.js tracking | diff $OLD/ops.txt -
```

Extract the whole of `www/`, not the card alone: a card imports the shared
modules beside it, so a lone copy dies with `ERR_MODULE_NOT_FOUND`, and the old
card has to run against the modules of its own commit. Run the shipped
`ops.mjs`, which finds the dump relative to its own path.

The scenario file is named after the card, which `ops.mjs` takes from the
file's name; `--card=<name>` names it for a copy saved under another. `--html`
prints the rendered markup too.

Two sources of noise are pinned, or a card would differ from itself: the sky
map twinkles stars with `Math.random()` and pulses the meridian off `Date.now()`.

A log is not a picture. It proves two versions agree, not that either is right.

## Does it look right?

`render.html` lays a card's scenarios out side by side in a real browser —
the only thing here that exercises layout, fonts, `<canvas>` and the shadow DOM
for real.

```bash
node tools/card-harness/serve.mjs              # from the repo root; a port may follow
open "http://127.0.0.1:8901/tools/card-harness/render.html?card=nina-sky-map-card"
```

`serve.mjs` serves the repo on the loopback address, and answers every picture
a card asks Home Assistant for with a sample: a synthetic 3:2 star field it
draws itself, never a captured frame. That covers the image panel's frames and
thumbnails, the live stack, and the site camera's `entity_picture`, at whatever
width each asks for. So the image cards render loaded, with their overlays,
pills and spinner hand-off over a picture, and the live stack and site camera
take its shape. `&images=fail` has the server refuse every one of them
instead, which is each card's failed state: the image panel's no-image panel
and dimmed thumbnails, and the live stack's and site camera's "Could not
load". It goes by the page asking, so two tabs can show both.

Each card is laid out 320 px wide, the narrowest column a Sections view
uses, and `&width=500` lays it out at the widest, however many scenarios the
page holds: the row scrolls sideways rather than narrowing them.

`&theme=light` sets Home Assistant's default light theme on the page. Without
it no theme is set, and a card draws in the dark colours it falls back to —
which is also all `ops.mjs` sees, since node resolves no stylesheet.

Served, not opened as a file: the cards are ES modules that import each other,
and a `file://` origin refuses. `?scenario=` renders one of them alone. The page
title carries the error count, and a scenario that throws shows its stack in
place rather than taking the others down.

## Adding a card

Write `scenarios/<card name>.mjs` exporting `scenarios`, keyed by name:

```js
{
  hass: (dump) => rig(dump, "site_configured").without("site_latitude").build(),
  config: { device_id: "hub" },    // optional, straight to setConfig
  attached: true,  // optional: the element is on a page, see below
  events: (dump) => [{ type: "nina_image_save", data: { … } }],  // optional
  after: (dump) => [rig(dump, "nina_unreachable").build()],  // optional
  reconfigure: [{ show_strip: false }],  // optional, later configs
  folded: ["card"],  // optional, sections folded as a viewer would
  images: "hold",  // optional: images load only when `act` says
  act: ({ load, log, dump, hand, frame }) => ({ "pressed": (card) => … }),  // optional
  storage: { "<key>": "1" },  // optional: what the browser holds, or "refused"
}
```

`folded` names the sections to fold on this card alone, without touching the
browser's storage; `"card"` is the whole card. `render.html` clears any fold a
click left in storage when it loads, so one session's clicks do not carry into
the next screenshot.

`Rig.add` is for a row from another integration, which no rig state can hold:
the site camera card's camera entity.

`after` is later `hass` objects, handed over in turn after the first render —
for a card whose output depends on what it showed before, such as the image
panel taking a newly saved frame. Each is logged as `hass`; the markup printed
is what the last left. `Rig.changedAt(date)` stamps `last_changed`, measured
against the pinned `Date.now()`; `Rig.restored(id)` swaps a row for core's
restored placeholder; `Rig.beforeSetup()` drops every row but keeps the
registry, as Home Assistant does before the entry sets up; `linkScenarios()`
is the shared set of lost-link scenarios. A brief outage is not one of them:
the integration keeps the last data through it, so a card never sees it.

`reconfigure` is later configs, handed to `setConfig` in turn once the states
are in, as the card editor does on every edit to a card it has already
rendered. Each is logged as `setConfig <config>`, and the card is drawn again
as after its first render. Unlike `act`, `render.html` applies them too, so
the browser shows what a config change leaves.

`events` are bus events `ops.mjs` fires at whatever the card subscribed to,
once the first render has settled; each is logged, so the lines after it are
what it set off. `render.html` fires none.

`act` is what a viewer does once the states are in: named steps, each a
function of the card, run in order and logged as `act <name>`. An element's
`click()` runs the card's own click handlers, and each action a press calls is
logged as `callService <domain>.<service> <data>`, carried out by nothing.
Under `ops.mjs` every image fails at once unless `images` is `"hold"`; then
each stays in flight until a step calls `load()`, so a scenario can act while
one is loading. `log` lets a step record what is on screen at that point,
which the final markup cannot show, and `hand(hass)` gives the card a later
state built from `dump`, as `after` does, between two steps. Neither a step
nor `hand` fires the animation frame a render queues; `frame()` does, so a step
that changes what a canvas shows is followed by one. `render.html` runs no
steps.

Node has no `localStorage`, so a card's stored choices are neither read nor
written unless the scenario has `storage`: the keys the browser holds before
the card loads. Each write is then logged as `stored <key>=<value>` or
`unstored <key>`. `"refused"` is a browser that blocks site data, where every
call throws.

A card paints its canvas on an animation frame, which node never fires, so
`ops.mjs` runs the ones the *first* render queued, and `frame()` later ones.

Nothing here appends the element to a page, so its `isConnected` is unset and
a card that checks it starts no timer. `attached` sets it, for a card that
paints only on an attached element: the sky map. Its flip warning queues the
next pulse on a timer that does not fire before `ops.mjs` exits, so the pulse
is logged as one paint and seen only in `render.html`.
