// Run `numberOption()` from `nina-card-config.js`, for `test_card_config.py`.
//
// Usage: node card_config.mjs <cases.json>, each case `{ value, ...options }`;
// a case without `value` passes `undefined`, as the editor does for a cleared
// field.
import { readFile } from "node:fs/promises";

import { numberOption } from "../../custom_components/nina_astrophotography/www/nina-card-config.js";

const cases = JSON.parse(await readFile(process.argv[2], "utf8"));

process.stdout.write(
  JSON.stringify(cases.map(({ value, ...options }) => numberOption(value, options))),
);
