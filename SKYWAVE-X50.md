# Skywave X50 (U422A)

Experimental Home Assistant profile for observation only. The reported V12
has not been tested on hardware. The existing BLE connection and INFO probes
still run. No X40 controls, writable features or volume scale are enabled.

1. Connect the integration with the phone app disconnected. Check diagnostics
   for profile `skywave_x50`, firmware, protocol version and transport.
2. Record the displayed volume and `runtime.state.raw_volume` before and after
   one step down on the physical remote. Repeat while idle and during playback.
3. Change one input or mode at a time. Compare the display with `raw_source`
   and `raw_sound_mode`. Restore the original input and mode.

Missing replies are unknown. Treat all mappings as hypotheses. Do not publish
addresses, serial numbers or full diagnostics. The automated tests use
synthetic frames and do not establish compatibility.
