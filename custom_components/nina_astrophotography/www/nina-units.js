/**
 * A row's state, attributes and number, readings in the unit Home Assistant
 * shows them in, the meridian flip window read from them and the flip under
 * way, a sequence wait, times as text, a guider not guiding, the camera's ADU
 * full scale, a light's sharpness against its run, and text off the rig made
 * safe to print.
 *
 * Not a card, so not in `frontend.py`'s `CARD_FILENAMES`.
 *
 * Home Assistant converts a state into the instance's unit system, or into a
 * unit the user picked for that entity, before a card sees it: a wind speed
 * published in m/s arrives in km/h on a metric instance and in mph on a US
 * customary one. The unit it chose is the state's `unit_of_measurement`, and
 * the precision to show it at is the registry's `display_precision`, already
 * scaled for that unit. A card prints the reading in that unit and converts it
 * only to compare it against a threshold of its own.
 */

/**
 * Whether a state carries no reading: absent, empty, `unknown` for none yet,
 * `unavailable` for a device that is down, or a card's own dash.
 */
export function missing(value) {
  return value === null || value === undefined || value === "" || value === "—"
    || value === "unknown" || value === "unavailable";
}

/** A reading to print, dashed when there is none. */
export function shown(value) {
  return missing(value) ? "—" : value;
}

/**
 * The state of row `id`, or `fallback` only when Home Assistant holds no row:
 * `unknown` and `unavailable` come back as they are, so test the result with
 * `missing()` or print it through `shown()`.
 */
export function stateOf(hass, id, fallback = null) {
  const row = hass?.states?.[id];
  return row ? row.state : fallback;
}

/** Attribute `name` of row `id`, or `fallback` where either is absent or null. */
export function attrOf(hass, id, name, fallback = null) {
  return hass?.states?.[id]?.attributes?.[name] ?? fallback;
}

/** The state of row `id` as a finite number, or `null` for none. */
export function numberOf(hass, id) {
  const value = parseFloat(hass?.states?.[id]?.state);
  return Number.isFinite(value) ? value : null;
}

/**
 * Whether row `id` has a reading, which is how a card tells a device
 * connected: a device that is down makes its rows `unavailable`. `unknown`
 * counts as none too, since it is no evidence the device answered. So does a
 * row that is absent, as a disabled one is: probe a row that ships enabled.
 */
export function reads(hass, id) {
  return !missing(hass?.states?.[id]?.state);
}

/**
 * Whether a mount tracks, from its tracking rate, or a guider guides, from its
 * status: `Stopped` is one of the mount's own rates, and the guider status
 * that is not guiding. `null` where `reads()` finds no reading.
 */
export function trackingOn(hass, id) {
  return reads(hass, id) ? stateOf(hass, id) !== "Stopped" : null;
}

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" };

/**
 * Text off the rig — a filter, target or fit name — made safe for
 * `innerHTML`. A name typed with a tag would otherwise run as markup.
 */
