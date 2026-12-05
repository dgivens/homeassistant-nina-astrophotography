/**
 * Brings a card's shadow root in line with new markup in place, for a card
 * that renders its whole markup again on each update.
 *
 * Home Assistant hands a card `hass` on every state change anywhere in the
 * instance, so a card compares the markup it built with the last it wrote and
 * patches only when they differ.
 *
 * Every attribute ends as the markup has it, so state a card sets from script,
 * such as an image's `src` or a loading class, is undone by the next patch:
 * this suits a card whose markup holds all it shows.
 *
 * Not a card, so not in `frontend.py`'s `CARD_FILENAMES`.
 */

/**
 * Brings `root` in line with `html`, keeping every element whose tag, id, fold
 * and `data-focus` are unchanged at its place; an empty root takes every node.
 * `data-fold` and `data-focus` are `nina-collapse.js`'s: a section's heading,
 * and the key its `keepFocus` finds a replaced control by.
 * A kept element keeps its hover and its running animation, where a replaced
 * one would lose them on every update. An element that becomes another control
 * is replaced, never reused: a press or the focus held across an update would
 * otherwise land on Start where the viewer meant Stop. A canvas whose drawing
 * set a size the markup does not give is reset to the markup's, which clears
 * it, so a card draws its canvases again after every patch.
 */
export function patch(root, html) {
  const next = document.createElement("template");
  next.innerHTML = html;
  morph(root, next.content);
}

function morph(node, next) {
  const want = [...next.childNodes];
  while (node.childNodes.length > want.length) node.lastChild.remove();
  want.forEach((wanted, i) => {
    const have = node.childNodes[i];
    if (!have) {
      node.appendChild(wanted);
    } else if (have.nodeName !== wanted.nodeName
      || (have.nodeType === Node.ELEMENT_NODE
        && (have.id !== wanted.id
          || have.dataset.fold !== wanted.dataset.fold
          || have.dataset.focus !== wanted.dataset.focus))) {
      have.replaceWith(wanted);
    } else if (have.nodeType !== Node.ELEMENT_NODE) {
      if (have.nodeValue !== wanted.nodeValue) have.nodeValue = wanted.nodeValue;
    } else {
      for (const { name } of [...have.attributes]) {
        if (!wanted.hasAttribute(name)) have.removeAttribute(name);
      }
      for (const { name, value } of wanted.attributes) {
        if (have.getAttribute(name) !== value) have.setAttribute(name, value);
      }
      morph(have, wanted);
    }
  });
}
