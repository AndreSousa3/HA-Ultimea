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
    assert profile.default_volume_max == 100
    assert profile.xupmix_ack_echo
    assert not profile.power_on_supported
    assert not code.profiles.can_turn_on(model, list(code.const.Feature))
    assert code.profiles.writable_features_for_model(model, list(code.const.Feature)) == {
        code.const.Feature.SOURCE, code.const.Feature.POWER,
        code.const.Feature.VOLUME, code.const.Feature.MUTE, code.const.Feature.SOUND_MODE, code.const.Feature.XUPMIX,
        code.const.Feature.TONE, code.const.Feature.SURROUND_LEVEL, code.const.Feature.HEIGHT_LEVEL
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
    assert code.profiles.sound_mode_value_for_model(model, code.const.SoundMode.MOVIE) == 1
    assert set(code.profiles.sound_modes_for_model(model)) == {
        code.const.SoundMode.MOVIE, code.const.SoundMode.MUSIC, code.const.SoundMode.VOICE, code.const.SoundMode.SPORT,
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
        assert set(player.sound_mode_list) == {"Movie", "Music", "Voice", "Sport", "Night", "Game"}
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
        for action in (dev.async_set_power(True),
                       dev.async_set_source(code.const.Source.AUX),
                       dev.async_set_sound_mode(code.const.SoundMode.STYLE),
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


def test_followup_v125_replay(code):
    """Issue #47, Android capture 235613. Only numeric command/reply pairs."""
    async def run():
        dev, peer = device_with_peer(code, model=EVIDENCE["model"])
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        flags = code.media_player.MediaPlayerEntityFeature
        original = peer.write_gatt_char
        frames = {
            "aa0100020401b1": ["bb03000218c4c4c410", "bb0100020401b1"],
            "aa0100020210be": ["bb0100020210be", "bb0100020200ae"],
            "aa0100020201af": ["bb0100020201af"],
            "aa0100020202b0": ["bb0100020202b0", "bb020002170202c7"],
            "aa0100020204b2": ["bb0100020204b2"],
            "aa00000106b1": ["bb0100010602b3"],
            "aa0100021701c4": ["bb020002170201c6"],
            "aa0100021702c5": ["bb020002170202c7"],
            "aa0100021703c6": [],
            "aa0100020900b5": ["bb0100020900b5"],
        }
        writes = []

        async def replay(uuid, packet, response=False):
            if packet[3] == 0 or packet[3:5] == b"\x01\x01":
                return await original(uuid, packet, response=response)
            writes.append(packet.hex())
            for reply in frames[packet.hex()]:
                dev._notification(None, bytearray.fromhex(reply))

        peer.write_gatt_char = replay
        peer.rx(1, 7, b"\x32")
        assert player.volume_level == .5
        assert code.media_player.UltimeaMediaPlayer(dev, 49).volume_level == 1
        assert player.supported_features & flags.TURN_OFF
        assert not player.supported_features & flags.TURN_ON
        assert set(player.source_list) == {"eARC", "Optical", "Bluetooth", "USB"}
        await player.async_select_sound_mode("Movie")
        assert player.sound_mode == "Movie"
        for name in ("eARC", "Optical", "Bluetooth", "USB", "Bluetooth"):
            await player.async_select_source(name)
            assert player.source == name
            assert bool(player.supported_features & flags.PLAY) == (name == "Bluetooth")
        assert player.state == "paused"
        await player.async_media_play()
        assert player.state == "playing"
        await player.async_media_pause()
        assert player.state == "paused"
        await player.async_media_next_track()
        assert writes.count("aa0100021703c6") == 1
        frames["aa00000106b1"] = ["bb0100010604b5"]
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_bluetooth_playback(3)
        assert writes.count("aa0100021703c6") == 1
        assert player.state == "on"
        await player.async_turn_off()
        assert player.state == "off"
    asyncio.run(run())


@pytest.mark.parametrize("model,source,action", [
    ("Poseidon D80 Boom", 2, 1), ("Skywave F40", 4, 1), ("Skywave F40", 2, 5), ("Skywave F40", 4, 4), ("Skywave X40", 2, 4)
])
def test_playback_rejects_unproven_combinations(code, model, source, action):
    dev, peer = device_with_peer(code, model=model)
    peer.rx(1, 6, bytes([source]))
    with pytest.raises(code.device.UltimeaCommandError):
        asyncio.run(dev.async_bluetooth_playback(action))
    assert not peer.trace
