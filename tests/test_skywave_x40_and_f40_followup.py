"""Issue #47 playback capture and #54 labelled remote/live-volume evidence."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from test_style import code, device_with_peer

FIXTURES = Path(__file__).parent / "fixtures"
F40 = json.loads((FIXTURES / "skywave_f40_v125_previous_track.json").read_text())
X40 = json.loads((FIXTURES / "skywave_x40_v18_remote_cycle.json").read_text())


def test_f40_previous_is_confirmed_by_six_avrcp_backward_press_release_pairs(code):
    events = F40["events"]
    lines = [e for e in events if e["transport"] == "ble"]
    assert any(e["hex"] == "bb0100010602b3" for e in lines)
    assert any(e["hex"] == "bb020001057d002d" for e in lines)
    tx = [e for e in lines if e["direction"] == "host_to_bar"
          and e["hex"] == "aa0100021704c7"]
    assert len(tx) == 6
    for event in tx:
        assert code.protocol.build_command(2, 0x17, b"\x04").hex() == event["hex"]
        avrcp = [e for e in events if e["transport"] == "avrcp"
                 and 0 < e["at"] - event["at"] < 1]
        assert len(avrcp) == 4
        # The bar emits Previous press/release; phone acknowledges both.
        assert [e["direction"] for e in avrcp] == [
            "bar_to_host", "host_to_bar", "bar_to_host", "host_to_bar"]
        assert [bytes.fromhex(e["hex"])[6] for e in avrcp] == [0x4c, 0x4c, 0xcc, 0xcc]
        assert all(bytes.fromhex(e["hex"])[1:3] == b"\x11\x0e" for e in avrcp)
        assert not any(e["transport"] == "ble" and e["direction"] == "bar_to_host"
                       and 0 < e["at"] - event["at"] < 1 for e in events)


def test_f40_previous_sends_once_and_never_changes_playing_state(code):
    async def run():
        dev, peer = device_with_peer(code, model=F40["model"])
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        flags = code.media_player.MediaPlayerEntityFeature
        original = peer.write_gatt_char
        source = b"\x02"
        writes = []
        async def replay(uuid, data, response=False):
            if data[3:5] == b"\x01\x06":
                peer.rx(1, 6, source)
            elif data[3:5] == b"\x02\x17":
                writes.append(data.hex())
                # Captured skip has no BLE echo. No invented playback state.
            else:
                await original(uuid, data, response=response)
        peer.write_gatt_char = replay
        peer.rx(1, 6, source)
        peer.rx(2, 0x17, b"\x02\x01")
        assert player.supported_features & flags.PREVIOUS_TRACK
        await player.async_media_previous_track()
        assert writes == ["aa0100021704c7"]
        assert player.state == "playing"
        await player.async_media_next_track()
        assert writes == ["aa0100021704c7", "aa0100021703c6"]
        source = b"\x04"
        with pytest.raises(code.device.UltimeaCommandError, match="no longer active"):
            await dev.async_bluetooth_playback(4)
        assert len(writes) == 2
        assert not player.supported_features & flags.PREVIOUS_TRACK
    asyncio.run(run())


def test_x40_mapping_read_and_push_without_inheriting_setters(code):
    dev, peer = device_with_peer(code, model=X40["model"])
    c = code.const
    p = code.profiles
    player = code.media_player.UltimeaMediaPlayer(dev, None)
    for raw, source in X40["observed_sources"].items():
        raw = int(raw)
        for group, command in ((1, c.INFO_SOURCE), (2, c.CMD_SOURCE)):
            peer.rx(group, command, bytes([raw]))
            assert dev.state.raw_source == raw
            assert dev.state.source == c.Source(source)
            if raw == 5:
                assert player.source == "HDMI IN"
        assert p.source_value_for_model(dev.identity.model, c.Source(source)) is None
    for raw in (0, 3, 255):
        for group, command in ((1, c.INFO_SOURCE), (2, c.CMD_SOURCE)):
            peer.rx(group, command, bytes([raw]))
            assert dev.state.raw_source == raw and dev.state.source is None
    for raw, mode in X40["observed_modes"].items():
        for group, command in ((1, c.INFO_SOUND_MODE), (2, c.CMD_SOUND_MODE)):
            peer.rx(group, command, bytes([int(raw)]))
            assert dev.state.sound_mode == c.SoundMode(mode)
        assert p.sound_mode_value_for_model(dev.identity.model, c.SoundMode(mode)) is None
    peer.rx(2, c.CMD_SOUND_MODE, b"\x04")
    assert player.sound_mode == "Standard"
    assert p.decode_sound_mode_value("Skywave F40", 4) == c.SoundMode.SPORT
    assert p.decode_sound_mode_value(c.VERIFIED_MODEL, 4) == c.SoundMode.SPORT
    assert p.sound_mode_value_for_model("Skywave F40", c.SoundMode.STANDARD) is None
    assert p.sound_mode_value_for_model("other", c.SoundMode.STANDARD) is None
    assert p.sound_modes_for_model(dev.identity.model) == ()
    assert not p.writable_features_for_model(dev.identity.model, dev.capabilities.features)
    assert not player.supported_features
    assert player.source_list is None and player.sound_mode_list is None
    peer.rx(1, c.INFO_SOUND_MODE, b"\xff")
    assert player.sound_mode is None
    for raw, mute in X40["remote_mute"].items():
        peer.rx(2, c.CMD_MUTE, bytes([int(raw)]))
        assert player.is_volume_muted is mute


def x40_peer(code, *, raw=10, apply=True, echo=True, power=True):
    """Simulated fresh INFO registers; not an app capture of candidate SETs."""
    dev, peer = device_with_peer(code, model=X40["model"])
    c = code.const
    dev.identity.firmware = X40["firmware"]
    dev.identity.protocol_version = 1
    original = peer.write_gatt_char
    state = {"raw":raw,"power":power,"apply":apply,"echo":echo}
    async def replay(uuid, packet, response=False):
        group, cmd = packet[3:5]
        data = bytes(packet[5:-1])
        if (group,cmd) == (1,c.INFO_POWER):
            peer.trace.append((group,cmd,data))
            peer.rx(group,cmd,bytes([state["power"]]))
        elif (group,cmd) == (1,c.INFO_VOLUME):
            peer.trace.append((group,cmd,data))
            peer.rx(group,cmd,bytes([state["raw"]]))
        elif (group,cmd) == (2,c.CMD_VOLUME):
            peer.trace.append((group,cmd,data))
            if state["apply"]:
                state["raw"] = data[0]
            if state["echo"]:
                peer.rx(group,cmd,data)
        else:
            await original(uuid,packet,response=response)
    peer.write_gatt_char = replay
    return dev, peer, state


def test_x40_relative_volume_is_fresh_bounded_one_shot(code):
    async def run():
        dev, peer, state = x40_peer(code, echo=False)
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        flags = code.media_player.MediaPlayerEntityFeature
        assert player.supported_features == flags.VOLUME_STEP
        # False UI cache must not set the wrong target.
        dev.state.raw_volume = 99
        assert player.volume_level is None
        await player.async_volume_down()
        assert state["raw"] == dev.state.raw_volume == 9
        await asyncio.gather(player.async_volume_up(), player.async_volume_up())
        assert state["raw"] == dev.state.raw_volume == 11
        assert [t for t in peer.trace if t[0] == 2] == [(2,3,b"\x09"),(2,3,b"\x0a"),(2,3,b"\x0b")]
        count = len([t for t in peer.trace if t[0] == 2])
        with pytest.raises(code.device.UltimeaCommandError, match="exceed"):
            await dev.async_x40_adjust_volume(1)
        state["raw"] = 16
        with pytest.raises(code.device.UltimeaCommandError, match="fresh raw volume"):
            await dev.async_x40_adjust_volume(-1)
        assert len([t for t in peer.trace if t[0] == 2]) == count
        # Even with an explicit volume scale there is no absolute setter.
        assert code.media_player.UltimeaMediaPlayer(dev, 100).volume_level == .16
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_volume(10)
        state["power"] = False
        with pytest.raises(code.device.UltimeaCommandError, match="no longer powered on"):
            await dev.async_x40_adjust_volume(1)
        assert not player.supported_features
        assert len([t for t in peer.trace if t[0] == 2]) == count
    asyncio.run(run())


def test_x40_fake_echo_does_not_confirm_or_retry(code):
    async def run():
        dev, peer, state = x40_peer(code, apply=False, echo=True)
        with pytest.raises(code.device.UltimeaCommandError, match="fresh readback"):
            await dev.async_x40_adjust_volume(1)
        assert state["raw"] == dev.state.raw_volume == 10
        assert [t for t in peer.trace if t[0] == 2] == [(2,3,b"\x0b")]
    asyncio.run(run())


@pytest.mark.parametrize("change", ["wrong_firmware","wrong_protocol","wrong_transport","disconnected","off"])
def test_x40_relative_volume_guard_prevents_ble_io(code,change):
    dev, peer, _ = x40_peer(code)
    if change == "wrong_firmware":
        dev.identity.firmware = "V19"
    elif change == "wrong_protocol":
        dev.identity.protocol_version = 2
    elif change == "wrong_transport":
        dev._transport = code.const.TRANSPORT_CUSTOM
    elif change == "disconnected":
        peer.is_connected = False
    elif change == "off":
        dev.state.power = False
    assert not dev.x40_volume_step_available
    with pytest.raises(code.device.UltimeaCommandError):
        asyncio.run(dev.async_x40_adjust_volume(1))
    assert not peer.trace


def test_x40_rejects_changed_session_before_write(code):
    async def run():
        dev, peer, _ = x40_peer(code)
        original = dev.async_query
        async def interrupted(*a, **k):
            reply = await original(*a, **k)
            if a[1] == code.const.INFO_VOLUME:
                dev._session_generation += 1
            return reply
        dev.async_query = interrupted
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_x40_adjust_volume(1)
        assert not any(t[0] == 2 for t in peer.trace)
    asyncio.run(run())


def test_x40_all_unverified_candidate_setters_remain_disabled_on_v18(code):
    async def run():
        dev, peer, _ = x40_peer(code)
        c = code.const
        for method, argument in (
            (dev.async_set_volume, 11), (dev.async_set_mute, True),
            (dev.async_set_power, True), (dev.async_set_power, False),
            (dev.async_set_source, c.Source.HDMI), (dev.async_set_sound_mode, c.SoundMode.STANDARD),
            (dev.async_set_xupmix, True), (dev.async_set_style_preset, "flat"),
        ):
            with pytest.raises(code.device.UltimeaCommandError):
                await method(argument)
        assert not peer.trace
    asyncio.run(run())
