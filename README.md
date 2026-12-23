<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/ultimea-banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/ultimea-banner-light.svg">
    <img src="docs/assets/ultimea-banner-light.svg" alt="ULTIMEA for Home Assistant — local Bluetooth integration for compatible soundbars" width="820">
  </picture>
</p>

<h1 align="center">ULTIMEA for Home Assistant</h1>

<p align="center">
  Control your ULTIMEA soundbar from Home Assistant — directly over Bluetooth.<br>
  No cloud account, phone app or internet connection is needed for everyday control.
</p>

<p align="center">
  <a href="https://github.com/Chreece/HA-Ultimea/releases/latest"><img alt="Latest stable release" src="https://img.shields.io/github/v/release/Chreece/HA-Ultimea?label=stable"></a>
  <a href="https://github.com/Chreece/HA-Ultimea/releases"><img alt="Latest release including betas" src="https://img.shields.io/github/v/release/Chreece/HA-Ultimea?include_prereleases&amp;label=latest%20beta%20%2F%20release"></a>
  <img alt="Home Assistant 2026.7+" src="https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5">
  <img alt="HACS custom repository" src="https://img.shields.io/badge/HACS-Custom-41BDF5">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

[Installation](#installation) · [Device support](#device-support) · [Adaptive Room Audio](#adaptive-room-audio) · [Help and feedback](#help-and-feedback)

> This is an unofficial, independent community integration, not affiliated with ULTIMEA.

## What you can do

Depending on your soundbar model:

- Control power, volume, mute, input and sound mode from your Home Assistant dashboard or automations.
- Adjust Custom EQ, Style presets, X-Upmix and display or standby settings where supported.
- Automate audio for different rooms, quiet hours, movies, music and voice assistants with the included blueprint.
- Connect through a Home Assistant Bluetooth adapter or a compatible ESPHome Bluetooth proxy.

Only controls supported by your model are shown. A soundbar that connects successfully may initially show status only.

## Installation

**Requirements:** Home Assistant 2026.7 or newer, working [Bluetooth](https://www.home-assistant.io/integrations/bluetooth/) access, and a compatible soundbar within Bluetooth range.

### With HACS (recommended)

1. Open **HACS** in Home Assistant.
2. Open the three-dot menu → **Custom repositories**.
3. Add `https://github.com/Chreece/HA-Ultimea` and choose **Integration**.
4. Find **ULTIMEA**, select **Download**, and restart Home Assistant.
5. Turn on your soundbar. Go to **Settings → Devices & services** and configure the discovered ULTIMEA device, or choose **Add integration → ULTIMEA** if it is not discovered automatically.

That's it! The available entities appear under your ULTIMEA device. Add the media player to your dashboard to start controlling it.

### Install or update to a beta

To test a newer prerelease when one is available, open ULTIMEA in HACS, choose **⋮ → Redownload**, enable beta versions if offered, and select the newest prerelease from [Releases](https://github.com/Chreece/HA-Ultimea/releases). Restart Home Assistant afterwards.

Keep your existing integration entry when updating. You normally do not need to remove or pair the soundbar again. For everyday use, choose the [latest stable release](https://github.com/Chreece/HA-Ultimea/releases/latest) if it already supports your model.

<details>
<summary>Manual installation without HACS</summary>

Download the source archive of the desired [release](https://github.com/Chreece/HA-Ultimea/releases), extract it and copy the `custom_components/ultimea` folder into your Home Assistant `/config/custom_components/` directory. Restart Home Assistant, then add ULTIMEA in **Settings → Devices & services**.

</details>

## Device support

All profiles below are included in stable 2026.12.23. The status column distinguishes hardware-confirmed controls from capture-backed or partially tested features; a stable package is not proof of every device/firmware combination.

| Soundbar | Available controls | Status |
| --- | --- | --- |
| Poseidon D80 Boom | Power, volume, mute, inputs, modes, EQ/Style, X-Upmix, settings | ✅ Stable · hardware verified |
| Poseidon D70 | Power off, volume, mute, inputs | ✅ Stable · [confirmed](https://github.com/Chreece/HA-Ultimea/issues/4) |
| Aura A40 | Read-only status | ✅ Stable · read-only |
| Poseidon M100 | Power off, volume, mute, four inputs, six modes, X-Upmix, tone, surround | 🧪 Partial hardware confirmation · [new controls capture-backed; original modes and reconnect fixes confirmed](https://github.com/Chreece/HA-Ultimea/issues/48) |
| Poseidon D80 (non-Boom) | D80 Boom controls except X-Upmix | 🧪 Reporter-tested locally · [upstream retest requested](https://github.com/Chreece/HA-Ultimea/issues/44) |
| Poseidon D50 | Power, volume, mute, inputs, 8 mode selections | 🧪 Capture-backed · [HA hardware retest requested](https://github.com/Chreece/HA-Ultimea/issues/43) |
| Poseidon M60 | Power off, volume, mute, inputs, sound modes | 🧪 Capture-backed · HA hardware retest requested |
| Aura A60 Pro | Read-only status | 🔎 Read-only · [V57 diagnostic evidence](https://github.com/Chreece/HA-Ultimea/issues/40) |
| Apollo S40 Pro | V36 power on/off while BLE reachable, 0–100 volume, five inputs (ARC/Optical/AUX/Bluetooth/USB), six modes + Custom EQ and Style, ten EQ bands, nine Style presets, mute, six display brightness settings, prompt sound, auto standby, screen timeout | ✅ [V36 tested · Style and all ten EQ bands restore after reload and wake](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7960554763) |
| Poseidon M20 Pro | Power on/off while BLE reachable, volume, mute switch, four inputs, six modes, Bass/Midrange/Treble | ✅ [Hardware confirmed · volume range, tone labels, mute switch and wake recovery](https://github.com/Chreece/HA-Ultimea/issues/46#issuecomment-7885860636) |
| Skywave F40 | Power off, volume, mute, four inputs, six modes, X-Upmix, tone, surround, up-firing, Bluetooth play/pause/next/previous | ✅ [Hardware confirmed · five adjustments; Previous Track capture-backed, HA retest requested](https://github.com/Chreece/HA-Ultimea/issues/47) |
| Skywave X40 | Live BLE power on/off, five inputs, six modes, limited relative volume; read-only mute | ✅ [V18 upstream b6 · input, mode, relative volume (9–10) confirmed; power/extended bounds limited](https://github.com/Chreece/HA-Ultimea/issues/54#issuecomment-7981794846) |
| Other compatible models | Read-only discovery/status where available | 🔎 [Needs more evidence](https://github.com/Chreece/HA-Ultimea/issues) |

**Good to know:** Bluetooth power-on is not available on D70, M60, M100 or F40. M20 Pro and Apollo S40 Pro power-on require the soundbar to remain reachable over BLE. Apollo V36/v1 writes use exact captured acknowledgements. The owner confirmed b2 power, volume, three inputs, six modes and Low/Normal brightness in Home Assistant. The owner also confirmed ARC (not eARC), Optical, mute/unmute and all display brightness settings including Off in b3. All four observed status sensors were confirmed earlier and are retained for existing automations. Apollo also has capture-backed prompt sound (None/Low/Medium/High), screen timeout (5/30/60 seconds or Never), and auto standby (15/30/60 minutes, 4/24/48 hours or Never). Standby uses a model-specific one-byte GET and SET. In 2026.12.21b2 the confirmed read command populates its selector on an awake refresh, including startup, reconnect and wake; no value is invented if a valid response is missing. The last observed value may become stale while disconnected. The owner tested every option of all three settings in HA successfully. The new Style selector offers all nine exact captured points (four corners, four edge midpoints and center); no arbitrary graph interpolation. Custom EQ is now independently capture-backed in 2026.12.21b3: select Custom EQ in the media player to edit the ten bands (31 Hz–16 kHz, −6 to +6 dB, 1 dB step), with fresh complete readback and exact acknowledgement per edit. b4 hardware confirmed both Style preset and independent Custom EQ band edits. The contributed logs prove the full INFO 01:08 active profile response; b5 restores the mode and ten gains directly on refresh without selecting another mode, and reads the active table before a band edit. The decoder is shared with verified D80 EQ/Style profiles, whose original scalar fallback remains available. The [b6 hardware retest](https://github.com/Chreece/HA-Ultimea/issues/45#issuecomment-7960554763) confirms both Style and all ten individually edited Custom EQ gains restore after reload while powered on and after reload while off followed by wake. No ULTIMEA account is required by the integration; cloud preset names/storage are not synchronized. The owner confirmed the Style preset selector, individual frequency sensor updates and exact 0–100 volume mapping in 2026.12.21b1. The owner confirmed automatic standby readback after HA reload while on and after waking from an off-state reload in 2026.12.21b2. Relative volume steps have app capture/replay evidence; absolute volume was explicitly tested in HA. USB may return to AUX if no USB device is attached. Night mode may change brightness and volume automatically; display Off does not turn off the bar. Remote volume, mode and brightness pushes are observed. Physical-remote BassMX and media keys work on the bar, but no corresponding BLE SET has been established; those writes remain unsupported. See the [remote evidence guide](docs/BLE_CAPTURE.md#c-check-bluetooth-audio-playback-commands-and-omitted-frames). D50 Custom EQ and Style can be selected but not edited; its conservative default volume ceiling is 15 until confirmed. M100 Custom EQ editing/selection remains disabled. The F40 owner confirmed the Bass/Midrange/Treble/Surround/Up-firing ordering; the M20 Pro owner confirmed Bass/Midrange/Treble (−6 to +6) in the app. M100 tone label ordering still needs hardware verification. The M20 Pro exposes a dedicated Mute switch in addition to the media-player mute action and observed binary sensor. After wake, it retries missing tone readback, not a guessed BassMX activation; sliders remain unavailable until valid levels are read. The owner confirmed the mute switch and EQ sliders now work directly and after power off/on. The X40 owner confirmed all five input and six mode transitions and power off/on through the guarded fork, with fresh INFO readback. The [upstream b6 report](https://github.com/Chreece/HA-Ultimea/issues/54#issuecomment-7981794846) also confirms eARC ↔ HDMI IN, Movie ↔ Music, and volume 10 → 9 → 10, with the BLE link retained and no ULTIMEA errors reported; power/mute and out-of-range volume were not retested. Mode 04 is Standard, not Sport. These controls are limited to V18 common-v1 on a live BLE connection; power-on after lost BLE or long standby is not established. Experimental relative volume permits one-step reductions within raw 0–20 and increases only up to the verified level 11. Night can lower the volume to 6; the integration reads the new value rather than restoring the old one. Keep the Bluetooth connection open. No absolute volume setter or assumed maximum; X40 mute writes and advanced audio remain disabled.

**Check percentage-based volume automations:** F40 changes introduced in 2026.12.15b1 changed the default maximum from 49 to 100. M20 Pro's 0–31 physical range is now owner-confirmed; configured limits above 31 are capped (smaller limits remain respected). M100 uses 100 from its capture. Explicit maximum-volume settings are retained within model-specific ceilings. Apollo V36 changes introduced in 2026.12.21b1 change the default and maximum raw ceiling from 49 to 100: app, bar display and captured writes/echoes confirm the full range. **Review existing volume automations:** HA 40% now means raw 40 instead of raw 20 using the default. Explicit lower configured maxima remain respected; set the maximum to 49 to retain the previous mapping. Updating does not itself send a volume command. The observed volume sensor reports the raw device level.

Don't see your model? Try adding it and [tell us what you find](#help-and-feedback). New controls are added when there is reliable evidence for that particular model.

## Adaptive Room Audio

Want your soundbar to adapt automatically to what's happening at home? The included **ULTIMEA Adaptive Room Audio** blueprint can:

- Adjust volume and sound mode during quiet hours or at night.
- Lower volume when Home Assistant speaks or an Assist satellite is active.
- Switch inputs and sound modes to follow connected media players.
- Set different volume limits and preferences for each room, while respecting manual adjustments.

The blueprint is installed automatically when the integration first loads. Go to **Settings → Automations & scenes → Blueprints**, find **ULTIMEA Adaptive Room Audio**, and create an automation from it. Existing user-edited blueprint files are not overwritten.

[Setup guide and examples](docs/ADAPTIVE_AUDIO_BLUEPRINT.md) · [Blueprint source](blueprints/automation/ultimea/adaptive_room_audio.yaml)

## Music Assistant

You can combine ULTIMEA volume and mute controls with a Music Assistant player that sends audio to the soundbar (for example a TV/streamer connected by eARC or an audio host already paired via Bluetooth). See the [Music Assistant setup guide](docs/MUSIC_ASSISTANT.md) for details. ULTIMEA's Bluetooth Low Energy control connection does not stream music.

## Integration settings

Open the ULTIMEA integration's **Configure** options to adjust:

| Setting | Default | When to change it |
| --- | --- | --- |
| Keep Bluetooth connection open | On | Turn off if the official phone app cannot connect while Home Assistant is connected. |
| Disconnect delay | 15 seconds | With the connection kept open disabled, choose how long Home Assistant keeps the connection after activity. |
| Maximum protocol volume | 100 (D50: 15, M20 Pro: 31) | Set the confirmed maximum for your particular soundbar so the Home Assistant volume scale is correct. |
| Unavailable heartbeat interval | 30 seconds | Adjust how often the integration tries to recover an unavailable soundbar. |

With a persistent connection, supported device notifications update Home Assistant as you use the physical remote. The M20 Pro profile uses the heartbeat interval for a targeted core-state refresh while connected (default 30 seconds). Its owner confirmed 1–3 second status updates when using the physical remote; the fallback remains in place. With on-demand connections, status is refreshed when the integration reads the device again; the last known status may not reflect remote changes made while disconnected. Editable EQ/Style curves are not cached across Bluetooth sessions.

## Localization

English, German, Greek and French translations are included. Thanks to [@Diablec](https://github.com/Diablec) for contributing the French localization. Home Assistant uses the language selected in your profile.

## Help and feedback

**Soundbar not found?** Make sure it is on, within range of a working Home Assistant Bluetooth adapter or connectable proxy, and not held by another Bluetooth app. Close the ULTIMEA phone app and try adding or reloading the integration again.

**Connected, but no controls?** Your model may currently be read-only. Check the support table and report your model and firmware if support is missing.

**Phone app cannot connect?** Disable **Keep Bluetooth connection open** in the integration options, then allow the configured disconnect delay to expire.

**Something not working, or want to help support another model?** We'd love to hear from you!

1. Update to the relevant stable release or beta and restart Home Assistant.
2. Download diagnostics: **Settings → Devices & services → ULTIMEA → device → ⋮ → Download diagnostics**.
3. [Open an issue or reply to your model's existing issue](https://github.com/Chreece/HA-Ultimea/issues), including your model, firmware, Home Assistant and integration versions, Bluetooth adapter/proxy, diagnostics, and what works or doesn't. Check that addresses, serial numbers and other private information are redacted.

No programming experience is needed. A simple confirmation that a feature works is genuinely useful. If you're interested in helping add controls, see our [Bluetooth capture guide](docs/BLE_CAPTURE.md) for labelled app writes, [physical remote/button notifications and advertisement changes](docs/BLE_CAPTURE.md#capture-physical-remote-or-soundbar-button-changes).

## Learn more

- [Changelog](CHANGELOG.md) and [all releases](https://github.com/Chreece/HA-Ultimea/releases)
- [Technical protocol documentation](docs/PROTOCOL.md), [shared protocol architecture](docs/ARCHITECTURE.md) and [D80 Style capture details](docs/D80_STYLE.md)
- [Contributing guide](CONTRIBUTING.md)
- [MIT license](LICENSE)

## Contributors

Thank you to the community for making the December stable release possible: [@Diablec](https://github.com/Diablec) (Apollo and French translation), [@TeddyZee](https://github.com/TeddyZee) (X40), [@riesemann](https://github.com/riesemann) (M20 Pro), [@rpi4aosp14-create](https://github.com/rpi4aosp14-create) (F40), [@ReplicaObscura](https://github.com/ReplicaObscura) (M100), [@knielsen1967](https://github.com/knielsen1967) (D80), [@jsamonas](https://github.com/jsamonas) (D50), and [@joaovorocha](https://github.com/joaovorocha) (A60 Pro). See the [Changelog](CHANGELOG.md) for individual evidence and credits.

## ❤️ Voluntary support

This is a private hobby project maintained in my free time and provided independently of contributions.

If you enjoy the project and would like to send me a voluntary personal thank-you, you can use **[Ko-fi](https://ko-fi.com/chreece)**.

Contributions are completely optional and do **not** buy or guarantee features, support, development work, early access, priority, or any other service. This is not a charitable donation and no donation receipt is issued.

<!-- ko-fi-support -->
<p align="center">
  <a href="https://ko-fi.com/chreece">
    <img src="https://raw.githubusercontent.com/Chreece/pir2ha/main/.github/ko-fi-banner.svg" alt="Support Chreece on Ko-fi" width="600">
  </a>
</p>
