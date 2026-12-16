# Using ULTIMEA with Music Assistant

ULTIMEA provides local Bluetooth Low Energy (BLE) **controls** for supported models, including volume, mute and input selection. The BLE command channel does not transport audio, so the soundbar's ULTIMEA entity cannot accept a Music Assistant audio URL. An ESPHome Bluetooth proxy can forward these control commands but is not an audio transmitter.

Music Assistant can use the ULTIMEA entity as an external amplifier control while a supported player supplies the actual audio. For example, a compatible TV or network streamer connected to the soundbar by eARC or Optical can be the Music Assistant player. A supported player running on a host that is already paired with the soundbar for Bluetooth audio is another option.

## Setup

1. Configure the audio player in Music Assistant using a supported [player provider](https://www.music-assistant.io/player-support/). Make sure music from that player is audible through the soundbar.
2. Select the corresponding physical input on the soundbar using the ULTIMEA entity or physical remote.
3. In Music Assistant, open **Settings → Plugins → Home Assistant**. Add the [Home Assistant plugin](https://www.music-assistant.io/ha-plugin/) if it isn't already present. The Music Assistant Home Assistant App normally connects automatically.
4. Under the plugin's volume and mute entity lists, select the ULTIMEA media player for a model that supports volume and mute.
5. In the actual audio player's individual settings, enable the advanced options if necessary and open **Player Controls**. Choose the exposed ULTIMEA entity for volume and mute. See [individual player settings](https://www.music-assistant.io/settings/individual-player/#player-controls).
6. Test at a comfortable low volume. You can continue selecting sound modes and inputs in Home Assistant.

Leave Music Assistant's power control unchanged if the soundbar cannot wake over BLE. In particular, Skywave F40 supports BLE power off only. A compatible TV can wake the soundbar via HDMI-CEC if that works in the user's setup.

The bundled [Adaptive Room Audio blueprint](ADAPTIVE_AUDIO_BLUEPRINT.md) can optionally follow an external Home Assistant media player's activity and select the corresponding soundbar input. Select the actual audio/output player's entity for the route.

The Skywave F40 Bluetooth Play/Pause/Next commands control an already paired Bluetooth audio source. Music Assistant should manage its own queue via its actual player provider. These commands do not make the ULTIMEA entity a standalone streaming endpoint.

For further integration ideas, tell us how your audio is connected (TV/HDMI, optical, Bluetooth from a host, or another player) and which player Music Assistant currently uses.
