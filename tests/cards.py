"""Reading entity names back out of the Lovelace card sources.

Both suites parse the cards the same way and must not disagree about it:
`tests/unit/test_cards.py` checks the names against the committed entity list,
`tests/ha/test_entity_resolver.py` against a live registry.

Free of Home Assistant, because the unit suite imports it.
"""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "nina_astrophotography"
WWW_DIR = COMPONENT / "www"

DOMAINS = (
    "sensor",
    "binary_sensor",
    "switch",
    "light",
    "number",
    "select",
    "button",
    "image",
    "event",
)

LITERAL = re.compile(rf"([\"'`])(?:{'|'.join(DOMAINS)})\.[a-z][a-z0-9_]*\1")
# A registry lookup: `_eid("<domain>", "<translation key>")`.
RESOLVED = re.compile(rf"_eid\(\"({'|'.join(DOMAINS)})\", \"([a-z0-9_]+)\"\)")
# Every way a card can invoke one, so a call the regex above cannot read is
# caught rather than silently unchecked.
INVOCATION = re.compile(r"\._eid\(")

# The instance name the registry snapshot was taken under, slugified.
INSTANCE = "n_i_n_a"


def resolving_cards() -> list[Path]:
    """The cards that name entities through the registry."""
    return [
        card
        for card in sorted(WWW_DIR.glob("*.js"))
        if INVOCATION.search(card.read_text(encoding="utf-8"))
    ]


def lookups(card: Path) -> list[tuple[str, str]]:
    """Every registry lookup in one card as `(domain, key)`."""
    return RESOLVED.findall(card.read_text(encoding="utf-8"))
