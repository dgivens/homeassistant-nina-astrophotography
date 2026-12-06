/**
 * Configuration shared by every card: the release, the registration, the
 * fallback prefix, numeric options, and the visual editor's form, which Home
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

// Builds an entity id the registry cannot resolve: the slugified instance
// name, so `prefix:` is set for a renamed instance or a second rig.
export const DEFAULT_PREFIX = "n_i_n_a";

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

const FALLBACK = {
  type: "expandable",
  // Nameless, so `prefix` stays top-level instead of nesting under the section.
  name: "",
  title: "Entity id fallback",
  schema: [
    {
      name: "prefix",
      label: "Instance prefix",
      helper:
        "Builds the ids the registry cannot supply, such as the guider switch. "
        + "The instance name as it appears in entity ids; set it for a renamed "
        + "instance or a second rig.",
      default: DEFAULT_PREFIX,
      selector: { text: {} },
    },
  ],
};

/**
 * The form for a card whose own options are `fields`.
 *
 * `label` and `helper` are read back by `computeLabel`/`computeHelper`. `ha-form`
 * displays `default` but never saves it, and sends a cleared field as
 * `undefined`, so `setConfig` applies every default itself.
 */
export function configForm(fields = []) {
  return standaloneForm([RIG, ...fields, FALLBACK]);
}

/** The form for a card that reads no rig, so offers neither instance nor prefix. */
export function standaloneForm(fields) {
  return {
    schema: fields,
    computeLabel: (schema) => schema.label ?? schema.name,
    computeHelper: (schema) => schema.helper,
  };
}
