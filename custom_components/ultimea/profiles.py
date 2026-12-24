"""APK-derived ULTIMEA model/protocol profiles.

Semantic capabilities are intentionally separated from numeric wire IDs.
ULTIMEA reuses command numbers across protocol families, so a command that is
harmless on one profile can be destructive on another. Unknown/APK-common
models therefore remain read-only until their write mapping is explicitly
proven for that wire family.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from .eq_style import APOLLO_STYLE_PRESETS, STYLE_PRESETS

from .const import (
    CMD_AUTO_STANDBY,
    F40_CMD_PLAYBACK,
    CMD_BRIGHTNESS,
    CMD_MUTE,
    CMD_POWER,
    CMD_PROMPT_SOUND,
    CMD_SCREEN_TIMEOUT,
    CMD_SOUND_MODE,
    CMD_SOURCE,
    CMD_VOLUME,
    CMD_XUPMIX,
    CMD_TONE, CMD_SURROUND_LEVEL, CMD_HEIGHT_LEVEL,
    INFO_TONE, INFO_SURROUND_LEVEL, INFO_HEIGHT_LEVEL,
    DEFAULT_VOLUME_MAX,
    TRANSPORT_COMMON,
    GROUP_CONTROL,
    GROUP_INFO,
    INFO_AUTO_STANDBY,
    INFO_BRIGHTNESS,
    INFO_MUTE,
    INFO_POWER,
    INFO_PROMPT_SOUND,
    INFO_SCREEN_TIMEOUT,
    INFO_SOUND_MODE,
    INFO_SOURCE,
    INFO_VOLUME,
    INFO_XUPMIX,
    INFO_VALUE_TO_SOURCE,
    SOUND_MODE_TO_VALUE,
    SOURCE_TO_VALUE,
    VALUE_TO_SOURCE,
    Feature,
    SoundMode,
    Source,
    VERIFIED_MODEL,
    VERIFIED_MODEL_NUMBER,
)

APK_EMBEDDED_MODELS = frozenset(
    {
        "Apollo B60", "Apollo B70", "Nova S50", "Nova S70", "Nova S80",
        "Poseidon M70d", "Poseidon M80", "Poseidon M90V",
    }
)

APK_CAPABILITY_VOCABULARY = frozenset(
    {
        "hasARC", "hasAuraCast", "hasAuraCastChannelSetting", "hasAux",
        "hasBluetooth", "hasDisplayScreen", "hasDolbyAtmos", "hasHDMI",
        "hasHifiMode", "hasInfraredTransmission", "hasLed",
        "hasMultipleSurroundVolume", "hasSingleLed", "hasSignalInputSourceGet",
        "hasSurround", "hasSurroundVoiceCancelControl",
        "hasSurroundVoiceCancelStrength", "hasSurroundVolume", "hasThxEqMode",
        "hasToneControl", "hasTWS", "hasUSB", "hasVoiceCancelStrength",
        "hasVoiceEnhance", "hasXupMix", "isMediaControlSupported",
        "sceneSupported", "supportPowerOn",
    }
)

POSEIDON_D50_MODEL = "Poseidon D50"
POSEIDON_D80_MODEL = "Poseidon D80"
POSEIDON_M100_MODEL = "Poseidon M100"
POSEIDON_M20_PRO_MODEL = "Poseidon M20 Pro"
APOLLO_S40_PRO_MODEL = "Apollo S40 Pro"
SKYWAVE_F40_MODEL = "Skywave F40"
SKYWAVE_X40_MODEL = "Skywave X40"
SKYWAVE_X50_MODEL = "Skywave X50"
POSEIDON_D70_MODEL = "Poseidon D70"
POSEIDON_M60_MODEL = "Poseidon M60"
AURA_A40_MODEL = "Aura A40"
AURA_A60_PRO_MODEL = "Aura A60 Pro"

VERIFIED_D80_FEATURES = frozenset(
    {
        Feature.POWER,
        Feature.MUTE,
        Feature.VOLUME,
        Feature.SOURCE,
        Feature.SOUND_MODE,
        Feature.BRIGHTNESS,
        Feature.SCREEN_TIMEOUT,
        Feature.PROMPT_SOUND,
        Feature.AUTO_STANDBY,
        Feature.XUPMIX,
        Feature.EQUALIZER,
        Feature.STYLE,
    }
)

VERIFIED_D70_FEATURES = frozenset(
    {
        Feature.VOLUME,
        Feature.SOURCE,
        Feature.MUTE,
        Feature.POWER,
    }
)

# Android HCI capture-backed M60 controls. Setting/telemetry reads seen in the
# capture deliberately are not made writable without matching SET data.
VERIFIED_M60_FEATURES = frozenset(
    {Feature.POWER, Feature.MUTE, Feature.VOLUME, Feature.SOURCE, Feature.SOUND_MODE}
)

DEFAULT_SOURCE_NAMES: Mapping[Source, str] = {
    Source.EARC: "eARC",
    Source.HDMI: "HDMI",
    Source.OPTICAL: "Optical",
    Source.AUX: "AUX",
    Source.BLUETOOTH: "Bluetooth",
    Source.USB: "USB",
}

# D70-specific CONTROL source enum, captured by the reporter in issue #4.
# The follow-up confirms BT=02 and USB=04; ARC remains 00, not D80's 10.
D70_SOURCE_CONTROL_VALUES: Mapping[Source, int] = {
    Source.EARC: 0x00,
    Source.OPTICAL: 0x01,
    Source.BLUETOOTH: 0x02,
    Source.AUX: 0x03,
    Source.USB: 0x04,
}
D70_SOURCE_NAMES: Mapping[Source, str] = {
    Source.EARC: "ARC",
    Source.OPTICAL: "Optical",
    Source.AUX: "AUX",
}

# The PCAP confirms INFO source 00=ARC and that D70 has no HDMI.
# Remaining labels follow the app's common INFO enum for the supported
# input family; no HDMI value is accepted by this model.
D70_INFO_SOURCE_VALUES: Mapping[int, Source] = {
    0x00: Source.EARC,
    0x01: Source.OPTICAL,
    0x02: Source.BLUETOOTH,
    0x03: Source.AUX,
    0x04: Source.USB,
}

# M60 INFO and CONTROL both use 0x10 for eARC. It has no AUX or HDMI input.
M60_SOURCE_VALUES: Mapping[Source, int] = {
    Source.EARC: 0x10,
    Source.OPTICAL: 0x01,
    Source.BLUETOOTH: 0x02,
    Source.USB: 0x04,
}
M60_INFO_SOURCE_VALUES: Mapping[int, Source] = {
    value: source for source, value in M60_SOURCE_VALUES.items()
}

# M60 Custom is 0x08, unlike D80 Custom EQ (0x07). Its captured reply is a
# frequency table, not the D80 writable gain-curve format.
M60_SOUND_MODE_VALUES: Mapping[SoundMode, int] = {
    SoundMode.MOVIE: 0x01,
    SoundMode.MUSIC: 0x02,
    SoundMode.VOICE: 0x03,
    SoundMode.SPORT: 0x04,
    SoundMode.NIGHT: 0x05,
    SoundMode.GAME: 0x06,
    SoundMode.CUSTOM: 0x08,
}

# Aura A40 V56: INFO source 01 = Optical was observed in issue #5.
# Other values follow the app-derived common INFO enum; their physical inputs
# are corroborated by the A40 ability flags and manufacturer documentation.
# No A40 CONTROL/SET command has been captured.
A40_INFO_SOURCE_VALUES: Mapping[int, Source] = {
    0x01: Source.OPTICAL,
    0x02: Source.BLUETOOTH,
    0x03: Source.AUX,
    0x04: Source.USB,
}


@dataclass(frozen=True, slots=True)
class WireCommand:
    """One profile-specific ULTIMEA command."""

    group: int
    command: int


@dataclass(frozen=True, slots=True)
class FeatureWireSpec:
    """Known read/write path for one semantic capability on one wire family."""

    read: WireCommand | None = None
    write: WireCommand | None = None


def _info(command: int) -> WireCommand:
    return WireCommand(GROUP_INFO, command)


def _control(command: int) -> WireCommand:
    return WireCommand(GROUP_CONTROL, command)


# Hardware-verified Poseidon D80 Boom mappings. In particular, 02:0F is NOT
# present here: on the D80 it is a destructive restore-defaults operation and
# must never be reachable through an ordinary Home Assistant feature write.
D80_WIRE_FEATURES: Mapping[Feature, FeatureWireSpec] = {
    Feature.POWER: FeatureWireSpec(_info(INFO_POWER), _control(CMD_POWER)),
    Feature.MUTE: FeatureWireSpec(_info(INFO_MUTE), _control(CMD_MUTE)),
    Feature.VOLUME: FeatureWireSpec(_info(INFO_VOLUME), _control(CMD_VOLUME)),
    Feature.SOURCE: FeatureWireSpec(_info(INFO_SOURCE), _control(CMD_SOURCE)),
    Feature.SOUND_MODE: FeatureWireSpec(
        _info(INFO_SOUND_MODE), _control(CMD_SOUND_MODE)
    ),
    Feature.BRIGHTNESS: FeatureWireSpec(
        _info(INFO_BRIGHTNESS), _control(CMD_BRIGHTNESS)
    ),
    Feature.SCREEN_TIMEOUT: FeatureWireSpec(
        _info(INFO_SCREEN_TIMEOUT), _control(CMD_SCREEN_TIMEOUT)
    ),
    Feature.PROMPT_SOUND: FeatureWireSpec(
        _info(INFO_PROMPT_SOUND), _control(CMD_PROMPT_SOUND)
    ),
    Feature.AUTO_STANDBY: FeatureWireSpec(
        _info(INFO_AUTO_STANDBY), _control(CMD_AUTO_STANDBY)
    ),
    Feature.XUPMIX: FeatureWireSpec(
        _info(INFO_XUPMIX), _control(CMD_XUPMIX)
    ),
    # Custom EQ and Style are special 02:04 profile transactions handled by
    # runtime.py, but the write command itself is hardware-proven on the D80.
    Feature.EQUALIZER: FeatureWireSpec(write=_control(CMD_SOUND_MODE)),
    Feature.STYLE: FeatureWireSpec(write=_control(CMD_SOUND_MODE)),
}

# Static Frontier-family evidence recovered from the official app. These are
# deliberately NOT assigned to any product model yet. Most importantly,
# Frontier 02:0F means single-LED brightness while D80 02:0F is destructive.
# Reporter-confirmed Poseidon D70 writes from issue #4. The submitted
# packet archive could not be independently downloaded; do not infer other
# controls or INFO read mappings from the write samples.
D70_WIRE_FEATURES: Mapping[Feature, FeatureWireSpec] = {
    Feature.VOLUME: FeatureWireSpec(write=_control(CMD_VOLUME)),
    Feature.SOURCE: FeatureWireSpec(write=_control(CMD_SOURCE)),
    Feature.MUTE: FeatureWireSpec(write=_control(CMD_MUTE)),
    Feature.POWER: FeatureWireSpec(write=_control(CMD_POWER)),
}

M60_WIRE_FEATURES: Mapping[Feature, FeatureWireSpec] = {
    Feature.POWER: FeatureWireSpec(_info(INFO_POWER), _control(CMD_POWER)),
    Feature.MUTE: FeatureWireSpec(_info(INFO_MUTE), _control(CMD_MUTE)),
    Feature.VOLUME: FeatureWireSpec(_info(INFO_VOLUME), _control(CMD_VOLUME)),
    Feature.SOURCE: FeatureWireSpec(_info(INFO_SOURCE), _control(CMD_SOURCE)),
    Feature.SOUND_MODE: FeatureWireSpec(_info(INFO_SOUND_MODE), _control(CMD_SOUND_MODE)),
}

FRONTIER_STATIC_WIRE_FEATURES: Mapping[Feature, FeatureWireSpec] = {
    Feature.SINGLE_LED_SHUTDOWN_TIME: FeatureWireSpec(
        _info(0x16), _control(0x14)
    ),
    Feature.SINGLE_LED_BRIGHTNESS: FeatureWireSpec(
        _info(0x11), _control(0x0F)
    ),
    Feature.SINGLE_LED_POWER: FeatureWireSpec(
        _info(0x12), _control(0x10)
    ),
}


# Verified common-v1 signed-level commands. Each GET carries range triplets
# followed by current signed values (one wire unit = one tenth of a level).
LEVEL_WIRE_FEATURES = {
    Feature.TONE: FeatureWireSpec(_info(INFO_TONE), _control(CMD_TONE)),
    Feature.SURROUND_LEVEL: FeatureWireSpec(_info(INFO_SURROUND_LEVEL), _control(CMD_SURROUND_LEVEL)),
    Feature.HEIGHT_LEVEL: FeatureWireSpec(_info(INFO_HEIGHT_LEVEL), _control(CMD_HEIGHT_LEVEL)),
}
LEVEL_CHANNELS = {
    Feature.TONE: ("bass", "midrange", "treble"),
    Feature.SURROUND_LEVEL: ("surround_level",),
    Feature.HEIGHT_LEVEL: ("height_level",),
}
LEVEL_LIMITS = {
    Feature.TONE: 6, Feature.SURROUND_LEVEL: 6, Feature.HEIGHT_LEVEL: 3,
}
STANDARD_MODES = {m: v for m, v in SOUND_MODE_TO_VALUE.items() if 1 <= v <= 6}


class ControlStrategy(StrEnum):
    """Transaction semantics, shared by any model with the same evidence."""

    STANDARD = "ack_or_readback"
    GUARDED_ECHO = "guarded_echo"
    LIVE_READBACK = "live_readback"


@dataclass(frozen=True, slots=True)
class ControlPolicy:
    strategy: ControlStrategy = ControlStrategy.STANDARD
    firmware: str | None = None
    firmware_reply: bytes | None = None
    protocol_version: int | None = None
    transport: str | None = None
    transport_required_features: frozenset[Feature] = frozenset()
    values: Mapping[Feature, frozenset[int]] = field(default_factory=dict)
    live_wire: Mapping[Feature, FeatureWireSpec] = field(default_factory=dict)
    wake_abilities: bytes | None = None
    volume_trial_range: tuple[int, int] | None = None
    volume_increase_ceiling: int | None = None

    def identity_matches(self, firmware, version, transport, feature=None) -> bool:
        return (
            (self.firmware is None or firmware == self.firmware)
            and (self.protocol_version is None or version == self.protocol_version)
            and (self.transport is None or transport == self.transport)
            and (feature not in self.transport_required_features or transport == TRANSPORT_COMMON)
        )


@dataclass(frozen=True, slots=True)
class UltimeaModelProfile:
    key: str
    verified: bool
    model_number: str | None = None
    apk_embedded: bool = False
    verified_features: frozenset[Feature] = frozenset()
    # Read paths confirmed independently of a successful probe at this boot.
    # These never authorize a SET, and missing values stay unknown.
    confirmed_read_features: frozenset[Feature] = frozenset()
    wire_features: Mapping[Feature, FeatureWireSpec] = field(default_factory=dict)
    source_control_values: Mapping[Source, int] = field(default_factory=dict)
    source_info_values: Mapping[int, Source] = field(default_factory=dict)
    # Unsolicited CONTROL notifications can be confirmed without a SET mapping.
    source_push_values: Mapping[int, Source] = field(default_factory=dict)
    source_names: Mapping[Source, str] = field(default_factory=dict)
    sound_mode_values: Mapping[SoundMode, int] = field(default_factory=dict)
    sound_mode_read_values: Mapping[int, SoundMode] = field(default_factory=dict)
    # Full frequency-table acknowledgements for ordinary mode selections.
    mode_table_ack_values: frozenset[int] = frozenset()
    sound_mode_ack_timeout: float = 2.0
    source_ack_timeout: float = 2.0
    default_volume_max: int = DEFAULT_VOLUME_MAX
    observed_state_sensors: bool = False
    poll_observed_state: bool = False
    xupmix_ack_echo: bool = False
    power_on_supported: bool = True
    # Preserve D80's legacy disconnect fallback. D70's captured ACK is
    # authoritative and must not be replaced by a guessed OFF state.
    power_off_disconnect_fallback: bool = True
    control: ControlPolicy = field(default_factory=ControlPolicy)
    # Advanced audio is a common ten-band table; read and edit policy differs.
    style_presets: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    style_select: bool = False
    full_curve_info_only: bool = False
    retain_scalar_mode_on_disconnect: bool = False
    raw_volume_ceiling: int | None = None
    enforce_raw_volume_ceiling: bool = False
    unknown_volume_max: bool = False
    raw_selectors_only: bool = False
    display_off: bool = False
    standby_values: Mapping[int, int] = field(default_factory=dict)
    tone_reads_awake_only: bool = False
    dedicated_mute_switch: bool = False
    playback_command: int | None = None
    observed_volume_percentage: bool = False

    @property
    def standby_minutes(self) -> Mapping[int, int]:
        return {value: minutes for minutes, value in self.standby_values.items()}


    def wire_spec(self, feature: Feature) -> FeatureWireSpec | None:
        """Return an explicitly proven wire mapping, never a numeric guess."""
        return self.wire_features.get(feature)

    def encode_source(self, source: Source) -> int | None:
        """Return this profile's proven CONTROL source value."""
        return self.source_control_values.get(source)

    def decode_control_source(self, value: int) -> Source | None:
        """Decode one profile-specific CONTROL source value."""
        return next(
            (
                source
                for source, wire_value in self.source_control_values.items()
                if wire_value == value
            ),
            None,
        )

    def decode_info_source(self, value: int) -> Source | None:
        """Decode one profile-specific INFO source value."""
        return self.source_info_values.get(value)

    def source_name(self, source: Source) -> str:
        """Return the Home Assistant label for one semantic source."""
        return self.source_names.get(source, DEFAULT_SOURCE_NAMES[source])

    def source_options(self) -> tuple[str, ...]:
        """Return writable source labels in stable semantic order."""
        return tuple(
            self.source_name(source)
            for source in DEFAULT_SOURCE_NAMES
            if source in self.source_control_values
        )

    def source_for_name(self, name: str) -> Source | None:
        """Resolve a Home Assistant source label accepted by this profile."""
        return next(
            (
                source
                for source in self.source_control_values
                if self.source_name(source) == name
            ),
            None,
        )

    def encode_sound_mode(self, mode: SoundMode) -> int | None:
        """Return the profile's explicitly mapped sound-mode wire value."""
        if self.raw_selectors_only:
            return None
        if self.sound_mode_values:
            return self.sound_mode_values.get(mode)
        if self.sound_mode_read_values:
            return None  # Explicit read-only mode mapping.
        return SOUND_MODE_TO_VALUE.get(mode)

    def decode_sound_mode(self, value: int) -> SoundMode | None:
        """Decode a sound-mode value without assuming D80 custom IDs."""
        if self.raw_selectors_only:
            return None
        if self.sound_mode_read_values:
            return self.sound_mode_read_values.get(value)
        values = self.sound_mode_values or SOUND_MODE_TO_VALUE
        return next((mode for mode, wire_value in values.items() if wire_value == value), None)


