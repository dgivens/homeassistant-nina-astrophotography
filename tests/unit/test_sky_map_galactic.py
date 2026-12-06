"""The sky map's Milky Way in `www/nina-sky-map-card.js`, run under node."""

from pathlib import Path

import pytest

from helpers import needs_node, run_node

DRIVER = Path(__file__).parent / "sky_map_galactic.mjs"

# Galactic (l, b) → J2000 (RA, Dec), all in degrees.
POINTS = {
    "galactic centre": ((0, 0), (266.405, -28.936)),
    "north galactic pole": ((0, 90), (192.859, 27.128)),
    "l = 90° in Cygnus": ((90, 0), (318.004, 48.330)),
    "anticentre": ((180, 0), (86.405, 28.936)),
}

# (latitude, sidereal time in hours): the centre up and down, the equator
# grazing the horizon, a southern site, the pole, the equator.
SITES = [
    (31.5, 18.0),
    (31.5, 6.0),
    (31.5, 12.86),
    (-30.0, 17.0),
    (89.0, 3.0),
    (0.0, 12.0),
]


@pytest.fixture(scope="module")
def results() -> dict:
    return run_node(
        DRIVER,
        {"convert": [lb for lb, _ in POINTS.values()], "equator": SITES},
    )


@needs_node
@pytest.mark.parametrize("point", POINTS)
def test_galactic_coordinates_convert_to_equatorial(results: dict, point: str) -> None:
    index = list(POINTS).index(point)
    assert results["convert"][index] == pytest.approx(POINTS[point][1], abs=0.001)


@needs_node
@pytest.mark.parametrize("site", SITES)
def test_the_galactic_equator_is_one_arc_ending_below_the_horizon(
    results: dict, site: tuple[float, float]
) -> None:
    """A great circle is up for half its length, so a second run is a seam or a
    chord drawn across the disc; an end above the horizon leaves the band short
    of it, where the disc's clip should cut it.
    """
    [run] = results["equator"][SITES.index(site)]
    assert run[0] < 0
    assert run[-1] < 0
