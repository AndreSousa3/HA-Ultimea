#!/usr/bin/env python3
"""Extract candidate ULTIMEA numeric ATT frames from an Android H4 btsnoop log.

Offline, standard library only. Does not connect to any device. Omits
identity/name, authentication and unrelated traffic; optional omitted-frame
metadata contains no payloads. Review output before sharing.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path
import struct
import sys
from typing import BinaryIO

HEADER = struct.Struct(">8sII")
RECORD = struct.Struct(">IIIIQ")
FREQUENCIES = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
INFO_SHORT = {0x01, 0x05, 0x06, 0x07, 0x08, 0x0A, 0x0C, 0x0D, 0x0E, 0x0F, 0x18}
ATT_WRITES = {0x12, 0x52}
ATT_NOTIFICATIONS = {0x1B, 0x1D}


def records(stream: BinaryIO) -> Iterator[tuple[int, int, bytes]]:
    header = stream.read(HEADER.size)
    if len(header) != HEADER.size:
        raise ValueError("Missing btsnoop header")
    magic, version, linktype = HEADER.unpack(header)
    if (magic, version, linktype) != (b"btsnoop\x00", 1, 1002):
        raise ValueError("Expected an uncompressed Android HCI UART (H4) btsnoop v1 log")
    while raw := stream.read(RECORD.size):
        if len(raw) != RECORD.size:
            raise ValueError("Truncated btsnoop record header")
        original, included, flags, _, stamp = RECORD.unpack(raw)
        if included > original or included > 1024 * 1024:
            raise ValueError("Invalid btsnoop packet length")
        packet = stream.read(included)
        if len(packet) != included:
            raise ValueError("Truncated btsnoop packet")
        if included == original:
            yield stamp, flags & 1, packet


def att_pdus(stream: BinaryIO) -> Iterator[tuple[int, int, int, bytes]]:
    """Reassemble ACL fragments separately for each direction and connection."""
    pending: dict[tuple[int, int], bytearray] = {}
    for stamp, direction, packet in records(stream):
        if len(packet) < 5 or packet[0] != 0x02:
            continue
        handle_flags, size = struct.unpack_from("<HH", packet, 1)
        handle = handle_flags & 0x0FFF
        boundary = (handle_flags >> 12) & 3
        key = direction, handle
        acl = packet[5:]
        if len(acl) != size:
            pending.pop(key, None)
            continue
        if boundary == 1:  # continuation
            if key not in pending:
                continue
            pending[key].extend(acl)
        else:  # start / complete
            pending[key] = bytearray(acl)
        data = pending[key]
        if len(data) < 4:
            continue
        length, cid = struct.unpack_from("<HH", data)
        if len(data) < length + 4:
            continue
        del pending[key]
        if cid == 0x0004 and len(data) == length + 4:
            yield stamp, direction, handle, bytes(data[4:])


def frames(value: bytes, header: int) -> Iterator[bytes]:
    """Accept only complete checksum-valid frames at ATT value boundaries."""
    offset = 0
    while offset + 6 <= len(value) and value[offset] == header:
        size = 6 + value[offset + 1]
        frame = value[offset:offset + size]
        if len(frame) != size or frame[2] != 0:
            return
        if frame[-1] != (0xAA + sum(frame[2:-1])) & 0xFF:
            return
        yield frame
        offset += size


def numeric_payload(frame: bytes) -> bool:
    """Conservative output allowlist; never export model/serial/name payloads."""
    group, command = frame[3:5]
    data = frame[5:-1]
    if group == 0 and command == 0:
        return len(data) <= 64 and (not data or all(v <= 100 for v in data))
    if group == 1:
        if command == 0x0B:
            # Confirmed legacy standby GET observed in Apollo settings page.
            # Only zero-payload or a single known enum-sized numeric value.
            return not data or (len(data) == 1 and data[0] <= 6)
        if command in INFO_SHORT:
            return len(data) <= (2 if command in (0x01, 0x05) else 1)
        if command == 0x17:
            return not data or len(data) == 2 or (
                3 <= len(data) <= 63 and len(data) == 3 + 2 * data[2]
            )
        return False
    if group == 2 and 0x02 <= command <= 0x1F:
        if len(data) <= 4:
            return True
        if command == 0x04 and len(data) == 41 and data[0] in (7, 8):
            return tuple(int.from_bytes(data[i:i+2], "little") for i in range(1, 41, 4)) == FREQUENCIES
    return False


def extract(stream: BinaryIO, *, omitted_summary: bool = False) -> list[str]:
    output: list[str] = []
    sessions: dict[int, int] = {}
    first: int | None = None
    omitted = 0
    exported = 0
    for stamp, direction, handle, att in att_pdus(stream):
        if len(att) < 3:
            continue
        opcode = att[0]
        if direction == 0 and opcode in ATT_WRITES:
            label, header = "APP->BAR", 0xAA
        elif direction == 1 and opcode in ATT_NOTIFICATIONS:
            label, header = "BAR->APP", 0xBB
        else:
            continue
        for frame in frames(att[3:], header):
            allowed = numeric_payload(frame)
            if not allowed:
                omitted += 1
                if not omitted_summary:
                    continue
            if first is None:
                first = stamp
            if handle not in sessions:
                sessions[handle] = len(sessions) + 1
            elapsed = (stamp - first) / 1_000_000
            prefix = f"+{elapsed:.3f}s link={sessions[handle]} {label} {frame[3]:02x}:{frame[4]:02x}"
            if not allowed:
                # Report only timing, direction, command IDs and declared
                # payload size, never any excluded bytes or real handles.
                output.append(f"# omitted {prefix} payload_len={frame[1]}")
                continue
            exported += 1
            output.append(f"{prefix} {frame.hex(' ')}")
    return [
        "# Candidate ULTIMEA numeric frames (relative times; no addresses or serial/name queries)",
        "# Review the report before sharing. Match app actions to these lines; a frame alone does not prove a feature.",
        f"# Exported frames: {exported}; omitted valid frames: {omitted}",
        *output,
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="uncompressed btsnoop_hci.log")
    parser.add_argument("-o", "--output", type=Path, help="write text report instead of stdout")
    parser.add_argument("--omitted-summary", action="store_true",
                        help="include omitted frame timing/command/length only (no payloads)")
    args = parser.parse_args()
    try:
        if args.output and args.output.resolve() == args.capture.resolve():
            raise ValueError("Report must not overwrite the original capture")
        with args.capture.open("rb") as stream:
            report = "\n".join(extract(stream, omitted_summary=args.omitted_summary)) + "\n"
        if args.output:
            args.output.write_text(report, encoding="utf-8")
        else:
            print(report, end="")
    except (OSError, ValueError) as err:
        print(f"Capture extraction failed: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
