"""Offline HCI snoop parser contract; synthetic packets, no device identifiers."""
from __future__ import annotations

import importlib.util
import io
from pathlib import Path
import struct

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "extract-ultimea-snoop.py"
spec = importlib.util.spec_from_file_location("ultimea_capture_extractor", SCRIPT)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def frame(header, group, cmd, data=b""):
    return bytes([header, len(data), 0, group, cmd, *data, (0xAA+group+cmd+sum(data)) & 255])


def acl(handle, boundary, payload):
    return b"\x02" + struct.pack("<HH", handle | boundary << 12, len(payload)) + payload


def l2cap(opcode, value, cid=4):
    att = bytes([opcode, 0x11, 0x00]) + value
    return struct.pack("<HH", len(att), cid) + att


def snoop(*packets):
    stream = io.BytesIO(struct.pack(">8sII", b"btsnoop\x00", 1, 1002))
    stream.seek(0, io.SEEK_END)
    for i, (direction, packet) in enumerate(packets):
        stream.write(struct.pack(">IIIIQ", len(packet), len(packet), direction, 0, i*1_000_000))
        stream.write(packet)
    stream.seek(0)
    return stream


def test_extract_valid_write_and_fragmented_notification_only():
    tx = frame(0xAA, 2, 3, b"\x0f")
    rx = frame(0xBB, 2, 3, b"\x0f")
    fragmented = l2cap(0x1B, rx)
    result = mod.extract(snoop(
        (0, acl(1, 2, l2cap(0x52, tx))),
        (1, acl(1, 2, fragmented[:7])),
        (0, acl(2, 2, l2cap(0x52, b"not ultimea"))),
        (1, acl(1, 1, fragmented[7:])),
    ))
    assert "# Exported frames: 2; omitted valid frames: 0" in result
    assert result[3] == "+0.000s link=1 APP->BAR 02:03 " + tx.hex(" ")
    assert result[4] == "+3.000s link=1 BAR->APP 02:03 " + rx.hex(" ")


def test_omits_identity_name_and_nonprotocol_traffic():
    frames = [
        (1, acl(1, 2, l2cap(0x1B, frame(0xBB, 1, 4, b"TEST-SERIAL")))),
        (0, acl(1, 2, l2cap(0x52, frame(0xAA, 2, 1, b"PRIVATE NAME")))),
        (1, acl(1, 2, l2cap(0x1B, frame(0xBB, 0, 1, b"\x01\x02")))),
        (1, acl(1, 2, l2cap(0x1B, frame(0xBB, 1, 2, b"PRIVATE NICKNAME")))),
        (0, acl(1, 2, l2cap(0x52, frame(0xAA, 2, 3, b"\x10"), cid=5))),
        (1, acl(1, 2, l2cap(0x1B, frame(0xBB, 2, 3, b"\x10")[:-1] + b"\xff"))),
        (1, acl(1, 2, l2cap(0x1B, frame(0xAA, 2, 3, b"\x10")))),
    ]
    report = mod.extract(snoop(*frames))
    assert len(report) == 3
    assert "# Exported frames: 0; omitted valid frames: 4" in report


def test_unknown_short_controls_and_safe_eq_curve_are_preserved():
    curve = b"\x08" + b"".join(struct.pack("<Hh", frequency, 0) for frequency in mod.FREQUENCIES)
    tx = frame(0xAA, 2, 0x19, b"\x02\x03")
    rx = frame(0xBB, 2, 4, curve)
    report = mod.extract(snoop(
        (0, acl(1, 2, l2cap(0x12, tx))),
        (1, acl(1, 2, l2cap(0x1D, rx))),
    ))
    assert report[3].endswith(tx.hex(" "))
    assert report[4].endswith(rx.hex(" "))


def test_unsupported_format_and_truncated_record_fail_clearly():
    with pytest.raises(ValueError, match="Expected"):
        mod.extract(io.BytesIO(struct.pack(">8sII", b"btsnoop\x00", 1, 1001)))
    with pytest.raises(ValueError, match="Truncated"):
        mod.extract(io.BytesIO(struct.pack(">8sII", b"btsnoop\x00", 1, 1002) + b"x"))


def test_opt_in_omitted_summary_is_payload_free_and_keeps_default_unchanged():
    serial = frame(0xBB, 1, 4, b"TEST-SERIAL")
    auth = frame(0xAA, 0, 1, b"\x9a\x8b")
    volume = frame(0xBB, 2, 3, b"\x05")
    vendor = frame(0xBB, 2, 0x20, b"\x11\x22\x33\x44\x55")
    packets = (
        (1, acl(0xabc, 2, l2cap(0x1b, serial))),
        (0, acl(0xabc, 2, l2cap(0x52, auth))),
        (1, acl(0xabc, 2, l2cap(0x1b, volume))),
        (1, acl(0xabc, 2, l2cap(0x1b, vendor))),
    )
    ordinary = mod.extract(snoop(*packets))
    assert ordinary[3:] == ["+0.000s link=1 BAR->APP 02:03 " + volume.hex(" ")]
    summary = mod.extract(snoop(*packets), omitted_summary=True)
    assert summary[2] == "# Exported frames: 1; omitted valid frames: 3"
    assert summary[3:] == [
        "# omitted +0.000s link=1 BAR->APP 01:04 payload_len=11",
        "# omitted +1.000s link=1 APP->BAR 00:01 payload_len=2",
        "+2.000s link=1 BAR->APP 02:03 " + volume.hex(" "),
        "# omitted +3.000s link=1 BAR->APP 02:20 payload_len=5",
    ]
    text = "\n".join(summary)
    for prohibited in ("TEST-SERIAL", serial.hex(" "), auth.hex(" "), vendor.hex(" "), "abc"):
        assert prohibited not in text


def test_omitted_summary_works_without_any_allowlisted_frames():
    private = frame(0xBB, 1, 2, b"PRIVATE NICKNAME")
    result = mod.extract(snoop((1, acl(1, 2, l2cap(0x1b, private)))),
                         omitted_summary=True)
    assert result[2] == "# Exported frames: 0; omitted valid frames: 1"
    assert result[3:] == ["# omitted +0.000s link=1 BAR->APP 01:02 payload_len=16"]


def test_candidate_standby_info_exports_only_narrow_numeric_data():
    tx = frame(0xAA, 1, 0x0B)
    rx = frame(0xBB, 1, 0x0B, b"\x06")
    invalid = frame(0xBB, 1, 0x0B, b"\x07")
    text_payload = frame(0xBB, 1, 0x0B, b"PRIVATE")
    report = mod.extract(snoop(
        (0, acl(1, 2, l2cap(0x52, tx))),
        (1, acl(1, 2, l2cap(0x1B, rx))),
        (1, acl(1, 2, l2cap(0x1B, invalid))),
        (1, acl(1, 2, l2cap(0x1B, text_payload))),
    ))
    assert report[2] == "# Exported frames: 2; omitted valid frames: 2"
    assert report[3].endswith(tx.hex(" "))
    assert report[4].endswith(rx.hex(" "))
