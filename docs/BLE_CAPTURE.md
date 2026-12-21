# Help us add controls for your soundbar

Thank you for helping! A short capture of the official ULTIMEA app or of Bluetooth status changes caused by the physical remote is useful when your soundbar connects to Home Assistant but cannot yet be controlled. You don't need to reverse-engineer the protocol yourself.

## Android: record a short session

1. Enable Developer options (usually **Settings → About phone → Build number**, tap seven times). The exact location varies by manufacturer.
2. In Developer options, enable **Bluetooth HCI snoop log**, choosing full logging if your phone offers it. Some phones need Bluetooth to be toggled off/on afterwards. If the snoop file is still missing, reboot the Android device after enabling the option; this was necessary on an older Samsung tablet (Apollo S40 Pro contributor).
3. Close the Home Assistant connection if it prevents the official app connecting (temporarily disable **Keep Bluetooth connection open**, or disable the integration entry). Disconnect unrelated Bluetooth devices if practical.
4. Open the official ULTIMEA app, connect to the soundbar, and make a short sequence of deliberate changes at comfortable settings: volume up/down, mute/unmute, each available input, each available mode. Pause a few seconds between actions and write down their order. If testing power, do that at the end; some models cannot wake over Bluetooth.
5. Turn off Bluetooth HCI snoop logging. Retrieve the `btsnoop_hci.log` file (on many modern Android phones, a Developer options **Take bug report** or an `adb bugreport` ZIP includes it under `FS/data/misc/bluetooth/logs/`; names/locations vary). Extract just the HCI log locally. **Do not post the entire bug report**.
6. Re-enable the Home Assistant integration if you disabled it.

Don't change settings you do not want changed. A capture of even one or two controls is valuable. If your phone doesn't offer snoop logs, tell us what phone you have; ordinary diagnostics and remote-control observations are also helpful.

## Capture physical remote or soundbar button changes

Some features are available on the physical remote or the soundbar itself but not in the official app (for example BassMX, LED/brightness, navigation or media keys). A button press may update the soundbar's Bluetooth status, even if the remote sends infrared rather than a Bluetooth command. Not every button generates a Bluetooth message.

### A. Connected Bluetooth notifications and status

Use the same Android HCI snoop procedure above, but make a separate recording:

1. Enable the snoop log, release any conflicting Home Assistant connection, and connect to the soundbar in the ULTIMEA app. Keep the app open and connected.
2. Wait about 10 seconds without touching the app or the remote. Note the starting input, mode, playback state and relevant visible settings.
3. **Use only the physical remote or on-bar buttons**, one button press at a time. Do not select anything in the app. Wait 5–10 seconds between presses; write down the approximate time from the start of the session, exact button, and observed result on the soundbar or in the app.
4. Repeat a change and its reverse, where available (e.g. BassMX+ and BassMX−, LED changing through each displayed level, play then pause while Bluetooth audio is already playing). Test at comfortable settings; there is no need to test high volume or reset the soundbar. Test power or switching away from Bluetooth last, since the connection or playback may stop.
5. Export the snoop log and run the same offline extractor, using a distinct filename such as `ultimea-remote-frames.txt`. Restore any integration settings changed for the test. Attach only the reviewed numeric report and button sequence to the issue.

Label remote and app sessions separately. The app may still issue automatic status requests while idle; report the button press even if nothing changes in the app. For playback keys, include the active input, whether an audio source was actually playing, and whether playback changed.

The extractor labels application traffic `APP->BAR` and device notifications `BAR->APP`; an unsolicited device notification after a remote press can establish a readable state or event. An app GET and its reply can establish a readable state even without a push. An echo or status notification alone is **not proof** that sending the equivalent bytes will operate the device. Actual app writes or independently verified direct write/read tests are required before enabling new Home Assistant write controls.

