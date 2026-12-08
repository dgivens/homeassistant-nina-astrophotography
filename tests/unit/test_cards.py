"""The Lovelace cards name entities the integration creates, and build their
own image URLs.

They read `hass.states` and build their own URLs to the integration's
same-origin image proxy (`views.py`), so a renamed entity or a changed route
leaves them behind.

Source checks only: these read the card files as text. A card names an entity
by asking the registry for a `translation_key` (`_eid`), checked here against
the keys the integration names. `tests/ha/test_entity_resolver.py` covers the
resolver itself, against a live registry. The attribute names a card reads are
checked against `card_states.json`, the states the integration publishes.
"""

from functools import cache
import json
from pathlib import Path
import re

import pytest
import yaml

from cards import (
    COMPONENT,
    INVOCATION,
    LITERAL,
    RESOLVED,
    ROOT,
    WWW_DIR,
    lookups,
    resolving_cards,
)

CARDS = sorted(WWW_DIR.glob("*.js"))
assert CARDS, "no cards found"

# Keys with no name of their own in `en.json`: the guider switch is the guider
# device's one function, so it takes that device's name, which a name for the
# key would override.
NAMED_BY_DEVICE = {("switch", "guider")}


@cache
def _translation_keys(domain: str) -> frozenset[str]:
    """Every `translation_key` this domain has a name for.

    `en.json` rather than the descriptor tables: the weather channels come from
    a factory that passes `translation_key=key`, so the tables hold no literal
    for any of them.

    Switch-device channels are absent either way — they take driver-supplied
    names at runtime, so a card cannot resolve one.
    """
    names = json.loads(
        (COMPONENT / "translations" / "en.json").read_text(encoding="utf-8")
    )
    return frozenset(names["entity"].get(domain, {}))


@pytest.mark.parametrize("card", CARDS, ids=lambda p: p.name)
def test_every_registry_lookup_is_one_this_suite_can_read(card: Path) -> None:
    """A lookup built from anything but literals is checked by nothing: the
    test below can only read the calls this regex matches.
    """
    source = card.read_text(encoding="utf-8")

    assert len(RESOLVED.findall(source)) == len(INVOCATION.findall(source))


@pytest.mark.parametrize("card", CARDS, ids=lambda p: p.name)
def test_every_registry_lookup_names_a_real_key(card: Path) -> None:
    """A wrong key resolves nothing, and the card reads blank with no error."""
    wrong = [
        f"{domain}.{key}"
        for domain, key in lookups(card)
        if key not in _translation_keys(domain) and (domain, key) not in NAMED_BY_DEVICE
    ]

    assert not wrong, f"{card.name} names keys that do not exist: {wrong}"


# The forms a card reads an attribute by name in, each capturing the name.
ATTRIBUTE_READS = (
    # `row.attributes?.slews_at`, or through a local holding the map:
    # `verdictAttributes.r_squared_threshold`.
    re.compile(r"[aA]ttributes\??\.([a-z_]\w*)"),
    # `"r_squared_threshold" in verdictAttributes`
    re.compile(r'"([a-z_]\w*)" in \w*Attributes\b'),
    # A card's own accessor, its first argument holding at most one call:
    # `this._list(run, "curve")`.
    re.compile(r'\._(?:attr|list)\((?:[^(),]|\([^()]*\))+, "([a-z_]\w*)"'),
    # The shared reader, each of its first two arguments holding at most one
    # call: `attrOf(this._hass, this._eid("sensor", "session_avg_hfr"), "by_filter", {})`.
    re.compile(
        r'\battrOf\((?:[^(),]|\([^()]*\))+, (?:[^(),]|\([^()]*\))+, "([a-z_]\w*)"'
    ),
)
# `const { kind = null, ends_at } = row.attributes ?? {}`: one read per binding.
DESTRUCTURED = re.compile(r"\{([^{}]*)\} = [\w?.]+\.attributes\b")
# Forms that touch an attribute map but name nothing themselves.
NAMELESS = (
    # The whole definitions of `_attr`, `_list` and `attrOf`, which read the
    # name their caller passed. Any other computed key is left for the guard to
    # find.
    re.compile(r"^  _(?:attr|list)\(id, \w+[^)]*\) \{$[\s\S]*?^  \}$", re.MULTILINE),
    re.compile(
        r"^export function attrOf\(hass, id, \w+[^)]*\) \{$[\s\S]*?^\}$", re.MULTILINE
    ),
    # A local taking the whole map, which the forms above then read.
    re.compile(r"\b\w+Attributes = [^;]*?\.attributes\b"),
    # `nina-patch.js`, iterating a DOM element's attributes.
    re.compile(r"\b(?:have|wanted)\.attributes\b"),
)
ATTRIBUTE_ACCESS = re.compile(r"\w*[aA]ttributes\b|\._(?:attr|list)\(|\battrOf\(")
# Comments that open after whitespace, so neither a URL's `//` nor a `/*` in a
# string such as `"image/*"` starts one.
COMMENT = re.compile(r"(?:^|(?<=\s))(?:/\*[\s\S]*?\*/|//.*$)", re.MULTILINE)

