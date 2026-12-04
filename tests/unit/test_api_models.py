"""The model contract's own logic."""

from nina_astrophotography.api.models import SwitchChannelModel, VersionInfo
import pytest


@pytest.mark.parametrize(
    ("minimum", "maximum", "step_size", "binary"),
    [
        # §5.3.5: Max − Min == StepSize means the channel goes on the switch platform.
        (0.0, 1.0, 1.0, True),
        (0.0, 100.0, 1.0, False),
        # `ReadonlySwitches` carry only Id/Name/Description/Value — no range to test.
        (None, 1.0, 1.0, False),
        (0.0, None, 1.0, False),
        (0.0, 1.0, None, False),
    ],
)
def test_a_switch_channel_is_binary_when_its_range_is_one_step(
    minimum: float | None, maximum: float | None, step_size: float | None, binary: bool
) -> None:
    channel = SwitchChannelModel(
        index=0,
        name="Outlet 1",
        description="",
        value=1.0,
        minimum=minimum,
        maximum=maximum,
        step_size=step_size,
        writable=True,
    )
    assert channel.binary is binary


@pytest.mark.parametrize(
    ("nina_version", "stops"),
    [
        ("3.2.0.9001", False),
        ("3.1.2.9001", False),
        # The 3.2.1 hotfix carries the fix from its first release candidate.
        ("3.2.1.3000", True),
        ("3.2.1.3002", True),
        # The 3.3 nightlies gained it between 1004 and 1005.
        ("3.3.0.1004", False),
        ("3.3.0.1005-nightly", True),
        ("3.4.0.1000", True),
        (None, False),
        ("", False),
    ],
)
def test_the_builds_whose_guider_stop_reaches_a_looping_phd2(
    nina_version: str | None, stops: bool
) -> None:
    version = VersionInfo(api_version=None, nina_version=nina_version)
    assert version.stops_phd2_from_every_state is stops
