"""`numberOption()` in `www/nina-card-config.js`, run under node."""

from pathlib import Path

import pytest

from helpers import needs_node, run_node

DRIVER = Path(__file__).parent / "card_config.mjs"

QUALITY = {"min": 1, "max": 100, "fallback": 85}
LATITUDE = {"min": -90, "max": 90, "clamp": False}

# The option as YAML or the editor hands it, then what the card reads.
CASES = {
    "in range": ({**QUALITY, "value": 50}, 50),
    "text": ({"value": " 38.5 "}, 38.5),
    "cleared in the editor": (QUALITY, 85),
    "left empty in YAML": ({**QUALITY, "value": None}, 85),
    "blank": ({**QUALITY, "value": " "}, 85),
    "not a number": ({**QUALITY, "value": "high"}, 85),
    "a boolean": ({**QUALITY, "value": True}, 85),
    "above the range": ({**QUALITY, "value": 150}, 100),
    "below the range": ({**QUALITY, "value": 0}, 1),
    # YAML's `.inf`, held to the range like any number past it.
    "infinite": ({"min": 2, "max": 3600, "value": "Infinity"}, 3600),
    "rounded": ({**QUALITY, "integer": True, "value": "6.6"}, 7),
    "unclamped, in range": ({**LATITUDE, "value": -33.9}, -33.9),
    "unclamped, out of range": ({**LATITUDE, "value": 385}, None),
}


@pytest.fixture(scope="module")
def results() -> dict[str, object]:
    """Every case in one node run."""
    read = run_node(DRIVER, [case for case, _ in CASES.values()])
    return dict(zip(CASES, read, strict=True))


@needs_node
@pytest.mark.parametrize("case", CASES)
def test_a_numeric_option_reads_as_a_number_in_its_range(
    results: dict[str, object], case: str
) -> None:
    assert results[case] == CASES[case][1]
