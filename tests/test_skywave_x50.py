"""Skywave X50 observation policy. All frames here are synthetic."""

import asyncio

import pytest

from test_style import code, device_with_peer


@pytest.mark.parametrize("model", [
    "Skywave X50", " skywave X50 BLE ", "ULTIMEA Skywave X50",
    "Ultimea Skywave X50 BLE", "U422A",
])
def test_x50_no_control_inheritance(code, model):
    p, c = code.profiles, code.const
    profile = p.profile_for_model(model)
    assert profile is p.X50_PROFILE
    assert not profile.verified and profile.unknown_volume_max
    assert not profile.control.live_wire
    assert not p.writable_features_for_model(model, set(c.Feature))
    assert not p.can_turn_on(model, set(c.Feature))
    assert not p.source_options_for_model(model)
    assert not p.sound_modes_for_model(model)
    assert all(p.source_value_for_model(model, s) is None for s in c.Source)
    assert all(p.sound_mode_value_for_model(model, m) is None for m in c.SoundMode)
    for other in ("Skywave X40", "Skywave X50 Pro", "U422AB", "X50", None):
        assert p.profile_for_model(other) is not profile


@pytest.mark.parametrize("firmware", ["V12", "V18"])
def test_x50_observe_without_assigning_unverified_labels(code, firmware):
    async def run():
        dev, peer = device_with_peer(code, model="Skywave X50")
        c = code.const
        dev.identity.firmware = firmware
        dev.capabilities.features = set(c.Feature)
        assert dev.identity.profile == "skywave_x50"
        assert not any(dev.control_feature_available(f) for f in c.Feature)
        for group, source, mode in (
            (c.GROUP_INFO, c.INFO_SOURCE, c.INFO_SOUND_MODE),
            (c.GROUP_CONTROL, c.CMD_SOURCE, c.CMD_SOUND_MODE),
        ):
            for value in (1, 4, 5, 16, 8):
                peer.rx(group, source, bytes([value]))
                peer.rx(group, mode, bytes([value]))
                assert dev.state.raw_source == dev.state.raw_sound_mode == value
                assert dev.state.source is dev.state.sound_mode is None
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        assert not player.supported_features
        peer.rx(c.GROUP_INFO, c.INFO_VOLUME, bytes([10]))
        assert dev.state.raw_volume == 10 and player.volume_level is None
        for action in (dev.async_set_volume(12), dev.async_set_power(False),
                       dev.async_set_mute(True), dev.async_set_source(c.Source.EARC)):
            with pytest.raises(code.device.UltimeaCommandError):
                await action
        assert not peer.trace

    asyncio.run(run())
