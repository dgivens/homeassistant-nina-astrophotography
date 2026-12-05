"""`palette()` in `www/nina-theme.js`, run under node.

Each theme text colour carries what Chrome 158's canvas answered for it:
`fillStyle` read back after setting it, and the pixel a `fillRect` painted.
Outside legacy sRGB the read-back keeps the colour's own syntax and scale, so
only the pixel says how light the text is. Node has no canvas and CI no
browser, so a stand-in replays those recordings.
"""

from pathlib import Path

import pytest

from helpers import needs_node, run_node

DRIVER = Path(__file__).parent / "theme_palette.mjs"

# value, fillStyle, pixel, then the palette's `light` and `text`. Run in this
# order on one canvas; `None` is a value the canvas cannot parse.
CASES = {
    "Home Assistant's light theme": (
        "#212121",
        "#212121",
        [33, 33, 33, 255],
        True,
        "#212121",
    ),
    "Home Assistant's dark theme": (
        "#e1e1e1",
        "#e1e1e1",
        [225, 225, 225, 255],
        False,
        "#e1e1e1",
    ),
    "translucent legacy rgba": (
        "rgba(0, 0, 0, 0.87)",
        "rgba(0, 0, 0, 0.87)",
        [0, 0, 0, 222],
        True,
        "#000000",
    ),
    "space-separated rgb with alpha": (
        "rgb(0 0 0 / 0.87)",
        "rgba(0, 0, 0, 0.87)",
        [0, 0, 0, 222],
        True,
        "#000000",
    ),
    "color-mix resolving to color(srgb)": (
        "color-mix(in srgb, white 90%, black)",
        "color(srgb 0.9 0.9 0.9)",
        [230, 230, 230, 255],
        False,
        "#e6e6e6",
    ),
    "translucent color(srgb)": (
        "color(srgb 0.9 0.9 0.9 / 0.5)",
        "color(srgb 0.9 0.9 0.9 / 0.5)",
        [229, 229, 229, 128],
        False,
        "#e5e5e5",
    ),
    "pale oklch": (
        "oklch(0.95 0.02 250)",
        "oklch(0.95 0.02 250)",
        [229, 240, 252, 255],
        False,
        "#e5f0fc",
    ),
    "pale lab": ("lab(90 0 0)", "lab(90 0 0)", [226, 226, 226, 255], False, "#e2e2e2"),
    "dark oklch": (
        "oklch(0.25 0 0)",
        "oklch(0.25 0 0)",
        [34, 34, 34, 255],
        True,
        "#222222",
    ),
    # After a dark ink, so carrying the last theme's colour over would show.
    "a value the canvas cannot parse": ("not-a-colour", None, None, False, "#ffffff"),
}


@pytest.fixture(scope="module")
def results() -> dict[str, list]:
    """Every case in one node run."""
    shown = run_node(DRIVER, [case[:3] for case in CASES.values()])
    return dict(zip(CASES, shown, strict=True))


@needs_node
@pytest.mark.parametrize("case", CASES)
def test_palette_reads_the_theme_text_colour(
    results: dict[str, list], case: str
) -> None:
    assert results[case] == list(CASES[case][3:])