D80_BOOM_PROFILE = UltimeaModelProfile(
    key="poseidon_d80_boom",
    style_presets=STYLE_PRESETS,
    verified=True,
    model_number=VERIFIED_MODEL_NUMBER,
    verified_features=VERIFIED_D80_FEATURES,
    wire_features=D80_WIRE_FEATURES,
    source_control_values=SOURCE_TO_VALUE,
    source_info_values=INFO_VALUE_TO_SOURCE,
    source_names=DEFAULT_SOURCE_NAMES,
)
# Issue #44: the owner tested the existing D80 Boom controls on the non-Boom
# D80, with X-Upmix explicitly absent. Do not assign the Boom model number.
D80_PROFILE = UltimeaModelProfile(
    key="poseidon_d80",
    style_presets=STYLE_PRESETS,
    verified=True,
    verified_features=VERIFIED_D80_FEATURES - {Feature.XUPMIX},
    wire_features={f: spec for f, spec in D80_WIRE_FEATURES.items() if f is not Feature.XUPMIX},
    source_control_values=SOURCE_TO_VALUE,
    source_info_values=INFO_VALUE_TO_SOURCE,
    source_names=DEFAULT_SOURCE_NAMES,
)

# Issue #43: official-app HCI capture, V34. Only the five basic setters
# were captured; 07/08 select modes but do not establish curve-write support.
D50_PROFILE = UltimeaModelProfile(
    key="poseidon_d50",
    verified=True,
    verified_features=VERIFIED_M60_FEATURES,
    wire_features=M60_WIRE_FEATURES,
    source_control_values=D70_SOURCE_CONTROL_VALUES,
    source_info_values=D70_INFO_SOURCE_VALUES,
    source_names=D70_SOURCE_NAMES,
    sound_mode_values=SOUND_MODE_TO_VALUE,
    mode_table_ack_values=frozenset({0x07, 0x08}),
    # 15 is the highest captured explicit volume write, not the device max.
    # Users can set the actual maximum in integration options once known.
    default_volume_max=15,
    power_on_supported=True,
    power_off_disconnect_fallback=False,
)

