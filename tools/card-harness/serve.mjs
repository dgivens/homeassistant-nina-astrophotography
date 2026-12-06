/**
 * Serve the repo for `render.html`, answering every picture a card asks Home
 * Assistant for with a sample star field.
 *
 *   node tools/card-harness/serve.mjs [port]      # 8901 unless given
 *
 * The image panel and the live stack ask the integration's proxy, under
 * `/api/nina_astrophotography/`, and the site camera its entity's
 * `entity_picture`. A static server holds none of them, so each gets the
 * sample, the same bytes whatever width it asks for: the URL is the record,
 * and `ops.mjs` already logs it.
 *
 * A page opened with `&images=fail` gets a 404 for each instead, which is the
 * card's failed state. The server tells which page asked by the request's
 * referrer, the page's own address, so two tabs can show both.
 */

import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { dirname, extname, join, sep } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const PORT = Number(process.argv[2] ?? 8901);
// Loopback alone does not stop DNS rebinding: a page under another name could
// otherwise read the repo through this server.
const HOSTS = new Set([`127.0.0.1:${PORT}`, `localhost:${PORT}`]);

// ES modules load only under a JavaScript type.
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".png": "image/png",
  ".svg": "image/svg+xml",
};

// The dump redacts an image entity's `entity_picture`, token and all, to
// `<per run>`, which the page resolves as a path beside itself.
const isPicture = (path) => path.startsWith("/api/") || path.endsWith("/<per run>");

/**
 * A synthetic star field, 3:2 so a card fitting itself to the picture's shape
 * shows it, from a seeded generator so every run serves the same bytes.
 */
function starField(width = 600, height = 400, count = 110) {
  let seed = 405;
  const random = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const at = (n) => n.toFixed(0);
  const stars = [];
  for (let i = 0; i < count; i++) {
    const x = random() * width;
    const y = random() * height;
    // Mostly faint, a few bright, as a real field is.
    const r = 0.7 + 2.6 * random() ** 5;
    if (r > 1.8) stars.push(`<circle cx="${at(x)}" cy="${at(y)}" r="${at(r * 3)}" fill="url(#halo)"/>`);
    stars.push(`<circle cx="${at(x)}" cy="${at(y)}" r="${r.toFixed(1)}" opacity="${(0.45 + 0.55 * random()).toFixed(1)}"/>`);
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
<defs>
<radialGradient id="halo"><stop offset="0" stop-color="#dfe6ff" stop-opacity="0.5"/><stop offset="1" stop-color="#dfe6ff" stop-opacity="0"/></radialGradient>
<radialGradient id="nebula"><stop offset="0" stop-color="#b0304a" stop-opacity="0.35"/><stop offset="1" stop-color="#b0304a" stop-opacity="0"/></radialGradient>
</defs>
<rect width="${width}" height="${height}" fill="#07080d"/>
<ellipse cx="${width * 0.55}" cy="${height * 0.45}" rx="${width * 0.3}" ry="${height * 0.22}" transform="rotate(-20 ${width * 0.55} ${height * 0.45})" fill="url(#nebula)"/>
<g fill="#fff">${stars.join("")}</g>
</svg>
`;
}

const SAMPLE = starField();

// Never cached, so an edited card shows on the next reload.
function send(response, status, type, body) {
  response.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store" });
  response.end(body);
}

const server = createServer(async (request, response) => {
  if (!HOSTS.has(request.headers.host)) return send(response, 403, "text/plain", "unknown host\n");
  let path;
  try {
    path = decodeURIComponent(new URL(request.url, "http://harness").pathname);
  } catch {
    return send(response, 400, "text/plain", "bad path\n");
  }

  if (isPicture(path)) {
    const page = request.headers.referer ?? "";
    const fail = URL.canParse(page) && new URL(page).searchParams.get("images") === "fail";
    if (fail) return send(response, 404, "text/plain", "images=fail\n");
    return send(response, 200, "image/svg+xml", SAMPLE);
  }

  const file = join(ROOT, path);
  if (!file.startsWith(ROOT + sep)) return send(response, 403, "text/plain", "outside the repo\n");
  try {
    const body = await readFile(file);
    send(response, 200, TYPES[extname(file)] ?? "application/octet-stream", body);
  } catch {
    send(response, 404, "text/plain", "not found\n");
  }
});

// Loopback only: this serves the whole repo.
server.listen(PORT, "127.0.0.1", () => {
  console.log(`http://127.0.0.1:${PORT}/tools/card-harness/render.html?card=nina-image-panel-card`);
});