export function safe(value) {
  return String(value).replace(/[&<>"]/g, (character) => ESCAPES[character]);
}

// Every unit Home Assistant can show these quantities in, as maps into and out
// of its family's base unit. The factors are core's (`util/unit_conversion.py`),
// and `tests/ha/test_card_units.py` holds this table to them.
const scaled = (family, factor) => ({
  family,
  toBase: (value) => value * factor,
  fromBase: (value) => value / factor,
});

const UNITS = {
  "°C": { family: "temperature", toBase: (c) => c, fromBase: (c) => c },
  "°F": { family: "temperature", toBase: (f) => (f - 32) / 1.8, fromBase: (c) => c * 1.8 + 32 },
  "K": { family: "temperature", toBase: (k) => k - 273.15, fromBase: (c) => c + 273.15 },

  "m/s": scaled("speed", 1),
  "km/h": scaled("speed", 1 / 3.6),
  "mph": scaled("speed", 0.44704),
  "kn": scaled("speed", 1852 / 3600),
  "ft/s": scaled("speed", 0.3048),
  "in/s": scaled("speed", 0.0254),
  "mm/s": scaled("speed", 0.001),
  "m/min": scaled("speed", 1 / 60),
  // Core rounds to a whole force on the way in, so the way out is approximate:
  // force 6 reads back as 12.3 m/s, though it spans 10.8 to 13.8.
  "Beaufort": {
    family: "speed",
    toBase: (force) => 0.836 * force ** 1.5,
    fromBase: (ms) => Math.round((ms / 0.836) ** (2 / 3)),
  },

  "mm/h": scaled("rain", 1),
  "mm/d": scaled("rain", 1 / 24),
  "in/h": scaled("rain", 25.4),
  "in/d": scaled("rain", 25.4 / 24),

  "hPa": scaled("pressure", 1),
  "mbar": scaled("pressure", 1),
  "Pa": scaled("pressure", 0.01),
  "mPa": scaled("pressure", 0.00001),
  "kPa": scaled("pressure", 10),
  "cbar": scaled("pressure", 10),
  "bar": scaled("pressure", 1000),
  "atm": scaled("pressure", 1013.25),
  "mmHg": scaled("pressure", 1.33322387415),
  "inHg": scaled("pressure", 33.86388640341),
  "inH₂O": scaled("pressure", 2.490889083333348),
  "psi": scaled("pressure", 68.94757),

  "μs": scaled("duration", 0.000001),
  "ms": scaled("duration", 0.001),
  "s": scaled("duration", 1),
  "min": scaled("duration", 60),
  "h": scaled("duration", 3600),
  "d": scaled("duration", 86400),
  "w": scaled("duration", 604800),
};

/**
 * `value` in `from`, converted to `to` — or `null` when either unit is one
 * this table does not hold, or the two measure different things.
 */
export function convert(value, from, to) {
  if (!Number.isFinite(value)) return null;
  if (from === to) return value;
  const source = UNITS[from];
  const target = UNITS[to];
  if (!source || !target || source.family !== target.family) return null;
  return target.fromBase(source.toBase(value));
}

/**
 * A difference between two readings, converted: a 3 °C margin is 5.4 °F, not
 * the 37.4 °F that converting it as a temperature gives. Meaningless on the
 * Beaufort scale, which is not linear.
 */
export function interval(delta, from, to) {
  const moved = convert(delta, from, to);
  return moved === null ? null : moved - convert(0, from, to);
}

/**
 * An entity's state as `{value, unit, precision}`, or `null` when it is
 * missing or not a number — `unknown` and `unavailable` included.
 */
export function quantity(hass, id) {
  const entity = hass?.states?.[id];
  const value = parseFloat(entity?.state);
  if (!Number.isFinite(value)) return null;
  return {
    value,
    unit: entity.attributes?.unit_of_measurement ?? null,
    precision: hass.entities?.[id]?.display_precision ?? null,
  };
}

/** A quantity converted to `unit`, or `null` if it has none or cannot be. */
export function inUnit(q, unit) {
  return q ? convert(q.value, q.unit, unit) : null;
}

/** An entity's state in `unit`, or `null` if it has none or cannot be. */
export function quantityIn(hass, id, unit) {
  return inUnit(quantity(hass, id), unit);
}

/**
 * The meridian flip as `{earliest, latest}` minutes from now, or `null` with no
 * countdown. The sensor counts down to the latest flip, meridian + the
 * profile's Max. N.I.N.A. slews no earlier than meridian + Min,
 * `flip_fires_at_minutes` (Max − Min) sooner, and otherwise at the first item
 * that ends after it.
 */
export function flipWindow(hass, id) {
  const latest = quantityIn(hass, id, "min");
  if (latest === null) return null;
  const firesAt = parseFloat(hass.states[id].attributes?.flip_fires_at_minutes) || 0;
  return { earliest: Math.max(0, latest - Math.max(0, firesAt)), latest };
}

/**
 * A flip window in whole minutes: "12–22", one number where both ends round
 * alike, or "≤ 6" once the window is open and the flip waits only on the item
 * running.
 */
export function flipRange({ earliest, latest }) {
  const [from, to] = [earliest.toFixed(0), latest.toFixed(0)];
  if (from === to) return to;
  return from === "0" ? `≤ ${to}` : `${from}–${to}`;
}

/** Whether a flip window is due inside `lead` minutes, and not already past. */
export function flipSoon(window, lead = 15) {
  return window !== null && window.latest > 0 && window.earliest < lead;
}

/**
 * The meridian flip N.I.N.A. is in, from the flip sensor `id`, or `null`.
 * Before the slew it waits with tracking off, and the countdown reads
 * `unknown`: then `waiting` is true and `slewsIn` the minutes left, `null`
 * once due or where nothing placed it. `tracking` is the mount's, `null` when
 * unread, and decides only when no slew is still to come.
 */
export function flipUnderway(hass, id, tracking, now = Date.now()) {
  const row = hass.states[id];
  if (row?.state !== "on") return null;
  const left = (Date.parse(row.attributes?.slews_at ?? "") - now) / 60000;
  const slewsIn = left > 0 ? left : null;
  return { waiting: slewsIn !== null || tracking === false, slewsIn };
}

/** A flip under way as words: "Waiting to flip · slews in 4 min", or "Flipping". */
export function flipStatus({ waiting, slewsIn }) {
  if (!waiting) return "Flipping";
  return slewsIn === null
    ? "Waiting to flip"
    : `Waiting to flip · slews in ${Math.ceil(slewsIn)} min`;
}

/** `4:07`, or `1:04:07` from an hour up. */
export function clock(seconds) {
  const whole = Math.ceil(seconds);
  const pad = (value) => String(value).padStart(2, "0");
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor(whole / 60) % 60;
  return hours > 0
    ? `${hours}:${pad(minutes)}:${pad(whole % 60)}`
    : `${minutes}:${pad(whole % 60)}`;
}

// `21:04` in the viewer's locale.
const hhmm = (at) => at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

/** " since 21:04" for epoch ms `ms`, or nothing without a time. */
export function since(ms) {
  return ms ? ` since ${hhmm(new Date(ms))}` : "";
}

/** `since()`, with the date when it was not today: a freeze can last days. */
export function sinceDated(ms) {
  if (!ms) return "";
  const at = new Date(ms);
  if (at.toDateString() === new Date(Date.now()).toDateString()) return since(ms);
  return ` since ${at.toLocaleDateString([], { month: "short", day: "numeric" })}, ${hhmm(at)}`;
}

/**
 * How long ago epoch ms `ms` was, in whole units counted down: "just now"
 * under a minute, "12 min ago", "1 h 30 min ago", "2 h ago", "3 d ago". `null`
 * for no time. A time ahead of `now`, from a rig clock running fast, is "just
 * now".
 */
export function ago(ms, now = Date.now()) {
  if (!Number.isFinite(ms)) return null;
  const minutes = Math.floor((now - ms) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours >= 24) return `${Math.floor(hours / 24)} d ago`;
  const rest = minutes % 60;
  return rest ? `${hours} h ${rest} min ago` : `${hours} h ago`;
}

/**
 * The badge a card heads its readings with while N.I.N.A. is not answering:
 * "No answer since 21:04" over the readings `LinkView` holds, "N.I.N.A.
 * unreachable" with none to hold, or `null` while the link is up.
 */
export function linkBadge(link) {
  if (link.stale) return `No answer${since(link.since)}`;
  return link.lost ? "N.I.N.A. unreachable" : null;
}

/**
 * The wait the sequence is in, from the waiting sensor `id`, or `null`.
 * `ends` is epoch ms, `null` where nothing places it: Target Scheduler and Wait
 * for Time name their end, and an altitude wait's is N.I.N.A.'s estimate, to
 * the minute (`approx`), where it has one. A Wait for Time Span is placed from
 * the read that first showed it, which can be minutes after it began, so its
 * `ends` is the latest it can end (`atMost`). `left` is the seconds to `ends`:
 * `null` with no `ends`, or once it has passed and a read has yet to show the
 * wait over.
 */
export function sequenceWait(hass, id, now = Date.now()) {
  const row = hass.states[id];
  if (row?.state !== "on") return null;
  const { kind = null, ends_at, started_at, span_seconds } = row.attributes ?? {};
  const named = Date.parse(ends_at ?? "");
  // `null * 1000` is 0, which would end an altitude wait as it started.
  const spanned = Number.isFinite(span_seconds)
    ? Date.parse(started_at ?? "") + span_seconds * 1000 : NaN;
  const atMost = !Number.isFinite(named) && Number.isFinite(spanned);
  const approx = Number.isFinite(named) && kind === "altitude";
  const ends = Number.isFinite(named) ? named : atMost ? spanned : null;
  return { kind, ends, atMost, approx, left: ends > now ? (ends - now) / 1000 : null };
}

// What each kind of wait is waiting for. A kind not listed is still a wait.
const WAITING_FOR = {
  scheduler: "Waiting for next target",
  time: "Wait for Time",
  time_span: "Wait for Time Span",
  altitude: "Waiting for an altitude",
};

/** A wait's kind as words: "Waiting for next target", or "Waiting". */
export function waitReason({ kind }) {
  return WAITING_FOR[kind] ?? "Waiting";
}

// `≈ 24 min`, or `≈ 1 h 04 min` from an hour up: seconds would claim a
// precision an end known to the minute does not have.
function about(seconds) {
  const minutes = Math.ceil(seconds / 60);
  return minutes < 60 ? `≈ ${minutes} min`
    : `≈ ${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
}

/**
 * A wait's time left: "Waiting · 1:04:07", "Waiting · ≤ 4:07",
 * "Waiting · ≈ 24 min", or "Waiting".
 */
export function waitCountdown({ left, atMost, approx }) {
  if (left === null) return "Waiting";
  return `Waiting · ${approx ? about(left) : `${atMost ? "≤ " : ""}${clock(left)}`}`;
}

// How far, in °C, the sensor may sit from its setpoint before darks taken at
// the setpoint stop matching its lights, and how near it must come back before
// a drift is over, so a reading hovering at the limit does not flicker.
const SETPOINT_TOLERANCE = 1;
const SETPOINT_RETURN = 0.7;

/**
 * A cooled camera more than a degree Celsius from its setpoint either way, so
 * that the setpoint's darks no longer calibrate its lights, or `null`. `ids`
 * names the rows of the camera `temperature`, its `setpoint`, and the `cooler`
 * switch, which must read on. Below it, the air is colder than the setpoint:
 * a cooler only cools.
 *
 * `since` is when the caller first saw this drift, or `null`; a drift seen
 * lasts until the sensor is back within 0.7 °C, and the result's `since` is
 * when it began. `left` is the seconds until it has lasted `hold`, and the
 * setpoint `grace`: that runs from the setpoint changing or the cooler turning
 * on, whichever is later, since a camera takes minutes to cool to a new
 * setpoint. `left` is `null` where neither change is known. `warning` and, in
 * fewer words, `chip` say how far off it is, in the temperature's own unit.
 */
export function offSetpoint(
  hass, { temperature, setpoint, cooler }, { grace, hold, since = null }, now = Date.now(),
) {
  if (hass.states[cooler]?.state !== "on") return null;
  const temp = quantity(hass, temperature);
  const target = temp && inUnit(quantity(hass, setpoint), temp.unit);
  if (target == null) return null;
  const delta = temp.value - target;
  const off = interval(delta, temp.unit, "°C");
  const limit = since === null ? SETPOINT_TOLERANCE : SETPOINT_RETURN;
  if (off === null || Math.abs(off) <= limit) return null;
  const began = since ?? now;
  const changed = (id) => Date.parse(hass.states[id]?.last_changed ?? "");
  const starts = [setpoint, cooler].map(changed).filter(Number.isFinite);
  const by = `${Math.abs(delta).toFixed(1)} ${temp.unit}`;
  return {
    warning: delta > 0 ? `Camera ${by} above its setpoint`
      : `Camera ${by} below its setpoint: ambient is colder`,
    chip: delta > 0 ? "above setpoint" : "ambient below setpoint",
    since: began,
    left: starts.length ? Math.max(
      grace - (now - Math.max(...starts)) / 1000, hold - (now - began) / 1000, 0) : null,
  };
}

// The guider statuses that are PHD2 running but not guiding, as a warning.
// N.I.N.A. reports `Selected` from connecting until guiding first starts.
const NOT_GUIDING = {
  LostLock: "Guide star lost",
  Looping: "Guider looping, not guiding",
  Selected: "Guider looping, not guiding",
  Paused: "Guider paused, not guiding",
  Calibrating: "Guider calibrating, not guiding",
};

// The guider statuses the switch reads off. `LostLock` reads off after a stop,
// and after a star lost for ten minutes, which the card cannot tell apart.
const STOPPED = {
  Stopped: "Guiding stopped",
  LostOrStopped: "Guide star lost, or guiding stopped",
};

/**
 * The guider not guiding, or `null`. `ids` names the rows of the guider
 * `status`, the total `rms`, the `guider` switch, and the `lights` sensor
 * whose `recent_lights` say when each light was saved.
 *
 * `kind` is `Stopped` for a guider stopped, which the switch reads off.
 * `LostOrStopped` is a `LostLock` the switch reads off: a stop's leftover, or
 * a star lost for ten minutes. Otherwise it is the status, for a guider the
 * switch reads running; with no switch to read, only `Stopped` is told apart
 * from that leftover.
 *
 * Not guiding is timed from when RMS turned `unknown`, which it reads from the
 * first status that is not guiding until PHD2 guides again, so a lock lost,
 * looping and lost again is one stretch; or from the switch turning on, if
 * later, so a restart starts it again. The switch turning off partway through
 * a stretch, as a long `LostLock` does, leaves it. With no RMS row, the
 * status's own change starts it. `left` is the seconds until it has lasted
 * `grace`, and `lit` whether the newest light began its exposure after it
 * began, so was unguided throughout: autofocus and plate solving expose
 * without saving a light. The exposure's start, not its save, since N.I.N.A.
 * stops guiding seconds after saving a light, and the rig's clock need not
 * agree with Home Assistant's. Both are `null` and false for a stretch whose
 * start is unknown.
 */
export function notGuiding(hass, { status, rms, guider, lights }, grace, now = Date.now()) {
  const read = hass.states[status]?.state;
  const running = hass.states[guider]?.state;
  const kind = running === "off" && read === "LostLock" ? "LostOrStopped"
    : read === "Stopped" || (running === "off" && read in NOT_GUIDING) ? "Stopped"
    : running === "on" && read in NOT_GUIDING ? read : null;
  if (!kind) return null;
  const warning = NOT_GUIDING[kind] ?? STOPPED[kind];
  const changed = (id) => Date.parse(hass.states[id]?.last_changed ?? "");
  const starts = hass.states[rms]?.state === "unknown"
    ? [changed(rms), running === "on" ? changed(guider) : NaN] : [changed(status)];
  const known = starts.filter(Number.isFinite);
  if (!known.length) return { kind, warning, left: null, lit: false };
  const since = Math.max(...known);
  const newest = hass.states[lights]?.attributes?.recent_lights?.at(-1);
  const exposed = Date.parse(newest?.date ?? "") - (newest?.exposure ?? 0) * 1000;
  return {
    kind,
    warning,
    left: Math.max(grace - (now - since) / 1000, 0),
    lit: exposed > since,
  };
}

// The card's own warning, a glanceable grade below the published danger limit:
// stars stay round up to half a pixel of the imaging camera, and below 1″/px
// seeing hides guiding error, so it stops falling at 0.5″. Split evenly between
// the axes, 0.5″ total RMS widens a 2.5″ FWHM star by about 5%.
const RMS_WARN_PX = 0.5;
const RMS_WARN_FLOOR = 0.5;
// With no scale to judge by, a typical rig's 2″/px.
const RMS_TYPICAL_SCALE = 2;

/**
 * The total RMS, in arcseconds, past which guiding warns and is in danger. The
 * danger limit is the one the total RMS row `id` publishes as `rms_danger`, a
 * whole pixel of the imaging scale it carries as `image_scale`; the warning is
 * half that pixel. `scale` is that, or `null` where it is unknown and a typical
 * rig's limits stand in.
 *
 * `judged` is false where the row's `guider_pixel_scale` is unknown: the guider
 * converts RMS from guide pixels by it, so without it the figures are not
 * arcseconds, neither a grade nor `scale` applies, and the row publishes no
 * danger limit. A typical rig's then only sizes the bars.
 */
export function rmsLimits(hass, id) {
  const rmsAttributes = hass.states[id]?.attributes ?? {};
  const judged = parseFloat(rmsAttributes.guider_pixel_scale) > 0;
  const read = parseFloat(rmsAttributes.image_scale);
  const scale = judged && read > 0 ? read : null;
  const published = parseFloat(rmsAttributes.rms_danger);
  return {
    warn: Math.max(RMS_WARN_PX * (scale ?? RMS_TYPICAL_SCALE), RMS_WARN_FLOOR),
    danger: published > 0 ? published : RMS_TYPICAL_SCALE,
    scale,
    judged,
  };
}

/**
 * `"danger"`, `"warn"` or `""` for an RMS against `rmsLimits`, and always `""`
 * where they are not `judged`. An `axis` is judged against its share of the
 * total, `1/√2` of it, which two equal axes reach together: one axis past it
 * alone elongates stars.
 */
export function rmsGrade(rms, { warn, danger, judged }, axis = false) {
  if (!judged) return "";
  const share = axis ? Math.SQRT1_2 : 1;
  return rms > danger * share ? "danger" : rms > warn * share ? "warn" : "";
}

/** The guider status as the Guiding heading names it: "Active", "Lost lock". */
export function guiderStatus(status) {
  return { Guiding: "Active", LostLock: "Lost lock" }[status] ?? status;
}

// The depths a camera's ADC delivers, or N.I.N.A. scales to.
const ADC_BITS = [12, 14, 16];

/**
 * The largest ADU the camera reports, from frames' max ADU: 65535 for data
 * scaled to 16 bits, 16383 or 4095 for a camera delivering its native 14 or 12.
 * N.I.N.A.'s bit depth can't say which: for ASCOM and DSLR cameras it is a
 * profile setting the user types. A hot pixel or star core saturates in nearly
 * every light, so the brightest pixel, rounded up to the next of those depths,
 * is the full scale. Frames with none saturated, such as a run of bias frames,
 * can underestimate it; no max at all is 65535. Frames from two cameras read
 * as the deeper one.
 */
export function aduFullScale(maxima) {
  const known = maxima.filter((v) => Number.isFinite(v) && v > 0);
  const depth = known.length ? Math.ceil(Math.log2(Math.max(...known) + 1)) : 16;
  return 2 ** (ADC_BITS.find((bits) => depth <= bits) ?? 16) - 1;
}

// The lights an HFR is held against, and the fewest that make a baseline,
// which is also how many lights from the run's start make its anchor.
const HFR_BASELINE = 10;
const HFR_BASELINE_MIN = 3;
// Whole percent over the baseline: at most this is sharp, above that soft.
// HFR scatters 3–8% from one light to the next with seeing and guiding.
const HFR_SHARP = 5;
const HFR_SOFT = 15;
// Whole percent over the anchor that is soft however slowly it came: a
// rolling median trails a steady rise by half its window, so focus drifting
// with temperature, or dew forming, never clears HFR_SOFT against it.
// Beyond the 15% a single light may jump, since seeing also wanders over a
// run.
const HFR_DRIFT = 25;
// A light with under this share of its baseline's stars is not called sharp:
// cloud or haze leaves only bright stars, whose HFR can read low.
const HFR_STARS = 0.5;

function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

const percentOver = (value, reference) => Math.round((value / reference - 1) * 100);

/**
 * How sharp a light is against the lights taken before it in its run, or
 * `null` for a light with no HFR. `grade` is `good`, `warn` or empty, and
 * `why` says what set it:
 *
 * - `few`: under three lights before it in its run, so ungraded. `count` is
 *   how many.
 * - `soft`: `change`, the whole percent over `baseline`, the median HFR of
 *   the `count` lights before it (up to ten), is over 15.
 * - `drift`: `drift`, the whole percent over `anchor`, the median of the
 *   run's first three lights, is over 25.
 * - `stars`: at most 5% over, but `stars`, its share of the baseline lights'
 *   median star count, is under half, so not called sharp.
 * - `null`: graded on `change` alone, green at most 5% over.
 *
 * Grades on whole percent, as the card prints them. Never against a fixed
 * number of pixels: HFR in pixels follows the image scale and binning as much
 * as focus and seeing, so a sharp light on a long focal length measures more
 * than a soft one on a short refractor.
 *
 * The run is as the frame statistics card reads one, less gain and offset,
 * which do not move HFR: the lights since the last change of target that
 * share the light's filter and exposure. Filters focus and see differently,
 * and a target's altitude sets its seeing. So a target visited in short
 * blocks, as Target Scheduler and a mosaic do, may never be graded. Binning
 * is not reported, so a change of it within a run reads as a change of
 * focus. The median, so one light a cloud or a gust spoilt does not move it.
 *
 * `lights` in any order, duplicates allowed, each with the `date`, `target`,
 * `filter`, `exposure`, `hfr` and `stars` of `recent_lights` or
 * `recent_frames`; `light` is found among them by its `date`, and need not be
 * one.
 */
export function hfrGrade(light, lights) {
  const hfr = light?.hfr;
  if (!(Number.isFinite(hfr) && hfr > 0)) return null;
  const byDate = new Map(lights.map((l) => [l.date, l]));
  byDate.set(light.date, light);
  const ordered = [...byDate.values()]
    .map((l) => ({ l, at: Date.parse(l.date) }))
    .sort((a, b) => a.at - b.at)
    .map(({ l }) => l);
  const at = ordered.indexOf(light);
  let start = at;
  while (start > 0 && ordered[start - 1].target === light.target) start--;
  const run = ordered.slice(start, at)
    .filter((l) => l.filter === light.filter && l.exposure === light.exposure
      && Number.isFinite(l.hfr) && l.hfr > 0);
  if (run.length < HFR_BASELINE_MIN) return { grade: "", why: "few", count: run.length };

  const recent = run.slice(-HFR_BASELINE);
  const baseline = median(recent.map((l) => l.hfr));
  const anchor = median(run.slice(0, HFR_BASELINE_MIN).map((l) => l.hfr));
  const change = percentOver(hfr, baseline);
  const drift = percentOver(hfr, anchor);
  const counted = recent.map((l) => l.stars).filter((s) => Number.isFinite(s) && s > 0);
  const stars = Number.isFinite(light.stars) && counted.length
    ? light.stars / median(counted) : null;
  const why = change > HFR_SOFT ? "soft"
    : drift > HFR_DRIFT ? "drift"
    : change <= HFR_SHARP && stars !== null && stars < HFR_STARS ? "stars"
    : null;
  const grade = why === "soft" || why === "drift" ? "warn"
    : why === null && change <= HFR_SHARP ? "good" : "";
  return { grade, why, count: recent.length, baseline, change, anchor, drift, stars };
}

/**
 * A quantity's number as Home Assistant would print it, or `null` for none.
 * `decimals` is only for an entity the registry gives no precision.
 */
export function displayed(q, decimals) {
  return q ? q.value.toFixed(q.precision ?? decimals) : null;
}

/**
 * A quantity's number to at least `digits` significant figures, its whole part
 * never cut short and no trailing zeros, or `null` for none. For a reading that
 * spans orders of magnitude, such as illuminance from a dark sky to noon,
 * where any fixed number of decimals either pads one end or zeroes the other.
 * A precision the registry gives takes precedence.
 */
export function significant(q, digits) {
  if (!q) return null;
  if (q.precision !== null) return q.value.toFixed(q.precision);
  if (q.value === 0) return "0";
  const whole = Math.floor(Math.log10(Math.abs(q.value))) + 1;
  return String(Number(q.value.toFixed(Math.max(0, digits - whole))));
}