# Issue #48: V18 labelled app follow-up and verified six-mode mapping.
M100_FEATURES = VERIFIED_M60_FEATURES | {
    Feature.XUPMIX, Feature.TONE, Feature.SURROUND_LEVEL,
}
M100_PROFILE = UltimeaModelProfile(
    key="poseidon_m100",
    verified=True,
    verified_features=M100_FEATURES,
    wire_features={**M60_WIRE_FEATURES, Feature.XUPMIX: D80_WIRE_FEATURES[Feature.XUPMIX],
                   **{f: LEVEL_WIRE_FEATURES[f] for f in (Feature.TONE, Feature.SURROUND_LEVEL)}},
    source_control_values=M60_SOURCE_VALUES,
    source_info_values=M60_INFO_SOURCE_VALUES,
    sound_mode_values=STANDARD_MODES,
    sound_mode_read_values={v: m for m, v in SOUND_MODE_TO_VALUE.items() if 1 <= v <= 7},
    # A full Custom response establishes a read state, but sending its zero
    # gains might overwrite user EQ. No Custom selector or EQ edits yet.
    mode_table_ack_values=frozenset({7}),
    sound_mode_ack_timeout=3.0,
    source_ack_timeout=3.0,
    default_volume_max=100,
    xupmix_ack_echo=True,
    power_on_supported=False,
    power_off_disconnect_fallback=False,
)

