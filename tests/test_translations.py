"""Protect localization keys and Home Assistant interpolation identifiers."""
import json
from collections import Counter
from pathlib import Path
from string import Formatter

COMPONENT = Path(__file__).parents[1] / "custom_components" / "ultimea"


def leaves(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from leaves(child, (*path, key))
    else:
        yield path, value


def placeholders(text):
    return Counter(field for _, field, _, _ in Formatter().parse(text)
                   if field is not None)


def test_french_translation_matches_english_key_and_placeholder_contract():
    strings = dict(leaves(json.loads((COMPONENT / "strings.json").read_text())))
    english = dict(leaves(json.loads((COMPONENT / "translations/en.json").read_text())))
    french = dict(leaves(json.loads((COMPONENT / "translations/fr.json").read_text())))
    assert strings == english
    assert french.keys() == english.keys()
    for key, original in english.items():
        localized = french[key]
        assert isinstance(localized, str) and localized.strip(), key
        assert placeholders(localized) == placeholders(original), key
    assert french[("entity", "number", "equalizer_band", "name")].format(frequency="1 kHz") == "EQ 1 kHz"
    assert french[("entity", "sensor", "style_band", "name")].format(frequency="1 kHz") == "Style 1 kHz"
