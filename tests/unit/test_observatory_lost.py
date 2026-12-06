"""The observatory card's Camera and Mount, under the card harness.

A device's chip, its folded heading and the folded card's fault line must
agree, or a folded card hides what the open one shows.
"""

from pathlib import Path
import re
import subprocess

import pytest

from helpers import needs_node

ROOT = Path(__file__).resolve().parents[2]
OPS = ROOT / "tools" / "card-harness" / "ops.mjs"
CARD = (
    ROOT
    / "custom_components"
    / "nina_astrophotography"
    / "www"
    / "nina-observatory-card.js"
)

# What each scenario shows of the camera or mount: the chip and the heading's
# cue where the card is open, the fault line where it is folded.
CASES = {
    ("camera_unknown", "Camera"): {"chip": "disconnected", "cue": "danger"},
    ("camera_unknown_folded", "Camera"): {"fault": True},
    ("mount_unknown", "Mount"): {"chip": "disconnected", "cue": "danger"},
    ("mount_unknown_folded", "Mount"): {"fault": True},
    ("unknown_idle_folded", "Camera"): {"fault": False},
    ("unknown_idle_folded", "Mount"): {"fault": False},
    ("folded_camera_disabled", "Camera"): {"fault": False},
    ("mount_ra_disabled", "Mount"): {"chip": "connected", "cue": None},
}


def shown(scenario: str, device: str) -> dict:
    out = subprocess.run(
        ["node", str(OPS), str(CARD), scenario, "--html"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    html = re.sub(
        r"<style>.*?</style>", "", out.split("--- nodes ---")[0], flags=re.DOTALL
    )
    chip = re.search(rf"equip-chip (\w+)[^>]*>\s*<span[^>]*></span>\s*{device}\b", html)
    heading = re.search(
        rf'data-fold="{device.lower()}"[^>]*>[^<]*(<span class="fold-cue (\w+)")?', html
    )
    faults = re.findall(r'fault-alert">([^<]*)', html)
    return {
        "chip": chip and chip[1],
        "cue": heading and heading[2],
        "fault": any(f"{device} disconnected" in line for line in faults),
    }


@needs_node
@pytest.mark.parametrize(("scenario", "device"), CASES)
def test_a_device_with_no_reading_mid_sequence_is_lost_open_and_folded(
    scenario: str, device: str
) -> None:
    expected = CASES[scenario, device]
    assert {key: shown(scenario, device)[key] for key in expected} == expected
