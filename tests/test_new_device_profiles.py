"""Evidence-backed device profiles from issues #43, #44 and #48."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types

ROOT = Path(__file__).parents[1]
COMPONENT = ROOT / "custom_components" / "ultimea"
PACKAGE = "_ultimea_new_device_profiles"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(COMPONENT)]
sys.modules[PACKAGE] = package


def load(name):
    spec = importlib.util.spec_from_file_location(f"{PACKAGE}.{name}", COMPONENT / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


c = load("const")
p = load("profiles")
wire = load("protocol")


def test_d50_only_verified_writes_and_sources():
    model = "Poseidon D50"
    profile = p.profile_for_model(model)
    assert profile.key == "poseidon_d50"
    assert p.writable_features_for_model(model, list(c.Feature)) == {
        c.Feature.POWER, c.Feature.MUTE, c.Feature.VOLUME, c.Feature.SOURCE, c.Feature.SOUND_MODE
    }
    assert p.can_turn_on(model, profile.verified_features)
    assert not profile.power_off_disconnect_fallback
    assert p.default_volume_max_for_model(model) == 15
    for value, source in enumerate((c.Source.EARC, c.Source.OPTICAL, c.Source.BLUETOOTH, c.Source.AUX, c.Source.USB)):
        assert p.source_value_for_model(model, source) == value
        assert p.decode_source_value(model, value, info=False) is source
        assert wire.build_command(2, 2, bytes([value])).hex() == (
            "aa01000202" + f"{value:02x}{0xae+value:02x}"
        )
    assert p.decode_source_value(model, 5, info=False) is None
    assert p.source_value_for_model(model, c.Source.HDMI) is None
    assert p.source_name_for_model(model, c.Source.EARC) == "ARC"
    assert tuple(p.sound_modes_for_model(model)) == tuple(c.SOUND_MODE_TO_VALUE)
    assert p.sound_mode_value_for_model(model, c.SoundMode.CUSTOM) == 7
    assert p.sound_mode_value_for_model(model, c.SoundMode.STYLE) == 8


def test_d50_nickname_requires_exact_advertisement_and_wire_family():
    common = c.TRANSPORT_COMMON
    resolve = p.resolve_reported_model
    assert resolve("Office Surround", "Poseidon D50 BLE", common, 1) == "Poseidon D50"
    assert resolve("Office Surround", "Office Surround", common, 1) == "Office Surround"
    assert resolve("Office Surround", "Poseidon D50 Pro", common, 1) == "Office Surround"
    assert resolve("Office Surround", "Poseidon D50", c.TRANSPORT_CUSTOM, 1) == "Office Surround"
    assert resolve("Office Surround", "Poseidon D50", common, 2) == "Office Surround"
    assert resolve("Poseidon M100", "Poseidon D50", common, 1) == "Poseidon M100"
    assert resolve("Poseidon M20 Pro", "Poseidon D50", common, 1) == "Poseidon M20 Pro"


def test_d80_non_boom_never_gets_xupmix():
    boom = p.profile_for_model(c.VERIFIED_MODEL)
    model = "Poseidon D80"
    profile = p.profile_for_model(model)
    assert profile.key == "poseidon_d80"
    assert profile.model_number is None
    assert profile.verified_features == boom.verified_features - {c.Feature.XUPMIX}
    assert p.writable_features_for_model(model, list(c.Feature)) == profile.verified_features
    assert profile.wire_spec(c.Feature.XUPMIX) is None
    assert boom.wire_spec(c.Feature.XUPMIX) is not None


def test_m100_writes_are_limited_to_capture_backed_features():
    model = "Poseidon M100"
    profile = p.profile_for_model(model)
    assert p.writable_features_for_model(model, list(c.Feature)) == {
        c.Feature.SOUND_MODE, c.Feature.POWER, c.Feature.MUTE, c.Feature.VOLUME,
        c.Feature.SOURCE, c.Feature.XUPMIX, c.Feature.TONE, c.Feature.SURROUND_LEVEL
    }
    assert profile.sound_mode_ack_timeout == 3.0
    assert profile.wire_spec(c.Feature.SOUND_MODE).read.command == 8
    assert profile.wire_spec(c.Feature.SOUND_MODE).write.command == 4
    for value, mode in ((1, c.SoundMode.MOVIE), (2, c.SoundMode.MUSIC), (3, c.SoundMode.VOICE),
                        (4, c.SoundMode.SPORT), (5, c.SoundMode.NIGHT), (6, c.SoundMode.GAME)):
        assert p.sound_mode_value_for_model(model, mode) == value
        assert p.decode_sound_mode_value(model, value) is mode
    for mode in (c.SoundMode.CUSTOM, c.SoundMode.STYLE):
        assert p.sound_mode_value_for_model(model, mode) is None
    assert not p.can_turn_on(model, list(c.Feature))
    for model in ("Skywave X40", "Apollo S40 Pro", "Aura A40", "Aura A60 Pro", "Unknown soundbar"):
        assert not p.writable_features_for_model(model, list(c.Feature))
