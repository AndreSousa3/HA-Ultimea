"""Issue #46 exact app MUTE writes, independent INFO fallback."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from test_style import code, device_with_peer

CAPTURE = json.loads((Path(__file__).parent / "fixtures/poseidon_m20_pro_v17_mute.json").read_text())


def test_m20_captured_writes_and_matching_readback(code):
    async def run():
        dev, peer = device_with_peer(code, model=CAPTURE["model"])
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        assert player.supported_features & code.media_player.MediaPlayerEntityFeature.VOLUME_MUTE
        sent = []
        value = b"\x01"
        original = dev._async_request

        async def request(group, cmd, data=b"", **kwargs):
            nonlocal value
            if (group,cmd) == (2,code.const.CMD_MUTE):
                sent.append(code.protocol.build_command(group,cmd,data).hex())
                value = data
                # No captured ACK. Simulate missed ACK and a fresh INFO result.
                raise code.device.UltimeaCommandError("no echo")
            return await original(group,cmd,data,**kwargs)

        async def query(group,cmd,**kwargs):
            assert (group,cmd) == (1,code.const.INFO_MUTE)
            peer.rx(group,cmd,value)
            return value

        dev._async_request = request
        dev.async_query = query
        for mute in (True,False):
            await player.async_mute_volume(mute)
            assert player.is_volume_muted is mute
        assert sent == [w["hex"] for w in CAPTURE["writes"]]
    asyncio.run(run())


@pytest.mark.parametrize("reply", [b"", b"\x01", b"\xff"])
def test_m20_missed_echo_never_accepts_stale_matching_state(code,reply):
    async def run():
        dev, _ = device_with_peer(code, model=CAPTURE["model"])
        dev.state.muted = True
        dev._async_request = AsyncMock(side_effect=code.device.UltimeaCommandError("no echo"))
        dev.async_query = AsyncMock(return_value=reply)
        with pytest.raises(code.device.UltimeaCommandError, match="no echo"):
            await dev.async_set_mute(True)
        dev._async_request.assert_awaited_once()
        dev.async_query.assert_awaited_once()
    asyncio.run(run())
