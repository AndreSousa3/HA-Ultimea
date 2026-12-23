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


def test_x40_mapping_read_and_push_without_inheriting_generic_setters(code):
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
        assert p.source_value_for_model(dev.identity.model, c.Source(source)) == raw
    for raw in (0, 3, 255):
        for group, command in ((1, c.INFO_SOURCE), (2, c.CMD_SOURCE)):
            peer.rx(group, command, bytes([raw]))
            assert dev.state.raw_source == raw and dev.state.source is None
    for raw, mode in X40["observed_modes"].items():
        for group, command in ((1, c.INFO_SOUND_MODE), (2, c.CMD_SOUND_MODE)):
            peer.rx(group, command, bytes([int(raw)]))
            assert dev.state.sound_mode == c.SoundMode(mode)
        assert p.sound_mode_value_for_model(dev.identity.model, c.SoundMode(mode)) == int(raw)
    peer.rx(2, c.CMD_SOUND_MODE, b"\x04")
    assert player.sound_mode == "Standard"
    assert p.decode_sound_mode_value("Skywave F40", 4) == c.SoundMode.SPORT
    assert p.decode_sound_mode_value(c.VERIFIED_MODEL, 4) == c.SoundMode.SPORT
    assert p.sound_mode_value_for_model("Skywave F40", c.SoundMode.STANDARD) is None
    assert p.sound_mode_value_for_model("other", c.SoundMode.STANDARD) is None
    assert set(p.sound_modes_for_model(dev.identity.model)) == {c.SoundMode(m) for m in X40["observed_modes"].values()}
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
    state = {"raw":raw, "power":power, "source":16, "mode":1,
             "apply":apply, "echo":echo}
    dev.state.power = power
    dev._async_create_runtime_task = lambda coro, *a, **k: coro.close()
    info = {c.INFO_POWER:"power", c.INFO_VOLUME:"raw",
            c.INFO_SOURCE:"source", c.INFO_SOUND_MODE:"mode"}
    control = {c.CMD_POWER:"power", c.CMD_VOLUME:"raw",
               c.CMD_SOURCE:"source", c.CMD_SOUND_MODE:"mode"}
    async def replay(uuid, packet, response=False):
        group, cmd = packet[3:5]
        data = bytes(packet[5:-1])
        if group == 1 and cmd in info:
            peer.trace.append((group,cmd,data))
            peer.rx(group,cmd,bytes([state[info[cmd]]]))
        elif group == 2 and cmd in control:
            peer.trace.append((group,cmd,data))
            if state["apply"]:
                state[control[cmd]] = data[0]
                if cmd == c.CMD_SOUND_MODE:
                    if data[0] == 5:
                        state["raw"] = 6
                    elif data[0] == 4:
                        state["raw"] = 10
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
        assert player.supported_features == (flags.VOLUME_STEP | flags.TURN_ON | flags.TURN_OFF | flags.SELECT_SOURCE | flags.SELECT_SOUND_MODE)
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
        await dev.async_x40_adjust_volume(-1)
        assert state["raw"] == 15
        with pytest.raises(code.device.UltimeaCommandError, match="exceed"):
            await dev.async_x40_adjust_volume(1)
        state["raw"] = 6
        await dev.async_x40_adjust_volume(1)
        assert state["raw"] == 7
        state["raw"] = 21
        with pytest.raises(code.device.UltimeaCommandError, match="trial range"):
            await dev.async_x40_adjust_volume(-1)
        count += 2
        assert len([t for t in peer.trace if t[0] == 2]) == count
        # Even with an explicit volume scale there is no absolute setter.
        assert code.media_player.UltimeaMediaPlayer(dev, 100).volume_level == .21
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_volume(10)
        state["power"] = False
        with pytest.raises(code.device.UltimeaCommandError, match="no longer powered on"):
            await dev.async_x40_adjust_volume(1)
        assert player.supported_features == (flags.TURN_ON | flags.TURN_OFF)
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
            (dev.async_set_source, c.Source.AUX), (dev.async_set_sound_mode, c.SoundMode.SPORT),
            (dev.async_set_sound_mode, c.SoundMode.CUSTOM),
            (dev.async_set_xupmix, True), (dev.async_set_style_preset, "flat"),
        ):
            with pytest.raises(code.device.UltimeaCommandError):
                await method(argument)
        assert not peer.trace
    asyncio.run(run())