D70_PROFILE = UltimeaModelProfile(
    key="poseidon_d70",
    verified=True,
    verified_features=VERIFIED_D70_FEATURES,
    wire_features=D70_WIRE_FEATURES,
    source_control_values=D70_SOURCE_CONTROL_VALUES,
    # INFO 01:06 = 00 (ARC) is confirmed in the actual PCAP.
    source_info_values=D70_INFO_SOURCE_VALUES,
    source_names=D70_SOURCE_NAMES,
    # The soundbar cannot receive Bluetooth power-on after shutdown.
    power_on_supported=False,
    # Actual PCAP packet 249 acknowledges 02:09:00, so any missing ACK,
    # rejected GATT write or premature disconnect must remain an error.
    power_off_disconnect_fallback=False,
)
M60_PROFILE = UltimeaModelProfile(
    key="poseidon_m60",
    verified=True,
    verified_features=VERIFIED_M60_FEATURES,
    wire_features=M60_WIRE_FEATURES,
    source_control_values=M60_SOURCE_VALUES,
    source_info_values=M60_INFO_SOURCE_VALUES,
    source_names=DEFAULT_SOURCE_NAMES,
    sound_mode_values=M60_SOUND_MODE_VALUES,
    mode_table_ack_values=frozenset({0x08}),
    # A captured 02:09:01 ACK did not translate into reliable operational
    # power-on. Keep TURN_ON unavailable until it is hardware-proven.
    power_on_supported=False,
    power_off_disconnect_fallback=False,
)
APK_COMMON_PROFILE = UltimeaModelProfile(
    key="apk_common", verified=False, apk_embedded=True
)
A40_PROFILE = UltimeaModelProfile(
    key="aura_a40",
    observed_volume_percentage=True,
    verified=False,
    observed_state_sensors=True,
    # Explicit INFO read mapping only. No feature is proven writable on A40.
    source_info_values=A40_INFO_SOURCE_VALUES,
)
A60_PRO_PROFILE = UltimeaModelProfile(
    key="aura_a60_pro",
    verified=False,
    observed_state_sensors=True,
    # Issue #40: V57 reports INFO 01:06=10 while on eARC. No other
    # source code or CONTROL write was captured; do not inherit D80 enums.
    source_info_values={0x10: Source.EARC},
)
# Issue #45: V36, protocol v1, labelled official-app writes and exact echoes.
# Owner confirmed app, display and captured raw SET/echo all agree 0–100.
APOLLO_VOLUME_CEILING = 100
# The app reads this ability block before each acknowledged wake.
APOLLO_V36_WAKE_ABILITIES = bytes.fromhex("0000000001000101010000000101000101")
APOLLO_BRIGHTNESS_VALUES = frozenset(range(6))
# Issue #45: legacy single-byte standby enum, distinct from D80's uint16 GET/SET.
APOLLO_INFO_AUTO_STANDBY = 0x0B
APOLLO_CMD_AUTO_STANDBY = 0x07
APOLLO_STANDBY_VALUES = {0: 0, 15: 1, 30: 2, 60: 3, 1440: 4, 2880: 5, 240: 6}
APOLLO_STANDBY_MINUTES = {value: minutes for minutes, value in APOLLO_STANDBY_VALUES.items()}
APOLLO_SOURCES = {source: SOURCE_TO_VALUE[source] for source in (
    Source.OPTICAL, Source.BLUETOOTH, Source.AUX, Source.USB,
)}
# The Apollo app labels this input ARC and uses 00, not the general eARC SET 10.
APOLLO_SOURCES[Source.EARC] = 0x00
APOLLO_FEATURES = frozenset({
    Feature.POWER, Feature.VOLUME, Feature.SOURCE, Feature.SOUND_MODE, Feature.BRIGHTNESS, Feature.MUTE,
    Feature.PROMPT_SOUND, Feature.SCREEN_TIMEOUT, Feature.AUTO_STANDBY, Feature.STYLE, Feature.EQUALIZER,
})
APOLLO_CONTROL_VALUES = {
    Feature.POWER: frozenset({0, 1}),
    Feature.VOLUME: frozenset(range(APOLLO_VOLUME_CEILING + 1)),
    Feature.SOURCE: frozenset(APOLLO_SOURCES.values()),
    Feature.SOUND_MODE: frozenset(STANDARD_MODES.values()),
    Feature.BRIGHTNESS: APOLLO_BRIGHTNESS_VALUES,
    Feature.MUTE: frozenset({0, 1}),
    Feature.PROMPT_SOUND: frozenset(range(4)),
    Feature.SCREEN_TIMEOUT: frozenset(range(4)),
    Feature.AUTO_STANDBY: frozenset(APOLLO_STANDBY_VALUES.values()),
}
APOLLO_S40_PRO_PROFILE = UltimeaModelProfile(
    key="apollo_s40_pro",
    control=ControlPolicy(
        strategy=ControlStrategy.GUARDED_ECHO,
        firmware="V36", firmware_reply=b"\x24\x00", protocol_version=1,
        transport_required_features=frozenset({Feature.EQUALIZER}),
        values=APOLLO_CONTROL_VALUES, wake_abilities=APOLLO_V36_WAKE_ABILITIES,
    ),
    style_presets=APOLLO_STYLE_PRESETS,
    style_select=True,
    full_curve_info_only=True,
    retain_scalar_mode_on_disconnect=True,
    raw_volume_ceiling=APOLLO_VOLUME_CEILING,
    display_off=True,
    standby_values=APOLLO_STANDBY_VALUES,
    verified=True,
    model_number="U3301",
    verified_features=APOLLO_FEATURES,
    confirmed_read_features=frozenset({
        Feature.VOLUME, Feature.SOURCE, Feature.SOUND_MODE, Feature.MUTE,
        Feature.BRIGHTNESS, Feature.POWER, Feature.PROMPT_SOUND, Feature.SCREEN_TIMEOUT,
        Feature.AUTO_STANDBY,
    }),
    wire_features={
        **{f: D80_WIRE_FEATURES[f] for f in APOLLO_FEATURES - {Feature.AUTO_STANDBY}},
        Feature.AUTO_STANDBY: FeatureWireSpec(
            read=_info(APOLLO_INFO_AUTO_STANDBY), write=_control(APOLLO_CMD_AUTO_STANDBY)
        ),
    },
    source_control_values=APOLLO_SOURCES,
    source_info_values={v: k for k, v in APOLLO_SOURCES.items()},
    source_push_values={v: k for k, v in APOLLO_SOURCES.items()},
    source_names={Source.EARC: "ARC"},
    sound_mode_values={**STANDARD_MODES, SoundMode.CUSTOM: 0x07, SoundMode.STYLE: 0x08},
    default_volume_max=APOLLO_VOLUME_CEILING,
    observed_state_sensors=True,
    power_on_supported=True,
    power_off_disconnect_fallback=False,
)

