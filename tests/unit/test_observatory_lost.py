"""The observatory card under the card harness: its Camera and Mount readings,
and what its camera buttons send.

A device's chip, its folded heading and the folded card's fault line must
agree, or a folded card hides what the open one shows. The positive cases are
what keep the negative ones from passing on markup this parser no longer finds.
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

# The chip and the heading's cue where the card is open, the fault line where
# it is folded.
LOST = {
    ("camera_unknown", "Camera"): {"chip": "disconnected", "cue": "danger"},
    ("camera_unknown_folded", "Camera"): {"fault": True},
    ("mount_unknown", "Mount"): {"chip": "disconnected", "cue": "danger"},
    ("mount_unknown_folded", "Mount"): {"fault": True},
}

NOT_A_FAULT = {
    ("unknown_idle_folded", "Camera"),
    ("unknown_idle_folded", "Mount"),
    ("folded_camera_disabled", "Camera"),
}


def ops(scenario: str, *flags: str) -> str:
    """What `ops.mjs` prints for `scenario`."""
    result = subprocess.run(
        ["node", str(OPS), str(CARD), scenario, *flags],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        pytest.fail(f"ops.mjs exited {result.returncode}:\n{result.stderr}")
    return result.stdout


def shown(scenario: str, device: str) -> dict[str, str | bool | None]:
    html = re.sub(
        r"<style>.*?</style>",
        "",
        ops(scenario, "--html").split("--- nodes ---")[0],
        flags=re.DOTALL,
    )
    chip = re.search(
        rf'equip-chip ([\w ]+)"[^>]*>\s*<span[^>]*></span>\s*{device}\b', html
    )
    heading = re.search(
        rf'data-fold="{device.lower()}"[^>]*>[^<]*(<span class="fold-cue (\w+)")?', html
    )
    faults = re.findall(r'fault-alert">([^<]*)', html)
    return {
        "chip": chip and chip[1],
        "cue": heading and heading[2],
        "fault": any(f"{device} disconnected" in line for line in faults),
        "faults": " · ".join(faults),
        "pulsing": ", ".join(
            re.findall(r'class="metric warn">\s*<div class="label">([^<]*)', html)
        ),
    }


@needs_node
@pytest.mark.parametrize(("scenario", "device"), LOST)
def test_a_row_with_no_reading_mid_sequence_is_lost_open_and_folded(
    scenario: str, device: str
) -> None:
    expected = LOST[scenario, device]
    seen = shown(scenario, device)
    assert {key: seen[key] for key in expected} == expected


@needs_node
@pytest.mark.parametrize(("scenario", "device"), sorted(NOT_A_FAULT))
def test_an_idle_rig_or_a_disabled_row_is_never_a_fault(
    scenario: str, device: str
) -> None:
    assert shown(scenario, device)["fault"] is False


@needs_node
def test_the_mount_chip_reads_the_park_row() -> None:
    assert shown("mount_ra_disabled", "Mount")["chip"] == "connected"


# A camera off its setpoint warns as the open card's chip, the folded heading's
# cue, and the folded card's fault line, once past its grace and held.
OFF_SETPOINT = {
    "camera_off_setpoint": {"chip": "connected warn", "cue": "warn"},
    "camera_cooling_down": {"chip": "connected", "cue": None},
    "camera_drift_brief": {"chip": "connected", "cue": None},
}


@needs_node
@pytest.mark.parametrize("scenario", OFF_SETPOINT)
def test_a_camera_off_its_setpoint_warns_once_cooled_and_held(scenario: str) -> None:
    expected = OFF_SETPOINT[scenario]
    seen = shown(scenario, "Camera")
    assert {key: seen[key] for key in expected} == expected


@needs_node
def test_a_folded_card_says_how_far_the_camera_is_off_its_setpoint() -> None:
    assert "Camera 7.0 °C above its setpoint" in str(
        shown("camera_off_setpoint_folded", "Camera")["faults"]
    )


@needs_node
@pytest.mark.parametrize(
    ("scenario", "pulsing"),
    [
        ("camera_off_setpoint_open", "Temp, Setpoint"),
        ("camera_cooling_down_open", ""),
    ],
)
def test_the_open_camera_section_pulses_the_readings_off_setpoint(
    scenario: str, pulsing: str
) -> None:
    assert shown(scenario, "Camera")["pulsing"] == pulsing


# What Cool Camera and Warm Camera send, from the card's options or their
# defaults, an option out of the action's range held to it.
CAMERA_BUTTONS = {
    "camera_cool_pressed": 'camera_cool {"temperature":-10,"minutes":15}',
    "camera_cool_configured": 'camera_cool {"temperature":-15,"minutes":5}',
    "camera_cool_out_of_range": 'camera_cool {"temperature":-50,"minutes":0}',
    "camera_warm_pressed": 'camera_warm {"minutes":20}',
    "camera_warm_configured": 'camera_warm {"minutes":30}',
}


@needs_node
@pytest.mark.parametrize("scenario", CAMERA_BUTTONS)
def test_the_camera_buttons_send_the_cards_options(scenario: str) -> None:
    calls = re.findall(
        r"^callService nina_astrophotography\.(.*)$", ops(scenario), re.MULTILINE
    )
    assert calls == [CAMERA_BUTTONS[scenario]]
