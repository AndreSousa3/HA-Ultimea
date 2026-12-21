# ULTIMEA protocol architecture

Models share a single BLE runtime. A new marketing name is not a new
protocol implementation, nor does a compatible frame prove a writable control.

```text
Home Assistant entities (semantic features, stable IDs)
                  |
             runtime.py
       lifecycle, authentication,
       state and transaction dispatch
           /          |           \
      audio.py    device.py    control_adapters.py
      EQ/Style    ordinary     guarded echo / live
      and levels  transactions independent readback
           \          |           /
             protocol.py
      framing, checksum, wire codecs
                  |
               BLE GATT

profiles.py: model registry, verified feature and wire maps, value
enums, control policy, capability limits and presentation choices
eq_style.py: exact captured preset tables and shared curve validation
```

## Model profiles, not model-specific runtimes

The model registry in `profiles.py` selects an explicit profile. Ordinary
controls use common verified command maps, including model-specific source and
sound-mode enums. A profile can reuse the same map or omit a feature; known
read-only controls and app-derived models do not inherit setters.

| Model | Transaction policy | Audio/settings differences |
| --- | --- | --- |
| Poseidon D80 Boom | Standard | Ten-band Custom EQ, five Style curves, X-Upmix readback |
| Poseidon D80 | Standard | Same EQ/Style, no X-Upmix |
| Poseidon D70 | Standard | Verified basic writes, no proven Bluetooth wake |
| Poseidon D50 | Standard | Mode-table ACKs are selectors, not editable curves |
| Poseidon M60 | Standard | Custom ID 08; selector ACK, no EQ writes |
| Poseidon M100 | Standard | Tone and surround levels, X-Upmix echo; Custom read only |
| Poseidon M20 Pro | Standard | Volume ceiling 31, awake-only tone and post-wake retries, mute switch |
| Skywave F40 | Standard | Tone/surround/height, X-Upmix echo, Bluetooth playback, source-push mapping |
| Apollo S40 Pro | Guarded echo | V36/v1, full INFO curve, nine exact Style positions, legacy standby enum |
| Skywave X40 | Live readback | V18/common-v1, bounded relative volume; no absolute volume or generic writes |
| Aura A40, Aura A60 Pro | Read only | Observed state, no proven SETs |
| APK-only and unidentified | Read only | Never promote a capability flag or learned raw command to a setter |

The transaction strategies preserve the established confirmation policy:
- **Standard:** proven command mapping plus matching ACK or existing
  feature-specific readback. Write-only features require their confirmed echo.
- **Guarded echo:** check live protocol, firmware or proven wake abilities,
  power and current session; send exactly once and require the expected echo.
  Full curve writes require the selected profile, and Custom edits require a
  freshly confirmed one-band difference. Never fall back to standard writes.
- **Live readback:** a connected, matching firmware/transport session with a
  known fresh current value; send once and verify independent INFO. Only
  the specifically proven controls and bounded relative volume are allowed.

## Shared audio

All verified ten-band EQ models use the same validated curve codec and writer
in `audio.py` and `eq_style.py`. A profile supplies exact captured Style
presets. The D80 family retains scalar INFO plus confirmed active-profile
selection as fallback; Apollo requires the complete active INFO curve before
a passive read or edit. Selecting Style explicitly before a guarded preset
write is intentional. The common writer checks the returned full table.
Only Apollo's capture currently establishes its full INFO curve behavior on
hardware; D80 can decode the equivalent format if returned. Ordinary mode
tables on other models are not proof that gain edits are supported.

## Adding models and functionality

1. Capture the official app action, reply, firmware, protocol and transport.
   Use [the capture guide](BLE_CAPTURE.md); review and redact the evidence.
2. Reuse an existing wire mapping/transaction strategy only for confirmed
   matching behavior. Add a profile with explicit verified features, value
   ranges, enum differences and read paths. Keep unproven controls disabled.
3. Add a new reusable transaction adapter only if the confirmed behavior
   truly differs (for example a different ACK/readback or sequencing rule).
4. Write capture-based regression tests for correct frames, rejected values,
   stale/session-changed data, missing ACKs and unknown model write refusal.
   Retest physically with the contributor before promoting to stable.
5. Keep existing Home Assistant unique IDs and entity keys; change
   presentation only via the profile's supported features and options.

No new hardware capabilities or firmware compatibility are claimed by the
architecture refactor. The profiles are evidence boundaries, not guesses.
