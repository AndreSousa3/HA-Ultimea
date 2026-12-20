"""Issue #46: confirmed volume range and safe recovery of missing tone readback."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from test_style import code, device_with_peer
from test_tester_readback import prepare_poll_device

TONE = bytes.fromhex("fa0a06fa0a06fa0a060ad80a")


def test_m20_confirmed_volume_max_caps_old_config_and_raw_writes(code):
    async def run():
        dev, peer = device_with_peer(code, model="Poseidon M20 Pro")
        player = code.media_player.UltimeaMediaPlayer(dev, 100)
        assert player._volume_max == 31
        assert code.media_player.UltimeaMediaPlayer(dev, 20)._volume_max == 20
        await player.async_set_volume_level(0.5)
        assert peer.trace[-1] == (2, 3, b"\x10")
        assert player.volume_level == 16 / 31
        # Simulated upper boundary only; no physical maximum-volume test.
        await player.async_set_volume_level(1.0)
        assert peer.trace[-1] == (2, 3, b"\x1f")
        peer.trace.clear()
        with pytest.raises(code.device.UltimeaCommandError, match="0–31"):
            await dev.async_set_volume(32)
        assert not peer.trace
    asyncio.run(run())


def test_m20_missing_tone_recovers_on_awake_live_poll(code):
    async def run():
        dev, peer = prepare_poll_device(code)
        c = code.const
        entities = []
        await code.number.async_setup_entry(None, SimpleNamespace(
            runtime_data=SimpleNamespace(device=dev)), entities.extend)
        state = {13: b"\x00", 14: b"\x01", 7: b"\x05", 6: b"\x01", 8: b"\x02",
                 27: b""}
        async def query(group, cmd, **kwargs):
            assert group == 1
            peer.trace.append((group, cmd, b""))
            peer.rx(group, cmd, state[cmd])
            return state[cmd]
        dev.async_query = query
        await dev._async_poll_observed_state_once()
        assert dev.state.power is False
        assert not any(cmd == 27 for _,cmd,_ in peer.trace)
        peer.rx(1, 27, TONE)  # late reply while off must not revive the sliders
        assert c.Feature.TONE not in dev.state.audio_levels
        state[13] = b"\x01"
        await dev._async_poll_observed_state_once()
        assert dev.state.power
        assert all(not e.available for e in entities)
        assert "tone: invalid or empty reply" in dev.last_observed_poll_error
        state[27] = TONE
        await dev._async_poll_observed_state_once()
        assert [e.native_value for e in entities] == [1, -4, 1]
        assert all(e.available for e in entities)
        assert not dev.last_observed_poll_error
        await dev._async_poll_observed_state_once()
        assert peer.trace.count((1,27,b"")) == 2
        assert all(group == 1 for group,_,_ in peer.trace)
    asyncio.run(run())


@pytest.mark.parametrize("outcome", ["valid", "invalid", "off", "disconnect"])
def test_m20_wake_read_only_retries_are_bounded_and_guarded(code, monkeypatch, outcome):
    async def run():
        dev, peer = device_with_peer(code, model="Poseidon M20 Pro")
        dev.identity.protocol_version = 1
        dev.keep_connected = True
        dev.async_refresh_state = AsyncMock()
        monkeypatch.setattr(code.runtime, "_M20_TONE_RETRY_DELAYS", (0, 0, 0))
        replies = 0

        async def query(cmd, **kwargs):
            nonlocal replies
            assert cmd == code.const.INFO_TONE
            replies += 1
            if outcome == "off":
                peer.rx(2, 9, b"\x00")
            elif outcome == "disconnect":
                peer.is_connected = False
            elif outcome == "valid" and replies == 2:
                peer.rx(1, cmd, TONE)
                return TONE
            else:
                peer.rx(1, cmd, b"")
            return b""
        dev._async_try_query = query
        await dev._async_delayed_post_power_refresh()
        assert replies == {"valid":2, "invalid":3, "off":1, "disconnect":1}[outcome]
        assert dev.state.audio_levels.get(code.const.Feature.TONE) == (
            (1, -4, 1) if outcome == "valid" else None)
        assert not peer.trace
    asyncio.run(run())
