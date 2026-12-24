"""Contract tests for the profile registry and reusable transaction strategies."""
from dataclasses import replace
import asyncio

import pytest

from test_style import code, device_with_peer
from test_apollo_capture_followup import apollo_peer


def test_registry_preserves_no_write_boundary_and_profile_maps(code):
    p, c = code.profiles, code.const
    assert len(p.MODEL_PROFILES) == 17  # 13 products and four X50 aliases
    assert len({profile.key for profile in p.MODEL_PROFILES.values()}) == 13
    for name, profile in p.MODEL_PROFILES.items():
        assert p.profile_for_model(" " + name.upper() + " ") is profile
        assert p.writable_features_for_model(name, list(c.Feature)) == profile.verified_features
        # The destructive D80 02:0f operation must not become a generic setter.
        assert all(spec.write is None or spec.write.command != 0x0F
                   for spec in profile.wire_features.values())
        if profile.style_presets:
            assert c.Feature.STYLE in profile.verified_features
    for name in (*p.APK_EMBEDDED_MODELS, "Unidentified Bar", None):
        assert not p.writable_features_for_model(name, list(c.Feature))
        assert not p.profile_for_model(name).control.live_wire
    assert not p.X40_PROFILE.wire_features
    assert p.D80_BOOM_PROFILE.style_presets is p.D80_PROFILE.style_presets
    assert len(p.D80_PROFILE.style_presets) == 5
    assert len(p.APOLLO_S40_PRO_PROFILE.style_presets) == 9


def test_guarded_adapter_is_selected_by_policy_not_product_name(code, monkeypatch):
    async def run():
        dev, peer, _state = apollo_peer(code)
        profile = replace(code.profiles.APOLLO_S40_PRO_PROFILE, key="synthetic_guarded")
        monkeypatch.setitem(code.profiles.MODEL_PROFILES, "test guarded", profile)
        dev.identity.model = "Test Guarded"
        await dev.async_set_volume(20)
        assert any(group == 2 and cmd == code.const.CMD_VOLUME and data == b"\x14"
                   for group, cmd, data in peer.trace)
        assert dev.state.raw_volume == 20
        dev.identity.firmware = "V37"
        before = list(peer.trace)
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_volume(21)
        assert peer.trace == before
    asyncio.run(run())


def test_standard_adapter_rejects_mismatched_command_before_ble(code):
    async def run():
        dev, peer = device_with_peer(code)
        with pytest.raises(code.device.UltimeaCommandError, match="verified feature mapping"):
            await dev._async_write_verified(
                0x0F, b"\x01", feature=code.const.Feature.VOLUME,
                refresh=None, is_expected=lambda: True)
        assert not peer.trace
    asyncio.run(run())


@pytest.mark.parametrize("model", ["Poseidon D80 Boom", "Poseidon D80"])
def test_shared_style_writer_reuses_exact_d80_payload(code, model):
    async def run():
        dev, peer = device_with_peer(code, model=model)
        await dev.async_set_style_preset("rock")
        expected = code.eq_style.build_style_payload("rock")
        assert [(g, c, data) for g, c, data in peer.trace if g == 2] == [(2, 4, expected)]
        assert dev.state.eq_band_gains_tenths_db == code.eq_style.STYLE_PRESETS["rock"]
        before = list(peer.trace)
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_style_preset("top")
        assert peer.trace == before
    asyncio.run(run())


def test_live_adapter_is_selected_by_policy_not_product_name(code, monkeypatch):
    from test_skywave_x40_and_f40_followup import x40_peer

    async def run():
        dev, peer, state = x40_peer(code, raw=10)
        profile = replace(code.profiles.X40_PROFILE, key="synthetic_live")
        monkeypatch.setitem(code.profiles.MODEL_PROFILES, "test live", profile)
        dev.identity.model = "Test Live"
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        assert player.volume_level is None
        await player.async_volume_down()
        assert state["raw"] == 9
        assert [(g, c, data) for g, c, data in peer.trace if g == 2] == [(2, 3, b"\x09")]
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_volume(8)
        assert state["raw"] == 9
    asyncio.run(run())
