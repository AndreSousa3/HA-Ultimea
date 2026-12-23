# Changelog

All notable changes to this project are documented here.

The project uses calendar versioning for public releases: `YYYY.MM.DD` with patch suffixes when needed.

## 2026.12.23

Stable release incorporating the November–December beta series since 2026.10.10.2. Existing entities and configuration entries are retained; no re-pairing is required. The underlying control logic is unchanged from 2026.12.21b6.

### New and improved device support

- **Apollo S40 Pro (V36, #45):** reachable BLE power, volume, mute, five inputs, six standard modes, display/prompt/standby settings, nine Style presets and ten independent Custom EQ bands. @Diablec [confirmed on b6](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7960554763) that Rock and all ten individually edited EQ bands restore after reload while on and after a reload while off followed by wake. The active curve is read directly without changing modes. No account needed; cloud preset storage, BassMX and playback SETs remain unsupported.
- **Skywave X40 (V18, #54):** @TeddyZee [confirmed six normal live actions on exact upstream b6](https://github.com/Chreece/HA-Ultimea/issues/54#issuecomment-7981794846): eARC/HDMI IN both directions, Movie/Music both directions and volume down/up (10→9→10). BLE stayed connected; no ULTIMEA errors/warnings were reported. Five inputs, six modes including Standard, live-session power, and bounded relative volume remain scoped to common-v1 V18. Power and extended volume bounds were not retested on upstream b6; mute is read-only and no absolute slider is enabled.
- **Poseidon M20 Pro (#46):** dedicated profile, 0–31 volume, four inputs, six modes, three tone controls and Mute switch. @riesemann confirmed the mute switch and EQ availability after power cycling. **Skywave F40 (#47):** power off, volume/mute/input/mode controls, X-Upmix, five audio sliders, and Bluetooth Play/Pause/Next/Previous. @rpi4aosp14-create confirmed all five sliders; Previous Track is capture-backed but still needs explicit HA confirmation.
- **Poseidon M100 (#48):** six modes, power off, volume/mute, four inputs, X-Upmix, tone/surround, retained scalar state and improved idle connection handling. @ReplicaObscura confirmed the original five modes and reconnect fixes; additional controls are capture-backed and await HA confirmation. BLE wake stays disabled.
- **Poseidon D80 (non-Boom, #44):** dedicated D80 profile without X-Upmix, based on @knielsen1967's local hardware tests; upstream regression feedback still welcome. **Poseidon D50 (#43):** capture-backed basic controls and advanced mode selection (not curve editing), with a conservative default raw volume limit of 15. **Poseidon M60:** capture-backed basic controls. D50 and M60 require further HA hardware feedback. **Aura A60 Pro (#40):** dedicated read-only status, based on @joaovorocha's V57 diagnostics.
- The common protocol registry, signed-level and EQ/Style operations and guarded transaction adapters now replace model-name branching without expanding verified capabilities. Unknown models remain read-only. The shared D80 full-curve INFO path retains the established scalar fallback; the new full-curve reply was hardware-confirmed on Apollo, not on D80.

### Localization and validation

- Add complete French localization contributed by @Diablec ([#45](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7960554763)); preserve Home Assistant's `{frequency}` placeholders and polish a few labels. Check all translation keys and placeholders against the English strings.
- Add simulated regression scenarios for the reported upstream X40 service calls and Apollo ten-band/Style reload and wake restoration. No raw packets or unreported gain values are attributed to contributors.

### Before updating

- **Review volume automations.** Apollo V36 and F40 defaults changed from 49 to 100. A percentage such as 40% may now send raw 40 instead of raw 20. Explicit lower limits are retained; set the maximum to 49 to keep the previous mapping. M20 Pro limits are capped at its confirmed hardware maximum of 31. Updating itself sends no volume command.
- Hardware confirmations above are specific to the tested models/firmware and scenarios. Some features remain capture-backed or experimental; see the support table and open issues. Keep Bluetooth connected for X40; never assume BLE wake after deep standby or an unverified maximum volume.

### Contributors

Thanks to @Diablec (Apollo S40 Pro and French translation), @TeddyZee (X40 fork, mappings and upstream live tests), @riesemann (M20 Pro), @rpi4aosp14-create (F40), @ReplicaObscura (M100), @knielsen1967 (non-Boom D80), @jsamonas (D50 reports) and @joaovorocha (A60 Pro diagnostics), and to everyone who reported problems, shared captures and helped test the integration.

## 2026.12.21b6

- **Shared protocol architecture:** central model registry, declarative feature/transaction policies, shared signed-level and EQ/Style operations, and reusable guarded-echo and live-readback adapters. Existing registered models reuse the same implementation; retain each capture-backed capability, enum, preset list, limit, transport/session guard and confirmation policy.
- Remove model-identity branching from the runtime and entity platforms; preserve existing Home Assistant entities and option IDs. Unknown and read-only profiles remain unable to write. Verify ordinary command IDs against the mapped feature and confirm full EQ/Style writes in the same Bluetooth session.
- Add architecture and contributor guidance, profile/adapter reuse tests and shared D80 curve tests. No new hardware feature or firmware support; physical regression testing requested before the next stable release.

## 2026.12.21b5

- **Apollo S40 Pro (#45):** the contributor confirmed Style Rock/Bass/Classic and independent Custom EQ band edits in b4. The new HA debug logs prove that INFO 01:08 returns the complete active 41-byte table for both modes. Decode and publish the reported profile and all ten gains directly at startup/reload/reconnect/wake, without selecting or resetting the profile. Read the current Custom EQ table before writing a single changed gain; preserve all other bands and existing live V36/v1/power/session/full-echo guards. Style diagnostics are intentionally unavailable in Custom EQ.
- Share validated full INFO curve decoding with verified EQ/Style-capable D80 Boom and D80; retain their existing scalar-mode/selector fallback. No new controls or inferred readback capability for other models. The full INFO format is hardware-confirmed on Apollo, not yet independently confirmed on D80. Regression fixtures contain the two exact contributor payloads. Hardware reload/wake retest requested. Thanks @Diablec!

## 2026.12.21b4

- **Apollo S40 Pro (#45):** fix b3's rejected Custom EQ band and Style preset writes after successful profile selection. The captured 02:04 full profile reply, not the unverified scalar 01:08 readback for profiles 07/08, now authorizes explicit edits. Style preset requests select Style and require the complete table first; Custom EQ requires an already confirmed same-session curve, reselects Custom EQ to retrieve all ten bands, and preserves the other nine. Retain the live V36/v1, power, session and exact write-echo guards. Passive refresh still never activates an unconfirmed profile; persistence after reload requires further evidence if INFO does not report the active advanced mode. Hardware retest requested. Thanks @Diablec!

## 2026.12.21b3

- **Apollo S40 Pro (#45):** the contributor confirmed automatic standby readback in b2, including HA reload with the soundbar on and an off-state reload followed by wake.
- Add capture-backed **Custom EQ** (profile 07) and ten editable frequency bands (31 Hz–16 kHz, −6 to +6 dB, 1 dB step). Select the mode explicitly; read the full active curve before editing a single band, preserve the other nine and require an exact full echo on the same verified V36/common-v1 connection. The Style selector and read-only Style sensors remain separate. No ULTIMEA account needed in HA; cloud preset names/storage are not synchronized. Hardware retest requested. Thanks @Diablec!

## 2026.12.21b2

- **Apollo S40 Pro (#45):** the updated app capture confirms the automatic standby zero-payload INFO 01:0b request and one-byte response 06 (4 hours). Enable the existing standby selector to read the real setting for V36/common-v1 after confirmed power-on, on startup/reconnect/HA wake and after a detected physical wake on the same connection. No guessed default, D80 fallback, new SET, or extra polling. Hardware retest requested.
- The contributor confirmed the exact HA 0–100 volume mapping and Style selector/frequency sensor updates in b1. Thank you @Diablec!

## 2026.12.21b1

- **Apollo S40 Pro (#45):** the contributor confirmed every prompt sound, screen timeout and automatic standby option in Home Assistant. App, bar display and exact captured volume SET/echo now agree on 0–100 (including 51, 79 and 100). Default and hard ceiling are now 100; explicit lower maximum settings remain respected. **Review percentage automations**: default HA 40% maps to raw 40 instead of 20; set maximum 49 to preserve the previous mapping. No automatic volume write on update.
- Add capture-backed Style mode and a single nine-position Style preset selector (four corners, four edge midpoints, neutral center). Require live V36/v1 and fresh power-on state; mode selection requires a valid full profile-08 response and preset writes require exact full echoes. Keep all four existing read-only status entities and invalidate Style curves across BLE sessions. No interpolation, arbitrary Custom EQ, BassMX or playback setters. New Style/volume mapping awaits HA retest.
- The settings summary identifies candidate INFO 01:0b with lengths 0 and 1 but not the payload/response semantics. Update the sanitized capture extractor to include only empty or one-byte 0–6 candidate frames. Keep standby initial value unknown until its actual GET is established.
- **Poseidon M20 Pro (#46):** the contributor confirmed the dedicated mute switch and tone sliders after power off/on in b2. Document the resolved reports. Thanks @Diablec and @riesemann for the thorough testing!

## 2026.12.20b2

- **Apollo S40 Pro (#45):** add capture-backed Prompt sound (None/Low/Medium/High), Screen timeout (5/30/60 seconds/Never) and Automatic standby (15/30/60 minutes, 4/24/48 hours/Never) configuration selectors. The V36/v1 exact-echo guard applies to all writes.
- Apollo standby uses its own one-byte 02:07 enum, never D80's 02:15 uint16 command. No standby GET is established: show unknown until a valid acknowledged value is observed, then last known state; no fabricated default. Prompt/screen use the confirmed INFO replies. Hardware retest requested.
- Document the owner's official app volume scale (0–100), signed BassMX display and editable Style-like graph. Preserve the existing raw write ceiling of 49 to avoid untested louder levels and changed automation behavior; no unverified BassMX, EQ or playback writes. Thanks @Diablec for the detailed evidence.

## 2026.12.20b1

- **Poseidon M20 Pro (#46):** the contributor confirmed the actual 0–31 volume range and Bass/Midrange/Treble (−6 to +6) labels in the app. Cap legacy higher volume scales and device writes at 31. Add a dedicated Mute switch using the existing evidence-backed mute/unmute path; the observed mute binary sensor stays read-only and the media-player action remains supported.
- Recover missing M20 Pro tone levels after a power cycle using bounded, read-only INFO 01:1B retries on the existing link, and missing-tone fallback on the persistent observed-state poll. Never enable the sliders with invented/default values or send an unverified BassMX write. The owner's reported mute visibility and wake quirk require hardware retesting.
- **Apollo S40 Pro (#45):** the new remote summary contains only nine omitted startup frames (all before 1.346 s); the Android tablet did not stream the music, so it could not observe the iPhone's separate audio-control link. No new BassMX/playback SET is justified. Explain HA's normalized volume percentage (40% → raw 20 with ceiling 49); don't change the ceiling until the actual app range is confirmed.
- Thanks to @riesemann and @Diablec for the detailed follow-up reports and capture evidence.

## 2026.12.19b3

- **Apollo S40 Pro (#45, U3301 V36/protocol v1):** the contributor confirmed every b2 control on hardware. Add ARC (raw 00, not eARC 10), Optical, mute/unmute, and all six display brightness settings including Off, using exact official-app SET/echo evidence. Keep the existing guarded session, volume ceiling, and read-only status sensors. Display Off does not power off the soundbar; other models retain their existing brightness options.
- Preserve physical-remote volume, Music mode and LED brightness pushes, with regression replay of the new remote-only trace. No identifiable playback or BassMX command is established; do not expose those writes.
- Thanks to @Diablec for the three new sanitized captures and hardware confirmations. The subsequent [b3 hardware test](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7872389247) confirms both new inputs, mute/unmute and every brightness setting. The owner confirmed physical BassMX and media keys too, but no corresponding BLE setter is proven.

## 2026.12.19b2

- **Apollo S40 Pro (issue #45, U3301 V36/protocol v1):** add capture-backed power off/on while reachable over BLE, bounded absolute volume and fresh-read relative steps, Bluetooth/AUX/USB selection, all six sound modes, and Low/Normal display brightness. Keep the four confirmed observed sensors. Require the exact acknowledged SET in the checked Bluetooth session; no replay on disconnect or guessed success from cached state.
- Apollo raw level 49 is the highest acknowledged value, not a measured maximum; cap volume writes and any larger configured scale there. Preserve the observed USB-to-AUX automatic fallback and mode-driven volume/brightness updates. Optical is readable but not SET-tested; eARC, mute, other brightness values and settings remain unwritable.
- Add the sanitized official-app capture and replay regressions, and document the Android reboot sometimes needed to enable the HCI snoop log. Thanks to @Diablec for the detailed labelled capture and confirmed read-only sensors! New controls await testing in Home Assistant.

## 2026.12.19b1

- **Poseidon M20 Pro (#46):** the contributor confirmed the b2 controls work smoothly and captured the missing app mute/unmute SETs (02:0A 00/01). Expose mute while keeping the observed sensor. Confirm a missing echo using exact fresh INFO, not cached state. New mute support awaits the owner's hardware retest.
- **Skywave X40 (#54):** @TeddyZee confirmed 17 live before/after readback transitions in the V18 fork. Add all five input selections, six sound modes and power off/on (live BLE even during standby); serialize operations and require same-session matching fresh INFO after one write. Never reconnect to write or retry. Wake after BLE has disconnected remains unsupported. Mute stays read-only because the two reported mute trials have ambiguous raw semantics.
- **X40 relative volume:** expand conservative one-step control to raw 0–20 for downward steps, with increases capped at the tested level 11. Refresh actual volume following mode changes (Night may reduce it to 6). No absolute slider, assumed maximum or arbitrary high-volume increase. The extended range remains experimental.
- F40: the contributor acknowledged b2; all five sliders were independently confirmed earlier, but an explicit HA Previous Track retest is still welcome.
- Add sanitized contributor fixtures and regression tests. Thanks to @riesemann, @TeddyZee and @rpi4aosp14-create for the continued hardware testing.

## 2026.12.18b2

- **Skywave F40 (#47):** Previous Track is now available on Bluetooth input. The labelled V125 capture contains six `02:17 04` requests followed by accepted AVRCP Backward press/release pairs. Like Next, the command is sent only once after confirming the input, without guessing playback state or retrying skips. Thanks to @rpi4aosp14-create for also confirming all five audio sliders in Home Assistant.
- **Skywave X40 (#54):** use @TeddyZee's owner-confirmed V18 read/push mappings for eARC, HDMI IN, Optical, USB, Bluetooth and all six modes, including Standard (04, not Sport). Unknown codes no longer show stale input/mode labels. Retain the nine confirmed readable paths.
- **X40 experimental relative volume:** allow one-step changes only within the tested raw range 9–11 on a live, powered-on V18 common-v1 connection, with fresh power/volume and same-session readback. No absolute setter, automatic retry or assumed maximum. Other candidate setters remain read-only pending exact direct write/read evidence (in particular mute direction and power). Thanks to @TeddyZee for sharing the labelled fixture, fork and live volume trials.
- Added sanitized capture/remote evidence, playback and volume-trial regression tests, and protocol documentation.

## 2026.12.18b1

### Added

- **Poseidon M20 Pro (#46):** capture-backed power on/off (when BLE is reachable), absolute volume, Bluetooth/AUX/USB/Optical input, all six standard sound modes and three tone sliders. Keep existing status sensors and connected readback; mute remains read-only. Default maximum volume is now 31 from the device capability block; verify the actual range and review percentage-based volume automations. Existing explicit limits are retained.
- **Poseidon M100 (#48):** add Sport, volume, mute, Optical/Bluetooth/USB/eARC, power off, X-Upmix, three tone sliders and surround level. Preserve the three-second mode acknowledgement window and allow delayed input echoes. BLE wake stays disabled. Custom EQ can be observed but not selected or edited until safe nonzero-curve writes are established.
- **Skywave F40 (#47):** five capture-backed sliders: Bass, Midrange, Treble, Surround (−6 to +6), and Up-firing (−3 to +3). Previous Track still needs a labelled Bluetooth playback capture.
- **Skywave X40 (#54):** dedicated read-only profile and observed volume, input, mode and mute sensors. Raw input 16 has the provisional eARC label; exact input confirmation and SET captures are still needed. No writes inherited from the F40.
- Level adjustments validate signed ranges and fresh readback, keep sibling tone values unchanged, and require matching acknowledgement. The F40 tone labels were confirmed by its owner; M20 Pro and M100 tone label ordering uses the equivalent wire format and needs individual verification. Observed source/mode sensors now also expose raw codes.

### Contributor follow-up

- Apollo S40 Pro (#45): the owner confirmed that all four status sensors in 2026.12.16b1 respond correctly to the physical remote and on-bar buttons. Keep writes disabled until captured.
- Thanks to @riesemann, @ReplicaObscura, @rpi4aosp14-create, @Diablec and @TeddyZee for the captures, diagnostics and hardware feedback. New write support is beta and has not yet been retested through Home Assistant on the physical devices.

## 2026.12.16b1

### Fixed

- Apollo S40 Pro (issue #45): expose the input sensor even when the soundbar starts in standby or the cached capability list lacks the input feature. Preserve previously confirmed read paths during a capability re-probe; the sensor remains unknown until an input is reported.
- Add a read-only muted binary sensor to models with observed-status sensors and a confirmed/probed mute feature, including Apollo S40 Pro and Poseidon M20 Pro. It follows the reported mute state and provides no write control.

### Contributor follow-up

- Poseidon M20 Pro (issue #46): the owner confirmed remote-driven volume, sound mode and input updates in 1–3 seconds on beta 2026.12.15b1. Leave the existing model-specific readback fallback in place; writes still need command evidence.
- Skywave F40 (issue #47): the owner confirmed Bluetooth play, pause and next in 2026.12.15b1. Previous track and the five tone/speaker adjustment mappings still need labelled capture evidence.
- Added [Music Assistant setup guidance](docs/MUSIC_ASSISTANT.md) for using a separate audio player with ULTIMEA volume/mute control. The BLE integration does not carry an audio stream.

## 2026.12.15b1

### Skywave F40 beta

- **Check volume automations before updating.** The owner confirmed the maximum is 100. The previous default was 49, so the same percentage can now play louder. Explicit values under Maximum protocol volume remain unchanged.
- Select Movie alongside Music, Voice, Sport, Night and Game. Switch among eARC, Optical, Bluetooth and USB. Both eARC notification values now show the same input.
- Turn the soundbar off with a confirmed response. Bluetooth power-on remains unavailable.
- Use Play, Pause and Next track on Bluetooth input. Play and Pause follow the reported status. Next sends one request without retrying.
- Thanks to @rpi4aosp14-create for confirming volume, mute, five sound modes and X-Upmix and providing a second capture in [#47](https://github.com/Chreece/HA-Ultimea/issues/47). The new controls passed offline replay and need hardware feedback.

## 2026.12.14b2

### Added

- Skywave F40 (issue #47): capture-backed volume, mute, five sound-mode selections (Music, Voice, Sport, Night and Game) and provisional X-Upmix control. All captured writes had matching device echoes. Movie remains readable but not selectable; power, input switching and other unverified writes remain disabled.
- Poseidon M20 Pro (issue #46): dedicated read-only profile, volume/input/sound-mode sensors and targeted readback of core states on persistent common-v1 connections at the configured heartbeat interval (default 30 seconds). Polling skips busy, disconnected and on-demand sessions; diagnostics report attempts and outcomes.
- Apollo S40 Pro (issue #45): dedicated read-only profile and visible status sensors, preserving the existing remote-driven updates confirmed by the owner.
- Offline Bluetooth capture extractor and [contributor capture guide](docs/BLE_CAPTURE.md), with sanitized capture replay and runtime regression tests.

### Beta testing

- Thanks to @rpi4aosp14-create for the F40 capture, @riesemann for the M20 Pro diagnostics, @Diablec for confirming Apollo status updates, and @ReplicaObscura for confirming the M100 fixes from the previous beta.
- F40: please verify volume, mute, mode labels and whether the X-Upmix switch matches the official app. The provisional default volume ceiling is 49, the highest captured explicit write, not a confirmed hardware maximum. Existing explicit volume-limit settings are retained. Movie, power and input setters still require evidence.
- M20 Pro: keep the Bluetooth connection open and check that physical-remote changes appear within the configured refresh interval. This fallback needs hardware confirmation.
- M100: the contributor confirmed mode retention and six successful commands around the idle deadline. Deep standby may make the soundbar disappear from Bluetooth until woken externally; BLE power-on remains disabled. Further command captures are welcome.

## 2026.12.14b1

### Fixed

- Retain the last observed sound mode and raw mode across Bluetooth disconnects on profiles without editable EQ/Style curves, including the Poseidon M100. Refresh from device readbacks; explicit power-off and unknown modes still invalidate the mode. Session-bound EQ/Style curves retain their strict invalidation rules.
- Prevent the idle disconnect timer from interrupting active Bluetooth commands, including authentication. Serialize connection teardown and reconnection, acquire the live client after waiting for the command lock, and ignore retired-client disconnect callbacks.
- Require a fresh matching sound-mode INFO response when verifying a missed SET acknowledgement, rather than accepting a cached state.
- Added five regression tests for M100 state retention, missed acknowledgements, overlapping idle teardown and requests, and reconnection. Updated the isolated D70 ACK test harness to exercise the new lifecycle without weakening assertions.

### Beta testing

- Thanks to @ReplicaObscura for confirming all five M100 sound modes on 2026.12.13b1 through an ESPHome Bluetooth proxy and reporting the disappearing mode state and intermittent disconnect in issue #48.
- Please retest with `keep_connected` disabled, confirm that the last mode remains visible after idle disconnect, and try normal mode changes before and after the idle deadline. The identified race is fixed in code, but the reported transient error still needs hardware confirmation.
- No additional M100 write commands have been enabled pending the offered official-app capture. Last-known mode state cannot track remote changes while disconnected until another readback is received.

## 2026.12.13b1

### Added

- Poseidon D50 (issue #43): dedicated capture-backed profile for power on/off, mute, volume, ARC/Optical/Bluetooth/AUX/USB and eight sound-mode selections. The exact D50 BLE advertisement identifies nickname-returning common v1 firmware. Custom EQ and Style can be selected using the verified frequency-table acknowledgements; editing curves and Style presets remains disabled.
- Poseidon D80 (non-Boom, issue #44): dedicated profile with reporter-confirmed D80 Boom controls except X-Upmix. No Boom model number or X-Upmix writes are assigned.
- Poseidon M100 (issue #48): Movie, Music, Voice, Night and Game mode selection, with a model-specific three-second acknowledgement timeout. Sport and other unverified writes remain disabled.
- Added regression tests for device identification, command/profile isolation, source and mode mappings, captured table acknowledgements and direct-write rejection.

### Notes for beta testers

- Install this prerelease from HACS (Redownload / select the beta version), restart Home Assistant, and let the existing integration reconnect. Please report firmware, confirmed working controls, failures and fresh redacted diagnostics in the relevant issue.
- D50 uses a conservative default volume control ceiling of 15, the highest explicit captured volume write, not a confirmed hardware maximum. Keep sound levels comfortable; the actual maximum can be configured once verified. INFO source codes other than the observed AUX read still need confirmation. Existing explicit volume-limit settings are retained.
- Read-only models remain read-only until their write commands are verified. No changes to the latest stable release are intended.

## 2026.11.17b1

### Added

- Added a read-only Aura A60 Pro profile from issue #40's V57 diagnostic. Its observed `INFO 01:06=10` source is now recognized as eARC, with visible volume, input and sound-mode sensors. Unobserved source values remain unknown and no write controls are enabled.
- Added sanitized diagnostic replay tests for the non-complement safe-code exchange, all nine reported state replies, all 25 raw capability bytes, standby options and direct-write rejection. A60 Pro volume remains a raw level because its maximum has not been verified.
- First A60 Pro read-only beta for hardware feedback. Beta versions are published as GitHub prereleases without replacing the latest stable release.

### Fixed

- Synchronized the packaged changelog with the root changelog, including the previously missing October 10 entries.

## 2026.10.10.2

### Fixed

- Corrected Poseidon D70 shutdown to wait for the matching `02:09 00` response. The reporter's actual PCAP proves an ACK arrives around 150 ms after the write; the prior no-ACK assumption in `2026.10.10.1` was incorrect.
- Removed the unnecessary no-response GATT dispatch path. D70 power-off failures or missing ACKs no longer optimistically set the soundbar off; D80's previously proven disconnect behavior remains unchanged.
- Parsed the attached D70 PCAPNG (249 BLE packets, 139 valid protocol frames), confirmed the V50 firmware, control replies for all five sources/mute/volume/power-off, and added anonymized capture-derived regression tests.
- Restricted the D70 INFO source mapping to supported inputs, excluding HDMI.

## 2026.10.10.1

### Added

- Poseidon D70: source selectors for Bluetooth and USB in addition to ARC, Optical and AUX, using the exact reporter-confirmed `02:02` control values.
- D70 mute/unmute (`02:0A 00/01`) and power off (`02:09 00`) from the hardware reporter's command samples. Power-on is deliberately unavailable when the device is off and cannot accept Bluetooth connections.
- Explicit no-reply D70 power-off transmission after the normal authenticated BLE handshake. No waiting for an impossible shutdown ACK, and no false OFF state after a rejected GATT write.
- Nine regression tests from the reporter-confirmed command payloads, preserving D80/A40 safety gating.

## 2026.10.10

### Added

- Added evidence-backed Aura A40 V56 read-only profile with visible volume, source and sound-mode status sensors; no unproven A40 controls are enabled.
- Restricted A40 INFO decoding to its four documented inputs and prevented unsupported HDMI/ARC decoding from the common fallback.
- Diagnostics and Capabilities sensor now separate available read features from verified writable features.
- Added sanitized Aura A40 issue #5 regression fixture and source/write-isolation tests.

## 2026.10.06

### Fixed

- A newly playing media player mapped to eARC, HDMI, Optical, AUX, Bluetooth, or USB now wakes an affected ULTIMEA soundbar immediately when the bar is off, before the slower routing policy calculations run.
- Genuine source stops such as `playing -> idle/off` no longer wait through the ten-second transient handoff guard; that guard is now limited to `playing -> paused`, preserving the protected announcement/input-handoff path.
- Kept the existing attribute-only source-event protection and the confirmed pause/source/EQ/resume handoff behavior unchanged.
- Added regression coverage for both immediate source-start wake-up and the paused-only transient guard.

## 2026.10.04.2

### Fixed

- Source-routing media-player triggers now react only when a mapped player enters or leaves the `playing` state. Attribute-only refreshes no longer participate in source selection.
- This prevents unrelated TV attribute updates (for example a changing `volume_level` while the TV remains `on`) from selecting the fallback eARC input while an AUX announcement player is temporarily paused by the protected handoff.
- Added a defensive runtime guard for attribute-only source events and regression coverage for all eARC/HDMI/Optical/AUX/Bluetooth/USB source trigger pairs.

## 2026.10.04.1

### Fixed

- Fixed a source-routing feedback loop where the six-second transient-pause guard could expire before a protected source handoff had finished.
- The full handoff can legitimately take up to 7.65 seconds before playback resumes (pause confirmation, input confirmation, source settle and DSP settle). The guard is now 10 seconds so the blueprint cannot mistake its own temporary pause for a real stopped route and bounce AUX back to the fallback source.
- This guard runs only on the parallel pause-observer path; it does not add 10 seconds to the announcement handoff or delay playback resume.

## 2026.10.04

### Fixed

- Source handoffs now issue the pause request on the mapped playback controller at the start of a new mapped `playing` event, before the blueprint evaluates the rest of its volume/routing policy.
- The triggering route is preserved logically after this early pause so source selection still completes instead of mistaking the blueprint's own pause for the end of playback.
- Playback remains paused through source confirmation and the one-shot input sound-mode update, then waits an additional two seconds for the ULTIMEA audio/DSP path to settle before resuming.
- The transient-pause debounce window is extended to cover the longer protected handoff without allowing the blueprint's own pause event to start a competing fallback route.

## 2026.10.03

### Fixed

- Prevented a soundbar's remembered power-on volume from being mistaken for a manual adjustment and overwriting the learned normal/max-volume helper.
- Manual volume learning now waits until the soundbar has been continuously on for at least 10 seconds, ignores volume changes that arrive together with a source change, and ignores automation-originated volume writes.
- Genuine manual volume changes remain learnable after the soundbar has settled.

## 2026.10.02.3

### Added

- Added optional per-input **Pause/resume controllers** for eARC, HDMI, Optical, AUX, Bluetooth, and USB.
- These upstream media players are used only to pause/resume playback during a source handoff and never trigger a ULTIMEA source change by themselves.
- This supports split-output setups such as a room-specific Snapcast client triggering AUX while MPD remains the actual playback controller.

### Changed

- When pause/resume controllers are configured for the target input, the mapped route/output entity is never used as the pause target.
- If no controller is configured, the blueprint retains backward-compatible behavior and tries to pause the winning mapped media player itself.
- Every selected active controller must confirm `paused` before the soundbar source can change, and only controllers that remain paused are resumed after source confirmation/settle.

## 2026.10.02.2

### Fixed

- Source handoff now requires the winning media player to **actually report `paused`** before the blueprint is allowed to change the ULTIMEA input.
- If `media_pause` is rejected, ignored, or never reaches `paused` within two seconds, the handoff aborts before touching the soundbar source so the notification/content is not sacrificed.
- After confirmed pause, the blueprint waits 150 ms, requests the source, and requires the bar's live `source` attribute to confirm the requested input within three seconds.
- If the soundbar never confirms the new source, the automation stops with the media player still paused rather than resuming content into the wrong input.
- Only after confirmed source plus the existing 500 ms settle window does the blueprint apply the input default sound mode and resume the same media player.
- Added order-sensitive regression coverage proving pause confirmation must precede `select_source` and source confirmation must precede resume.

## 2026.10.02.1

### Changed

- Mapped media players are now paused during a real ULTIMEA input handoff so the beginning of playback/announcements is not lost while the soundbar changes source.
- The handoff waits 250 ms after pausing, requests the new source, waits up to two seconds for the live soundbar source to confirm, then allows another 500 ms settle window before resuming playback.
- The same winning media player is resumed only if it is still paused; no pause is inserted when the bar is already on that player's mapped input.
- The input's one-shot default sound mode is applied only after the requested source is live.
- Temporary pause/resume events generated by the handoff are debounced so they cannot trigger a competing source-routing run, while genuine pauses/stops still recalculate routing normally.

## 2026.10.02

### Changed

- Active mapped source routes can now wake an `off` ULTIMEA soundbar. A mapped media player in `playing` state or an active mapped Assist Satellite may call `media_player.turn_on`.
- Source routing now reacts when a soundbar returns from `unavailable` or `unknown` to a known state. If a real mapped route is already active and the bar comes back as `off`, the blueprint turns it on and lets the subsequent `off → on` event perform a fresh source/default-mode routing pass.
- Fallback sources and legacy audio-input selectors never wake the soundbar by themselves; wake-up is reserved for an actual active mapped source.

## 2026.10.01.4

### Added

- Added dedicated Assist Satellite source routing, separate from the existing voice-assistant volume-ducking selection.
- Added **Assistants → soundbar input** and a configurable **Assistant input** supporting No change, eARC, HDMI, Optical, AUX, Bluetooth, or USB.
- Active mapped assistants take source-routing priority while their state is not idle, unknown, or unavailable.
- When all mapped assistants return to idle, normal playing-media-player and fallback source routing resumes automatically.

### Changed

- With one selected ULTIMEA soundbar, mapped assistants do not require Home Assistant area assignment; multiple-bar setups continue to use areas for disambiguation.
- Assistant-triggered source changes reuse the existing ARC/eARC adaptation and per-input default sound-mode handling.

## 2026.10.01.3

### Fixed

- Fixed a parallel automation race where one media-player state change could start source routing and Connected content / EQ follow at the same time.
- Connected-content EQ runs now wait up to three seconds for the soundbar's live source to reach that media player's mapped input before evaluating EQ.
- EQ eligibility and content are rebuilt from current live source state after the routing barrier, so an old-input run cannot overwrite the new input's one-shot default sound mode.
- This specifically prevents cases such as eARC/TV content deciding Movie after the automation has already routed the bar to AUX and applied AUX's Music default.

## 2026.10.01.2

### Fixed

- Connected content / EQ follow is now gated by the soundbar's currently active input.
- A media player can drive Movie/Music/Voice/Sport/Game only when it is selected under **Devices connected to the soundbar** and is also assigned under **Media players →** the bar's current input.
- Connected-content events from players mapped to another input are ignored.
- Classifier entities and the optional AI/snapshot hook participate only when the current input has at least one eligible Connected content media player.
- With multiple soundbars, Home Assistant area matching continues to disambiguate which bar an eligible current-input player belongs to.

## 2026.10.01.1

### Fixed

- Fixed automation-driven source changes so the selected input's default sound mode is applied in the same source-routing run instead of depending on a second `bar_source_change` event.
- Remote/app/manual source changes now seed the per-input default immediately on the source event; the 750 ms source-change delay is reserved only for hardware source-specific volume recall/clamping.
- Preserved one-shot default semantics: later manual, EQ/content, Night or external automation sound-mode changes are accepted while the bar remains on the same input.

## 2026.10.01

### Added

- Added one optional default sound-mode mapping per ULTIMEA input: eARC/ARC, HDMI, Optical, AUX, Bluetooth and USB.
- Each input default can be **Automatic / no input default**, Movie, Music, Voice, Sport, Night or Game.

### Changed

- Per-input sound modes are one-shot defaults rather than enforced modes. A configured default is applied only when the bar actually enters that input; later manual, EQ/content, Night or external automation changes are accepted while the bar remains on that input.
- **Automatic / no input default** leaves the source change itself mode-neutral so the existing Night/EQ/content rules can choose the sound mode immediately.
- Night policy retains priority over per-input defaults while quiet-hours or configured night-mode conditions are active.
- Unsupported per-input defaults are ignored when they are not present in the target bar's reported `sound_mode_list`.

## 2026.09.30.1

### Changed

- Quiet-hour fades now respect manual volume changes directionally instead of aborting the whole fade.
- Before quiet hours, manually raising volume holds that value and can learn it as the new minimum; manually lowering volume is held until the scheduled fade itself needs to go lower.
- After quiet hours, manually raising volume is held until the scheduled fade itself needs to go higher; manually lowering volume holds that value and can learn it as the new maximum/zone target.
- Active fades now re-read current minimum and maximum helpers on every five-second step, so newly learned endpoints take effect immediately inside the already-running transition.
- Direct low-volume conditions such as TTS/Assist remain authoritative while active.

### Fixed

- Prevented an active quiet-hour fade from continuing to use stale min/max endpoints after the user changes and learns a new endpoint.
- Preserved the existing three-second settled manual-learning behavior and learning-echo suppression during directional fade control.

## 2026.09.30

### Added

- Added event-driven media-player source routing to Adaptive Room Audio. Media players can be mapped to eARC, HDMI, Optical, AUX, Bluetooth or USB; the most recently started mapped player wins, and one global fallback source can be selected for when none are playing.
- Added capture-backed partial Poseidon D70 support from issue #4: absolute volume plus ARC, Optical and AUX source writes. Uncaptured D70 setters remain disabled.
- Added model-specific source wire values and Home Assistant labels so models can safely use different source enums without changing D80 behavior.

### Changed

- With one selected ULTIMEA soundbar, mapped source-routing media players no longer require Home Assistant area assignment. Multiple selected bars still use areas to disambiguate the target bar.
- Guarded handoff / restore duration `0` now truly disables the transition. Automatic restores are immediate, and a manual volume change never starts a handoff.
- Manual min/max learning now waits for the volume to remain unchanged for three seconds before saving it. The resulting helper write is treated as a learning echo and cannot command the soundbar back.
- Maximum volume is now a hard ceiling. Per-zone normal-volume entities may lower a zone target but can never raise it above the configured maximum.
- Source changes now allow hardware per-source volume recall to settle briefly and then clamp only downward when the recalled volume exceeds the effective maximum; source-change handling never raises volume.

### Fixed

- Fixed INFO source decoding to use the INFO source enum rather than the CONTROL enum, including `01:06 00` return-channel state.
- Adaptive source routing now translates its eARC choice to ARC automatically when the target soundbar exposes ARC instead of eARC.
- Fixed source-routing and volume-policy interactions that could restore stale/intermediate learned volumes or a per-zone value above the configured maximum.

## 2026.09.08.5

### Fixed

- Managed Adaptive Room Audio blueprint updates now reload the live Home Assistant automation definition after startup when the Automation integration had already expanded an older copy. Removed triggers such as the old permanent five-second `transition_tick` therefore cannot remain active after an integration update just because of component setup order.
- Existing automations that reference the ULTIMEA blueprint are reloaded by their automation ID when possible. A brand-new blueprint installation falls back to one full automation reload because automations that previously failed on a missing blueprint cannot be discovered by blueprint reference.
- User-modified or otherwise unmanaged blueprint files remain preserved and are never overwritten or auto-reloaded by this path.

## 2026.09.08.4

### Changed

- Removed the permanent five-second `transition_tick` and one-minute `policy_tick` triggers from Adaptive Room Audio. The automation no longer executes periodically while idle.
- Quiet-boundary fades are now event-driven: one automation run starts at the transition boundary and performs its five-second fade cadence with internal delays only while the fade is active.
- Soundbar main-state watching now ignores attribute-only changes; the separate volume-level trigger exists only when manual-volume learning is enabled.
- Changed the blueprint automation mode to `parallel` so immediate TTS/Assist/condition/source events remain responsive while a boundary fade run is active.

## 2026.09.08.3

### Added

- Added optional per-zone normal-volume entities. Exactly one numeric entity in the same Home Assistant area as a soundbar overrides the global maximum/normal volume for that zone; unassigned or ambiguous matches safely fall back to the global maximum.
- `input_number`/`number` zone volume entities participate in manual normal-volume learning, while sensor-backed zone volumes remain read-only.

### Changed

- Quiet-hour fades and guarded restore/handoff targets now calculate against each soundbar's effective zone maximum while retaining the shared global minimum/quiet endpoint and fixed five-second transition stepping.

## 2026.09.08.2

### Added

- Added optional area-matched audio-input selector entities. The Home Assistant entity picker can be searched by friendly name/label and accepts both `input_select` and `select`; exactly one same-area selector must match each soundbar, with no unassigned/global fallback.
- Added a configurable guarded handoff/restore duration. Non-urgent automation retakes are interpolated in fixed five-second steps and stop when the observed volume no longer matches the expected intermediate value.

### Changed

- Quiet-boundary recovery is clamped to the existing five-second fade slope, so returning from an automation-originated duck cannot jump directly to a distant scheduled target.
- Queued stale intermediate handoff volume events are ignored once the live soundbar volume has advanced, preventing self-generated steps from being learned as manual changes; direct minimum-volume requests such as TTS/Assist remain immediate.

## 2026.09.08.1

### Changed

- Minimum and maximum volume no longer require `input_number` helpers: each endpoint now has a fixed percentage plus an optional numeric entity override (`input_number`, `number`, or numeric `sensor`).
- Room-list sources now consume comma-separated room tokens from entity state and also inspect attributes that are lists or comma-separated strings.
- Added an explicit **Learn min/max from manual volume changes** option. Learning is opt-in and writes only to writable `input_number`/`number` endpoint entities; read-only sensors and fixed numeric values are never mutated.
- Manual volume changes during the configured before/after quiet-hours fade now stop the fade for that soundbar. Transition ticks detect that the current volume no longer matches the previous automation target and leave the user's value alone for the rest of that transition window. Direct minimum-volume conditions can still override the user value while active.
- The one-minute reconciliation no longer writes volume while a quiet-hours fade is active, so it cannot restart a fade that the user interrupted.

## 2026.09.08

### Added

- Added the **ULTIMEA Adaptive Room Audio** automation blueprint with room-aware quiet hours, smooth before/after quiet-hour volume fades, TTS/Assist/binary/list-state ducking, Night mode, connected-content EQ follow and optional provider-neutral AI classification actions.
- Added persistent min/max volume learning through user-selected `input_number` helpers so manual soundbar volume choices become the new active endpoint instead of being immediately overwritten.
- Bundled the blueprint inside `custom_components/ultimea` so HACS/manual integration installations carry the automation with the integration itself.

### Automatic blueprint delivery

- ULTIMEA now installs the bundled blueprint automatically into `/config/blueprints/automation/ultimea/adaptive_room_audio.yaml` when the integration loads.
- Existing ULTIMEA-managed copies are updated automatically only while their digest still matches the last version installed by ULTIMEA.
- Existing byte-identical manual copies are safely adopted for future managed updates.
- User-modified or otherwise different existing blueprint files are preserved and never overwritten.
- Blueprint file work is performed in Home Assistant's executor and a blueprint-install failure does not prevent the soundbar integration from loading.
- If the Automation integration is already loaded, its blueprint cache is reset after an install/update so the new blueprint becomes visible without a second Home Assistant restart.

### Tests and documentation

- Added installer regression tests for first install, unchanged reload, safe managed update, user-edit preservation and adoption of an identical pre-existing copy.
- Added a regression check that the public repository blueprint and the HACS-bundled blueprint stay byte-for-byte identical.
- Updated README and blueprint documentation with automatic-install/update behavior and the HACS first-load boundary.

## 2026.09.06

### Changed

- Added profile-gated semantic wire mappings so a readable/capability-supported feature is no longer automatically treated as writable.
- D80 control paths now come only from the hardware-verified D80 profile; APK-common and generic devices remain read-only for controls until an exact setter mapping is proven for their wire family.
- Recorded the statically recovered Frontier single-LED command family as dormant profile evidence: `01:16/02:14` shutdown time, `01:11/02:0F` brightness and `01:12/02:10` power. These mappings are not assigned to any product model yet.
- Added semantic capability slots for incoming audio format and single-LED functions without creating guessed entities.
- Updated GitHub Actions checkout/setup-python dependencies to v7.

### Safety

- Media-player controls, configuration selects, Custom EQ numbers, X-Upmix and Style actions now require an explicit profile-specific writable mapping.
- Numeric command IDs are no longer allowed to define universal semantics. In particular, D80 `02:0F` remains outside all ordinary feature writes because it is the destructive restore-default command on that profile, while static Frontier evidence assigns the same numeric command to single-LED brightness.

### Evidence and limits

- D80 `01:10`, `01:11` and `01:12` remain intentionally unresolved and are not exposed as entities.
- D80 `01:62` remains unsupported/no-response, so incoming signal-format telemetry is not exposed on the D80.
- Frontier single-LED mappings remain dormant until a concrete product/profile ownership link is proven.

## 2026.09.05.4

### Added

- Added selectable D80 `Style` sound mode using the verified profile `0x08` selection/full-curve reply.
- Added five explicit Style actions: Bass, Rock, Pop, Classical and Reset (flat center), using the later labelled official-app capture and exact 41-byte device echoes.
- Added ten read-only Style gain sensors (31 Hz through 16 kHz), with signed 0.1 dB readback. No fake editable Style sliders or inferred XY interpolation.
- Added English, German and Greek entity labels and a Style badge on the dynamic media-player picture.

### Fixed

- Style/Custom EQ curves are validated for profile, frequencies and gain range; profile readback ignores short mode ACKs and waits for the full matching curve.
- Resubscribe the control notification characteristic on every new BLE connection instead of reusing a previous-session subscription marker.
- Clear custom-profile values when the mode changes, the bar powers off or the BLE session ends. Unknown/missing readback never becomes a flat curve or a remembered preset.
- Post-start/reconnect refresh reads all exposed statuses. A profile read is issued only after a fresh current-mode response confirms that same profile; background work never selects Style or resets it.
- Serialize sound-mode/profile operations and safe-code handshakes so concurrent commands cannot bypass session setup or mix Style and Custom EQ band writes.
- Keep Custom EQ writes gated to freshly confirmed profile `0x07`.
- Run the full protocol and mocked-device regression suite in a virtual environment. Manifest and both changelogs are updated atomically.

### Evidence and limits

- Corner names come from `d80-postaction-decoded-20260905-110322.json`, not the earlier unnamed A/B samples.
- Style buttons are actions, not a persistent preset selector. Reconnect does not infer an active Style from a saved curve. A missing/unrecognised current-mode report leaves Style readback unavailable.
- Continuous Style X/Y controls, physical-remote Bass/Mid/Treble/Surround and incoming audio codec telemetry remain unexposed without their missing protocol evidence.


## 2026.09.05.3

### Fixed

- Remove obsolete legacy `sensor.*` X-Upmix entity-registry entries on setup/reload. X-Upmix state and control now live only on the authoritative `switch` entity.

## 2026.09.05.2

### Added

- Added a dynamic media-player entity picture that shows the current input and EQ/sound mode together in one compact icon.
- Added source-aware MDI fallback icons for cards that do not render `entity_picture`.
- The dynamic icon also identifies decoded Custom Style profile `0x08` as `STY` without exposing it as a persistent selectable sound mode.

## 2026.09.05.1

### Added

- Added ten hardware-verified Poseidon D80 Boom Custom EQ `number` entities for 31/62/125/250/500 Hz and 1/2/4/8/16 kHz, with the app/device `-6…+6 dB` range.
- Added `Custom EQ` as a media-player sound mode backed by profile `0x07` and the D80's exact 41-byte EQ payload/readback path.
- Added a hardware-verified X-Upmix `switch`: SET uses `02:16 00/01` and state verification uses authoritative INFO `01:18`.
- Added a diagnostic Capabilities sensor that exposes the recovered semantic `fetchAbilities` field names while retaining the raw capability bytes.

### Fixed

- Restored the hardware-proven D80 INFO getter map: source `01:06`, volume `01:07`, sound mode `01:08`, prompt `01:0A`, screen timeout `01:0C`, power `01:0D`, mute `01:0E`, brightness `01:0F`, standby `01:17`, X-Upmix `01:18`.
- Corrected source GET decoding so eARC is `00` on INFO while eARC SET remains `10`.
- Corrected mute INFO decoding to the D80 wire convention `00=muted`, `01=unmuted`.
- After a post-start capability re-probe, a complete state refresh now runs so newly exposed entities are populated immediately.

### Evidence guardrails

- Custom Style profile `0x08` is decoded as a valid 41-byte curve format but is not exposed as a persistent sound mode because an authoritative restart/reconnect active-mode getter has not been proven.
- Bass, Mid, Treble and Surround are still not exposed because the D80 BLE GET+SET state path has not been proven for those physical-remote functions.

## 2026.09.05

### Added

- Added the official `00:01` safe-code session exchange recovered from the ULTIMEA app and validated against the Poseidon D80 Boom.
- Safe-code payload generation now uses the proven one-byte MD5 transform: final digest byte + 5, truncated to 8 bits.
- Firmware safe-code responses are pair-integrity validated before normal commands continue.
- The observed D80 `RX[0] == TX[0] ^ 0xFF` relation is recorded as a diagnostic only; it is not required because the app-side complement check was not statically proven.

### Changed

- Home Assistant startup no longer performs ULTIMEA BLE connections or status polling while HA is still booting.
- The first complete identity/capability/state refresh is scheduled only after `homeassistant_started` (or immediately on an integration reload when HA is already running).
- When a soundbar becomes available again after being unavailable, the integration reconnects once and refreshes all capability-proven statuses, including on-demand connection mode.
- Every new BLE protocol session establishes safe-code state before non-bootstrap commands; the state is reset on disconnect and when the active APK transport changes.

## 2026.09.02

First public HACS-ready release.

### Added

- Added APK-derived multi-model capability probing with common `8D11/8D22` and custom-common `8D55/8D66` transport detection; D80 Boom remains the verified profile.
- Generic support for ULTIMEA Poseidon D80 Boom (U2623); no device MAC is hard-coded.
- Bluetooth discovery using ULTIMEA manufacturer/service data followed by device-side model verification.
- Native Home Assistant `media_player` with power, volume, mute, source and sound-mode controls.
- Configuration `select` entities for display brightness, screen timeout, prompt sound and automatic standby.
- Full initial/reconnect state refresh for power, mute, volume, source, sound mode and all exposed settings.
- Device model, serial and firmware detection.
- Push state updates through the D80 notification characteristic.
- Command ACK matching with state-query verification fallback.
- Persistent and on-demand BLE connection modes.
- Unavailable-device heartbeat with automatic targeted reconnect and full state refresh on recovery.
- Support for Home Assistant's shared Bluetooth manager and connectable Bluetooth proxies.
- Diagnostics with Bluetooth address and serial redaction.
- English, German and Greek translations.
- Local Home Assistant brand assets for light and dark themes.
- HACS and hassfest GitHub validation workflows.
- Repository documentation, issue templates, contributing guide and security policy.

### Fixed since development builds

- Prevent the unavailable heartbeat, advertisement-replay reconnects, delayed disconnects and post-power refreshes from entering Home Assistant's startup task bucket; all runtime-spawned work now uses config-entry background tasks and cannot block bootstrap.
- Populate runtime states on setup/reconnect instead of leaving entities unknown.
- Avoid false service failures when a control command succeeds but its immediate notification ACK is missed.
- Prevent already-configured soundbars from being rediscovered as a separate MAC-address entry.
- Never use a test-device MAC as a supported-device identifier.
- Match Home Assistant's current Bluetooth advertisement callback signature (`service_info`, `change`) to prevent callback replay errors.

### Not yet implemented

- Bass, mid, treble and surround level.
- Firmware OTA.