# Issue #46: V17 app captures, actual 0–31 volume range and tone labels
# independently confirmed in the official app. The second capture
# establishes MUTE SET 00/01; the rest passed the owner's b2 hardware test.
M20_VOLUME_MAX = 31
M20_FEATURES = frozenset({
    Feature.POWER, Feature.VOLUME, Feature.SOURCE, Feature.SOUND_MODE,
    Feature.TONE, Feature.MUTE,
})
M20_SOURCES = {source: SOURCE_TO_VALUE[source] for source in (
    Source.OPTICAL, Source.BLUETOOTH, Source.AUX, Source.USB,
)}
M20_PRO_PROFILE = UltimeaModelProfile(
    key="poseidon_m20_pro",
    raw_volume_ceiling=M20_VOLUME_MAX,
    enforce_raw_volume_ceiling=True,
    tone_reads_awake_only=True,
    dedicated_mute_switch=True,
    verified=True,
    verified_features=M20_FEATURES,
    wire_features={**{f: D80_WIRE_FEATURES[f] for f in M20_FEATURES if f != Feature.TONE},
                   Feature.TONE: LEVEL_WIRE_FEATURES[Feature.TONE]},
    source_control_values=M20_SOURCES,
    source_info_values={v: k for k, v in M20_SOURCES.items()},
    sound_mode_values=STANDARD_MODES,
    default_volume_max=M20_VOLUME_MAX,
    observed_state_sensors=True,
    poll_observed_state=True,
    power_on_supported=True,
    power_off_disconnect_fallback=False,
)

