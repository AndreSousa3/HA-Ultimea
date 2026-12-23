"""Issue #45: official app capture, explicit V36/v1 control boundary."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest

from test_style import code, device_with_peer

CAPTURE = Path(__file__).parent / "fixtures" / "apollo_s40_pro_v36_capture.txt"
def read_events(path):
    return [
        (words[1], words[2], bytes.fromhex(" ".join(words[4:])))
        for line in path.read_text().splitlines() if not line.startswith("#")
        for words in [line.split()]
    ]


EVENTS = read_events(CAPTURE)
REMAINING_EVENTS = read_events(CAPTURE.with_name("apollo_s40_pro_v36_remaining_controls.txt"))
MUTE_EVENTS = read_events(CAPTURE.with_name("apollo_s40_pro_v36_mute.txt"))
REMOTE_EVENTS = read_events(CAPTURE.with_name("apollo_s40_pro_v36_remote.txt"))
CONFIG_EVENTS = read_events(CAPTURE.with_name("apollo_s40_pro_v36_app_config.txt"))
READBACK_EVENTS = read_events(CAPTURE.with_name("apollo_s40_pro_v36_app_config_readback.txt"))
STYLE_EVENTS = read_events(CAPTURE.with_name("apollo_s40_pro_v36_volume_style.txt"))
CUSTOM_EQ_EVENTS = read_events(CAPTURE.with_name("apollo_s40_pro_v36_custom_eq.txt"))
INFO_STYLE, INFO_CUSTOM = [
    bytes.fromhex(line)
    for line in CAPTURE.with_name("apollo_s40_pro_v36_profile_info.txt").read_text().splitlines()
    if not line.startswith("#")
]
ACKS = {}
for events in (EVENTS, REMAINING_EVENTS, MUTE_EVENTS, CONFIG_EVENTS, STYLE_EVENTS, CUSTOM_EQ_EVENTS):
    for i, (_, direction, frame) in enumerate(events):
        if direction == "APP->BAR" and frame[3] == 2:
            link, rx_direction, rx = events[i + 1]
            assert rx_direction == "BAR->APP"
            if frame[3:5] == b"\x02\x04" and frame[5:6] in (b"\x07", b"\x08") and len(frame) == 7:
                assert rx[3:6] == frame[3:6] and len(rx) == 47
            else:
                assert rx[3:] == frame[3:]
            assert link == events[i][0]
            # Keep the older Style selection's captured flat response for the
            # existing Style fixture; the new trace began at another curve.
            ACKS.setdefault(frame, rx)



def apollo_peer(code):
    dev, peer = device_with_peer(code, model="Apollo S40 Pro")
    dev.identity.firmware = "V36"
    dev.identity.protocol_version = 1
    original = peer.write_gatt_char
    state = {1: b"\x01\x00", 5: b"\x24\x00", 6: b"\x01", 7: b"\x0e", 8: b"\x01",
             13: b"\x01", 14: b"\x01", 15: b"\x02",
             10: b"\x01", 11: b"\x06", 12: b"\x02",
             "custom_curve": code.protocol.build_equalizer_payload((0,) * 10),
             "style_curve": code.eq_style.build_style_payload("flat", apollo=True)}
    dev._async_create_runtime_task = lambda coro, *a, **k: coro.close()

    async def write(uuid, packet, response=False):
        group, cmd = packet[3:5]
        if (group, cmd) == (0, 0):
            peer.trace.append((group, cmd, b""))
            dev._notification(None, bytearray(next(
                frame for _, direction, frame in EVENTS
                if direction == "BAR->APP" and frame[3:5] == b"\x00\x00")))
        elif group == 1 and cmd in state:
            peer.trace.append((group, cmd, b""))
            data = state[cmd]
            if cmd == 8 and not state.get("fixed_mode_info"):
                if data == b"\x07":
                    data = state["custom_curve"]
                elif data == b"\x08":
                    data = state["style_curve"]
            peer.rx(group, cmd, data)
        elif group == 2:
            packet = bytes(packet)
            peer.trace.append((group, cmd, packet[5:-1]))
            if cmd == 4 and packet[5] in (7, 8):
                # The peer stores the last table; selection reads it, never
                # resets it. Replay captured echoes and simulate other valid edits.
                data = packet[5:-1]
                key = "custom_curve" if packet[5] == 7 else "style_curve"
                if len(data) == 41:
                    state[key] = data
                    if packet in ACKS:
                        dev._notification(None, bytearray(ACKS[packet]))
                    else:
                        peer.rx(2, 4, data)
                else:
                    peer.rx(2, 4, state[key])
            else:
                dev._notification(None, bytearray(ACKS[packet]))
            # Raw captured Night/Movie mode pushes: no compensating SET.
            if cmd == 4 and packet[5] in (5, 1):
                vals = (1, 20) if packet[5] == 5 else (2, 14)
                peer.rx(2, 12, bytes([vals[0]]))
                peer.rx(2, 3, bytes([vals[1]]))
                state[7] = bytes([vals[1]])
                state[15] = bytes([vals[0]])
            info = {2: 6, 3: 7, 4: 8, 6: 10, 7: 11, 8: 12, 9: 13, 10: 14, 12: 15}.get(cmd)
            if info is not None and not (info == 8 and state.get("fixed_mode_info")):
                state[info] = packet[5:6] if cmd == 4 else packet[5:-1]
        else:
            await original(uuid, packet, response=response)

    peer.write_gatt_char = write
    return dev, peer, state


def test_apollo_fixture_checksums_and_exact_control_profile(code):
    c = code.const
    assert len(EVENTS) == 102
    assert code.profiles.APOLLO_V36_WAKE_ABILITIES == next(
        frame[5:-1] for _, direction, frame in EVENTS
        if direction == "BAR->APP" and frame[3:5] == b"\x00\x00")
    assert (len(REMAINING_EVENTS), len(MUTE_EVENTS), len(REMOTE_EVENTS)) == (58, 27, 32)
    assert len(CONFIG_EVENTS) == len(STYLE_EVENTS) == 60
    assert len(READBACK_EVENTS) == 62
    assert len(CUSTOM_EQ_EVENTS) == 72
    for _, _, frame in EVENTS + REMAINING_EVENTS + MUTE_EVENTS + REMOTE_EVENTS + CONFIG_EVENTS + READBACK_EVENTS + STYLE_EVENTS + CUSTOM_EQ_EVENTS:
        assert frame[-1] == (sum(frame[3:-1]) + 0xaa) & 255
    profile = code.profiles.profile_for_model("Apollo S40 Pro")
    assert set(profile.verified_features) == {
        c.Feature.POWER, c.Feature.VOLUME, c.Feature.SOURCE, c.Feature.SOUND_MODE, c.Feature.BRIGHTNESS, c.Feature.MUTE,
        c.Feature.PROMPT_SOUND, c.Feature.SCREEN_TIMEOUT, c.Feature.AUTO_STANDBY, c.Feature.STYLE, c.Feature.EQUALIZER}
    assert code.profiles.source_options_for_model("Apollo S40 Pro") == ("ARC", "Optical", "AUX", "Bluetooth", "USB")
    assert code.profiles.decode_source_value("Apollo S40 Pro", 1, info=True) is c.Source.OPTICAL
    assert code.profiles.source_value_for_model("Apollo S40 Pro", c.Source.OPTICAL) == 1
    assert code.profiles.source_value_for_model("Apollo S40 Pro", c.Source.EARC) == 0
    assert code.profiles.decode_source_value("Apollo S40 Pro", 0, info=True) is c.Source.EARC
    for mode in (c.SoundMode.MUSIC, c.SoundMode.VOICE, c.SoundMode.SPORT,
                 c.SoundMode.GAME, c.SoundMode.NIGHT, c.SoundMode.MOVIE):
        v = profile.encode_sound_mode(mode)
        assert code.protocol.build_command(2, 4, bytes([v])) in ACKS


def test_apollo_media_player_and_brightness_capture_replay(code):
    async def run():
        dev, peer, state = apollo_peer(code)
        c = code.const
        player = code.media_player.UltimeaMediaPlayer(dev, 100)
        flags = code.media_player.MediaPlayerEntityFeature
        assert player.supported_features == (flags.TURN_OFF | flags.TURN_ON |
            flags.VOLUME_SET | flags.VOLUME_STEP | flags.SELECT_SOURCE | flags.SELECT_SOUND_MODE | flags.VOLUME_MUTE)
        assert player._volume_max == 100  # owner confirmed full raw range
        for mode in ("Music", "Voice", "Sport", "Game", "Night", "Movie"):
            await player.async_select_sound_mode(mode)
            assert player.sound_mode == mode
        assert [x for x in peer.trace if x[0] == 2] == [(2, 4, bytes([v])) for v in (2,3,4,6,5,1)]
        assert dev.state.raw_volume == 14  # unsolicited Movie push
        for name in ("ARC", "Optical", "Bluetooth", "AUX", "USB"):
            await player.async_select_source(name)
            assert player.source == name
        peer.rx(2, 2, b"\x03")  # USB reverted to AUX, no fake stickiness
        assert player.source == "AUX"
        for raw in (48,49,16,17,16,15,0,19,21,20,51,79,100,11,18):
            await dev.async_set_volume(raw)
            assert dev.state.raw_volume == raw
        # Stale cache must not trigger an unintended large jump.
        state[7] = b"\x10"
        dev.state.raw_volume = 48
        await player.async_volume_up()
        assert dev.state.raw_volume == 17
        await player.async_volume_down()
        assert dev.state.raw_volume == 16
        entities = []
        await code.select.async_setup_entry(None, SimpleNamespace(
            runtime_data=SimpleNamespace(device=dev)), entities.extend)
        brightness = next(e for e in entities if e.entity_description.feature is c.Feature.BRIGHTNESS)
        assert brightness.options == ["dim", "low", "medium", "normal", "high", "off"]
        assert brightness.available
        for option in brightness.options:
            await brightness.async_select_option(option)
            assert brightness.current_option == option
            assert dev.state.screen_on is (option != "off")
        assert dev.state.power is True
        peer.rx(1, 15, b"\x00")
        assert brightness.current_option == "off"
        peer.rx(2, 12, b"\x01")
        assert brightness.current_option == "dim"
        assert dev.state.screen_on is True
        for muted in (True, False):
            await player.async_mute_volume(muted)
            assert player.is_volume_muted is muted
        assert (2, 10, b"\x00") in peer.trace
        assert (2, 10, b"\x01") in peer.trace
        await player.async_turn_off()
        assert player.state == "off"
        await player.async_turn_on()
        assert player.state == "on"
        assert not player.supported_features & (flags.PLAY | flags.PAUSE | flags.NEXT_TRACK | flags.PREVIOUS_TRACK)
    asyncio.run(run())


def test_apollo_unknown_commands_and_values_never_transmit(code):
    async def run():
        dev, peer, _ = apollo_peer(code)
        for action in (lambda: dev.async_set_volume(101),
                       lambda: dev.async_set_source(code.const.Source.HDMI),
                       lambda: dev.async_set_sound_mode(code.const.SoundMode.STANDARD)):
            with pytest.raises(code.device.UltimeaCommandError):
                await action()
        assert not peer.trace
    asyncio.run(run())


@pytest.mark.parametrize("reason", ["missing_firmware", "other_firmware", "other_protocol", "changed_firmware", "standby"])
def test_apollo_limits_write_to_verified_session(code, reason):
    async def run():
        dev, peer, state = apollo_peer(code)
        if reason == "missing_firmware": dev.identity.firmware = None
        elif reason == "other_firmware": dev.identity.firmware = "V37"
        elif reason == "other_protocol": dev.identity.protocol_version = 2
        elif reason == "changed_firmware": state[5] = b"\x25\x00"
        else: state[13] = b"\x00"
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_volume(16)
        assert all(g != 2 for g,_,_ in peer.trace)
    asyncio.run(run())


def test_apollo_missed_echo_never_succeeds_via_cached_value(code):
    async def run():
        dev, peer, _ = apollo_peer(code)
        dev.state.raw_volume = 16
        original = peer.write_gatt_char
        async def missed(uuid, packet, response=False):
            if packet[3] == 2:
                peer.trace.append((2, packet[4], packet[5:-1]))
                return
            await original(uuid, packet, response=response)
        peer.write_gatt_char = missed
        with pytest.raises(code.device.UltimeaCommandError, match="not acknowledged"):
            await dev._async_write_verified(3,b"\x10",feature=code.const.Feature.VOLUME,
                refresh=None,is_expected=lambda: True,timeout=0.01)
        assert [t for t in peer.trace if t[0] == 2] == [(2,3,b"\x10")]
    asyncio.run(run())

def test_apollo_wake_after_reconnect_requires_capture_matched_abilities(code):
    async def run():
        dev, peer, state = apollo_peer(code)
        state[13] = b"\x00"
        dev.state.power = False
        peer.is_connected = False
        # Simulate the app's new BLE link after an acknowledged power-off.
        async def reconnect():
            if not peer.is_connected:
                peer.is_connected = True
                dev._reset_safe_code_session()
            return peer
        dev.async_ensure_connected = reconnect
        await dev.async_set_power(True)
        assert dev.state.power is True
        assert (0,0,b"") in peer.trace
        assert (1,5,b"") not in peer.trace  # no unproven standby firmware GET
        assert [x for x in peer.trace if x[0] == 2] == [(2,9,b"\x01")]
        state[13] = b"\x00"
        dev.state.power = False
        original = peer.write_gatt_char
        async def different_caps(uuid, packet, response=False):
            if packet[3:5] == b"\x00\x00":
                peer.rx(0,0,b"\x01"*17)
            else:
                await original(uuid, packet, response=response)
        peer.write_gatt_char = different_caps
        peer.trace.clear()
        with pytest.raises(code.device.UltimeaCommandError, match="capability block"):
            await dev.async_set_power(True)
        assert not any(g == 2 for g,_,_ in peer.trace)
    asyncio.run(run())


def test_apollo_remote_only_pushes_follow_physical_controls(code):
    dev, peer, _ = apollo_peer(code)
    dev.state.power = True
    dev.state.raw_volume = 5
    dev.state.source = code.const.Source.BLUETOOTH
    player = code.media_player.UltimeaMediaPlayer(dev, 49)
    brightness = code.select.UltimeaSelect(dev, code.select.SELECTS[0])
    # After the first 20 connection/wake/INFO frames, there are only pushes.
    pushes = REMOTE_EVENTS[20:]
    assert all(direction == "BAR->APP" and frame[3] == 2
               for _, direction, frame in pushes)
    volumes, modes, brightnesses = [], [], []
    for _, _, frame in pushes:
        dev._notification(None, bytearray(frame))
        if frame[4] == 3:
            volumes.append(dev.state.raw_volume)
        elif frame[4] == 4:
            modes.append(player.sound_mode)
        elif frame[4] == 12:
            brightnesses.append(brightness.current_option)
    assert volumes == [4, 5]
    assert modes == ["Music"]
    assert brightnesses == ["medium", "normal", "high", "dim", "low",
                            "medium", "normal", "high", "dim"]
    assert dev.state.bluetooth_playing is None
    assert not peer.trace


def test_apollo_display_off_does_not_expand_other_model_options(code):
    async def run():
        dev, peer = device_with_peer(code, model="Poseidon D80 Boom")
        brightness = code.select.UltimeaSelect(dev, code.select.SELECTS[0])
        assert "off" not in brightness.options
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_brightness(code.const.Brightness.OFF)
        assert not peer.trace
        peer.rx(2, 12, b"\x02")
        peer.rx(2, 12, b"\x00")
        assert dev.state.screen_on is False
        assert brightness.current_option == "low"
    asyncio.run(run())


def test_apollo_remote_summary_omissions_are_only_connection_bootstrap():
    summary = CAPTURE.with_name("apollo_s40_pro_v36_remote_summary.txt").read_text().splitlines()
    omitted = [line.split() for line in summary if line.startswith("# omitted ")]
    assert len(omitted) == 9
    assert all(float(words[2][1:-1]) < 2 for words in omitted)
    assert [words[5] for words in omitted] == [
        "00:01", "00:01", "01:02", "01:02",
        "01:04", "01:04", "01:04", "01:04", "01:19",
    ]
    assert [line for line in summary if not line.startswith("#")] == [
        line for line in CAPTURE.with_name("apollo_s40_pro_v36_remote.txt").read_text().splitlines()
        if not line.startswith("#")
    ]


def test_apollo_ha_percentage_matches_verified_raw_range_and_respects_limits(code):
    dev, _, _ = apollo_peer(code)
    player = code.media_player.UltimeaMediaPlayer(dev, None)
    assert player._volume_max == 100
    dev.async_set_volume = AsyncMock()
    asyncio.run(player.async_set_volume_level(0.40))
    dev.async_set_volume.assert_awaited_once_with(40)
    limited = code.media_player.UltimeaMediaPlayer(dev, 49)
    assert limited._volume_max == 49
    asyncio.run(limited.async_set_volume_level(0.40))
    assert dev.async_set_volume.await_args.args == (20,)
    assert code.media_player.UltimeaMediaPlayer(dev, 200)._volume_max == 100


def test_apollo_config_capture_exact_sequences_and_reads(code):
    c = code.const
    p = code.profiles.APOLLO_S40_PRO_PROFILE
    assert p.wire_spec(c.Feature.PROMPT_SOUND).read.command == 0x0A
    assert p.wire_spec(c.Feature.SCREEN_TIMEOUT).read.command == 0x0C
    assert p.wire_spec(c.Feature.AUTO_STANDBY).read.command == 0x0B
    assert p.wire_spec(c.Feature.AUTO_STANDBY).write.command == 0x07
    assert [(direction, f) for _, direction, f in READBACK_EVENTS
            if f[3:5] == b"\x01\x0b"] == [
        ("APP->BAR", bytes.fromhex("aa 00 00 01 0b b6")),
        ("BAR->APP", bytes.fromhex("bb 01 00 01 0b 06 bc")),
    ]
    expected = {6: [0, 2, 3, 1], 7: [1, 2, 3, 4, 5, 0, 6], 8: [1, 3, 0, 2]}
    for cmd, values in expected.items():
        assert [f[5] for _, direction, f in CONFIG_EVENTS
                if direction == "APP->BAR" and f[3:5] == bytes([2, cmd])] == values
        assert all(code.protocol.build_command(2, cmd, bytes([v])) in ACKS
                   for v in values)


def test_apollo_config_selects_exact_echo_and_current_state(code):
    async def run():
        dev, peer, _ = apollo_peer(code)
        c = code.const
        # Ignore irrelevant legacy cached standby options from another format.
        dev.capabilities.standby_options = (480, 720)
        entities = []
        await code.select.async_setup_entry(None, SimpleNamespace(
            runtime_data=SimpleNamespace(device=dev)), entities.extend)
        by_feature = {e.entity_description.feature: e for e in entities}
        prompt = by_feature[c.Feature.PROMPT_SOUND]
        screen = by_feature[c.Feature.SCREEN_TIMEOUT]
        standby = by_feature[c.Feature.AUTO_STANDBY]
        assert all(e.available for e in (prompt, screen, standby))
        assert standby.options == ["never", "15_minutes", "30_minutes", "60_minutes",
                                   "4_hours", "24_hours", "48_hours"]
        assert standby.current_option is None  # no fabricated default
        await dev.async_detect_capabilities()
        assert standby.current_option == "4_hours"  # captured INFO 01:0B=06
        await dev.async_refresh_state()
        assert prompt.current_option == "low"
        assert screen.current_option == "30_seconds"
        assert standby.current_option == "4_hours"
        assert (1, 0x0b, b"") in peer.trace
        assert not any(g == 1 and cmd == c.INFO_AUTO_STANDBY for g, cmd, _ in peer.trace)
        assert not any(g == 2 for g, _, _ in peer.trace)
        sequences = [
            (prompt, ["none", "medium", "high", "low"], 6, [0, 2, 3, 1]),
            (standby, ["15_minutes", "30_minutes", "60_minutes", "24_hours",
                       "48_hours", "never", "4_hours"], 7, [1, 2, 3, 4, 5, 0, 6]),
            (screen, ["5_seconds", "60_seconds", "never", "30_seconds"], 8, [1, 3, 0, 2]),
        ]
        for entity, options, cmd, values in sequences:
            for option, value in zip(options, values, strict=True):
                await entity.async_select_option(option)
                assert entity.current_option == option
                assert [x for x in peer.trace if x[0] == 2][-1] == (2, cmd, bytes([value]))
        assert not any(g == 2 and cmd == c.CMD_AUTO_STANDBY for g, cmd, _ in peer.trace)
        assert dev.state.standby_minutes == 240
        # An unrelated D80 INFO reply and malformed/unsupported Apollo values
        # cannot change the confirmed setting.
        peer.rx(1, c.INFO_AUTO_STANDBY, b"\x00\x00")
        for invalid in (b"", b"\x07", b"\xff", b"\x01\x00"):
            peer.rx(1, 0x0b, invalid)
        peer.rx(2, 7, b"\x07")
        peer.rx(2, 7, b"\x01\x00")
        assert standby.current_option == "4_hours"
        count = len(peer.trace)
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_standby_minutes(480)
        with pytest.raises(code.device.UltimeaCommandError):
            await dev._async_apollo_control(c.Feature.AUTO_STANDBY, c.CMD_AUTO_STANDBY, b"\x01\x00")
        with pytest.raises(code.device.UltimeaCommandError):
            await dev._async_apollo_control(c.Feature.AUTO_STANDBY, 7, b"\x07")
        assert len(peer.trace) == count
    asyncio.run(run())


def test_apollo_config_does_not_guess_standby_on_missing_echo(code):
    async def run():
        dev, peer, _ = apollo_peer(code)
        c = code.const
        original = peer.write_gatt_char
        async def missed(uuid, packet, response=False):
            if packet[3:5] == b"\x02\x07":
                peer.trace.append((2, 7, packet[5:-1]))
                return
            await original(uuid, packet, response=response)
        peer.write_gatt_char = missed
        with pytest.raises(code.device.UltimeaCommandError, match="not acknowledged"):
            await dev._async_apollo_control(c.Feature.AUTO_STANDBY, 7, b"\x06", timeout=0.01)
        assert dev.state.standby_minutes is None
        assert [x for x in peer.trace if x[0] == 2] == [(2, 7, b"\x06")]
    asyncio.run(run())


@pytest.mark.parametrize("reason", ["wrong_firmware", "wrong_protocol", "standby"])
def test_apollo_config_writes_require_verified_live_session(code, reason):
    async def run():
        dev, peer, state = apollo_peer(code)
        if reason == "wrong_firmware":
            state[5] = b"\x25\x00"
        elif reason == "wrong_protocol":
            dev.identity.protocol_version = 2
            state[1] = b"\x02\x00"
        else:
            state[13] = b"\x00"
        for action in (lambda: dev.async_set_standby_minutes(15),
                       lambda: dev.async_set_prompt_sound(code.const.PromptSound.LOW),
                       lambda: dev.async_set_screen_timeout(code.const.ScreenTimeout.SECONDS_5)):
            with pytest.raises(code.device.UltimeaCommandError):
                await action()
        assert not any(g == 2 for g, _, _ in peer.trace)
    asyncio.run(run())


def test_apollo_standby_legacy_mapping_does_not_leak_to_other_models(code):
    dev, peer = device_with_peer(code, model="Poseidon D80 Boom")
    assert code.profiles.profile_for_model(dev.identity.model).wire_spec(
        code.const.Feature.AUTO_STANDBY).write.command == 0x15
    peer.rx(1, 0x0b, b"\x06")
    assert dev.state.standby_minutes is None
    peer.rx(2, 7, b"\x06")
    assert dev.state.standby_minutes is None
    peer.rx(2, 0x15, b"\xf0\x00")
    assert dev.state.standby_minutes == 240


@pytest.mark.parametrize("value, minutes", [(0, 0), (1, 15), (2, 30), (3, 60),
                                             (4, 1440), (5, 2880), (6, 240)])
def test_apollo_standby_read_decodes_verified_enum_without_write(code, value, minutes):
    async def run():
        dev, peer, state = apollo_peer(code)
        state[11] = bytes([value])
        await dev.async_refresh_state()
        assert dev.state.standby_minutes == minutes
        assert (1, 0x0b, b"") in peer.trace
        assert not any(g == 2 or (g, cmd) == (1, 0x17) for g, cmd, _ in peer.trace)
    asyncio.run(run())


@pytest.mark.parametrize("reason", ["wrong_firmware", "wrong_protocol", "off", "missing_power", "wrong_transport"])
def test_apollo_standby_reads_only_verified_awake_profile(code, reason):
    async def run():
        dev, peer, state = apollo_peer(code)
        if reason == "wrong_firmware":
            dev.identity.firmware = "V37"
        elif reason == "wrong_protocol":
            dev.identity.protocol_version = 2
            state[1] = b"\x02\x00"
        elif reason == "wrong_transport":
            dev._transport = "unverified"
        elif reason == "off":
            state[13] = b"\x00"
        else:
            state[13] = b""  # stale cached ON is insufficient
        await dev.async_detect_capabilities()
        await dev.async_refresh_state()
        assert not any(g == 1 and cmd in (0x0b, 0x17) for g, cmd, _ in peer.trace)
        assert dev.state.standby_minutes is None
    asyncio.run(run())


def test_apollo_standby_refresh_reads_external_change_and_ignores_bad_or_missing_reply(code):
    async def run():
        dev, peer, state = apollo_peer(code)
        await dev.async_refresh_state()
        assert dev.state.standby_minutes == 240
        # A fresh read may reflect a changed setting from the official app.
        state[11] = b"\x02"
        await dev.async_refresh_state()
        assert dev.state.standby_minutes == 30
        for invalid in (b"", b"\x07", b"\x01\x00"):
            state[11] = invalid
            await dev.async_refresh_state()
            assert dev.state.standby_minutes == 30
        assert not any(g == 2 for g, _, _ in peer.trace)
    asyncio.run(run())


def test_apollo_standby_physical_wake_reads_actual_setting_on_same_link(code):
    async def run():
        dev, peer, state = apollo_peer(code)
        dev._runtime_ready = True
        tasks = []
        dev._async_create_runtime_task = lambda coro, *a, **k: tasks.append(coro)
        state[13] = b"\x00"
        await dev.async_refresh_state()
        assert dev.state.standby_minutes is None
        assert not tasks
        # Unsolicited power change while BLE stays connected.
        state[13] = b"\x01"
        state[11] = b"\x03"
        state[8] = INFO_STYLE
        peer.rx(2, 9, b"\x01")
        assert len(tasks) == 1
        await tasks.pop()
        assert dev.state.standby_minutes == 60
        assert (1, 0x0b, b"") in peer.trace
        assert (1, 8, b"") in peer.trace
        assert dev.state.eq_profile_id == 8
        assert dev.state.eq_band_gains_tenths_db == code.eq_style.APOLLO_STYLE_PRESETS["classical"]
        assert not any(g == 2 for g, _, _ in peer.trace)
        # A queued wake read must not follow the device across a BLE session.
        peer.rx(2, 9, b"\x00")
        peer.rx(2, 9, b"\x01")
        assert len(tasks) == 1
        dev._reset_safe_code_session()
        peer.trace.clear()
        await tasks.pop()
        assert not peer.trace
    asyncio.run(run())


def test_apollo_volume_style_summary_and_standby_metadata():
    def numeric(path):
        return [line for line in path.read_text().splitlines() if not line.startswith("#")]
    assert numeric(CAPTURE.with_name("apollo_s40_pro_v36_volume_style_summary.txt")) == numeric(
        CAPTURE.with_name("apollo_s40_pro_v36_volume_style.txt"))
    config_summary = CAPTURE.with_name("apollo_s40_pro_v36_app_config_summary.txt")
    assert numeric(config_summary) == numeric(CAPTURE.with_name("apollo_s40_pro_v36_app_config.txt"))
    candidate = [line for line in config_summary.read_text().splitlines()
                 if line.startswith("# omitted ") and " 01:0b " in line]
    assert len(candidate) == 2
    assert [line.split()[-1] for line in candidate] == ["payload_len=0", "payload_len=1"]
    readback = CAPTURE.with_name("apollo_s40_pro_v36_app_config_readback.txt")
    assert [line for line in numeric(readback) if " 01:0b " not in line] == numeric(
        CAPTURE.with_name("apollo_s40_pro_v36_app_config.txt"))
    assert sum(line.startswith("# omitted ") for line in readback.read_text().splitlines()) == 13


def test_apollo_style_capture_exact_positions_and_volume(code):
    tx = [f for _, direction, f in STYLE_EVENTS if direction == "APP->BAR" and f[3:5] == b"\x02\x03"]
    assert [f[5] for f in tx] == [0,19,21,20,51,79,100,11,11,18]
    names = ["right", "rock", "top", "bass", "left", "pop", "bottom", "classical", "flat"]
    curves = [f for _, direction, f in STYLE_EVENTS
              if direction == "APP->BAR" and f[3:5] == b"\x02\x04" and len(f) == 47]
    assert len(curves) == 9
    for name, frame in zip(names, curves, strict=True):
        payload = code.eq_style.build_style_payload(name, apollo=True)
        assert frame[5:-1] == payload
        assert ACKS[frame][5:-1] == payload
        eq = code.eq_style.parse_d80_profile(payload)
        assert code.eq_style.identify_style_preset(eq.gains_tenths_db, apollo=True) == name


def test_apollo_style_selector_full_echo_and_distinct_custom_eq(code):
    async def run():
        dev, peer, state = apollo_peer(code)
        c = code.const
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        assert "Style" in player.sound_mode_list
        assert "Custom EQ" in player.sound_mode_list
        entities = []
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        await code.select.async_setup_entry(None, entry, entities.extend)
        style = next(e for e in entities if e.entity_description.feature is c.Feature.STYLE)
        assert len(style.options) == 9 and style.current_option is None
        await player.async_select_sound_mode("Style")
        assert player.sound_mode == "Style" and style.current_option == "flat"
        for name in style.options:
            await style.async_select_option(name)
            assert style.current_option == name
            assert player.extra_state_attributes["style_preset"] == name
            assert [x for x in peer.trace if x[0] == 2][-1] == (
                2, 4, code.eq_style.build_style_payload(name, apollo=True))
        # Confirmed Style is read directly from the active INFO table.
        assert state[8] == b"\x08"
        peer.trace.clear()
        await dev.async_refresh_state()
        assert player.sound_mode == "Style"
        assert not any(x[0] == 2 for x in peer.trace)
        await player.async_select_sound_mode("Music")
        assert style.current_option is None and dev.state.eq_band_gains_tenths_db is None
        writes = [x for x in peer.trace if x[0] == 2]
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_read_style(activate=False)
        assert [x for x in peer.trace if x[0] == 2] == writes
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_style_preset("invented")
        with pytest.raises(code.device.UltimeaCommandError):
            await dev._async_apollo_control(c.Feature.STYLE, 4,
                code.protocol.build_equalizer_payload((10,) * 10, profile=8))
        assert [x for x in peer.trace if x[0] == 2] == writes
        await style.async_select_option("right")
        assert [x for x in peer.trace if x[0] == 2][-2:] == [
            (2, 4, b"\x08"), (2, 4, code.eq_style.build_style_payload("right", apollo=True))]
        assert style.current_option == "right"
        buttons = []
        await code.button.async_setup_entry(None, entry, buttons.extend)
        assert not buttons
    asyncio.run(run())


@pytest.mark.parametrize("reason", ["wrong_firmware", "wrong_protocol", "standby"])
def test_apollo_style_guarded_like_other_settings(code, reason):
    async def run():
        dev, peer, state = apollo_peer(code)
        if reason == "wrong_firmware":
            state[5] = b"\x25\x00"
        elif reason == "wrong_protocol":
            dev.identity.protocol_version = 2
        else:
            state[13] = b"\x00"
        for action in (lambda: dev.async_set_style_preset("bass"),
                       lambda: dev.async_set_sound_mode(code.const.SoundMode.STYLE)):
            with pytest.raises(code.device.UltimeaCommandError):
                await action()
        assert not any(g == 2 for g, _, _ in peer.trace)
    asyncio.run(run())


def test_apollo_style_one_byte_echo_does_not_confirm_activation(code):
    async def run():
        dev, peer, _ = apollo_peer(code)
        original = peer.write_gatt_char
        async def partial(uuid, packet, response=False):
            if packet[3:5] == b"\x02\x04":
                peer.trace.append((2, 4, packet[5:-1]))
                peer.rx(2, 4, b"\x08")
                return
            await original(uuid, packet, response=response)
        peer.write_gatt_char = partial
        with pytest.raises(code.device.UltimeaCommandError, match="not acknowledged"):
            await dev._async_apollo_control(code.const.Feature.STYLE, 4, b"\x08", timeout=0.01)
        assert dev.state.eq_band_gains_tenths_db is None
    asyncio.run(run())


def test_apollo_extra_style_presets_do_not_leak_to_d80(code):
    with pytest.raises(ValueError):
        code.eq_style.build_style_payload("right")
    assert code.eq_style.identify_style_preset(code.eq_style.APOLLO_STYLE_PRESETS["right"]) is None


def test_apollo_style_full_write_requires_active_curve_and_exact_echo(code):
    async def run():
        dev, peer, _ = apollo_peer(code)
        c = code.const
        payload = code.eq_style.build_style_payload("bass", apollo=True)
        with pytest.raises(code.device.UltimeaCommandError):
            await dev._async_apollo_control(c.Feature.STYLE, 4, payload, timeout=0.01)
        assert not any(g == 2 for g, _, _ in peer.trace)
        await dev.async_set_sound_mode(c.SoundMode.STYLE)
        original = peer.write_gatt_char
        async def wrong(uuid, packet, response=False):
            if packet[3:5] == b"\x02\x04":
                peer.trace.append((2, 4, packet[5:-1]))
                peer.rx(2, 4, code.eq_style.build_style_payload("rock", apollo=True))
                return
            await original(uuid, packet, response=response)
        peer.write_gatt_char = wrong
        with pytest.raises(code.device.UltimeaCommandError, match="not acknowledged"):
            await dev._async_apollo_control(c.Feature.STYLE, 4, payload, timeout=0.01)
        # A nonmatching notification can report actual state, but it does not
        # confirm the requested Bass preset. Never publish requested gains.
        assert dev.state.eq_band_gains_tenths_db != code.eq_style.APOLLO_STYLE_PRESETS["bass"]
        assert [x for x in peer.trace if x[0] == 2][-1] == (2, 4, payload)
    asyncio.run(run())


def test_apollo_custom_eq_capture_proves_profile_and_each_band(code):
    p = code.protocol
    assert code.profiles.APOLLO_S40_PRO_PROFILE.wire_spec(code.const.Feature.EQUALIZER).write.command == 4
    select = p.build_command(2, 4, b"\x07")
    assert p.parse_equalizer_payload(ACKS[select][5:-1]).gains_tenths_db == (0,) * 10
    writes = [f for _, direction, f in CUSTOM_EQ_EVENTS if direction == "APP->BAR"
              and f[3:6] == b"\x02\x04\x07" and len(f) == 47]
    assert len(writes) == 25
    tables = [code.eq_style.parse_d80_profile(f[5:-1]) for f in writes]
    assert all(t is not None and t.profile == 7 and t.frequencies_hz == p.EQ_FREQUENCIES_HZ for t in tables)
    assert tables[10].gains_tenths_db == (-60,) * 10
    assert tables[21].gains_tenths_db == (60,) * 10
    assert [t.gains_tenths_db for t in tables[-3:]] == [(0,) * 10, (-60,) * 10, (60,) * 10]
    assert all(ACKS[f][5:-1] == f[5:-1] for f in writes)
    for i in range(10):
        assert any(t.gains_tenths_db[i] == -60 for t in tables)
        assert any(t.gains_tenths_db[i] == 60 for t in tables)


def test_apollo_custom_eq_entities_and_fresh_current_curve(code):
    async def run():
        dev, peer, state = apollo_peer(code)
        c, p = code.const, code.protocol
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        entities = []
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        await code.number.async_setup_entry(None, entry, entities.extend)
        assert len(entities) == 10 and all(not e.available and e.native_value is None for e in entities)
        assert [(e._frequency, e._attr_native_min_value, e._attr_native_max_value, e._attr_native_step)
                for e in entities] == [(f, -6.0, 6.0, 1.0) for f in p.EQ_FREQUENCIES_HZ]
        await player.async_select_sound_mode("Custom EQ")
        assert player.sound_mode == "Custom EQ" and all(e.available and e.native_value == 0 for e in entities)
        for i, entity in enumerate(entities):
            await entity.async_set_native_value(-6)
            assert entity.native_value == -6
            assert [x for x in peer.trace if x[0] == 2][-1] == (
                2, 4, p.build_equalizer_payload((-60,) * (i+1) + (0,) * (9-i)))
        assert dev.state.eq_band_gains_tenths_db == (-60,) * 10
        # A concurrent/select-on-app change must not overwrite nine stale bands.
        state["custom_curve"] = p.build_equalizer_payload((20,) * 10)
        await entities[3].async_set_native_value(6)
        assert dev.state.eq_band_gains_tenths_db == (20, 20, 20, 60, 20, 20, 20, 20, 20, 20)
        assert entities[0].native_value == 2 and entities[3].native_value == 6
        count = len([x for x in peer.trace if x[0] == 2 and len(x[2]) == 41])
        await entities[3].async_set_native_value(6)
        assert len([x for x in peer.trace if x[0] == 2 and len(x[2]) == 41]) == count
        await dev.async_refresh_state()
        assert entities[3].native_value == 6
        await player.async_select_sound_mode("Style")
        assert all(not e.available and e.native_value is None for e in entities)
        count = len([x for x in peer.trace if x[0] == 2])
        with pytest.raises(code.device.UltimeaCommandError, match="Select Custom EQ"):
            await dev.async_set_eq_band(0, 20)
        assert len([x for x in peer.trace if x[0] == 2]) == count
        await player.async_select_sound_mode("Custom EQ")
        assert entities[3].native_value == 6
        dev._reset_safe_code_session(preserve_mode=True)
        assert all(not e.available and e.native_value is None for e in entities)
        await dev.async_refresh_state()
        assert entities[3].native_value == 6
    asyncio.run(run())


@pytest.mark.parametrize("data", [INFO_STYLE, INFO_CUSTOM])
def test_apollo_b4_hardware_info_restores_mode_and_curve_with_no_control_write(code, data):
    async def run():
        dev, peer, state = apollo_peer(code)
        p = code.protocol
        eq = code.eq_style.parse_d80_profile(data)
        assert len(data) == 41 and eq.frequencies_hz == p.EQ_FREQUENCIES_HZ
        state[8] = bytes([eq.profile])
        state["style_curve" if eq.profile == 8 else "custom_curve"] = data
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        numbers, selects = [], []
        await code.number.async_setup_entry(None, entry, numbers.extend)
        await code.select.async_setup_entry(None, entry, selects.extend)
        style = next(e for e in selects if e.entity_description.feature is code.const.Feature.STYLE)
        sensors = [code.sensor.UltimeaStyleBand(dev, i, hz) for i, hz in enumerate(p.EQ_FREQUENCIES_HZ)]
        # Fresh runtime, no remembered profile, then a real reload query.
        await dev.async_refresh_state()
        assert [x for x in peer.trace if x[0] == 2] == []
        assert dev.state.eq_profile_id == eq.profile
        assert dev.state.eq_band_gains_tenths_db == eq.gains_tenths_db
        if eq.profile == 8:
            assert player.sound_mode == "Style" and style.current_option == "classical"
            assert [s.native_value for s in sensors] == [x / 10 for x in eq.gains_tenths_db]
            assert not any(e.available for e in numbers)
        else:
            assert player.sound_mode == "Custom EQ" and style.current_option is None
            assert [n.native_value for n in numbers] == [6, 6, 6, 6, 6, 5, 3, 6, 6, 6]
            assert not any(s.available for s in sensors)
            peer.trace.clear()
            await numbers[5].async_set_native_value(4)
            expected = p.build_equalizer_payload((60,) * 5 + (40, 30) + (60,) * 3)
            assert (1, 8, b"") in peer.trace
            assert [x for x in peer.trace if x[0] == 2] == [(2, 4, expected)]
            assert numbers[5].native_value == 4 and numbers[6].native_value == 3
        # Session reset drops evidence, but a new INFO reply restores it.
        dev._reset_safe_code_session()
        peer.trace.clear()
        await dev.async_refresh_state()
        assert dev.state.eq_profile_id == eq.profile
        assert not any(x[0] == 2 for x in peer.trace)
    asyncio.run(run())


@pytest.mark.parametrize("bad", ["length", "frequency", "gain", "profile", "firmware", "protocol", "transport", "off"])
def test_apollo_profile_info_rejects_bad_or_unverified_data(code, bad):
    async def run():
        dev, peer, state = apollo_peer(code)
        data = bytearray(INFO_CUSTOM)
        if bad == "length":
            data.pop()
        elif bad == "frequency":
            data[1] = 0
        elif bad == "gain":
            data[3] = 61
        elif bad == "profile":
            data[0] = 9
        elif bad == "firmware":
            dev.identity.firmware = "V37"
        elif bad == "protocol":
            dev.identity.protocol_version = 2
            state[1] = b"\x02\x00"
        elif bad == "transport":
            dev._transport = "unverified"
        else:
            state[13] = b"\x00"
        state[8] = bytes(data)
        await dev.async_refresh_state()
        assert dev.state.eq_profile_id is None
        assert dev.state.eq_band_gains_tenths_db is None
        assert dev.state.sound_mode is None
        assert not any(x[0] == 2 for x in peer.trace)
    asyncio.run(run())


@pytest.mark.parametrize("scalar_mode", [b"\x01", b"\x02", b"\x00", b"\x07", b"\x07\x00"])
def test_apollo_unconfirmed_info_never_selects_custom_on_read_or_edit(code, scalar_mode):
    async def run():
        dev, peer, state = apollo_peer(code)
        p = code.protocol
        # A scalar or malformed INFO reply cannot prove a current editable
        # Custom curve, even if an earlier selector was acknowledged.
        state[8] = scalar_mode
        state["fixed_mode_info"] = True
        state["custom_curve"] = p.build_equalizer_payload((60,) * 10)
        state["style_curve"] = code.eq_style.build_style_payload("rock", apollo=True)
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        numbers, selects = [], []
        await code.number.async_setup_entry(None, entry, numbers.extend)
        await code.select.async_setup_entry(None, entry, selects.extend)
        style = next(e for e in selects if e.entity_description.feature is code.const.Feature.STYLE)
        await player.async_select_sound_mode("Custom EQ")
        assert all(e.available and e.native_value == 6 for e in numbers)
        peer.trace.clear()
        with pytest.raises(code.device.UltimeaError, match="not confirmed active"):
            await dev.async_set_eq_band(0, 50)
        assert not any(x[0] == 2 for x in peer.trace)
        assert not any(e.available for e in numbers)
        await player.async_select_sound_mode("Style")
        assert style.current_option == "rock"
        peer.trace.clear()
        await style.async_select_option("classical")
        assert [x for x in peer.trace if x[0] == 2] == [
            (2, 4, b"\x08"), (2, 4, code.eq_style.build_style_payload("classical", apollo=True))]
        assert not any(x[:2] == (1, 8) for x in peer.trace)
        assert style.current_option == "classical"
        # Passive refresh may not activate a profile based on stale state.
        peer.trace.clear()
        await dev.async_refresh_state()
        assert not any(x[0] == 2 for x in peer.trace)
        assert not any(e.available for e in numbers)
        # Explicitly selecting Custom again recovers the stored gains
        # without an implicit selection during refresh.
        await player.async_select_sound_mode("Custom EQ")
        assert numbers[0].native_value == 6
    asyncio.run(run())


@pytest.mark.parametrize("change", ["mode_push", "disconnect"])
def test_apollo_custom_write_rejects_lost_profile_evidence(code, change):
    async def run():
        dev, peer, state = apollo_peer(code)
        await dev.async_read_custom_eq(activate=True)
        original = peer.write_gatt_char
        async def changed(uuid, packet, response=False):
            await original(uuid, packet, response=response)
            if packet[3:5] == b"\x01\x0d":
                if change == "mode_push":
                    state[8] = b"\x02"
                    peer.rx(2, 4, b"\x02")
                else:
                    dev._reset_safe_code_session(preserve_mode=True)
        peer.write_gatt_char = changed
        peer.trace.clear()
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_eq_band(0, 50)
        assert not any(g == 2 for g, _, _ in peer.trace)
    asyncio.run(run())


@pytest.mark.parametrize("reason", ["wrong_firmware", "wrong_protocol", "off", "wrong_transport"])
def test_apollo_custom_eq_profile_guards(code, reason):
    async def run():
        dev, peer, state = apollo_peer(code)
        if reason == "wrong_firmware":
            state[5] = b"\x25\x00"
        elif reason == "wrong_protocol":
            state[1] = b"\x02\x00"
        elif reason == "wrong_transport":
            dev._transport = "unverified"
        else:
            state[13] = b"\x00"
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_sound_mode(code.const.SoundMode.CUSTOM)
        assert not any(g == 2 for g, _, _ in peer.trace)
    asyncio.run(run())


def test_apollo_custom_eq_rejects_blind_and_malformed_writes(code):
    async def run():
        dev, peer, _ = apollo_peer(code)
        c, p = code.const, code.protocol
        await dev.async_read_custom_eq(activate=True)
        peer.trace.clear()
        for gain in (-61, 61, 5):
            with pytest.raises(code.device.UltimeaCommandError):
                await dev.async_set_eq_band(0, gain)
        for payload in (p.build_equalizer_payload((60,) * 10),
                        p.build_equalizer_payload((70,) + (0,) * 9),
                        p.build_equalizer_payload((10,) + (0,) * 9, profile=8),
                        p.build_equalizer_payload((10,) + (0,) * 9, frequencies_hz=(32,)+p.EQ_FREQUENCIES_HZ[1:])):
            with pytest.raises(code.device.UltimeaCommandError):
                await dev._async_apollo_control(c.Feature.EQUALIZER, 4, payload)
        assert not peer.trace
    asyncio.run(run())


def test_apollo_custom_eq_requires_full_matching_profile_and_exact_write_echo(code):
    async def run():
        dev, peer, _ = apollo_peer(code)
        c, p = code.const, code.protocol
        original = peer.write_gatt_char
        async def partial(uuid, packet, response=False):
            if packet[3:5] == b"\x02\x04":
                peer.rx(2, 4, b"\x07")
                return
            await original(uuid, packet, response=response)
        peer.write_gatt_char = partial
        with pytest.raises(code.device.UltimeaCommandError, match="not acknowledged"):
            await dev._async_apollo_control(c.Feature.EQUALIZER, 4, b"\x07", timeout=0.01)
        assert dev.state.eq_band_gains_tenths_db is None
        peer.write_gatt_char = original
        gains = await dev.async_read_custom_eq(activate=True)
        generation = dev._session_generation
        payload = p.build_equalizer_payload((10,) + gains[1:])
        async def wrong(uuid, packet, response=False):
            if packet[3:5] == b"\x02\x04":
                peer.rx(2, 4, p.build_equalizer_payload((20,) + gains[1:]))
                return
            await original(uuid, packet, response=response)
        peer.write_gatt_char = wrong
        with pytest.raises(code.device.UltimeaCommandError, match="not acknowledged"):
            await dev._async_apollo_control(c.Feature.EQUALIZER, 4, payload, timeout=0.01,
                expected_custom_curve=gains, expected_custom_generation=generation)
        assert dev.state.eq_band_gains_tenths_db != (10,) + gains[1:]
        # Old-session snapshots cannot authorize any edit.
        dev._reset_safe_code_session(preserve_mode=True)
        peer.trace.clear()
        with pytest.raises(code.device.UltimeaCommandError, match="session changed"):
            await dev._async_apollo_control(c.Feature.EQUALIZER, 4, payload, timeout=0.01,
                expected_custom_curve=gains, expected_custom_generation=generation)
        assert not any(g == 2 for g, _, _ in peer.trace)
    asyncio.run(run())


@pytest.mark.parametrize("mode", ["Style", "Custom EQ"])
def test_apollo_b6_reported_style_and_all_ten_bands_restore_after_reload_and_wake(code, mode):
    """Model the contributor's scenario; distinct gains here are synthetic."""
    async def run():
        dev, peer, state = apollo_peer(code)
        player = code.media_player.UltimeaMediaPlayer(dev, None)
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        numbers, selects = [], []
        await code.number.async_setup_entry(None, entry, numbers.extend)
        await code.select.async_setup_entry(None, entry, selects.extend)
        style = next(e for e in selects if e.entity_description.feature is code.const.Feature.STYLE)
        gains = [-6, -5, -4, -3, -2, -1, 1, 2, 3, 4]
        await player.async_select_sound_mode(mode)
        if mode == "Style":
            await style.async_select_option("classical")
            await style.async_select_option("rock")
        else:
            for number, gain in zip(numbers, gains, strict=True):
                await number.async_set_native_value(gain)

        def assert_restored():
            assert player.sound_mode == mode
            if mode == "Style":
                assert style.current_option == "rock"
                assert not any(n.available for n in numbers)
            else:
                assert style.current_option is None
                assert [n.native_value for n in numbers] == gains

        assert_restored()
        # Clear session-dependent observations, never reselect a mode on refresh.
        dev._reset_safe_code_session()
        peer.trace.clear()
        await dev.async_refresh_state()
        assert_restored()
        assert not any(group == 2 for group, _, _ in peer.trace)
        # Simulate the power-off/reload/wake sequence with persisted device curves.
        state[13] = b"\x00"
        peer.rx(2, code.const.CMD_POWER, b"\x00")
        dev._reset_safe_code_session()
        peer.trace.clear()
        await dev.async_refresh_state()
        assert not any(n.available for n in numbers)
        assert not any(group == 2 for group, _, _ in peer.trace)
        state[13] = b"\x01"
        peer.rx(2, code.const.CMD_POWER, b"\x01")
        await dev.async_refresh_state()
        assert_restored()
        assert not any(group == 2 for group, _, _ in peer.trace)
    asyncio.run(run())
