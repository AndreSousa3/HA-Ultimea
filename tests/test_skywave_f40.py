"""Replay the Skywave F40 V125 capture through the production profile/runtime."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from test_style import code, device_with_peer

EVIDENCE = json.loads((Path(__file__).parent / "fixtures/skywave_f40_v125_capture.json").read_text())


def test_capture_profile_has_only_echoed_writes(code):
    assert EVIDENCE["model"] == "Skywave F40"
    assert EVIDENCE["firmware"] == "V125"
    assert EVIDENCE["capture_exported_frames"] == len(EVIDENCE["events"]) == 93
    assert EVIDENCE["diagnostic"]["ability_flags"][24] == 1
    model = EVIDENCE["model"]
    profile = code.profiles.profile_for_model(model)
    assert profile.key == "skywave_f40"
    assert profile.default_volume_max == 49
    assert profile.xupmix_ack_echo
    assert not profile.power_on_supported
    assert not code.profiles.can_turn_on(model, list(code.const.Feature))
    assert code.profiles.writable_features_for_model(model, list(code.const.Feature)) == {
        code.const.Feature.VOLUME, code.const.Feature.MUTE, code.const.Feature.SOUND_MODE, code.const.Feature.XUPMIX
    }
    events = EVIDENCE["events"]
    for tx in (e for e in events if e["direction"] == "TX" and e["group"] == 2):
        payload = bytes.fromhex(tx["data_hex"])
        assert code.protocol.build_command(tx["group"], tx["command"], payload).hex() == tx["frame_hex"]
        assert any(
            e["direction"] == "RX" and e["group"] == 2 and e["command"] == tx["command"]
            and e["data_hex"] == tx["data_hex"] and 0 <= e["t"] - tx["t"] < 1
            for e in events
        )
    assert {e["command"] for e in events if e["direction"] == "TX" and e["group"] == 2} == {3, 4, 10, 22}
    assert code.profiles.decode_sound_mode_value(model, 1) is code.const.SoundMode.MOVIE
    assert code.profiles.sound_mode_value_for_model(model, code.const.SoundMode.MOVIE) is None
    assert set(code.profiles.sound_modes_for_model(model)) == {
        code.const.SoundMode.MUSIC, code.const.SoundMode.VOICE, code.const.SoundMode.SPORT,
        code.const.SoundMode.NIGHT, code.const.SoundMode.GAME,
    }


def test_f40_captured_acknowledgements_and_readback(code):
    async def run():
        dev, peer = device_with_peer(code, model=EVIDENCE["model"])
        original = peer.write_gatt_char
        events = EVIDENCE["events"]
        controls = {(e["command"], bytes.fromhex(e["data_hex"])): e for e in events
                    if e["direction"] == "RX" and e["group"] == 2}

        async def replay(uuid, packet, response=False):
            group, cmd = packet[3:5]
            data = bytes(packet[5:-1])
            if group == 2:
                evidence = controls[(cmd, data)]
                peer.trace.append((group, cmd, data))
                dev._notification(None, bytearray.fromhex(evidence["frame_hex"]))
            else:
                await original(uuid, packet, response=response)

        peer.write_gatt_char = replay
        peer.rx(1, 8, b"\x01")
        player = code.media_player.UltimeaMediaPlayer(dev, 49)
        assert player.sound_mode == "Movie"
        assert set(player.sound_mode_list) == {"Music", "Voice", "Sport", "Night", "Game"}
        await dev.async_set_volume(45)
        assert dev.state.raw_volume == 45
        await dev.async_set_mute(True)
        assert dev.state.muted is True
        await dev.async_set_mute(False)
        assert dev.state.muted is False
        for mode in (code.const.SoundMode.MUSIC, code.const.SoundMode.VOICE, code.const.SoundMode.SPORT,
                     code.const.SoundMode.NIGHT, code.const.SoundMode.GAME):
            await dev.async_set_sound_mode(mode)
            assert dev.state.sound_mode is mode
        for enabled in (False, True):
            await dev.async_set_xupmix(enabled)
            assert dev.state.xupmix_enabled is enabled
        before = list(peer.trace)
        for action in (dev.async_set_power(True), dev.async_set_power(False),
                       dev.async_set_source(code.const.Source.BLUETOOTH),
                       dev.async_set_sound_mode(code.const.SoundMode.MOVIE),
                       dev.async_set_style_preset("rock")):
            with pytest.raises(code.device.UltimeaCommandError):
                await action
        assert peer.trace == before
    asyncio.run(run())


def test_f40_xupmix_missing_ack_does_not_accept_cached_state(code):
    async def run():
        dev, peer = device_with_peer(code, model=EVIDENCE["model"])
        dev.state.xupmix_enabled = True
        dev._async_request = AsyncMock(side_effect=code.device.UltimeaCommandError("no echo"))
        dev.async_query = AsyncMock(return_value=b"")
        with pytest.raises(code.device.UltimeaCommandError, match="no echo"):
            await dev.async_set_xupmix(True)
        dev.async_query.assert_awaited_once_with(1, 24, timeout=1.5)
        assert not peer.trace
    asyncio.run(run())


def test_f40_movie_readback_and_other_models_xupmix_policy(code):
    dev, peer = device_with_peer(code, model=EVIDENCE["model"])
    peer.rx(1, 8, b"\x01")
    assert dev.state.sound_mode is code.const.SoundMode.MOVIE
    peer.rx(2, 22, b"\x01")
    assert dev.state.xupmix_enabled is True
    d80, d80_peer = device_with_peer(code)
    d80_peer.rx(2, 22, b"\x01")
    assert d80.state.xupmix_enabled is None
    assert not code.profiles.profile_for_model(d80.identity.model).xupmix_ack_echo