# Issue #54: TeddyZee's labelled V18 remote notifications and 17 confirmed
# before/after live HA transactions. The scoped dispatcher is separate from
# generic setters. In particular 04 is Standard, not Sport, and 05 is HDMI IN.
X40_OBSERVED_SOURCES = {
    0x10: Source.EARC, 0x05: Source.HDMI, 0x01: Source.OPTICAL,
    0x04: Source.USB, 0x02: Source.BLUETOOTH,
}
X40_OBSERVED_MODES = {
    1: SoundMode.MOVIE, 2: SoundMode.MUSIC, 3: SoundMode.VOICE,
    4: SoundMode.STANDARD, 5: SoundMode.NIGHT, 6: SoundMode.GAME,
}
# A separate runtime gate authorizes these operations only in a live
# V18/common-v1 session. Never inherit generic power/mute/absolute volume.
X40_LIVE_WIRE = {
    Feature.POWER: FeatureWireSpec(_info(INFO_POWER), _control(CMD_POWER)),
    Feature.SOURCE: FeatureWireSpec(_info(INFO_SOURCE), _control(CMD_SOURCE)),
    Feature.SOUND_MODE: FeatureWireSpec(_info(INFO_SOUND_MODE), _control(CMD_SOUND_MODE)),
    Feature.VOLUME: FeatureWireSpec(_info(INFO_VOLUME), _control(CMD_VOLUME)),
}
# 9–11 are the verified volume steps; the owner also reported ordinary use
# through 20 and Night mode at 6. Permit reduction within 0–20 and cautious
# increases up to 11 only. These are trial bounds, NOT a measured maximum.
X40_VOLUME_TRIAL_MIN = 0
X40_VOLUME_TRIAL_MAX = 20
X40_VOLUME_INCREASE_CEILING = 11
X40_LIVE_VALUES = {
    Feature.POWER: frozenset({0, 1}),
    Feature.SOURCE: frozenset(X40_OBSERVED_SOURCES),
    Feature.SOUND_MODE: frozenset(X40_OBSERVED_MODES),
    Feature.VOLUME: frozenset(range(X40_VOLUME_TRIAL_MIN, X40_VOLUME_TRIAL_MAX + 1)),
}
X40_PROFILE = UltimeaModelProfile(
    key="skywave_x40",
    control=ControlPolicy(
        strategy=ControlStrategy.LIVE_READBACK,
        firmware="V18", protocol_version=1, transport=TRANSPORT_COMMON,
        live_wire=X40_LIVE_WIRE, values=X40_LIVE_VALUES,
        volume_trial_range=(X40_VOLUME_TRIAL_MIN, X40_VOLUME_TRIAL_MAX),
        volume_increase_ceiling=X40_VOLUME_INCREASE_CEILING,
    ),
    unknown_volume_max=True,
    verified=False,
    confirmed_read_features=frozenset({
        Feature.VOLUME, Feature.POWER, Feature.MUTE, Feature.SOUND_MODE, Feature.SOURCE,
        Feature.BRIGHTNESS, Feature.SCREEN_TIMEOUT, Feature.PROMPT_SOUND, Feature.AUTO_STANDBY,
    }),
    # These selectors were verified in the V18 live-session dispatcher.
    # Do NOT populate wire_features: the generic setter cannot authorize them.
    source_control_values={source: value for value, source in X40_OBSERVED_SOURCES.items()},
    source_info_values=X40_OBSERVED_SOURCES,
    source_push_values=X40_OBSERVED_SOURCES,
    source_names={Source.HDMI: "HDMI IN"},
    sound_mode_values={mode: value for value, mode in X40_OBSERVED_MODES.items()},
    sound_mode_read_values=X40_OBSERVED_MODES,
    observed_state_sensors=True,
    power_on_supported=False,
    power_off_disconnect_fallback=False,
)

