// Run `palette()` from `nina-theme.js` over theme text colours, for
// `test_theme_palette.py`.
//
// Node has no canvas, so this one answers from a browser's recording: each case
// is `[value, fillStyle, pixel]`, what `fillStyle` reads back once `value` is
// set and the RGBA bytes a `fillRect` in it paints. A `null` recording is a
// value the canvas cannot parse: setting it leaves the colour before it, as a
// browser does, and the cases run in order on one canvas.
//
// Usage: node theme_palette.mjs <cases.json>. Prints `[light, text]` per case.
import { readFile } from "node:fs/promises";

const cases = JSON.parse(await readFile(process.argv[2], "utf8"));

const WHITE = ["#ffffff", [255, 255, 255, 255]];
let theme = "";
let recorded = {};

globalThis.getComputedStyle = () => ({ getPropertyValue: () => theme });
globalThis.document = {
  createElement: () => ({
    getContext() {
      let colour = WHITE;
      let pixel = [0, 0, 0, 0];
      return {
        get fillStyle() {
          return colour[0];
        },
        set fillStyle(value) {
          colour = value === "#fff" ? WHITE : (recorded[value] ?? colour);
        },
        clearRect() {
          pixel = [0, 0, 0, 0];
        },
        fillRect() {
          pixel = colour[1];
        },
        getImageData: () => ({ data: Uint8ClampedArray.from(pixel) }),
      };
    },
  }),
};

const { palette } = await import(
  "../../custom_components/nina_astrophotography/www/nina-theme.js"
);

recorded = Object.fromEntries(
  cases.filter(([, fillStyle]) => fillStyle !== null).map(([value, ...rest]) => [value, rest]),
);
const out = cases.map(([value]) => {
  theme = value;
  const { light, text } = palette({});
  return [light, text];
});
process.stdout.write(JSON.stringify(out));
