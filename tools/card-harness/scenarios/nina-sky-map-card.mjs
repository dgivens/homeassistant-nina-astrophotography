/**
 * Rig states for `nina-sky-map-card`, composed out of the committed dump.
 *
 * `site_configured` is the rig with everything up and an observing site;
 * `equipment_disconnected` is the same rig with the drivers down.
 */

import { flipScenarios, linkScenarios, rig } from "../hass.mjs";

const FLIP = "sensor.n_i_n_a_mount_time_to_meridian_flip";
const CAMERA = "sensor.n_i_n_a_camera_gain";

// The map paints only on an element attached to a page, so every one is.
const attached = (all) =>
  Object.fromEntries(Object.entries(all).map(([name, s]) => [name, { attached: true, ...s }]));

export const scenarios = attached({
  // Every id resolved, and the rig reporting where it is.
  tracking: { hass: (dump) => rig(dump, "site_configured").build() },

  // The same rig with no registry, which is the prefix fallback. Its ops must
  // match `tracking`'s: the same entities, reached the other way.
  templated: {
    hass: (dump) => rig(dump, "site_configured").unresolvable().build(),
    config: { latitude: 31.5478 },
  },

  // No site sensor, so Home Assistant's own latitude is what is left — a
  // different sky, and the one a hosted rig must not be drawn at.
  home_latitude: {
    hass: (dump) => rig(dump, "site_configured").without("site_latitude").build(),
  },

  // `latitude:` left empty in YAML, and one no place has: both are the rig's
  // site, so each must draw what `tracking` does.
  latitude_empty: { hass: (dump) => rig(dump, "site_configured").build(), config: { latitude: null } },
  latitude_impossible: {
    hass: (dump) => rig(dump, "site_configured").build(),
    config: { latitude: 385 },
  },

  // The override as YAML text, which must draw what `templated` does.
  latitude_as_text: {
    hass: (dump) => rig(dump, "site_configured").unresolvable().build(),
    config: { latitude: "31.5478" },
  },

  // Neither, which is a dashboard with no location configured at all.
  no_latitude: {
    hass: (dump) =>
      rig(dump, "site_configured").without("site_latitude").home(undefined).build(),
  },

  // The time to the flip shown in hours, which must draw what `tracking` does.
  flip_in_hours: {
    hass: (dump) =>
      rig(dump, "site_configured").displayedIn(FLIP, "h", 1 / 60).build(),
  },

  // Twenty minutes out, inside the warning window of a profile whose flip can
  // fire ten minutes before the countdown ends: the canvas warns. The reading is
  // invented — the corpus never caught a mount this close to its flip.
  flip_soon: {
    hass: (dump) => rig(dump, "site_configured").override(FLIP, 20).build(),
  },

  // N.I.N.A. waiting to flip, then slewing: the header and the meridian say
  // which, where the countdown alone would show nothing.
  ...flipScenarios(),

  // The map enlarged in the card editor after the first render: the canvas
  // grows with it, so the horizon ring and the markers stay on it.
  resized: {
    hass: (dump) => rig(dump, "site_configured").build(),
    reconfigure: [{ map_size: 480 }],
    act: ({ log }) => ({
      "canvas measured": ({ _canvas: { width, height, style } }) =>
        log.push(`canvas ${width} by ${height}, styled ${style.width} by ${style.height}`),
    }),
  },

  // The drivers down: no stars, no pointing, and the disconnected chip.
  mount_down: { hass: (dump) => rig(dump, "equipment_disconnected").build() },

  // The lost link, which is not the mount disconnected: the last pointing
  // held and dimmed, or nothing to show and the link named.
  ...linkScenarios(),

  // Folded to its header: the map is not painted.
  folded: { hass: (dump) => rig(dump, "site_configured").build(), folded: ["card"] },

  // Folded, then unfolded: the map is painted as it opens.
  unfolded: {
    hass: (dump) => rig(dump, "site_configured").build(),
    folded: ["card"],
    act: ({ frame }) => ({
      "unfolded": (card) => {
        card._collapse.set("card", true);
        card._applyFolds();
        frame();
      },
    }),
  },

  // Home Assistant hands the card every state change in the instance: one to a
  // row the map is not drawn from paints nothing, and the mount's own repaints.
  repainted: {
    hass: (dump) => rig(dump, "site_configured").build(),
    act: ({ dump, hand, frame }) => ({
      "a camera row goes": (card) => {
        const { [CAMERA]: _gone, ...states } = card._hass.states;
        hand({ ...card._hass, states });
        frame();
      },
      "the mount disconnects": () => {
        hand(rig(dump, "equipment_disconnected").build());
        frame();
      },
    }),
  },
});