# Issue #47, V125. The F40 echoes the eARC write (10) then reports 00.
F40_VERIFIED_FEATURES = frozenset({
    Feature.VOLUME, Feature.MUTE, Feature.SOUND_MODE, Feature.XUPMIX,
    Feature.SOURCE, Feature.POWER, Feature.TONE, Feature.SURROUND_LEVEL, Feature.HEIGHT_LEVEL,
})
F40_PROFILE = UltimeaModelProfile(
    key="skywave_f40",
    playback_command=F40_CMD_PLAYBACK,
    source_push_values={0: Source.EARC, 0x10: Source.EARC, 1: Source.OPTICAL, 2: Source.BLUETOOTH, 4: Source.USB},
    verified=True,
    verified_features=F40_VERIFIED_FEATURES,
    wire_features={**{f: spec for f, spec in D80_WIRE_FEATURES.items() if f in F40_VERIFIED_FEATURES},
                   **LEVEL_WIRE_FEATURES},
    source_control_values={source: SOURCE_TO_VALUE[source] for source in (
        Source.EARC, Source.OPTICAL, Source.BLUETOOTH, Source.USB
    )},
    source_info_values={0: Source.EARC, 1: Source.OPTICAL, 2: Source.BLUETOOTH, 4: Source.USB},
    sound_mode_values={m: v for m, v in SOUND_MODE_TO_VALUE.items() if 1 <= v <= 6},
    default_volume_max=100,
    xupmix_ack_echo=True,
    power_on_supported=False,
    power_off_disconnect_fallback=False,
)

# U422A: the app identifies this product, but no X50 wire mapping has
# been confirmed. Preserve raw selectors for diagnostics and never borrow
# X40 V18 controls, even on a matching firmware or protocol number.
X50_PROFILE = UltimeaModelProfile(
    key="skywave_x50",
    model_number="U422A",
    verified=False,
    unknown_volume_max=True,
    observed_state_sensors=True,
    raw_selectors_only=True,
    power_on_supported=False,
    power_off_disconnect_fallback=False,
)

GENERIC_COMMON_PROFILE = UltimeaModelProfile(key="generic_common", verified=False)