# Attributes Home Assistant sets on a row no integration wrote, so no dump of a
# loaded entry holds them: `restored` marks an entity restored from the
# registry before its integration has set it up.
SET_BY_HOME_ASSISTANT = {"restored"}


def _code(card: Path) -> str:
    return COMMENT.sub("", card.read_text(encoding="utf-8"))


@cache
def _published_attributes() -> frozenset[str]:
    """Every attribute name on any entity in any dump the cards are run against."""
    dumps = json.loads(
        (ROOT / "tests" / "ha" / "snapshots" / "card_states.json").read_text(
            encoding="utf-8"
        )
    )
    return frozenset(
        name
        for dump in dumps.values()
        for row in dump["states"].values()
        for name in row["attributes"]
    )


@pytest.mark.parametrize("card", CARDS, ids=lambda p: p.name)
def test_every_attribute_read_is_one_this_suite_can_read(card: Path) -> None:
    """The test below checks only the names these forms capture, so a read in
    any other form would go unchecked.
    """
    code = _code(card)
    for form in (DESTRUCTURED, *ATTRIBUTE_READS, *NAMELESS):
        code = form.sub("", code)
    unread = [
        code[max(0, at.start() - 40) : at.end() + 40]
        for at in ATTRIBUTE_ACCESS.finditer(code)
    ]

    assert not unread, f"{card.name} reads attributes these forms miss: {unread}"


@pytest.mark.parametrize("card", CARDS, ids=lambda p: p.name)
def test_no_card_reads_an_attribute_no_entity_publishes(card: Path) -> None:
    """A card reads attributes null-safely, so a misspelt or renamed one shows
    as no data rather than an error.

    Existence only: a name is checked against every entity in every dump, not
    against the entity the card reads it from.
    """
    code = _code(card)
    read = {
        re.split("[=:]", binding)[0].strip()
        for bindings in DESTRUCTURED.findall(code)
        for binding in bindings.split(",")
    }.union(*(form.findall(code) for form in ATTRIBUTE_READS))
    unknown = read - _published_attributes() - SET_BY_HOME_ASSISTANT

    assert not unknown, f"{card.name} reads unpublished attributes: {sorted(unknown)}"


@pytest.mark.parametrize("card", resolving_cards(), ids=lambda p: p.name)
def test_every_card_reading_the_rig_draws_through_link_view(card: Path) -> None:
    """A lost link turns every row `unavailable`, which a card reading them
    directly shows as equipment disconnected or nothing reported.
    """
    source = card.read_text(encoding="utf-8")

    assert "new LinkView()" in source
    assert "_view.read(" in source


@pytest.mark.parametrize("card", CARDS, ids=lambda p: p.name)
def test_no_card_hardcodes_an_entity_id(card: Path) -> None:
    """2.0 ids carry the instance name, so an id without one is wrong on every
    install — and silently, since a missing entity just reads as no data.
    """
    hardcoded = set(LITERAL.findall(card.read_text(encoding="utf-8")))

    assert not hardcoded, f"{card.name} hardcodes: {sorted(hardcoded)}"


# Strings no card may contain, and why.
FORBIDDEN = {
    # Not a parameter on /image/{index}; `autoPrepare` is.
    "useAutoStretch": "is not a parameter of /image/{index}",
    # /image is not a route: the index is a path segment, /image/{index}.
    "/image?": "puts the image index in the query string",
    # Home Assistant prefers getConfigElement(), so defining it hides the form.
    "getConfigElement": "hides the config form behind an editor element",
}


@pytest.mark.parametrize("card", CARDS, ids=lambda p: p.name)
@pytest.mark.parametrize("needle", FORBIDDEN, ids=FORBIDDEN.get)
def test_no_card_contains_what_the_api_or_the_host_rejects(
    card: Path, needle: str
) -> None:
    assert needle not in card.read_text(encoding="utf-8")


