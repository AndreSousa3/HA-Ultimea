"""Replay sanitized V17/V18/V125 contributor evidence from issues 46–48."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from test_style import code, device_with_peer

FIXTURES = Path(__file__).parent / "fixtures"
MODELS = {
    "Poseidon M20 Pro": "poseidon_m20_pro",
    "Poseidon M100": "poseidon_m100",
    "Skywave F40": "skywave_f40",
}


def capture_peer(code, model):
    """Replay exact captured responses, maintaining the simulated level registers."""
    dev, peer = device_with_peer(code, model=model)
    raw = json.loads((FIXTURES / f"{MODELS[model]}_followup.json").read_text())
    frames = [bytes.fromhex(e["hex"]) for e in raw["events"]]
    reads, replies, levels = {}, {}, {}
    tx = None
    for frame in frames:
        assert frame[-1] == (sum(frame[3:-1]) + 0xaa) & 255
        if frame[0] == 0xaa:
            tx = frame
        elif tx is not None:
            if frame[3:5] == tx[3:5] and frame[3] == 1:
                reads.setdefault(frame[4], frame[5:-1])
            if tx[3] == 2:
                replies.setdefault(tx, []).append(frame)
    for cmd in (0x1b, 0x1c, 0x1d):
        if cmd in reads:
            count = 3 if cmd == 0x1b else 1
            levels[cmd] = reads[cmd][-count:]
    original = peer.write_gatt_char

    async def replay(uuid, packet, response=False):
        data = bytes(packet)
        group, cmd = data[3:5]
        if group == 2:
            peer.trace.append((group, cmd, data[5:-1]))
            assert any(r[3:5] == data[3:5] and r[5:-1] == data[5:-1] for r in replies[data])
            for reply in replies[data]:
                dev._notification(None, bytearray(reply))
            if cmd in (0x18, 0x19, 0x1a):
                levels[cmd + 3] = data[5:-1]
        elif group == 1 and cmd in levels:
            peer.trace.append((group, cmd, b""))
            peer.rx(group, cmd, reads[cmd][:-len(levels[cmd])] + levels[cmd])
        elif group == 1 and cmd in reads:
            peer.trace.append((group, cmd, b""))
            peer.rx(group, cmd, reads[cmd])
        else:
            await original(uuid, packet, response=response)

    peer.write_gatt_char = replay
    dev._async_create_runtime_task = lambda coro, *a, **k: coro.close()
    return dev, peer, levels, frames


@pytest.mark.parametrize("model,expected", [
    ("Skywave F40", {"bass": -6, "midrange": -6, "treble": -6,
                     "surround_level": 6, "height_level": 3}),
    ("Poseidon M100", {"bass": 0, "midrange": 0, "treble": 0, "surround_level": 2}),
    ("Poseidon M20 Pro", {"bass": 1, "midrange": -4, "treble": 1}),
])
def test_level_entities_start_unknown_then_read_capture(code, model, expected):
    async def run():
        dev, peer, _, _ = capture_peer(code, model)
        entities = []
        await code.number.async_setup_entry(None, SimpleNamespace(
            runtime_data=SimpleNamespace(device=dev)), entities.extend)
        assert set(e._attr_translation_key for e in entities) == set(expected)
        assert all(e.native_value is None and not e.available for e in entities)
        await dev.async_refresh_state()
        assert {e._attr_translation_key: e.native_value for e in entities} == expected
        assert all(e.available for e in entities)
        assert all(e._attr_native_max_value == (3 if e._attr_translation_key == "height_level" else 6)
                   for e in entities)
        peer.rx(1, 13, b"\x00")
        assert all(not e.available for e in entities)
    asyncio.run(run())


def test_f40_labelled_levels_and_concurrent_write_preserve_siblings(code):
    async def run():
        dev, peer, levels, _ = capture_peer(code, "Skywave F40")
        F = code.const.Feature
        # The exact sequence in the labelled capture.
        for index in range(3):
            await dev.async_set_audio_level(F.TONE, index, 6)
            assert dev.state.audio_levels[F.TONE][index] == 6
            await dev.async_set_audio_level(F.TONE, index, -6)
            assert dev.state.audio_levels[F.TONE] == (-6, -6, -6)
        await asyncio.gather(dev.async_set_audio_level(F.SURROUND_LEVEL, 0, -6),
                             dev.async_set_audio_level(F.HEIGHT_LEVEL, 0, -3))
        assert dev.state.audio_levels[F.SURROUND_LEVEL] == (-6,)
        assert dev.state.audio_levels[F.HEIGHT_LEVEL] == (-3,)
        await dev.async_set_audio_level(F.SURROUND_LEVEL, 0, 6)
        await dev.async_set_audio_level(F.HEIGHT_LEVEL, 0, 3)
        assert dev.state.audio_levels[F.SURROUND_LEVEL] == (6,)
        assert dev.state.audio_levels[F.HEIGHT_LEVEL] == (3,)
        # Simulate stale local state and a remote change before the SET.
        dev.state.audio_levels[F.TONE] = (6, 6, 6)
        levels[0x1b] = bytes.fromhex("c4c4c4")
        await dev.async_set_audio_level(F.TONE, 2, 6)
        assert peer.trace[-1] == (2, 0x18, bytes.fromhex("c4c43c"))
        assert dev.state.audio_levels[F.TONE] == (-6, -6, 6)
    asyncio.run(run())


def test_m20_power_volume_modes_sources_tone_and_retained_sensors(code):
    async def run():
        dev, peer, _, _ = capture_peer(code, "Poseidon M20 Pro")
        c = code.const
        dev.state.power = False
        await dev.async_set_power(True)
        assert dev.state.power is True
        await dev.async_set_volume(14)
        assert dev.state.raw_volume == 14
        assert code.profiles.default_volume_max_for_model(dev.identity.model) == 31
        for source in (c.Source.BLUETOOTH, c.Source.AUX, c.Source.USB, c.Source.OPTICAL):
            await dev.async_set_source(source)
            assert dev.state.source == source
        for mode in (c.SoundMode.MUSIC, c.SoundMode.VOICE, c.SoundMode.SPORT,
                     c.SoundMode.GAME, c.SoundMode.NIGHT, c.SoundMode.MOVIE):
            await dev.async_set_sound_mode(mode)
            assert dev.state.sound_mode == mode
        await dev.async_set_audio_level(c.Feature.TONE, 2, 2)
        assert dev.state.audio_levels[c.Feature.TONE] == (1, -4, 2)
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        sensors, binary = [], []
        await code.sensor.async_setup_entry(None, entry, sensors.extend)
        await code.binary_sensor.async_setup_entry(None, entry, binary.extend)
        assert {s._attr_translation_key for s in sensors} == {
            "capabilities", "observed_volume", "observed_source", "observed_sound_mode"}
        assert [s._attr_translation_key for s in binary] == ["observed_mute"]
        # Mute was supplied in a later separate app write capture.
        assert code.media_player.UltimeaMediaPlayer(dev, None).supported_features & code.media_player.MediaPlayerEntityFeature.VOLUME_MUTE
        await dev.async_set_power(False)
        assert dev.state.power is False
        assert not dev.state.audio_levels
    asyncio.run(run())


def test_m100_replay_new_controls_and_read_only_custom(code):
    async def run():
        dev, peer, _, frames = capture_peer(code, "Poseidon M100")
        c = code.const
        await dev.async_set_sound_mode(c.SoundMode.SPORT)
        assert dev.state.sound_mode == c.SoundMode.SPORT
        assert dev.state.xupmix_enabled is True
        await dev.async_set_sound_mode(c.SoundMode.MUSIC)
        assert dev.state.xupmix_enabled is False
        for muted in (True, False):
            await dev.async_set_mute(muted)
            assert dev.state.muted is muted
        await dev.async_set_volume(12)
        assert dev.state.raw_volume == 12
        for source in (c.Source.OPTICAL, c.Source.BLUETOOTH, c.Source.USB, c.Source.EARC):
            await dev.async_set_source(source)
            assert dev.state.source == source
        await asyncio.gather(dev.async_set_audio_level(c.Feature.TONE, 0, -1),
                             dev.async_set_audio_level(c.Feature.TONE, 1, -3))
        await dev.async_set_audio_level(c.Feature.TONE, 2, -2)
        assert dev.state.audio_levels[c.Feature.TONE] == (-1, -3, -2)
        for level in (1, 4, 3, 2):
            await dev.async_set_audio_level(c.Feature.SURROUND_LEVEL, 0, level)
            assert dev.state.audio_levels[c.Feature.SURROUND_LEVEL] == (level,)
        for enabled in (True, False):
            await dev.async_set_xupmix(enabled)
            assert dev.state.xupmix_enabled is enabled
        table = next(f for f in frames if f[0] == 0xbb and f[3:6] == b"\x02\x04\x07")
        dev._notification(None, bytearray(table))
        assert dev.state.sound_mode == c.SoundMode.CUSTOM
        assert dev.state.eq_band_gains_tenths_db is None
        before = list(peer.trace)
        for call in (dev.async_set_power(True), dev.async_set_sound_mode(c.SoundMode.CUSTOM),
                     dev.async_set_audio_level(c.Feature.HEIGHT_LEVEL, 0, 1)):
            with pytest.raises(code.device.UltimeaCommandError):
                await call
        assert peer.trace == before
        await dev.async_set_power(False)
        assert dev.state.power is False
    asyncio.run(run())


def test_bad_level_read_or_unverified_model_cannot_write(code):
    async def run():
        F = code.const.Feature
        dev, peer = device_with_peer(code, model="Skywave F40")
        dev.async_query = AsyncMock(return_value=bytes.fromhex("fa0a06fa0a06fa0a06000700"))
        with pytest.raises(code.device.UltimeaCommandError, match="Fresh audio level"):
            await dev.async_set_audio_level(F.TONE, 0, 1)
        assert not any(t[0] == 2 for t in peer.trace)
        for value in (7, -7, 0.1, float("nan")):
            with pytest.raises(code.device.UltimeaCommandError, match="outside"):
                await dev.async_set_audio_level(F.TONE, 0, value)
        # A stale cached target cannot validate a missing write echo.
        dev.state.audio_levels[F.TONE] = (1, 0, 0)
        dev.async_query = AsyncMock(return_value=bytes.fromhex("fa0a06fa0a06fa0a06000000"))
        dev._async_request = AsyncMock(side_effect=code.device.UltimeaCommandError("no echo"))
        with pytest.raises(code.device.UltimeaCommandError, match="no echo"):
            await dev.async_set_audio_level(F.TONE, 0, 1)
        for model in ("Skywave X40", "Other"):
            dev, peer = device_with_peer(code, model=model)
            peer.rx(1, 0x1b, bytes.fromhex("fa0a06fa0a06fa0a06000000"))
            assert not dev.state.audio_levels
            with pytest.raises(code.device.UltimeaCommandError, match="not verified"):
                await dev.async_set_audio_level(F.TONE, 0, 1)
            assert not peer.trace
    asyncio.run(run())


def test_x40_read_only_dedicated_profile(code):
    async def run():
        dev, peer = device_with_peer(code, model="Skywave X40")
        c = code.const
        assert dev.identity.profile == "skywave_x40"
        for cmd, value in ((13, 1), (6, 16), (7, 11), (8, 1), (14, 1)):
            peer.rx(1, cmd, bytes([value]))
        assert dev.state.source == c.Source.EARC
        assert dev.state.raw_source == 16
        assert dev.state.raw_volume == 11
        assert dev.state.muted is False
        assert not code.profiles.writable_features_for_model(dev.identity.model, dev.capabilities.features)
        assert not code.media_player.UltimeaMediaPlayer(dev, None).supported_features
        for call in (dev.async_set_volume(12), dev.async_set_power(False),
                     dev.async_set_mute(True), dev.async_set_source(c.Source.EARC)):
            with pytest.raises(code.device.UltimeaCommandError):
                await call
        assert not peer.trace
    asyncio.run(run())
