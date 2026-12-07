/**
 * Loading a picture, shared by the cards that show one: the image panel, the
 * live stack and the site camera.
 *
 * A picture the integration proxies is asked for through `signedPath()`, which
 * `<img src>` can load without an Authorization header, and no wider than
 * `previewWidth()`, so the imaging PC renders no more of it than is drawn. A
 * card `preload()`s it off screen and sets `src` only once it has arrived, so
 * the `<img>` never shows a broken or half-loaded picture; what a failure
 * leaves on screen is each card's own choice.
 *
 * `IMAGE_STYLE` is the frame's furniture: the picture, the spinner, the
 * overlay and its pills, and the empty state. The frame itself, `.img-wrap`,
 * is each card's own, since its shape and cursor differ.
 *
 * Not a card, so not in `frontend.py`'s `CARD_FILENAMES`.
 */

// Signed just before use: a fresh signature per call busts the browser's cache
// across reloads of the same picture.
const SIGNED_URL_TTL_SECONDS = 30;

// Device pixels across for a preview the card could not measure.
const FALLBACK_PREVIEW_WIDTH = 1600;

export const IMAGE_STYLE = `
  .img-wrap img {
    width: 100%; height: 100%;
    object-fit: contain;
    display: block;
    transition: opacity 0.3s ease;
  }
  .img-wrap img.loading { opacity: 0.4; }
  .spinner {
    position: absolute; top: 50%; left: 50%;
    transform: translate(-50%,-50%);
    width: 32px; height: 32px;
    border: 2px solid rgba(255,255,255,0.15);
    border-top-color: var(--accent2);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
    display: none;
  }
  .spinner.active { display: block; }
  @keyframes spin { to { transform: translate(-50%,-50%) rotate(360deg); } }

  .overlay {
    position: absolute; bottom: 0; left: 0; right: 0;
    padding: 10px 12px 8px;
    background: linear-gradient(transparent, rgba(0,0,0,0.75));
    display: flex; align-items: flex-end; justify-content: space-between;
    gap: 8px;
  }
  .overlay:empty { display: none; }
  .overlay-left { display: flex; flex-wrap: wrap; gap: 5px; }
  .pill {
    display: inline-flex; align-items: center; gap: 4px;
    background: rgba(0,0,0,0.55); backdrop-filter: blur(4px);
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 20px; padding: 3px 8px;
    font-size: 0.65rem; font-weight: 600; white-space: nowrap;
  }
  .pill .dot { width: 5px; height: 5px; border-radius: 50%; background: var(--accent2); }
  /* Unshrinkable, so the pills wrap before the name is cut; max-width still
     bounds a long one. */
  .overlay .target {
    font-size: 0.65rem; color: var(--muted);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 45%;
    flex-shrink: 0;
  }

  .empty {
    position: absolute; inset: 0;
    display: none; flex-direction: column; align-items: center; justify-content: center;
    gap: 10px; padding: 24px;
    color: var(--muted); font-size: 0.82rem; text-align: center;
  }
  .empty.active { display: flex; }
  .empty svg { opacity: 0.3; }
  .empty .hint { font-size: 0.68rem; opacity: 0.7; }
`;

/** A short-lived URL for `path` that `<img src>` can load. */
export async function signedPath(hass, path) {
  const { path: signed } = await hass.callWS({
    type: "auth/sign_path",
    path,
    expires: SIGNED_URL_TTL_SECONDS,
  });
  return signed;
}

/**
 * `element`'s width in device pixels. Lovelace hands a card `hass` before
 * attaching it, in the same task, so an unmeasured element waits one task; one
 * still unmeasured — off-DOM, or in a hidden view — gets a cap, not the full
 * frame.
 */
export async function previewWidth(element) {
  if (!element?.clientWidth) await new Promise((resolve) => setTimeout(resolve));
  const css = element?.clientWidth;
  return css ? Math.ceil(css * (window.devicePixelRatio || 1)) : FALLBACK_PREVIEW_WIDTH;
}

/**
 * Load `url` off screen: its natural `[width, height]`, or a rejection if it
 * fails. Listens for `load` and `error` rather than awaiting `decode()`, since
 * those are all the card harness's `Image` fires.
 */
export function preload(url) {
  return new Promise((resolve, reject) => {
    const probe = new Image();
    probe.onload = () => resolve([probe.naturalWidth, probe.naturalHeight]);
    probe.onerror = () => reject(new Error("image failed to load"));
    probe.src = url;
  });
}

/**
 * Hide `img` until a picture loads; call it before setting `src`. A browser
 * draws an image with no src, or a failed one, as its alt text and a
 * broken-image icon. Hidden, it is not announced either. `settled` runs
 * after a load or a failure. The handlers are assigned, not added, so a caller
 * can replace one.
 */
export function hideUntilLoaded(img, settled = () => {}) {
  img.style.visibility = "hidden";
  img.onload = () => { img.style.visibility = ""; settled(); };
  // A later `src` that fails would otherwise swap the picture for the broken-image icon.
  img.onerror = () => { img.style.visibility = "hidden"; settled(); };
}
