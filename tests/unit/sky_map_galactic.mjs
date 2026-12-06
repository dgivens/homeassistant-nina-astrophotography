// Run the sky map's galactic plane functions, for `test_sky_map_galactic.py`.
//
// Usage: node sky_map_galactic.mjs <payload.json>, `{convert, equator}`:
// `[l, b]` pairs in degrees, and `[latitude, sidereal time]` sites.
//
// Prints `{convert, equator}`: `[ra, dec]` in degrees per pair, and per site the
// altitudes of each run `galacticEquator()` answers.
import { readFile } from "node:fs/promises";

import { install } from "../../tools/card-harness/dom.mjs";

const { convert, equator } = JSON.parse(await readFile(process.argv[2], "utf8"));

install();
// The card logs its version banner on import, and stdout is the result.
const banner = console.info;
console.info = () => {};
const { galacticEquator, galacticToEquatorial } = await import(
  "../../custom_components/nina_astrophotography/www/nina-sky-map-card.js"
);
console.info = banner;

process.stdout.write(JSON.stringify({
  convert: convert.map(([l, b]) => {
    const { ra, dec } = galacticToEquatorial(l, b);
    return [ra * 15, dec];
  }),
  equator: equator.map(([lat, lst]) =>
    galacticEquator(lat, lst).map((run) => run.map(({ alt }) => alt))),
}));
