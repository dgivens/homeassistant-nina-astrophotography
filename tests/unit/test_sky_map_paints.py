"""When `nina-sky-map-card` paints its canvas, run under node.

Home Assistant hands a card every state change in the instance, and the map
used to repaint on every animation frame; it paints only when what it shows
changes, and pulses the flip warning on a timer while it shows.
"""

from pathlib import Path

import pytest

from helpers import needs_node, run_node

DRIVER = Path(__file__).parent / "sky_map_paints.mjs"

# Whether a paint read Home Assistant's own latitude, and if so whether moving
# it repaints. Read only where the rig reports no site.
HOME = {
    "site_configured": "unread",
    "flip_soon": "unread",
    "home_latitude": "repaints",
}

# `[paints, pending timers]` each step leaves, in order, on one card in the
# flip warning.
PULSE = {
    "warning attached": [1, 1],
    "pulse": [1, 1],
    "detached": [0, 0],
    "reported to while detached": [0, 0],
    "reattached after five cycles": [1, 1],
    "five configs": [1, 1],
    "folded": [0, 0],
    "unfolded": [1, 1],
    "warning cleared": [1, 0],
}

# The same with reduced motion asked for, and the listeners left on its query.
REDUCED = {
    "warning attached": [1, 0, 1],
    "reduced motion turned off": [1, 1, 1],
    "detached": [0, 0, 0],
}


@pytest.fixture(scope="module")
def motion() -> dict:
    return run_node(DRIVER, {"reduced": False})


@pytest.fixture(scope="module")
def reduced() -> dict:
    return run_node(DRIVER, {"reduced": True})


@needs_node
@pytest.mark.parametrize("rig", HOME)
def test_a_row_repaints_the_map_exactly_when_a_paint_reads_it(
    motion: dict, rig: str
) -> None:
    """Catches both a row the map reads but does not watch, which leaves it
    stale, and a repaint on every `hass`.
    """
    reads = motion["reads"][rig]
    assert reads["first"] == 1
    assert reads["repainted"] == reads["read"]


@needs_node
@pytest.mark.parametrize("rig", HOME)
def test_home_latitude_repaints_the_map_where_it_is_drawn_from(
    motion: dict, rig: str
) -> None:
    assert motion["reads"][rig]["home"] == HOME[rig]


@needs_node
@pytest.mark.parametrize("step", PULSE)
def test_the_flip_warning_pulses_only_on_an_attached_open_card(
    motion: dict, step: str
) -> None:
    assert motion["pulse"][step] == PULSE[step]


@needs_node
@pytest.mark.parametrize("step", REDUCED)
def test_reduced_motion_holds_the_warning_still(reduced: dict, step: str) -> None:
    assert reduced["reduced"][step] == REDUCED[step]