def test_x40_all_17_live_reported_transactions(code):
    """Simulated protocol replay of owner-reported before/after states, not raw capture."""
    async def run():
        evidence = json.loads((FIXTURES / "skywave_x40_v18_live_readback.json").read_text())
        dev, peer, state = x40_peer(code)
        c = code.const
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        flags = code.media_player.MediaPlayerEntityFeature
        assert set(player.source_list) == {"eARC", "HDMI IN", "Optical", "Bluetooth", "USB"}
        assert set(player.sound_mode_list) == {"Movie", "Music", "Voice", "Standard", "Night", "Game"}
        assert not player.supported_features & (flags.VOLUME_SET | flags.VOLUME_MUTE)
        for t in evidence["transactions"]:
            previous = len(peer.trace)
            f = t["feature"]
            if f == "volume":
                assert state["raw"] == t["before"]
                await dev.async_x40_adjust_volume(t["after"] - t["before"])
                assert dev.state.raw_volume == t["after"]
            elif f == "source":
                assert state["source"] == t["before"]
                await dev.async_set_source(c.Source(X40["observed_sources"][str(t["after"])]))
                assert dev.state.raw_source == t["after"]
            elif f == "sound_mode":
                assert state["mode"] == t["before"]
                await dev.async_set_sound_mode(c.SoundMode(X40["observed_modes"][str(t["after"])]))
                assert dev.state.raw_sound_mode == t["after"]
                if t["after"] == 5:
                    assert dev.state.raw_volume == 6
                elif t["after"] == 4:
                    assert dev.state.raw_volume == 10
            else:
                assert state["power"] == t["before"]
                await dev.async_set_power(bool(t["after"]))
                assert dev.state.power == bool(t["after"])
                if not t["after"]:
                    assert player.supported_features == (flags.TURN_ON | flags.TURN_OFF)
            trace = peer.trace[previous:]
            expected = (2, t["control"], bytes([t["after"]]))
            assert [x for x in trace if x[0] == 2] == [expected]
            assert trace.index((1, t["info"], b"")) < trace.index(expected)
            assert (1, t["info"], b"") in trace[trace.index(expected)+1:]
        assert dev.state.raw_volume == 10 and state["source"] == 16 and state["mode"] == 1
        assert sum(t[0] == 2 for t in peer.trace) == 17
    asyncio.run(run())


def test_x40_power_no_reconnect_after_lost_session(code):
    async def run():
        dev, peer, _ = x40_peer(code)
        original = peer.write_gatt_char
        async def disconnect(uuid, packet, response=False):
            await original(uuid, packet, response=response)
            if packet[3:5] == b"\x02\x09":
                await peer.disconnect()
        peer.write_gatt_char = disconnect
        with pytest.raises(code.device.UltimeaCommandError, match="session changed"):
            await dev.async_set_power(False)
        assert [x for x in peer.trace if x[0] == 2] == [(2,9,b"\x00")]
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_power(True)
        assert [x for x in peer.trace if x[0] == 2] == [(2,9,b"\x00")]
    asyncio.run(run())


@pytest.mark.parametrize("feature", ["source","sound_mode","power"])
def test_x40_live_control_echo_is_not_readback(code,feature):
    async def run():
        dev, peer, _ = x40_peer(code, apply=False)
        calls = {"source": lambda: dev.async_set_source(code.const.Source.HDMI),
                 "sound_mode": lambda: dev.async_set_sound_mode(code.const.SoundMode.STANDARD),
                 "power": lambda: dev.async_set_power(False)}
        with pytest.raises(code.device.UltimeaCommandError, match="fresh readback"):
            await calls[feature]()
        assert sum(t[0] == 2 for t in peer.trace) == 1
    asyncio.run(run())


@pytest.mark.parametrize("field,value", [("firmware","V19"), ("protocol_version",2)])
def test_x40_all_setters_rejected_wrong_firmware_or_protocol(code,field,value):
    async def run():
        dev, peer, _ = x40_peer(code)
        setattr(dev.identity, field, value)
        assert not code.media_player.UltimeaMediaPlayer(dev, None).supported_features
        for method,arg in ((dev.async_set_source,code.const.Source.HDMI),
                           (dev.async_set_sound_mode,code.const.SoundMode.STANDARD),
                           (dev.async_set_power,False),(dev.async_x40_adjust_volume,1)):
            with pytest.raises(code.device.UltimeaCommandError):
                await method(arg)
        assert not peer.trace
    asyncio.run(run())


def test_x40_fresh_noop_does_not_send_control(code):
    async def run():
        dev, peer, _ = x40_peer(code)
        dev.state.raw_source = 5
        await dev.async_set_source(code.const.Source.EARC)
        await dev.async_set_sound_mode(code.const.SoundMode.MOVIE)
        await dev.async_set_power(True)
        assert not any(t[0] == 2 for t in peer.trace)
        assert dev.state.raw_source == 16
    asyncio.run(run())


def test_x40_upstream_b6_reported_services_keep_connection_and_restore_state(code):
    """Simulate the six actual upstream HA actions; no inferred packet capture."""
    async def run():
        evidence = json.loads((FIXTURES / "skywave_x40_v18_upstream_b6.json").read_text())
        dev, peer, state = x40_peer(code, echo=False)
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        c = code.const
        session = dev._session_generation
        for t in evidence["transactions"]:
            start = len(peer.trace)
            if t["feature"] == "source":
                key, raw, cmd, info = "source", "raw_source", c.CMD_SOURCE, c.INFO_SOURCE
                call = player.async_select_source(t["action"])
            elif t["feature"] == "sound_mode":
                key, raw, cmd, info = "mode", "raw_sound_mode", c.CMD_SOUND_MODE, c.INFO_SOUND_MODE
                call = player.async_select_sound_mode(t["action"])
            else:
                key, raw, cmd, info = "raw", "raw_volume", c.CMD_VOLUME, c.INFO_VOLUME
                call = player.async_volume_down() if t["action"] == "down" else player.async_volume_up()
            assert state[key] == t["before"]
            await call
            assert getattr(dev.state, raw) == state[key] == t["after"]
            assert peer.is_connected and dev._session_generation == session
            trace = peer.trace[start:]
            write = (2, cmd, bytes([t["after"]]))
            assert [x for x in trace if x[0] == 2] == [write]
            query = (1, info, b"")
            assert query in trace[:trace.index(write)]
            assert query in trace[trace.index(write) + 1:]
        assert (state["source"], state["mode"], state["raw"]) == (16, 1, 10)
    asyncio.run(run())