MODEL_PROFILES = {
    VERIFIED_MODEL.casefold(): D80_BOOM_PROFILE,
    POSEIDON_D80_MODEL.casefold(): D80_PROFILE,
    POSEIDON_D50_MODEL.casefold(): D50_PROFILE,
    POSEIDON_M100_MODEL.casefold(): M100_PROFILE,
    POSEIDON_D70_MODEL.casefold(): D70_PROFILE,
    POSEIDON_M60_MODEL.casefold(): M60_PROFILE,
    SKYWAVE_F40_MODEL.casefold(): F40_PROFILE,
    SKYWAVE_X40_MODEL.casefold(): X40_PROFILE,
    SKYWAVE_X50_MODEL.casefold(): X50_PROFILE,
    "skywave x50 ble": X50_PROFILE,
    "ultimea skywave x50": X50_PROFILE,
    "ultimea skywave x50 ble": X50_PROFILE,
    "u422a": X50_PROFILE,
    APOLLO_S40_PRO_MODEL.casefold(): APOLLO_S40_PRO_PROFILE,
    POSEIDON_M20_PRO_MODEL.casefold(): M20_PRO_PROFILE,
    AURA_A40_MODEL.casefold(): A40_PROFILE,
    AURA_A60_PRO_MODEL.casefold(): A60_PRO_PROFILE,
}


def profile_for_model(model: str | None) -> UltimeaModelProfile:
    normalized = (model or "").strip().casefold()
    if normalized in MODEL_PROFILES:
        return MODEL_PROFILES[normalized]
    if model in APK_EMBEDDED_MODELS:
        return APK_COMMON_PROFILE
    return GENERIC_COMMON_PROFILE


def resolve_reported_model(
    model: str, advertised_name: str | None, transport: str | None,
    protocol_version: int | None,
) -> str:
    """Recognize the D50's nickname-returning firmware using its BLE identity.

    Only the exact advertised model (optionally with BLE suffix), common GATT
    transport and v1 protocol are established by issue #43. Never promote a
    nickname alone or override another explicit product identity.
    """
    if profile_for_model(model) is not GENERIC_COMMON_PROFILE:
        return model
    if model.strip().casefold().startswith(("poseidon ", "aura ", "apollo ", "skywave ", "nova ", "solo ")):
        return model
    advertised = (advertised_name or "").strip().casefold().removesuffix(" ble").rstrip()
    if (
        advertised == POSEIDON_D50_MODEL.casefold()
        and transport == TRANSPORT_COMMON
        and protocol_version == 1
    ):
        return POSEIDON_D50_MODEL
    return model


def default_volume_max_for_model(model: str | None) -> int:
    return profile_for_model(model).default_volume_max


def decode_source_value(
    model: str | None,
    value: int,
    *,
    info: bool,
) -> Source | None:
    """Decode source values without mixing CONTROL and INFO enums."""
    profile = profile_for_model(model)
    if profile.raw_selectors_only:
        return None
    if info:
        # Explicit model read enums override generic mappings. In particular,
        # never mislabel unsupported HDMI/ARC values on the Aura A40.
        if profile.source_info_values:
            return profile.decode_info_source(value)
        return INFO_VALUE_TO_SOURCE.get(value)
    if profile.source_push_values:
        return profile.source_push_values.get(value)
    if profile.source_control_values:
        return profile.decode_control_source(value)
    return VALUE_TO_SOURCE.get(value)


def source_value_for_model(model: str | None, source: Source) -> int | None:
    """Return a proven CONTROL source value for this exact model."""
    return profile_for_model(model).encode_source(source)


def source_name_for_model(model: str | None, source: Source) -> str:
    """Return the model-appropriate Home Assistant source label."""
    return profile_for_model(model).source_name(source)


def source_options_for_model(model: str | None) -> tuple[str, ...]:
    """Return source labels that have proven setters on this model."""
    return profile_for_model(model).source_options()


def source_for_name_for_model(model: str | None, name: str) -> Source | None:
    """Resolve a source label through the exact model profile."""
    return profile_for_model(model).source_for_name(name)


def decode_sound_mode_value(model: str | None, value: int) -> SoundMode | None:
    """Decode a model-specific INFO/CONTROL sound-mode value."""
    return profile_for_model(model).decode_sound_mode(value)


def sound_mode_value_for_model(model: str | None, mode: SoundMode) -> int | None:
    """Return a proven model-specific CONTROL sound-mode value."""
    return profile_for_model(model).encode_sound_mode(mode)


def sound_modes_for_model(model: str | None) -> tuple[SoundMode, ...]:
    """Return the sound modes proven selectable for this exact model."""
    profile = profile_for_model(model)
    if profile.raw_selectors_only:
        return ()
    if profile.sound_mode_values:
        return tuple(profile.sound_mode_values)
    if profile.sound_mode_read_values:
        return ()
    return tuple(mode for mode in SOUND_MODE_TO_VALUE if mode not in (SoundMode.CUSTOM, SoundMode.STYLE))


def can_write_feature(
    model: str | None,
    feature: Feature,
    supported_features: Iterable[Feature],
) -> bool:
    """Return whether this exact model has a proven setter for a supported feature."""
    if feature not in supported_features:
        return False
    spec = profile_for_model(model).wire_spec(feature)
    return spec is not None and spec.write is not None


def can_turn_on(
    model: str | None,
    supported_features: Iterable[Feature],
) -> bool:
    """Allow power-on only when the soundbar stays BLE reachable while off."""
    return (
        profile_for_model(model).power_on_supported
        and can_write_feature(model, Feature.POWER, supported_features)
    )


def writable_features_for_model(
    model: str | None,
    supported_features: Iterable[Feature],
) -> frozenset[Feature]:
    """Return supported capabilities that also have an explicit safe setter."""
    features = frozenset(supported_features)
    return frozenset(
        feature
        for feature in features
        if can_write_feature(model, feature, features)
    )
