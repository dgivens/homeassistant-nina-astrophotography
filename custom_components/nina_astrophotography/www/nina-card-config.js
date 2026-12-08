/**
 * Configuration shared by every card: the release, the registration, the
 * rig a card shows, numeric options, and the visual editor's form, which Home
 * Assistant renders from `getConfigForm()`.
 *
 * Not a card, so not in `frontend.py`'s `CARD_FILENAMES`.
 */

// The release, which `manifest.json` must match: a test holds them together.
export const VERSION = "2.11.0";

const DOCUMENTATION = "https://github.com/dgivens/homeassistant-nina-astrophotography#lovelace-cards";

/**
 * Define the card's element, list it in the card picker, and log its version.
 *
 * Guarded: a second definition of the same tag, from a stale 1.4.5 `/local/`
 * resource or a second copy of the module under another URL, would otherwise
 * throw and abort the rest of the card's module.
 */
export function registerCard(tag, element, { name, description, preview }) {
  if (!customElements.get(tag)) customElements.define(tag, element);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: tag, name, description, preview, documentationURL: DOCUMENTATION });
  console.info(
    `%c ${tag.toUpperCase()} %c v${VERSION} `,
    "background:#5bcfcf;color:#1c1c2e;font-weight:700;padding:2px 6px;border-radius:4px 0 0 4px",
    "background:#1c1c2e;color:#5bcfcf;font-weight:700;padding:2px 6px;border-radius:0 4px 4px 0",
  );
}

/**
 * The key a card stores a viewer's choices under, such as a folded section:
 * its `device_id`, or for a card that names no rig, the key earlier releases
 * stored them under, so they survive an upgrade.
 */
export function rigKey(config) {
  return config?.device_id || "n_i_n_a";
}

/**
 * What a card shows in place of its own content while two or more N.I.N.A.
 * instances leave its rig to be chosen (`RigEntities.unchosen`): the first
 * child of its `ha-card`, which takes the `awaiting-rig` class meanwhile.
 * `CARD_STYLE` shows it and hides the rest.
 */
export const CHOOSE_RIG = `
  <div class="choose-rig" role="status">
    <div class="choose-rig-title">Choose an N.I.N.A. instance</div>
    <div class="choose-rig-detail">More than one is set up, so this card shows
      none until you pick one in its settings.</div>
  </div>`;

/** The whole markup of a card that renders again, while it awaits its rig. */
export function chooseRigCard(style) {
  return `<style>${style}</style><ha-card class="awaiting-rig">${CHOOSE_RIG}</ha-card>`;
}

/**
 * A numeric option as YAML or the editor hands it: a number or a string of
 * one. Absent, `null`, blank or not a number reads as `fallback`, as the
 * editor sends a cleared field as `undefined`. A number outside `min`–`max`,
 * infinity included, is held to the nearest end, or with `clamp: false` reads
 * as `fallback` too. `integer` rounds it first.
 */
export function numberOption(
  value,
  { min = -Infinity, max = Infinity, fallback = null, integer = false, clamp = true } = {},
) {
  const text = typeof value === "string" ? value.trim() : value;
  // `Number` reads `null`, `""` and `true` as numbers.
  if (text === "" || (typeof text !== "number" && typeof text !== "string")) return fallback;
  let n = Number(text);
  if (Number.isNaN(n)) return fallback;
  if (integer) n = Math.round(n);
  if (n >= min && n <= max) return n;
  return clamp ? Math.min(Math.max(n, min), max) : fallback;
}

const RIG = {
  name: "device_id",
  label: "N.I.N.A. instance",
  helper: "Only needed with two or more N.I.N.A. instances. The hub or any of its equipment.",
  selector: { device: { filter: { integration: "nina_astrophotography" } } },
};

/**
 * The form for a card whose own options are `fields`.
 *
 * `label` and `helper` are read back by `computeLabel`/`computeHelper`. `ha-form`
 * displays `default` but never saves it, and sends a cleared field as
 * `undefined`, so `setConfig` applies every default itself.
 */
export function configForm(fields = []) {
  return standaloneForm([RIG, ...fields]);
}

/** The form for a card that reads no rig, so offers no instance. */
export function standaloneForm(fields) {
  return {
    schema: fields,
    computeLabel: (schema) => schema.label ?? schema.name,
    computeHelper: (schema) => schema.helper,
  };
}
