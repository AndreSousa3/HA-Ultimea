"""Read-only tester evidence and model-scoped notification fallback."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from test_style import code, device_with_peer


@pytest.mark.parametrize("model,profile", [
    ("Apollo S40 Pro", "apollo_s40_pro"),
])
def test_readonly_profiles_offer_raw_status_sensors_not_setters(code, model, profile):
    async def run():
        dev, peer = device_with_peer(code, model=model)
        features = [code.const.Feature.VOLUME, code.const.Feature.SOURCE, code.const.Feature.SOUND_MODE,
                    code.const.Feature.POWER, code.const.Feature.MUTE]
        dev.restore_capabilities(features=[f.value for f in features])
        assert dev.identity.profile == profile
        assert not any(dev.control_feature_available(f) for f in dev.capabilities.features)
        # Missing V36/v1 identity stays read-only even with a known model name.
        peer.rx(1, 7, b"\x0f")
        peer.rx(1, 6, b"\x03")
        peer.rx(1, 8, b"\x02")
        peer.rx(1, 14, b"\x01")
        sensors = []
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        await code.sensor.async_setup_entry(None, entry, sensors.extend)
        observed = {e._feature: e for e in sensors if hasattr(e, "_feature")}
        assert len(observed) == 3
        assert observed[code.const.Feature.VOLUME].native_value == 15
        assert not getattr(observed[code.const.Feature.VOLUME], "_attr_native_unit_of_measurement", None)
        assert observed[code.const.Feature.SOURCE].native_value == "AUX"
        assert observed[code.const.Feature.SOUND_MODE].native_value == "Music"
        player = code.media_player.UltimeaMediaPlayer(dev, 100)
        assert not player.supported_features
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_volume(10)
        with pytest.raises(code.device.UltimeaCommandError):
            await dev.async_set_sound_mode(code.const.SoundMode.MOVIE)
        assert not peer.trace
    asyncio.run(run())


def prepare_poll_device(code, model="Poseidon M20 Pro"):
    dev, peer = device_with_peer(code, model=model)
    dev.restore_capabilities(features=["power", "mute", "volume", "source", "sound_mode"])
    dev.identity.protocol_version = 1
    dev._runtime_ready = True
    return dev, peer


def test_m20_silent_remote_changes_are_read_from_live_peer(code):
    async def run():
        dev, peer = prepare_poll_device(code)
        # Issue #46 has an initial successful read but no unsolicited remote
        # updates. Simulate new hardware state without emitting any pushes.
        state = {13: b"\x01", 14: b"\x01", 7: b"\x04", 6: b"\x01", 8: b"\x02",
                 27: bytes.fromhex("fa0a06fa0a06fa0a060ad80a")}
        original = peer.write_gatt_char

        async def read_only_reply(uuid, packet, response=False):
            group, command = packet[3:5]
            if group == 1 and command in state:
                assert packet[5:-1] == b""
                peer.trace.append((group, command, b""))
                peer.rx(group, command, state[command])
            else:
                await original(uuid, packet, response=response)

        peer.write_gatt_char = read_only_reply
        await dev._async_poll_observed_state_once()
        assert dev.state.raw_volume == 4
        assert dev.state.source is code.const.Source.OPTICAL
        assert dev.state.muted is False
        state.update({7: b"\x09", 6: b"\x03", 14: b"\x00", 8: b"\x01"})
        assert dev.state.raw_volume == 4
        await dev._async_poll_observed_state_once()
        assert dev.state.raw_volume == 9
        assert dev.state.source is code.const.Source.AUX
        assert dev.state.muted is True
        assert dev.state.sound_mode is code.const.SoundMode.MOVIE
        assert dev.observed_poll_attempts == 2
        assert dev.last_observed_poll_success
        assert dev.last_observed_poll_error is None
        assert not any(g == 2 for g, _, _ in peer.trace)
        assert {cmd for g, cmd, _ in peer.trace if g == 1} == {1, 13, 14, 7, 6, 8, 27}
        assert peer.trace.count((1, 27, b"")) == 1  # stop querying known tone values
    asyncio.run(run())


@pytest.mark.parametrize("reason", ["m100", "apollo", "on_demand", "disconnected", "not_started",
                                   "wrong_protocol", "wrong_transport", "active_request", "refresh_busy"])
def test_periodic_poll_does_not_touch_other_or_busy_sessions(code, reason):
    async def run():
        model = {"m100": "Poseidon M100", "apollo": "Apollo S40 Pro"}.get(reason, "Poseidon M20 Pro")
        dev, peer = prepare_poll_device(code, model)
        if reason == "on_demand": dev.keep_connected = False
        if reason == "disconnected": peer.is_connected = False
        if reason == "not_started": dev._runtime_ready = False
        if reason == "wrong_protocol": dev.identity.protocol_version = 2
        if reason == "wrong_transport": dev._transport = code.const.TRANSPORT_CUSTOM
        if reason == "active_request": dev._active_requests = 1
        if reason == "refresh_busy": await dev._refresh_lock.acquire()
        try:
            await dev._async_poll_observed_state_once()
            assert not peer.trace
            assert dev.observed_poll_attempts == 0
        finally:
            if reason == "refresh_busy": dev._refresh_lock.release()
    asyncio.run(run())


def test_m20_poll_uses_only_probed_features_and_stops_after_disconnect(code):
    async def run():
        dev, peer = prepare_poll_device(code)
        dev.restore_capabilities(features=["volume", "source"], protocol_version=1)
        async def query(group, command, **kwargs):
            assert (group, command) == (1, 13)
            peer.is_connected = False
            raise code.device.UltimeaConnectionError("link lost")
        dev.async_query = AsyncMock(side_effect=query)
        await dev._async_poll_observed_state_once()
        dev.async_query.assert_awaited_once()
        assert dev.last_observed_poll_success is None
        assert "connection_changed" in dev.last_observed_poll_error
        assert "link lost" in dev.last_observed_poll_error
    asyncio.run(run())


def test_m20_poll_task_is_unique_and_cancelled_on_unload(code):
    async def run():
        dev, peer = prepare_poll_device(code)
        dev._async_create_runtime_task = lambda target, name, **kwargs: asyncio.create_task(target, name=name)
        dev._ensure_observed_poll_task()
        first = dev._observed_poll_task
        assert first is not None
        dev._ensure_observed_poll_task()
        assert dev._observed_poll_task is first
        await dev.async_stop()
        assert first.done()
        assert dev._observed_poll_task is None
        assert not peer.trace
    asyncio.run(run())


def test_m100_deep_standby_does_not_enable_power_on(code):
    profile = code.profiles.profile_for_model("Poseidon M100")
    assert not profile.power_on_supported
    assert not code.profiles.can_turn_on("Poseidon M100", list(code.const.Feature))


def test_apollo_input_sensor_survives_startup_in_standby(code):
    """Issue #45: input is absent in cached capabilities while bar is off."""
    async def run():
        dev, peer = device_with_peer(code, model="Apollo S40 Pro")
        dev.restore_capabilities(features=["power", "volume", "sound_mode"])
        dev.state.power = False
        # The cached input flag was missing. Entity setup still creates it.
        sensors = []
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        await code.sensor.async_setup_entry(None, entry, sensors.extend)
        observed = {e._feature: e for e in sensors if hasattr(e, "_feature")}
        source = observed[code.const.Feature.SOURCE]
        assert source.native_value is None
        assert dev.supports(code.const.Feature.SOURCE)
        assert not any(dev.control_feature_available(f) for f in dev.capabilities.features)

        async def query(command, **kwargs):
            if command == code.const.INFO_SOURCE:
                return None  # standby: no current source reply
            return b"\x00" if command == code.const.INFO_POWER else None

        dev._async_try_query = AsyncMock(side_effect=query)
        await dev.async_detect_capabilities()
        assert dev.supports(code.const.Feature.SOURCE)
        assert source.native_value is None
        # The same entity updates when the device starts reporting an input.
        peer.rx(1, 13, b"\x01")
        peer.rx(1, 6, b"\x03")
        assert source.native_value == "AUX"
        peer.rx(2, 2, b"\x02")
        assert source.native_value == "Bluetooth"
        assert not any(group == 2 for group, _, _ in peer.trace)
    asyncio.run(run())


@pytest.mark.parametrize("model,expected", [
    ("Apollo S40 Pro", True), ("Poseidon M20 Pro", True),
    ("Poseidon D80 Boom", False), ("Unknown model", False),
])
def test_read_only_mute_sensor(code, model, expected):
    async def run():
        dev, peer = device_with_peer(code, model=model)
        dev.restore_capabilities(features=["mute"])
        entry = SimpleNamespace(runtime_data=SimpleNamespace(device=dev))
        entities = []
        await code.binary_sensor.async_setup_entry(None, entry, entities.extend)
        assert bool(entities) == expected
        if not expected:
            return
        (sensor,) = entities
        assert sensor.is_on is None
        peer.rx(1, 14, b"\x00")
        assert sensor.is_on is True
        peer.rx(2, 10, b"\x01")
        assert sensor.is_on is False
        assert not peer.trace
        # The binary sensor always remains read-only. Apollo and M20 also have a
        # separately verified media-player SET path.
        assert code.profiles.can_write_feature(model, code.const.Feature.MUTE, dev.capabilities.features) == (model in ("Poseidon M20 Pro", "Apollo S40 Pro"))
    asyncio.run(run())
