# Help us add controls for your soundbar

Thank you for helping! A short capture of the official ULTIMEA app is useful when your soundbar connects to Home Assistant but cannot yet be controlled. You don't need to reverse-engineer the protocol yourself.

## Android: record a short session

1. Enable Developer options (usually **Settings → About phone → Build number**, tap seven times). The exact location varies by manufacturer.
2. In Developer options, enable **Bluetooth HCI snoop log**, choosing full logging if your phone offers it. Some phones need Bluetooth to be toggled off/on afterwards. If the snoop file is still missing, reboot the Android device after enabling the option; this was necessary on an older Samsung tablet (Apollo S40 Pro contributor).
3. Close the Home Assistant connection if it prevents the official app connecting (temporarily disable **Keep Bluetooth connection open**, or disable the integration entry). Disconnect unrelated Bluetooth devices if practical.
4. Open the official ULTIMEA app, connect to the soundbar, and make a short sequence of deliberate changes at comfortable settings: volume up/down, mute/unmute, each available input, each available mode. Pause a few seconds between actions and write down their order. If testing power, do that at the end; some models cannot wake over Bluetooth.
5. Turn off Bluetooth HCI snoop logging. Retrieve the `btsnoop_hci.log` file (on many modern Android phones, a Developer options **Take bug report** or an `adb bugreport` ZIP includes it under `FS/data/misc/bluetooth/logs/`; names/locations vary). Extract just the HCI log locally. **Do not post the entire bug report**.
6. Re-enable the Home Assistant integration if you disabled it.

Don't change settings you do not want changed. A capture of even one or two controls is valuable. If your phone doesn't offer snoop logs, tell us what phone you have; ordinary diagnostics and remote-control observations are also helpful.

## Convert the capture to a smaller text report (optional)

Download [extract-ultimea-snoop.py](../scripts/extract-ultimea-snoop.py) (use GitHub's raw/download button) to the same folder as your extracted log. With Python 3.10+ installed, open a terminal in that folder:

```sh
python3 extract-ultimea-snoop.py btsnoop_hci.log -o ultimea-frames.txt
```

On Windows use `py -3` instead of `python3` if needed. Replace the filename with your actual log name. This runs completely offline, does not send anything to your soundbar, and does not upload data.

The extractor supports uncompressed Android H4 btsnoop logs. It selects checksum-valid ULTIMEA application writes and notifications, reassembles fragmented ACL packets, and omits identity/name, safe-code, unrelated and non-allowlisted payloads. Some vendor-specific or longer advanced-control messages may be omitted. A zero-frame result does not mean your soundbar is incompatible. If your format isn't supported, Wireshark can also export the relevant ATT writes/notifications and their value bytes as text.

**Review the text before posting it.** A Bluetooth capture may contain private information. Attach the filtered report to your model's GitHub issue along with the exact model and firmware and the order of app actions. Do not share Bluetooth addresses, serial numbers, credentials or other identifying data. If a necessary payload was omitted, we can request a specific sanitized sample.

[Open HA-Ultimea issues](https://github.com/Chreece/HA-Ultimea/issues)