# A card's own module registers it, under its file's name.
REGISTERED = re.compile(r'^registerCard\("([a-z-]+)", ', re.MULTILINE)
ELEMENTS = [
    card
    for card in CARDS
    if REGISTERED.findall(card.read_text(encoding="utf-8")) == [card.stem]
]
assert len(ELEMENTS) == 8, [card.name for card in ELEMENTS]

# `this._config.<key>`, `config.<key>` or its `cfg` alias, but not `hass.config`
# or the `nina-card-config.js` import.
CONFIG_READ = re.compile(r"(?:this\._config|(?<![\w.-])(?:config|cfg))\??\.([a-z_]+)")
FORM_FIELD = re.compile(r'\bname: "([a-z_]+)"')
# The method on one line, or its body up to the class-level closing brace.
FORM_METHOD = re.compile(
    r"static getConfigForm\(\) \{(?:[^\n]*\}$|.*?\n  \}$)", re.DOTALL | re.MULTILINE
)
SHARED_FIELDS = set(
    FORM_FIELD.findall((WWW_DIR / "nina-card-config.js").read_text(encoding="utf-8"))
)


def _form_fields(card: Path) -> set[str]:
    """The fields a card's visual editor offers: its own plus the shared ones."""
    form = FORM_METHOD.search(card.read_text(encoding="utf-8"))
    assert form, f"{card.name} has no getConfigForm()"
    shared = SHARED_FIELDS if "configForm(" in form[0] else set()
    return set(FORM_FIELD.findall(form[0])) | shared


@pytest.mark.parametrize("card", ELEMENTS, ids=lambda p: p.name)
def test_the_visual_editor_offers_exactly_the_options_the_card_reads(
    card: Path,
) -> None:
    """An option the form lacks can only be set in YAML, and a field the card
    never reads saves a key that does nothing.
    """
    read = set(CONFIG_READ.findall(card.read_text(encoding="utf-8")))

    assert _form_fields(card) == read


def test_the_documented_action_fields_are_the_translated_ones() -> None:
    """`services.yaml` is what the UI reads, `strings.json` is what it labels
    them with, and a field in one and not the other is invisible or unlabelled.
    """
    component = ROOT / "custom_components" / "nina_astrophotography"
    services = yaml.safe_load((component / "services.yaml").read_text(encoding="utf-8"))
    strings = json.loads((component / "strings.json").read_text(encoding="utf-8"))

    documented = {
        name: set(spec.get("fields") or {}) for name, spec in services.items()
    }
    translated = {
        name: set(spec.get("fields") or {})
        for name, spec in strings["services"].items()
    }

    assert documented == translated


# The sky map paints its sky dark in every theme, so the literals in its
# `_draw…` methods are right there; its header and CSS are on the themed card.
SKY_PAINTED = {"nina-sky-map-card.js"}
CANVAS_METHOD = re.compile(r"^  _draw\w*\(.*?^  \}$", re.MULTILINE | re.DOTALL)
PALETTE = re.compile(r'\w+: "#([0-9a-f]{6})"')


@cache
def _palette_literal() -> re.Pattern[str]:
    """An `rgb()` or `rgba()` spelling any accent of either palette."""
    theme = (WWW_DIR / "nina-theme.js").read_text(encoding="utf-8")
    triples = {
        r"\s*,\s*".join(str(int(hex_[i : i + 2], 16)) for i in (0, 2, 4))
        for hex_ in PALETTE.findall(theme)
    }
    assert len(triples) == 10, "nina-theme.js should declare five accents, twice"
    return re.compile(rf"rgba?\(\s*(?:{'|'.join(sorted(triples))})\s*[,)]")


@pytest.mark.parametrize("card", CARDS, ids=lambda p: p.name)
def test_no_card_spells_an_accent_as_a_colour_literal(card: Path) -> None:
    """A literal keeps the dark accent on a light theme, which swaps in darker
    ones through the `--accent` variables; mix a wash with `color-mix()`, and a
    canvas colour through `palette()`.
    """
    code = _code(card)
    if card.name in SKY_PAINTED:
        code = CANVAS_METHOD.sub("", code)
    assert not _palette_literal().findall(code)


def test_the_cards_report_the_integrations_version() -> None:
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    config = (WWW_DIR / "nina-card-config.js").read_text(encoding="utf-8")

    assert f'export const VERSION = "{manifest["version"]}";' in config