If the remote uses IR or a separate Bluetooth link to the soundbar, an Android HCI recording of the phone's own connection cannot capture that remote link itself. This method observes only traffic reaching the Android device, not every wireless transmission in the room. No separate hardware or speculative writes are necessary for this first test.

### B. Scan for Bluetooth advertisement changes (without connecting)

If no notification is visible, the soundbar might change its BLE advertising or scan-response data. Test this separately from connected traffic; a soundbar may advertise only while disconnected.

1. Disconnect/close the official ULTIMEA app and release the Home Assistant BLE connection temporarily. Open a BLE scanner, e.g. [nRF Connect for Mobile by Nordic Semiconductor](https://www.nordicsemi.com/Products/Development-tools/nrf-connect-for-mobile).
2. On Android, start scanning in the Scanner tab; accept the operating system's scan permissions if requested. Identify your own soundbar locally by its usual name/address. Expand its scanner result to see the advertised service and manufacturer data. **Do not connect, pair, write a characteristic, or initiate a firmware update.** Keep scanning throughout the test if possible.
3. Record a 10-second baseline. Note whether the soundbar is visible and connectable and whether manufacturer/service data change without button presses.
4. Press one physical remote button, wait 5–10 seconds and compare the same soundbar's advertising fields before and after the action. Repeat with the reverse action and once more to distinguish a real state change from an ordinary counter or rotating advertisement. If supported, record changes as they arrive, not just the latest cached scanner result.
5. Record the affected data field and byte positions/values that changed, relative times and visible device state. Note if the soundbar disappears/reappears or switches from connectable to non-connectable. A fluctuating RSSI alone is not evidence of a command or setting.
6. Stop scanning and restore the app/HA connection. Before posting, remove addresses, device names, serials, identifying/opaque payload portions and all other nearby devices. Share only relevant changing byte positions and values (or cropped, redacted screenshots); retain the original locally in case more specific sanitized evidence is needed.

The current snoop extractor intentionally exports only selected numeric ATT frames, **not advertisements**. A scan result can therefore be useful even when its text report has zero frames. Advertising observations help identify state or availability, not a verified setter. If neither connected traffic nor advertisements change, report that too: the feature may be local/IR only or the capture may not have observed the relevant link.

### C. Check Bluetooth audio playback commands and omitted frames

If remote media keys work but the numeric report has no corresponding entries, do not repeat the entire test. Keep the original raw snoop log private and try these two offline checks first.

1. **Check omitted ULTIMEA frames.** Download the current [extract-ultimea-snoop.py](../scripts/extract-ultimea-snoop.py) and run:

   ```sh
   python3 extract-ultimea-snoop.py btsnoop_hci.log --omitted-summary -o ultimea-remote-summary.txt
   ```

   On Windows use `py -3` if needed. The additional `# omitted` lines show only relative time, anonymous link number, direction, group/command and payload length. The excluded payloads (including identity and authentication bytes) stay private. In this mode time zero begins at the first valid frame, even if it is omitted. If a candidate appears near a button press, we can request a specific sanitized numeric payload, not the complete log. For Apollo's candidate automatic-standby INFO 01:0b, the current extractor includes only an empty request or a single numeric value 0–6; re-run it on the existing settings capture rather than sharing the raw snoop.
2. **Check Bluetooth Classic AVRCP for play/pause and track changes.** The Python extractor does not inspect that protocol. Open the original log locally in Wireshark and use display filter `btavrcp.passthrough.operation` (see [Wireshark's AVRCP fields](https://www.wireshark.org/docs/dfref/b/btavrcp.html)). The log must be from the Android device actually streaming Bluetooth audio to the soundbar; a separate tablet running the ULTIMEA app may not see this link. If the old recording is from the audio source, reuse it. Otherwise a short separate capture on the audio source, with Bluetooth music playing and the four labelled remote actions, is enough. Disconnect unrelated Bluetooth audio devices if practical and start logging before connecting to the bar so protocol channels can be decoded.
3. For each matching AVRCP packet from the soundbar/audio-source link only, report relative time, direction (bar → audio source or audio source → bar), command/response, operation and press/release state. **No packet bytes, addresses, device names, song titles or original log.** If you have TShark and only the soundbar is involved in playback, the following optional export selects numeric fields only:

   ```sh
   tshark -r btsnoop_hci.log -Y "btavrcp.passthrough.operation" -T fields -E header=y -e frame.time_relative -e hci_h4.direction -e btavctp.cr -e btavrcp.ctype -e btavrcp.passthrough.operation -e btavrcp.passthrough.state > ultimea-avrcp.tsv
   ```

   Review and remove any unrelated rows before sharing. If HCI direction is not displayed, identify it locally and label it manually. No matches can mean a different audio source/link, an incomplete capture or no decoded AVRCP, not necessarily that the button does nothing.
4. For BassMX, note the visible level before/after a single increase and decrease and whether the app changes too. If the app has a bass/EQ control on your specific firmware, capture one labelled change and its reverse separately. If the original capture has no useful omitted frames, a scan-only test (section B) is optional. Do not perform speculative writes or test maximum volume.

AVRCP operations sent **from the soundbar to the audio source** are evidence of media control on that link. They do not prove that the soundbar accepts a BLE playback SET; only a labelled app write with an observed result or a confirmed safe direct SET can establish that. If the audio source is available as a separate media player in Home Assistant, you can control playback there now. USB playback needs separate evidence.

### Example action notes (illustrative, not captured values)

| Approx. time | Action | Observable result |
|---|---|---|
| 0 s | Idle, app connected | Starting input Bluetooth; bass setting noted |
| 10 s | Remote BassMX+ | Bass increased one step; note any app update |
| 20 s | Remote BassMX− | Bass returned to starting level |
| 30 s | Remote LED | Display changed; note exact shown level |
| 40 s | Remote LED | Next displayed level |
| 50 s | Remote Play/Pause | Note playing/paused status and active input |

For the scan-only session, also include a before/after advertising comparison: field type (manufacturer or service data), byte offset and observed value, with private bytes omitted. If a button does not change anything, write “no visible change” instead of interpreting the bytes as a command.

If you only have Home Assistant, you can still provide useful confirmation: compare the integration's media-player attributes, status sensors and redacted diagnostics before and after each press. Note whether the change appears immediately, after a refresh, or not at all. This is supplementary evidence, not a substitute for a labelled capture.

## Convert the capture to a smaller text report (optional)

Download [extract-ultimea-snoop.py](../scripts/extract-ultimea-snoop.py) (use GitHub's raw/download button) to the same folder as your extracted log. With Python 3.10+ installed, open a terminal in that folder:

```sh
python3 extract-ultimea-snoop.py btsnoop_hci.log -o ultimea-frames.txt
```

On Windows use `py -3` instead of `python3` if needed. Replace the filename with your actual log name. This runs completely offline, does not send anything to your soundbar, and does not upload data.

The extractor supports uncompressed Android H4 btsnoop logs. It selects checksum-valid ULTIMEA application writes and notifications, reassembles fragmented ACL packets, and omits identity/name, safe-code, unrelated and non-allowlisted payloads. Some vendor-specific or longer advanced-control messages may be omitted. A zero-frame result does not mean your soundbar is incompatible. If your format isn't supported, Wireshark can also export the relevant ATT writes/notifications and their value bytes as text.

**Review the text before posting it.** A Bluetooth capture may contain private information. Attach the filtered report to your model's GitHub issue along with the exact model and firmware and the order and source (app, remote, or soundbar button) of actions. Do not share Bluetooth addresses, serial numbers, credentials or other identifying data. If a necessary payload was omitted, we can request a specific sanitized sample.

[Open HA-Ultimea issues](https://github.com/Chreece/HA-Ultimea/issues)
