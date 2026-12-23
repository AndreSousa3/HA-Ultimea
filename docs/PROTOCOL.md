# ULTIMEA BLE protocol notes

The original mappings were recovered from the official ULTIMEA Android application and validated against a physical Poseidon D80 Boom. Later model-specific evidence is documented separately below. The integration remains capability-driven; only explicitly supported model profiles expose verified setters.

## GATT

- Discovery service: `0000260a-0000-1000-8000-00805f9b34fb`
- Common service: `27758daa-bf3a-4ac6-bee5-6259ccb7c9b7`
- Common write: `27758d11-bf3a-4ac6-bee5-6259ccb7c9b7`
- Common notify: `27758d22-bf3a-4ac6-bee5-6259ccb7c9b7`
- Alternate app write: `27758d55-bf3a-4ac6-bee5-6259ccb7c9b7`
- Alternate app notify: `27758d66-bf3a-4ac6-bee5-6259ccb7c9b7`
- OTA service: `27758dff-bf3a-4ac6-bee5-6259ccb7c9b7`

OTA is intentionally not implemented.

## Frame

```text
AA LEN 00 GROUP CMD DATA... CHECKSUM   host -> soundbar
BB LEN 00 GROUP CMD DATA... CHECKSUM   soundbar -> host
```

Checksum for both directions:

```text
(0xAA + reserved + group + command + sum(data)) & 0xff
```

`LEN` is not included in the checksum. Notifications may contain stale padding after the declared frame length; parsers must honor `6 + LEN` rather than consuming the complete BLE notification buffer.

## Safe-code session `00:01`

The official app establishes a safe-code exchange before normal commands.

For one byte `b`:

```text
safe(b) = (MD5(bytes([b])).digest()[-1] + 5) & 0xff
```

APP request payload:

```text
[b, safe(b)]
```

Observed D80 firmware response:

```text
[b ^ 0xff, safe(b ^ 0xff)]
```

The integration validates the returned pair integrity. The first-byte complement relation is recorded diagnostically but is not required because static app analysis did not prove that the official app itself enforces that relation.

## Hardware-verified INFO group `0x01`

All are zero-payload queries.

| Function | Cmd | Response |
|---|---:|---|
| Protocol version | `01` | little-endian integer, captured `01 00` = 1.0 |
| Model | `02` | ASCII/NUL string |
| BLE MAC | `03` | 6 bytes |
| Serial | `04` | ASCII/NUL string |
| Firmware | `05` | little-endian integer |
| Source | `06` | eARC `00`, Optical `01`, Bluetooth `02`, AUX `03`, USB `04`, HDMI `05` |
| Volume | `07` | one-byte absolute volume |
| Sound mode | `08` | Movie `01`, Music `02`, Voice `03`, Sport `04`, Night `05`, Game `06`, Custom EQ `07` when active |
| Prompt sound | `0A` | None `00`, Low `01`, Medium `02`, High `03` |
| Screen timeout | `0C` | Never `00`, 5 s `01`, 30 s `02`, 60 s `03` |
| Power | `0D` | Off `00`, On `01` |
| Mute | `0E` | Muted `00`, unmuted `01` |
| Brightness | `0F` | configured brightness enum |
| Auto standby | `17` | current `uint16 LE` minutes + supported option list |
| X-Upmix | `18` | Off `00`, On `01` |

Responsive INFO commands `0B`, `10`, `11` and `12` remain unnamed and are not exposed as guessed entities.

## Hardware-verified CONTROL group `0x02`

| Function | Cmd | Data |
|---|---:|---|
| Device name | `01` | app-defined string payload |
| Source | `02` | Optical `01`, Bluetooth `02`, AUX `03`, USB `04`, HDMI `05`, eARC `10` |
| Volume | `03` | one-byte absolute volume |
| Sound mode / Custom curves | `04` | standard one-byte mode or 41-byte custom profile |
| Prompt sound | `06` | None `00`, Low `01`, Medium `02`, High `03` |
| Screen timeout | `08` | Never `00`, 5 s `01`, 30 s `02`, 60 s `03` |
| Power | `09` | Off `00`, On `01` |
| Mute | `0A` | Mute on `00`, mute off `01` |
| Display brightness | `0C` | Dim `01`, Low `02`, Medium `03`, Normal `04`, High `05` |
| Auto standby | `15` | two-byte little-endian minute count |
| X-Upmix | `16` | Off `00`, On `01` |

### X-Upmix ACK behavior

`02:16` changes the D80 state but does not provide a dependable same-command `02:16` echo. The verified implementation writes `02:16` and then reads authoritative `01:18` until the requested state is confirmed. Unrelated `02:0C` pushes may occur during this sequence and must not be treated as the X-Upmix ACK.

## Poseidon D70 capture-backed subset

Issue #4 provides third-party BLE captures for the Poseidon D70. These frames are
treated as model-specific evidence and do not modify the D80 enum globally.

Proven CONTROL frames:

| Semantic control | Command | Captured payload |
|---|---:|---:|
| Source: ARC | `02` | `00` |
| Source: Optical | `02` | `01` |
| Source: Bluetooth | `02` | `02` |
| Source: AUX | `02` | `03` |
| Source: USB | `02` | `04` |
| Volume | `03` | one-byte absolute value (`00`–`64` observed) |
| Mute on | `0A` | `00` |
| Mute off | `0A` | `01` |
| Power off only | `09` | `00` |

Examples supplied by the reporter:

```text
aa 01 00 02 03 64 13   volume 100
aa 01 00 02 03 00 af   volume 0
aa 01 00 02 03 0b ba   volume 11
aa 01 00 02 02 00 ae   ARC
aa 01 00 02 02 01 af   Optical
aa 01 00 02 02 03 b1   AUX
aa 01 00 02 02 02 b0   Bluetooth
aa 01 00 02 02 04 b2   USB
aa 01 00 02 0a 00 b6   Mute on
aa 01 00 02 0a 01 b7   Mute off
aa 01 00 02 09 00 b5   Power off
```

### Independently verified PCAP: `ultimad70_anon.zip`

The reporter also attached the ZIP directly in the conversation. The
PCAPNG was decoded locally, yielding **249 BLE packets, 139 valid AA/BB
ULTIMEA frames**, with the following direct evidence:

- `INFO 01:02` returns `Poseidon D70`.
- `INFO 01:05` replies `32 00` = **firmware V50**.
- `INFO 01:06` replies `00` = **ARC**. The D70's 17-byte
  `fetchAbilities` prefix confirms ARC, Bluetooth, AUX and USB,
  **no HDMI**; its INFO decoder is limited to those inputs.
- The app's `02:02` setters `00/01/02/03/04` all have matching
  `BB` control replies (ARC / Optical / Bluetooth / AUX / USB).
  An additional ARC push follows the USB reply.
