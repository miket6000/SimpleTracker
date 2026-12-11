"""Phase 3.1 unit tests: v2air codec (frame build/parse, spec §7.4/§7.5).

Vectors are the spec Appendix A air block, cross-checked with the
v2bench reference encoder.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

import pytest

from fwtypes import Firmware

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from v2bench import encode_air  # noqa: E402
from v2bench import AIR_TYPES  # noqa: E402

INQ_REQ, INQ_REP, PAIR_CMD, PAIR_ACK = 0x01, 0x02, 0x03, 0x04
VOLT_REQ, VOLT_REP, NAK, TELEMETRY = 0x05, 0x06, 0x07, 0x20
GS, B = 0x1A2B3C4D, 0xA1B2C3D4


@pytest.fixture(scope="module")
def lib(firmware: Firmware):
    return firmware.lib


def build(lib, src, dst, t, payload=b""):
    out = (ctypes.c_ubyte * 34)()
    n = lib.v2air_build(out, src, dst, t, payload, len(payload))
    return n, bytes(out[:n])


def parse(lib, data: bytes):
    out = (ctypes.c_ubyte * 34)()
    ok = lib.v2air_parse(data, len(data), out)
    if not ok:
        return None
    return {
        "src": int.from_bytes(bytes(out[0:4]), "little"),
        "dst": int.from_bytes(bytes(out[4:8]), "little"),
        "type": out[8],
        "len": out[9],
        "payload": bytes(out[10:10 + out[9]]),
    }


def test_pair_cmd_matches_appendix_a(lib) -> None:
    payload = (434500000).to_bytes(4, "little") + bytes([9, 3])
    n, frame = build(lib, GS, B, PAIR_CMD, payload)
    # spec Appendix A: 4D 3C 2B 1A D4 C3 B2 A1 03 06 A0 F1 E5 19 09 03
    # (the spec's "= 15 bytes" annotation is an arithmetic slip: 4+4+1+1+6 = 16)
    assert frame == encode_air(GS, B, PAIR_CMD, payload)
    assert len(frame) == 16


def test_inq_req_broadcast_is_full_frame(lib) -> None:
    n, frame = build(lib, GS, 0xFFFFFFFF, INQ_REQ)
    assert n == 10
    assert frame[:4] == GS.to_bytes(4, "little")
    assert frame[4:8] == b"\xff\xff\xff\xff"
    assert frame[8:] == bytes([INQ_REQ, 0])


def test_pair_ack_full_form(lib) -> None:
    n, frame = build(lib, B, GS, PAIR_ACK)
    assert frame == B.to_bytes(4, "little") + GS.to_bytes(4, "little") \
        + bytes([PAIR_ACK, 0])
    assert n == 10


def test_telemetry_is_compact(lib) -> None:
    pkt = bytes(range(19))
    n, frame = build(lib, B, 0xFFFFFFFF, TELEMETRY, pkt)
    assert frame == B.to_bytes(4, "little") + bytes([TELEMETRY, 19]) + pkt
    assert n == 25


def test_nak_builder(lib) -> None:
    n, frame = build(lib, GS, B, NAK)
    assert n == 10 and frame[8] == NAK and frame[9] == 0


def test_parse_round_trips_all_forms(lib) -> None:
    for src, dst, t, payload in (
        (GS, B, PAIR_CMD, (434500000).to_bytes(4, "little") + bytes([9, 3])),
        (B, GS, PAIR_ACK, b""),
        (GS, 0xFFFFFFFF, INQ_REQ, b""),
        (B, 0xFFFFFFFF, TELEMETRY, bytes(19)),
    ):
        n, frame = build(lib, src, dst, t, payload)
        f = parse(lib, frame)
        assert f is not None
        assert f["src"] == src and f["type"] == t and f["payload"] == payload
        assert f["len"] == len(payload)
        # compact frames (type >= 0x20) report dst == 0 (not on the wire)
        if t >= 0x20:
            assert f["dst"] == 0
        else:
            assert f["dst"] == dst


def test_parse_rejects_malformed(lib) -> None:
    # full frame claiming 6 payload bytes but carrying 2
    bad = GS.to_bytes(4, "little") + B.to_bytes(4, "little") \
        + bytes([PAIR_CMD, 6]) + b"\x01\x02"
    assert parse(lib, bad) is None
    # unknown type < 0x20 in compact form (truncated full frame)
    bad2 = GS.to_bytes(4, "little") + bytes([INQ_REQ, 0])
    assert parse(lib, bad2) is None
    # oversized payload length claim
    bad3 = B.to_bytes(4, "little") + bytes([TELEMETRY, 25]) + bytes(25)
    assert parse(lib, bad3) is None


def test_parse_full_type_ge_0x20_when_length_disambiguates(lib) -> None:
    # a full TELEMETRY frame (dst present, len 2) must parse as full
    data = B.to_bytes(4, "little") + GS.to_bytes(4, "little") \
        + bytes([TELEMETRY, 2]) + b"\x01\x02"
    f = parse(lib, data)
    assert f is not None and f["dst"] == GS and f["len"] == 2