- Mute `02:0A:00/01` and volume values `00/09/64` have
  matching `BB` replies.
- **Power off also has a matching ACK:**

```text
Packet 248 TX: aa 01 00 02 09 00 b5
Packet 249 RX: bb 01 00 02 09 00 b5
Elapsed TX to RX: 149.769 ms
```

This corrects the original mistaken assumption that D70 shutdown did
not acknowledge. The release `2026.10.10.1` used an optimistic,
one-way BLE write for this command; the fixed implementation awaits
`02:09:00` and marks the soundbar off **only after the matching ACK**.
If the GATT write fails, the expected reply never arrives or BLE
disconnects first, the error is propagated and the D70 is not falsely
marked off. Unlike D70, the separate D80 legacy disconnect policy
is preserved.

**No Bluetooth power on:** the hardware becomes unresponsive after
shutdown. Home Assistant offers `TURN_OFF` but not `TURN_ON`, and
direct power-on calls are rejected before Bluetooth I/O.

The capture also includes a 41-byte `INFO 01:08` response and
undocumented INFO requests; they are **not** evidence for safe D70
sound-mode, EQ, X-Upmix, standby or other writes, so those remain
disabled. The public test fixture `tests/fixtures/d70_pcap_evidence.json`
contains only the extracted protocol facts, without serial or addresses.
See [issue #4](https://github.com/Chreece/HA-Ultimea/issues/4).

## Poseidon M60 wire-verified profile

The Poseidon M60 was decoded from an official-app Android HCI snoop capture.
This is a distinct profile: it must not inherit the D80 Custom EQ/Style curve
semantics or the D70 source enum.

- `INFO 01:02` returns `Poseidon M60`.
- `INFO 01:04` returns a serial/firmware string (not retained in the public
  fixture).
- `00:00` returned the 26-byte ability bitmap
  `00 01 01 01 01 00 01 00 01 01 00 00 01 00 00 01 01 01 01 01 01 00 01 01 01 00`.
- Although `02:09 01` has a captured ACK and `01:0D` can report `01`, it did
  not provide reliable real-world wake behavior. Home Assistant deliberately
  exposes only `TURN_OFF`; direct Bluetooth power-on is rejected before I/O.

| Semantic control | SET | INFO state | Values proven on M60 |
|---|---:|---:|---|
| Power | `02:09` | `01:0D` | Off `00` exposed; `On 01` captured but unsupported |
| Volume | `02:03` | `01:07` | one-byte absolute (`0A`, `20` observed) |
| Mute | `02:0A` | `01:0E` | On `00`, Off `01` |
| Source | `02:02` | `01:06` | Optical `01`, Bluetooth `02`, USB `04`, eARC `10` |
| Sound mode | `02:04` | `01:08` | Movie `01`, Music `02`, Voice `03`, Sport `04`, Night `05`, Game `06`, Custom `08` |

Every captured SET above has a matching `BB` acknowledgement. There are only
four physical M60 inputs; AUX and HDMI are intentionally rejected by the
model decoder. Unlike D80, M60 INFO also uses `10` for eARC.

Selecting Custom with `02:04 08` returns a 41-byte payload containing the
profile ID and frequency table. It is evidence for selecting/decoding Custom,
not for D80-style editable EQ bands: no M60 full gain-curve write was
captured. The integration consequently exposes Custom as a media-player sound
mode only, without D80 Custom EQ number entities or Style actions.

Additional observed telemetry (`01:05`, `01:18`, `01:1B`, `01:1C`, `01:1F`)
is retained as undocumented and has no entity/control mapping. The sanitized
regression fixture is `tests/fixtures/poseidon_m60_diagnostic.json`; it has no
device address, identifier or serial number.

## Aura A40 V56 read-only evidence (issue #5)

A reporter's diagnostic confirms model `Aura A40`, firmware `V56`, protocol v1, common `8D11/8D22` transport, a valid heartbeat and state GET replies for power, mute, volume, source, sound mode, brightness, screen timeout and prompt sound. Its captured state was on, volume 13, Optical (INFO `01:06=01`) and Music (INFO `01:08=02`).

The 18-byte `fetchAbilities` payload was:

```text
00 01 01 00 00 00 01 01 01 00 00 00 01 00 00 01 01 00
```

The A40 has Optical, Bluetooth, AUX and USB inputs, with **no HDMI/ARC**. INFO source code `01` Optical is directly observed; `02` Bluetooth, `03` AUX and `04` USB are app-derived values consistent with the reported abilities and the published inputs. The A40 decoder does not fall back to generic HDMI/ARC codes. Firmware V56 is documented as improving 100-step volume control.

**No CONTROL/SET frame was supplied for the A40.** Therefore `aura_a40` is a read-only profile with zero verified writable features; model-specific D80/D70 SET payloads must not be inherited. A40 exposes read-only status sensors without making any unproven Bluetooth writes.

Sources: [issue #5](https://github.com/Chreece/HA-Ultimea/issues/5), [ULTIMEA A40 connections](https://support.ultimea.com/hc/en-us/articles/38299427461273-Multiple-Connection-Methods-for-the-Aura-A40-Soundbar), [ULTIMEA V56 update](https://support.ultimea.com/hc/en-us/articles/41571846052249-Aura-A40-APP-OTA-Upgrade-V56).

## Aura A60 Pro V57 read-only evidence (issue #40)

The reporter's standalone read-only probe identifies `Aura A60 Pro`, firmware
`V57`, protocol v1 and common `8D11/8D22` transport. It sent no CONTROL frame.
The sanitized values are retained in
`tests/fixtures/aura_a60_pro_v57_diagnostic.json`; no device address or serial
is included.

- Safe-code request `AA AD` and response `C4 C1` satisfy pair integrity but
  not the D80 complement relation. The existing runtime already accepts this.
- `INFO 01:06=10` was observed while the bar was on HDMI eARC. The
  `aura_a60_pro` profile maps only this observed INFO value to eARC. It does
  not assume that the remaining D80 CONTROL or INFO source enum applies.
- The nine state replies report power `01`, mute `01`, volume `2A`, source
  `10`, sound mode `01`, brightness `01`, screen timeout `02`, prompt sound
  `00`, and auto standby `0F 00 07 00 00 0F 00 1E 00 3C 00 A0 05 40 0B F0 00`.
- The standby payload contains current value 15 minutes, count **7**, and
  options **0, 15, 30, 60, 1440, 2880, 240** minutes. The initial zero is
  present in the bytes even though the issue's prose omits it.
- `fetchAbilities` returns the following **25 raw bytes**, retained verbatim:

```text
00 01 00 01 01 00 01 01 01 01 00 00 01 00 00 01 01 01 01 01 01 00 00 01 01
```

The app-derived capability labels remain diagnostic hints, not verified A60
Pro command mappings. In particular, tone/surround/X-Upmix flags do not prove
their INFO or SET commands. No writable features, source setters, Custom EQ
entities or Style actions are added. Volume status uses the raw level without
assuming a 100-step range.

Source: [issue #40](https://github.com/Chreece/HA-Ultimea/issues/40).

## Poseidon D50 (issue #43)

The [V34 official-app capture](https://github.com/Chreece/HA-Ultimea/issues/43#issuecomment-7042236279) records 164 ULTIMEA frames with matching control echoes. INFO 01:02 returns the app nickname instead of the model. The exact D50 Bluetooth advertisement (with optional BLE suffix), common 8D11/8D22 transport and protocol v1 identify this nickname-returning model; arbitrary nicknames alone do not enable the profile.

| Control | SET | INFO | Captured values |
|---|---|---|---|
| Power | `02:09` | `01:0D` | Off `00`, On `01`; reconnect and BLE wake demonstrated |
| Volume | `02:03` | `01:07` | Absolute values 5–15 explicitly written; maximum not established |
| Mute | `02:0A` | `01:0E` | On `00`, Off `01` |
| Source | `02:02` | `01:06` | ARC `00`, Optical `01`, Bluetooth `02`, AUX `03`, USB `04`; AUX readback observed |
| Sound mode | `02:04` | `01:08` | Movie `01`, Music `02`, Voice `03`, Sport `04`, Night `05`, Game `06`, Custom EQ `07`, Style `08` |

The D50 uses the D70 source enum; INFO mappings other than AUX still need confirmation. Custom EQ and Style selection return complete 41-byte frequency-table acknowledgements. These prove selection, not writable EQ gains or Style presets. Those controls, X-Upmix and unverified settings remain disabled. The conservative default volume ceiling of 15 is the highest explicit captured write, not a claim about hardware maximum; an explicit configured volume maximum is retained. The valid non-complement safe-code response is accepted. Dedicated HA profile introduced in beta 2026.12.13b1; integration hardware testing remains outstanding.

## Poseidon D80 (non-Boom, issue #44)

The [owner's report](https://github.com/Chreece/HA-Ultimea/issues/44#issuecomment-7601077968) confirms that the D80 Boom controls worked with their local non-Boom implementation except X-Upmix, which is not available. The separate `poseidon_d80` profile therefore inherits the D80 control mapping excluding X-Upmix and does not assign the Boom model number U2623. Cached X-Upmix capability is removed and direct X-Upmix writes are blocked. Official beta hardware confirmation and a firmware-specific patch/capture are still welcome.

## Poseidon M100 (issue #48)

The [original report](https://github.com/Chreece/HA-Ultimea/issues/48) establishes common 8D11/8D22 transport, protocol v1, exact model `Poseidon M100`, INFO `01:08` and CONTROL `02:04` sound-mode mapping. Movie `01`, Music `02` and Voice `03` have explicit official-app captures; Night `05` and Game `06` have live HA write/readback confirmation. The [beta test](https://github.com/Chreece/HA-Ultimea/issues/48#issuecomment-7682272251) confirms all five modes via an ESPHome Bluetooth proxy with keep_connected disabled. At that stage Sport `04` and other writes were still disabled. A three-second ACK timeout covers the reported 2.1–2.2 second echoes. The mode-linked `02:16` push does not establish an X-Upmix SET mapping.

Beta 2026.12.14b1 retains scalar sound-mode state across disconnects for profiles without editable EQ/Style, fixes idle teardown/request races, and requires a fresh matching mode INFO reply after a missed SET ACK. The [14b1 hardware retest](https://github.com/Chreece/HA-Ultimea/issues/48#issuecomment-7707949063) confirmed that mode state survives idle disconnect and six writes around the 15-second deadline succeeded without disconnect or missed-ACK errors. The sample is small, so the intermittent error is not proven eliminated. The M100 also stopped advertising in overnight deep standby and only reappeared when the TV woke it over eARC. Retain the BLE power-on prohibition.

The December 18 V18 [follow-up](https://github.com/Chreece/HA-Ultimea/issues/48) adds exact SET/echo pairs for Sport `04`, mute `02:0A 00/01` (muted/unmuted), volume `02:03` (8–12), Optical/Bluetooth/USB/eARC `02:02 01/02/04/10`, power off `02:09 00`, tone `02:18`, surround `02:19`, and X-Upmix `02:16 01/00` (also confirmed by INFO `01:18`). The ability block reports maximum volume 100. Mode and source writes may have delayed echoes; allow three seconds. The owner could not wake the device via BLE. A Custom EQ tab selection sends and echoes a full 41-byte profile-07 table with zero gains, so it is decoded as a read-only mode; sending that payload could reset custom gains. Do not select or edit Custom EQ until a labelled nonzero curve capture establishes the safe procedure. See the shared level format below and the sanitized `poseidon_m100_followup.json` fixture.

## Apollo S40 Pro (issue #45)

The [V36 tester report](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7707460938) confirms that the physical remote correctly updates the generic media player's volume, mute, source and sound mode attributes, including a reported state of volume 15, unmuted, Music, AUX. The dedicated read-only profile preserves the existing common decoder and adds raw volume, input and sound-mode status sensors for the already-probed features. No additional SET mapping, source enum or volume maximum has been inferred. The owner has offered to capture official-app commands. In the [December 16 report](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7762964266), volume and mode sensors were confirmed, but the input sensor was absent when the device started off. Preserve the four confirmed readable features in the Apollo profile across cached capability restoration and unsuccessful probes. Input state remains unknown until a valid report arrives. The mute binary sensor reflects the decoded mute bit. The owner subsequently confirmed all four sensors in 2026.12.16b1, with physical remote and soundbar button updates. The [December 19 V36 official-app capture](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7868861836) is now included as a sanitized [replay fixture](../tests/fixtures/apollo_s40_pro_v36_capture.txt). Protocol response is 01 00; firmware INFO 01:05 returns 24 00.

| Feature | Captured SET | Evidence / guard |
|---|---|---|
| Sound mode | 02:04 01 Movie, 02 Music, 03 Voice, 04 Sport, 05 Night, 06 Game | All six exact echoes. Night also pushes display 01 and volume 14 (hex); Movie restores display 02 and volume 0e. |
| Source | 02:02 00 ARC, 01 Optical, 02 Bluetooth, 03 AUX, 04 USB | Exact echo for each. ARC uses 00, not the general eARC SET 10. USB auto-reverted to AUX via a later push when no media attached. INFO 01:06=01 confirms Optical read. |
| Volume | 02:03 30,31,10,11,10,0f (hex) | Exact echoes, including step changes. Earlier captures reached raw 49; the later capture confirms the full 0–100 range including 64 hex (100). Relative steps read live volume first. |
| Brightness | 02:0c 00 Off, 01 Dim (app Lowest), 02 Low, 03 Medium, 04 Normal, 05 High | Exact echoes; INFO 01:0f=02. Off turns the display off, not the soundbar. Off is Apollo-specific; INFO 00 is decoded consistently with the SET, though a separate Off INFO reply was not captured. |
| Mute | 02:0a 00 mute, 01 unmute | Both exact echoes. Unmute also pushes the actual volume (0e); use that state instead of inventing a volume. |
| Power | 02:09 00 off, 01 on | Exact echoes. App reconnects after off and reads protocol/abilities before ON; wake requires BLE reachability plus the exact captured ability block. No untested long-standby guarantee. |

The Apollo dispatcher limits writes to the V36/v1 profile, checks live protocol and exact firmware while powered on (wake instead checks the captured abilities on the reachable link), requires fresh ON for settings, and accepts only exact acknowledged SETs. No state guess, cached-value acknowledgement or automatic retry/reconnect after sending. It retains all four previously confirmed read-only sensors. The [b2 hardware retest](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7869782183) confirms power off/on, absolute volume, AUX/USB/Bluetooth, all six modes and Low/Normal brightness in Home Assistant. Two subsequent labelled app captures establish [ARC, Optical and the additional display settings](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7870358989) and [mute/unmute](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7870530819), in the sanitized fixtures [remaining controls](../tests/fixtures/apollo_s40_pro_v36_remaining_controls.txt) and [mute](../tests/fixtures/apollo_s40_pro_v36_mute.txt). The [b3 hardware retest](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7872389247) confirms ARC/Optical, mute/unmute and all six display brightness choices in Home Assistant. Together the b2/b3 tests cover all five inputs, six modes, reachable BLE power on/off, the volume slider, mute/unmute and display brightness. The four observed sensors were confirmed earlier. Relative volume steps have capture/replay evidence; the explicit HA volume test was the absolute slider. Long-standby BLE wake remains unverified. The subsequent volume capture confirms the raw maximum.

In the [remote-only trace](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7871845393), the app establishes a connection on Bluetooth input with volume 5 and Music, then remains untouched. After the initial handshake the retained frames are unsolicited CONTROL notifications: volume 04 then 05, Music 02, and display brightness 03/04/05/01/02/03/04/05/01. Replay these as state changes, not outgoing commands; the existing handlers already support them. The export omitted nine valid non-allowlisted frames, so it cannot establish that the other buttons produce no BLE activity. No retained playback/track or BassMX SETs or identifiable state changes establish those controls yet. See the [remote fixture](../tests/fixtures/apollo_s40_pro_v36_remote.txt). The owner subsequently confirmed that the remote buttons **did** change playback (play/pause and previous/next) and BassMX despite no identifiable app messages in the exported trace. This is physical functionality, not a HA write test. In the [next report](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7874453598), the owner confirmed that audio was streaming from an iPhone, not the Android tablet running the app. The tablet log cannot establish AVRCP on that separate audio link. Its [omitted-frame summary](../tests/fixtures/apollo_s40_pro_v36_remote_summary.txt) retains the same 32 numeric frames and identifies all nine omitted frames within the first 1.346 seconds (safe-code, model/serial queries and one unanswered INFO 01:19 GET). None occur during the later remote button sequence. The summary contains only metadata for omitted frames, not their payloads. No additional BassMX or playback SETs are established. At that time the owner confirmed only the app's EQ presets; a later capture establishes writable Style (see below). The previously reported HA 40 / device 20 reflected the old guarded ceiling of 49: round(0.40 × 49) = 20. The verified 0–100 scale supersedes that ceiling.

### December 20 app configuration follow-up

The [labelled settings capture](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7884394360) supplies 60 numeric frames (15 other valid frames omitted) with explicit app action order. The [sanitized fixture](../tests/fixtures/apollo_s40_pro_v36_app_config.txt) reproduces the exact matching one-byte SET/echo pairs, and confirms two INFO reads.

| Setting | Captured wire mapping (hex) | Read evidence |
|---|---|---|
| Prompt sound (app “Invite tone”) | 02:06 00 None, 01 Low, 02 Medium, 03 High | INFO 01:0a=01 (Low) |
| Auto standby | **02:07** 00 Never, 01 15m, 02 30m, 03 60m, 04 24h, 05 48h, 06 4h | INFO 01:0b returns one-byte enum (captured 06 = 4h); never use D80's 01:17 / 02:15 uint16 scheme |
| Automatic screen off | 02:08 00 Never, 01 5s, 02 30s, 03 60s | INFO 01:0c=02 (30s) |

The V36/v1 exact-echo dispatcher, live firmware/protocol and fresh ON guards apply to all three settings. Standby uses the legacy one-byte enum exclusively on Apollo; 8h and 12h are not offered. In 2026.12.20b2/21b1 initial standby was unknown because only the SET echo was established. In 2026.12.21b2 the capture-backed INFO read is enabled for Apollo V36/common-v1, only after an awake power response. Only valid one-byte enum replies update the current selection; the reported value remains last observed until the next successful read or SET echo. No D80 fallback. The [December 20 HA retest](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7894621533) confirms every option of all three selectors works on the soundbar.

### December 21 volume and Style follow-up

The [December 20 report and captures](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7894621533) establish exactly matching app slider and bar display 0–100 (at a silent input), including 51, 79 and 100. The [numeric capture](../tests/fixtures/apollo_s40_pro_v36_volume_style.txt) and its [metadata version](../tests/fixtures/apollo_s40_pro_v36_volume_style_summary.txt) contain the same 60 retained frames. The 02:03 SET/echo sequence is raw decimal 0, 19, 21, 20, 51, 79, 100, 11, 11, 18; the initial INFO 01:07=10 confirms the starting value. Set default and ceiling to 100; explicit lower configured maximum remains honored. Review percentage automations because default 40% now maps to raw 40 instead of 20. No volume is changed on upgrade. The four original read-only status sensors are retained (including raw observed volume).

The owner selected Custom/Style, then moved the graph point in labelled order: right, Rock, top, Bass, left, Pop, bottom, Classic, center. The 02:04 08 one-byte selection returns a full 41-byte profile 08 curve; each subsequent 41-byte write has an exact full echo. The four corners and center match the D80 captured curves, and the four midpoint curves are independently captured for Apollo. A single Style preset select exposes precisely those nine points; select Style via the media player to retrieve the stored profile without resetting it. Selecting a preset from an ordinary mode first obtains the full Style response (as the app did); the curve write is allowed only with a valid current-session Style curve. The V36/v1 dispatcher checks live protocol, firmware, fresh ON and session; full preset writes require exact payload echoes, while selection requires a valid full curve reply. Historically, b1/b3 attempted to refresh an active Style curve only after a fresh mode-08 INFO response; never switch a different mode on passive refresh. See the b4 explicit-edit correction below. Curves are invalidated across BLE sessions. Do not interpolate a Style graph or enable BassMX or playback SETs. Custom EQ (profile 07) was not enabled in b1/b2; the subsequent labelled capture establishes that separate mode below.

The [settings metadata re-export](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7891098413) identified 01:0b messages at 12.451 and 12.481 s (lengths 0 and 1), between prompt sound and firmware queries. The [December 21 re-export](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7910894985), now available in the [sanitized readback fixture](../tests/fixtures/apollo_s40_pro_v36_app_config_readback.txt), retains 62 numeric frames (13 omitted) and proves the exact zero-payload GET `aa 00 00 01 0b b6` and BAR→APP response `bb 01 00 01 0b 06 bc`. The app sequence began at 4h and ended at 4h, with the final SET 02:07=06/echo, so the GET value uses the same legacy enum. Decode exactly one byte 0–6 using the existing minute mapping; reject all other lengths/values and never decode INFO 01:17 on Apollo. In b2, probe and refresh with the model-specific GET only after confirmed power-on for V36/common-v1, including startup/reconnect and HA wake; a detected physical power-on push schedules one read on the still-connected peer. No extra polling, automatic setter or wake-on-read. If a valid read is unavailable, the initial value stays unknown or retains the last valid observation. Other models keep their existing GETs.

The [December 21 b1 hardware retest](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7910894985) confirms the 0–100 HA slider value matches the physical display exactly, the Style preset selector works, and the per-frequency Style sensors update when a preset is selected. The owner also confirmed that automatic standby remained unknown at startup even after waiting several minutes in b1, because the GET had not yet been enabled. The re-export establishes the required readback (above). The [b2 hardware retest](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7913423570) confirmed 4h after HA reload while on, a successful change to 60m, unknown after a reload while off, and 60m automatically after waking. No new standby evidence required.

### December 21 Custom EQ follow-up

The [labelled Custom EQ capture and app report](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7913423570) confirms all ten frequency labels (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000 Hz) and −6 to +6 dB limits. The [sanitized fixture](../tests/fixtures/apollo_s40_pro_v36_custom_eq.txt) contains 72 numeric frames and six metadata-only omissions. Protocol v1, firmware V36 and the common ability block match the earlier reports. The separate Style selection 02:04=08 returns a valid non-flat 41-byte table; Custom EQ selection 02:04=07 returns the complete stored flat profile-07 table. The 25 full profile-07 writes each receive exact 41-byte echoes: progressive negative/positive band adjustments (including −1 dB at 4 kHz), all-zero resets, then the saved flat/low/high curves. Each frequency/gain pair is four bytes (uint16 LE Hz, int16 LE tenths of a dB), with captured gains −60, −10, 0 and +60.

Enable the existing ten HA Custom EQ number entities with 1 dB steps within the contributor-confirmed range, only for Apollo V36/common-v1. Select Custom EQ explicitly before editing; refresh only after confirmed live mode 07. The same guarded dispatcher verifies live protocol, firmware, powered-on state and BLE session. Before each band edit retrieve the complete active curve, preserve the other nine gains, and require an exact full-payload echo on the same connection. No blind write from a cached curve or automatic mode activation on edit. Wrong profiles, malformed lengths/frequencies, out-of-range edits and stale session snapshots are rejected; sliders are unavailable until a valid current Custom EQ curve is observed, and are separate from read-only Style sensors. No separate app account is needed for HA BLE commands; named cloud presets and arbitrary Style interpolation are not implemented. Hardware retest of Custom EQ selection, one-band adjustment and active-curve persistence requested.

The [b3 retest](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7916578972) confirms both media-player selectors display raw 07/08 correctly and enable the appropriate entities, but every EQ slider and the Style preset change fails at the scalar INFO-mode validation. The retained app traces establish the full 02:04 selector response and full-table echo; they do not establish that INFO 01:08 returns 07/08 after selection. The actual discrepant INFO payload is not yet known. In b4 explicit edits use the app's proven sequence instead: selecting a Style preset explicitly selects 08, validates a complete 08 response, and sends the captured preset with exact echo; a Custom EQ band edit requires a valid current-session 07 curve, reselects 07 to retrieve the latest complete curve, then edits only one gain and requires the exact full echo. Neither explicit edit depends on scalar INFO 01:08. A known mode push, power-off or lost session invalidates curve evidence; Custom EQ must be selected again if unavailable. All existing live identity, power, session and full-table validation remains. Passive startup/reload still requires matching scalar INFO before selecting an advanced profile and must not automatically change the sound mode. If an advanced profile is not recovered after reload, the raw INFO reply remains a useful next piece of evidence. A simulated regression covers ordinary/malformed scalar replies with successful full-profile replies, without claiming their exact values were observed on hardware. Hardware confirmation of b4 remains required at that stage.

### December 21 b4 live INFO readback

The [b4 hardware test](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7925684239) confirms Rock → Bass → Classic, and Custom EQ 1 kHz from +6 to +5 dB and 2 kHz from +6 to +3 dB without changing other bands. Both curves survive reload on the soundbar, but HA reported unknown because its refresh accepted only a single byte. The contributor supplied the exact 41-byte INFO 01:08 response payloads (not inferred SET echoes), retained in [the sanitized fixture](../tests/fixtures/apollo_s40_pro_v36_profile_info.txt): profile 08 matches the captured Classic curve (0, 0, 0, 35, 35, 35, 0, −20, −25, −25 tenths dB); profile 07 contains (60, 60, 60, 60, 60, 50, 30, 60, 60, 60). Style diagnostic sensors are intentionally unavailable in Custom EQ, whose sliders report its active gains.

In b5 decode full INFO 01:08 tables using the same profile/length/frequency/signed-gain validation as the existing D80 02:04 curve parser. Apply only on an awake, authenticated common connection with a model-verified EQ or Style capability (Apollo also requires V36/v1). The active mode and its curve can now be read on startup, reload, reconnect and wake without a mode-select SET. A Custom EQ band edit reads the active full INFO table, checks profile and session, changes one gain and requires an exact write echo; no intervening selector is needed. A confirmed ordinary mode, lost session or power-off invalidates the curve. Apollo never activates a profile on a scalar/malformed read. Preserve the established D80 scalar-mode/selector fallback; accept a full INFO table if returned by either verified D80 model, without claiming their firmware has been hardware-confirmed to send it. Do not extend advanced audio to unverified models. The [December 22 upstream b6 hardware retest](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7960554763) confirms Style Classic → Rock and ten distinct Custom EQ band edits. In both modes, the selected mode and Style preset or all ten slider values restored after reloading while on, and after powering off, reloading and waking. No additional readback workaround is warranted. Individual gain values were not supplied in that report; the regression scenario uses synthetic distinct gains, not a purported capture.

The owner also confirmed remote BassMX shows BS 0, BS ±1, BS ±2, etc.; endpoints and BLE mapping remain unproven.

### Remaining Apollo controls: investigation

The [U3301 manufacturer manual](https://support.ultimea.com/hc/en-us/articles/39153728679705-Apollo-S40-Pro-User-Manual) describes media keys for BT and USB, as well as BassMAX. The [manual copy](https://images.thdstatic.com/catalog/pdfImages/81/81ca9cd1-f1af-4d8e-b75a-949446ca00c9.pdf#page=5) lists a seven-level bass range (−3 to +3); the owner confirmed the BS display format; endpoints and equivalence to the app's graph still need confirmation. Do not equate BassMX with the F40/M100 multi-channel tone command or assume any specific BLE value from the printed range.

| Function | What we know | Next discriminating evidence |
|---|---|---|
| Play/Pause, Previous/Next (BT) | Owner confirmed remote operation; no identifiable retained ATT messages. The extractor reads fixed ATT CID 0004, not the Classic Bluetooth audio/control link. The bar may send AVRCP pass-through commands to the audio source. | Reuse the original raw capture *if it was made on the actual Bluetooth music source*, inspect AVRCP operation/press/release and response fields. If music came from a different device, capture on that source instead. AVRCP confirms source control, not an incoming BLE SET on the bar. |
| Play/Pause, Previous/Next (USB) | Manual documents USB media controls. Not tested on the owner's V36 unit. | Optional labelled observation and app SET/reply if the app exposes media buttons with a USB device attached. No USB media control assumed. |
| BassMX | Owner confirmed audible adjustment and BS signed display levels; no identifiable retained ATT response. Could be local DSP/IR handling only. | No repeat of the old trace needed. Compare whether remote BassMX changes the graph or any observed state; do not assume equivalence. An optional disconnected advertising comparison can establish only observable state. |
| Volume range | App display, bar display, wire and b1 HA retest confirm 0–100. | Confirmed; no repeat test needed. |
| App settings | All options and standby readback confirmed in HA b2, including reload and wake. | Confirmed; no further test needed. |
| Style graph / Custom EQ | Both Style preset edits and independent Custom EQ edits confirmed on hardware in b4; full INFO 01:08 response now proven. | Confirmed on upstream b6: Rock and all ten distinct Custom EQ gains restore after reload while on and after off-state reload followed by wake. No account needed in HA. |

For BT media control, [AVRCP's controller/target roles (Bluetooth SIG)](https://files.bluetooth.com/wp-content/uploads/dlm_uploads/2024/10/AVRCP_v1.6.3.pdf#page=17) explain the likely separate route. The F40 fixture demonstrates the distinct evidence required for a soundbar BLE setter: an app-to-bar playback SET followed by the bar's outgoing AVRCP operation on the phone link. Apollo's remote presses alone cannot establish that it accepts F40's playback command. Do not probe arbitrary commands or enable speculative setters. If the audio source is already integrated in Home Assistant, its own media-player controls can be used separately from the ULTIMEA soundbar.

See the [targeted capture guide](BLE_CAPTURE.md#c-check-bluetooth-audio-playback-commands-and-omitted-frames) for an offline, metadata-only re-export and an AVRCP filter. The earlier b2/b3 Apollo controls and all three configuration selectors are hardware-confirmed at the feature level; b1 also confirms Style preset selection, frequency sensor updates and revised absolute volume mapping. Remaining optional unimplemented features do not invalidate the earlier confirmations.

## Poseidon M20 Pro (issue #46)

The [V17 diagnostic](https://github.com/Chreece/HA-Ultimea/issues/46#issuecomment-7708613427) establishes common 8D11/8D22 transport, protocol v1, nine readable features, raw volume 4, optical (raw 1), unmuted and power off, with no verified writes. The physical remote reportedly produces no incoming GATT notifications while the proxy connection is open (reported RSSI around -83 to -86 dBm). The initial dedicated profile left all writes disabled and added visible raw-volume/input/sound-mode status sensors, and refreshed only probed core INFO states (power, mute, volume, source, mode) at the configured heartbeat interval on a persistent existing common-v1 connection. It skips busy/disconnected/on-demand sessions, does not run before HA startup or wake a device, and does not change polling for other models. The diagnostics expose poll attempts and the last success/error. The [December 15 retest](https://github.com/Chreece/HA-Ultimea/issues/46#issuecomment-7742647038) confirmed volume, Movie/Music and Optical/AUX/USB/Bluetooth status updates within 1–3 seconds. This does not isolate whether unsolicited notifications or the fallback delivered each update, so retain the fallback. The December 18 [V17 app capture](https://github.com/Chreece/HA-Ultimea/issues/46) establishes matching SET/echo pairs for power on/off (`02:09 01/00`), volume 14 (`02:03 0E`), Bluetooth/AUX/USB/Optical (`02:02 02/03/04/01`), Music/Voice/Sport/Game/Night/Movie (`02:04 02/03/04/06/05/01`), and three signed tone values (`02:18`). The `max_volume_range` capability field is 31; the owner's subsequent app check confirms the full 0–31 range. The first capture established an unmuted INFO response, but no mute write. Keep the existing status entities and fallback. Power-on is possible only when the bar is reachable over BLE. Tone labels follow the F40's confirmed ordering, now confirmed in the M20 Pro app; the third slot changes independently from 10 to 20 in the capture (`0a d8 0a` → `0a d8 14`). Sanitized evidence: `poseidon_m20_pro_followup.json`.

The [December 18 M20 Pro mute capture](https://github.com/Chreece/HA-Ultimea/issues/46#issuecomment-7851568348) gives official-app SET frames `aa0100020a00b6` (mute) and `aa0100020a01b7` (unmute). These match the common-v1 orientation; no reply frames were supplied. Enable the media-player mute control while retaining its read-only sensor. Require an exact echo or independently matching fresh INFO 01:0E; a stale cached state or malformed readback cannot confirm a missing echo. Do not send the unrelated group-04 follow-up. Sanitized SET-only fixture: `poseidon_m20_pro_v17_mute.json`. The [owner's b2 report](https://github.com/Chreece/HA-Ultimea/issues/46#issuecomment-7851639598) says everything tested works smoothly, but does not individually measure the volume maximum or name the three tone sliders. The [December 20 follow-up](https://github.com/Chreece/HA-Ultimea/issues/46#issuecomment-7883296398) confirms the 0–31 volume scale and Bass/Midrange/Treble labels with a −6 to +6 range. Enforce 31 as the write ceiling and cap legacy higher media-player scales; retain any smaller explicit limit. The contributor could not find a writable mute control in b3 (the observed mute binary sensor is intentionally read-only). Provide an explicit M20 Pro Mute switch using the same existing capture-backed media-player SET path, with no optimistic state update; the switch and sensor should reflect the actual report. The HA service `media_player.volume_mute` also remains supported. The [b2 hardware retest](https://github.com/Chreece/HA-Ultimea/issues/46#issuecomment-7885860636) confirms the dedicated mute switch works as expected.

The same report says HA tone sliders are unusable immediately after power off/on until BassMX is pressed on the physical remote. Power-off intentionally clears old tone levels, so one early failed/invalid INFO 01:1B read can leave the sliders unavailable. On M20 Pro after HA power-on, keep the same existing BLE link briefly and retry the previously captured INFO 01:1B read at bounded intervals if powered on and current tone levels are missing. On persistent common-v1 connections, the observed-state poll also requests missing tone levels after fresh ON confirmation, including after a remote wake. Skip while off, stop once the known-format reply is valid, never synthesize default/cached levels and never send a speculative BassMX SET. If the device genuinely requires the remote button to activate tone, the readback retries may not resolve it; fresh before/after diagnostics or a short official-app read sequence is needed. The same b2 hardware retest confirms EQ sliders work directly and after power off/on, without needing BassMX. No additional workaround or capture is needed for this resolved behavior.

## Skywave F40 (issue #47)

The [reporter's Android HCI capture](https://github.com/Chreece/HA-Ultimea/issues/47#issuecomment-7710352252) and initial diagnostic establish V125, common 8D11/8D22 transport, protocol v1 and 26 capability bytes. Offline extraction retained 93 numeric protocol frames; 42 valid but non-allowlisted frames were omitted. The public sanitized fixture `tests/fixtures/skywave_f40_v125_capture.json` contains no device addresses, serials, names or authentication pairs.

| Control | SET | INFO | Evidence |
| --- | --- | --- | --- |
| Volume | `02:03` | `01:07` | Absolute writes 39–49, matching echoes; initial read 50 |
| Mute | `02:0A` | `01:0E` | Both 00 and 01 written and echoed |
| Sound mode | `02:04` | `01:08` | 02, 03, 04, 05, 06 written and echoed; Movie 01 read only |
| X-Upmix candidate | `02:16` | `01:18` | Initial GET 01, SET 00 and 01 both echoed; capability index 24 set |

The [second V125 capture and owner report](https://github.com/Chreece/HA-Ultimea/issues/47#issuecomment-7715798087) confirm the first five modes, volume (maximum 100), mute and X-Upmix. The F40 uses an exact X-Upmix echo with fresh INFO fallback. The follow-up adds the following evidence.

| Function | CONTROL | Response |
| --- | --- | --- |
| Movie | `02:04 01` | Exact echo after unrelated tone updates |
| Input | `02:02` with eARC 10, Optical 01, Bluetooth 02 or USB 04 | Exact echo, then eARC reports 00. Only send 10 for eARC. |
| Power off | `02:09 00` | Exact echo before disconnect. Never assume success on link loss. |
| Bluetooth Play / Pause | `02:17 01` / `02:17 02` | AVRCP 44 / 46, then `02:17 02 01` / `02:17 02 02` |
| Bluetooth Next | `02:17 03` | AVRCP 4B twice across two distinct requests. No BLE acknowledgement or retry. |

The [December 15 retest](https://github.com/Chreece/HA-Ultimea/issues/47#issuecomment-7744083061) confirms Play, Pause and Next in Home Assistant. At that stage BLE wake, Previous Track and USB playback were unverified. The three signed values in 02:18 and individual 02:19 and 02:1A writes were echoed. The owner subsequently confirmed the precise action order Bass → Midrange → Treble → Surround → Up-firing (issue #47). All five sliders are now exposed in the beta. The sanitized `skywave_f40_followup.json` fixture retains the numeric frames.

The [December 18 hardware report and labelled capture](https://github.com/Chreece/HA-Ultimea/issues/47#issuecomment-7838179057) confirmed all five sliders in Home Assistant and supplied two rounds of Previous/Play-Pause/Next actions. The capture identifies V125 and Bluetooth input (`01:06 02`). Six `02:17 04` requests each cause AVRCP Backward (operation 4C press, CC release) and matching phone responses. The bar sends no BLE acknowledgement for Previous, just like Next. Send exactly once only after a fresh Bluetooth source read on the same connection; never retry the skip or infer the playing state from it. Expose Home Assistant Previous Track only for F40 on Bluetooth. USB playback and BLE wake remain unverified. Sanitized numeric BLE and AVRCP frames: `tests/fixtures/skywave_f40_v125_previous_track.json`.

## Shared signed audio levels (F40, M100, M20 Pro)

| Level | INFO | CONTROL | User range | Supported profiles |
| --- | --- | --- | --- | --- |
| Bass / Midrange / Treble | `01:1B` | `02:18` | −6 to +6 | F40, M100, M20 Pro |
| Surround | `01:1C` | `02:19` | −6 to +6 | F40, M100 |
| Up-firing | `01:1D` | `02:1A` | −3 to +3 | F40 |

INFO returns one three-byte (signed minimum, scale 10, maximum) metadata triplet per channel, then one signed value per channel. A user level of −6 is wire byte C4 (−60); +6 is 3C (+60). Height uses E2 (−30) and 1E (+30). The F40 labelled endpoint capture confirms the scale and order. The M100 and M20 Pro have identical three-channel metadata and echoed writes; the three labels are provisional on those two models until individually checked.

The integration validates metadata, length, range and quantization. It reads current levels before each write, serializes level operations with sound-mode operations, preserves unchanged sibling channels, and requires an exact echo or matching fresh INFO readback. It never writes a guessed zero or enables levels based only on capability flags. Sliders report unknown until valid data arrives and are unavailable when the bar is off. Last-observed scalar levels may be displayed across an idle disconnect, but are never used as the basis for a subsequent write.

## Skywave X40 (issue #54)

The [V18 diagnostic](https://github.com/Chreece/HA-Ultimea/issues/54) identifies common transport, protocol v1, successful read-only state: on, volume 11, unmuted, Movie, raw source 16. A dedicated profile retains the confirmed reads and displayed status entities; the owner also reported brightness, screen timeout, prompt sound and standby reads.

The [December 18 labelled remote observations](https://github.com/Chreece/HA-Ultimea/issues/54#issuecomment-7835391014) and [TeddyZee's fork](https://github.com/TeddyZee/HA-Ultimea/commit/0b687de69a448d5b5c2ed5393592d2c68c07b103) confirm the following **read/push** mappings. Thanks to TeddyZee for providing upstream-compatible evidence and experimental code.

| Observed input (INFO 01:06 / CONTROL push 02:02) | Code |
| --- | --- |
| eARC/ARC | 10 |
| HDMI IN | 05 |
| Optical | 01 |
| USB | 04 |
| Bluetooth | 02 |

| Observed mode (INFO 01:08 / CONTROL push 02:04) | Code |
| --- | --- |
| Cinema/Movie | 01 |
| Music | 02 |
| Voice | 03 |
| Standard | 04 |
| Night | 05 |
| Game | 06 |

These codes are hexadecimal. Crucially, X40 mode 04 means Standard, not Sport. Unknown input/mode codes clear the decoded value rather than preserving a stale label. The generic maps on other models are unchanged. The remote-cycle fixture in `tests/fixtures/skywave_x40_v18_remote_cycle.json` records the labelled reads/pushes, not an outgoing app capture.

The [December 18 live fork report](https://github.com/Chreece/HA-Ultimea/issues/54#issuecomment-7848175264) confirms 17 before/after INFO-checked transactions on exact U4124 X40 V18 common 8D11/8D22 protocol v1. This is the owner's report of real HA service calls and the installed guarded dispatcher, **not an independent raw BLE capture** or a test of the upstream beta. The fixture `skywave_x40_v18_live_readback.json` records those reported states without inventing packets.

| Control | SET / INFO | Verified transitions |
| --- | --- | --- |
| Relative volume | 02:03 / 01:07 | 0A → 0B → 0A → 09 → 0A |
| Input | 02:02 / 01:06 | 10 → 05 → 01 → 04 → 02 → 10 |
| Mode | 02:04 / 01:08 | 01 → 02 → 03 → 06 → 05 → 04 → 01 |
| Power | 02:09 / 01:0D | 01 → 00 → 01 on the same live connection |

Only the dedicated X40 dispatcher authorizes those controls; generic write maps remain disabled. Restrict to exact model/firmware, common transport, protocol v1, live connection and known power state. All nonpower writes freshly confirm awake state. Read the actual current value, serialize all X40 SETs, send a single write on the checked peer, and require matching fresh INFO on that same session even if an echo arrives. Do not retry SET or reconnect to write. A fresh matching no-op needs no SET. Power-on works only while BLE remains connected; two transient post-power state-query timeouts were reported, so refresh after a successful wake without claiming long-standby recovery.

**Bounded relative volume:** four direct live steps 9–11 are confirmed. The owner previously used levels up to 20 without full before/after traces, and Night mode lowered volume to 6 while Standard restored 10. Permit one-step downward changes within raw 0–20 and upward changes only up to 11, always using actual fresh INFO and exact readback. The extended lower range and downward steps outside 9–11 need upstream hardware testing. These are control bounds, not a measured maximum. Never adopt the fork's unmeasured 100 ceiling or expose an absolute volume setter. Refresh volume after a mode change without writing the previous volume back. With no explicit maximum, report raw volume alone. Use a persistent BLE connection. Diagnostics and the capability sensor report the live controls separately from generic verified setters.

The [December 23 upstream b6 report](https://github.com/Chreece/HA-Ultimea/issues/54#issuecomment-7981794846) confirms six service calls on U4124 V18, common-v1, Home Assistant 2026.12.3, exact commit e3ea4ce: source 10 → 05 → 10, mode 01 → 02 → 01, and volume 0A → 09 → 0A (hex). Integration diagnostics immediately read back every target, remained connected, and reported no ULTIMEA warnings/errors. A second BLE device continued to report without failed connections. This is a hardware service/readback report, not an independent raw capture; no power, mute, maximum or extended-bound volume test was performed. The sanitized upstream fixture records only the reported states and the offline regression checks the existing same-session fresh INFO path.

**Mute remains read-only.** Two further fork calls appeared to succeed, but the reporter explicitly identified potential contradictory INFO versus CONTROL decoding and no-op behavior. CONTROL mute 00/unmute 01 was observed; do not infer INFO semantics or authorize mute SET until the raw before/SET/after result is available. EQ, tone, X-Upmix and speaker-level writes also remain disabled pending evidence.


## Runtime synchronization

The first full identity/capability/state refresh runs after Home Assistant startup; reloads refresh immediately when HA is running. Home Assistant's shared Bluetooth manager selects a local adapter or connectable proxy. The integration does not control global Bluetooth scanning. Each new BLE session authenticates before dependent requests. An idle timer releases on-demand connections only after active requests finish; cached scalar modes cannot verify an unacknowledged write. Editable D80 EQ/Style curves remain session-bound, and background curve reads require fresh current-mode confirmation rather than activating a remembered profile. Unknown capability flags and unsupported model commands do not enable writes.

## Custom EQ and Custom Style

`02:04` is overloaded for standard sound modes and the D80 custom sound profiles.

A full custom profile is exactly 41 bytes:

```text
profile:u8 + 10 * (frequency_hz:uint16_le + gain_tenths_db:int16_le)
```

Frequencies:

```text
31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000 Hz
```

Gain range captured from the app is `-60..+60` tenths dB = `-6..+6 dB`.

- Profile `0x07` = **Custom Equalizer**. A one-byte `02:04 07` request returns the stored 41-byte profile, and full writes are echoed exactly by the D80. This is exposed by the integration.
- Profile `0x08` = **Custom Style** (the app's XY Style pad). Selection `02:04 08` returns the stored complete curve. The labelled later capture proves Bass/Rock/Pop/Classical corner writes and the flat Reset; see [D80_STYLE.md](D80_STYLE.md). Actions are exposed without pretending a preset survived reconnect. D80's background profile read uses a fresh matching scalar mode and selector when that is what the firmware returns. Since b5, validated full INFO 01:08 tables (hardware-confirmed on Apollo V36) are decoded directly by the same shared parser for verified EQ/Style-capable models, with no selector. No advanced capability is inferred from this on other devices.

## Capability block `00:00`

`fetchAbilities` returns a prefix of the app's `DHa` capability structure. The D80 capture contains 18 fields:

```text
0  hasLed
1  hasBass
2  hasSurround
3  haseARC
4  hasARC
5  hasHDMI
6  hasBluetooth
7  hasAux
8  hasUSB
9  hasDolbyAtmos
10 hasDolbyVision
11 hasBurnSN
12 hasOTA
13 chipCode
14 hasSingleLed
15 hasDisplayScreen
16 offStateBoot
17 hasCustomStandbyTime
```

The integration keeps the raw bytes and also exposes the recovered semantic names in the diagnostic Capabilities sensor. Missing later fields are omitted rather than interpreted as false.

## Intentionally not exposed

- Bass / Mid / Treble
- Surround level
- Incoming HDMI/eARC codec/format
- Firmware OTA
- Unknown INFO `0B/10/11/12`

These remain unimplemented because the D80 BLE state/control path has not been proven sufficiently to create reliable Home Assistant entities.
