"""Phase 2.1 unit tests: v2proto CRC, RX framer, dispatcher, DFU boot.

The real v2proto.c runs against the fake 64-byte CDC (fakes.c). Wire vectors
are generated with tools/v2bench.py (the reference codec) — the same vectors
as spec Appendix A.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

import pytest

from fwtypes import Firmware

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from v2bench import Decoder, encode_frame  # noqa: E402

TYPE_CMD, TYPE_RSP_OK, TYPE_RSP_ERR, TYPE_EVT = 1, 2, 3, 4


def device_frames(lib) -> list:
    """Read everything the fake CDC holds and decode it."""
    out = ctypes.create_string_buffer(512)
    got = lib.test_cdc_read(out, 512)
    dec = Decoder()
    return list(dec.feed(bytes(out[:got])))


def uid_bytes(uid: int) -> bytes:
    return int(uid & 0xFFFFFFFF).to_bytes(4, "little")


def hello_cmd(seq: int = 1) -> bytes:
    return encode_frame(TYPE_CMD, seq, bytes([0x00]))


def info_cmd(seq: int = 2) -> bytes:
    return encode_frame(TYPE_CMD, seq, bytes([0x01]))


@pytest.fixture()
def v2(firmware: Firmware):
    lib = firmware.lib
    lib.test_cdc_reset(True)
    lib.v2_test_reset_all()
    ctx, ctx_ptr = firmware.new_context()
    ctx.uid = 0xD0F85E68
    ctx.lora = lib.test_new_lora()
    return lib, ctx_ptr


def u32le(v: int) -> bytes:
    return v.to_bytes(4, "little")


def radio_config_cmd(seq: int, freq: int, sf: int, bw: int, cr: int,
                     pwr: int = 22) -> bytes:
    return encode_frame(TYPE_CMD, seq, bytes([0x03]) + u32le(freq)
                        + bytes([sf, bw, cr, pwr & 0xFF]))


def radio_read_cmd(seq: int = 4) -> bytes:
    return encode_frame(TYPE_CMD, seq, bytes([0x04]))


def test_crc16_matches_appendix_a_vectors(v2) -> None:
    lib, _ = v2
    # frame 1 body = VER..payload end of the Appendix-A HELLO cmd
    body = bytes.fromhex("02 01 01 00 01 00 00".replace(" ", ""))
    assert lib.crc16_usb(body, len(body)) == 0x49EC
    # and the reference codec's wire bytes store that value little-endian
    frame = hello_cmd(1)
    assert frame[-2:] == (0x49EC).to_bytes(2, "little")


def test_hello_answers_spec_layout(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    frames = device_frames(lib)
    assert len(frames) == 1
    ctype, seq, payload = frames[0]
    assert ctype == TYPE_RSP_OK and seq == 1
    assert payload[:2] == bytes([2, 0])          # fw 2.0
    assert payload[2:4] == (3).to_bytes(2, "little")  # caps EVENTS|SUBSCRIBE
    assert payload[4:8] == uid_bytes(0xD0F85E68)
    assert len(payload) == 8


def test_pre_hello_commands_get_not_supported(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, info_cmd(7), len(info_cmd(7)))
    frames = device_frames(lib)
    assert len(frames) == 1
    ctype, seq, payload = frames[0]
    assert ctype == TYPE_RSP_ERR and seq == 7 and payload[0] == 5


def test_corrupt_crc_frame_is_dropped_and_counted(v2) -> None:
    lib, ctx_ptr = v2
    good = hello_cmd(1)
    corrupt = bytearray(hello_cmd(2))
    corrupt[-1] ^= 0xFF
    stream = good + bytes(corrupt) + hello_cmd(3)
    lib.v2_usb_rx(ctx_ptr, stream, len(stream))
    frames = device_frames(lib)
    assert [f[1] for f in frames] == [1, 3]      # the corrupt one vanished
    assert all(f[0] == TYPE_RSP_OK for f in frames)
    assert lib.v2_test_drops() == 1


def test_oversized_len_is_dropped(v2) -> None:
    lib, ctx_ptr = v2
    bad = bytearray(hello_cmd(1))
    bad[6] = 0x81  # LEN = 129 > 128
    bad[-2] = bad[-1] = 0x00
    lib.v2_usb_rx(ctx_ptr, bytes(bad) + hello_cmd(2), len(bad) + len(hello_cmd(2)))
    frames = device_frames(lib)
    assert [f[1] for f in frames] == [2]
    assert lib.v2_test_drops() >= 1


def test_byte_at_a_time_feeding(v2) -> None:
    lib, ctx_ptr = v2
    frame = hello_cmd(9)
    for b in frame:
        lib.v2_usb_rx(ctx_ptr, bytes([b]), 1)
    frames = device_frames(lib)
    assert len(frames) == 1 and frames[0][1] == 9


def test_reboot_replies_then_resets(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)  # drain the HELLO response
    lib.v2_usb_rx(ctx_ptr, encode_frame(TYPE_CMD, 2, bytes([0x12])),
                  11)
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_OK and frames[0][1] == 2
    assert lib.test_reboot_count() == 1


def test_dfu_boot_bench_extension(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    lib.v2_usb_rx(ctx_ptr, encode_frame(TYPE_CMD, 3, bytes([0xF0])), 11)
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_OK and frames[0][1] == 3
    assert lib.test_dfu_calls() == 1


def test_reconnect_without_hello_is_rejected_again(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    lib.v2_test_clear_hello()
    lib.v2_usb_rx(ctx_ptr, info_cmd(8), len(info_cmd(8)))
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_ERR and frames[0][2][0] == 5


# ---- Phase 2.2: INFO / RADIO_CONFIG / RADIO_READ ------------------------

DEFAULT_INFO_RADIO = u32le(434_000_000) + bytes([9, 4, 1, 22])


def test_info_payload_layout(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    lib.v2_usb_rx(ctx_ptr, info_cmd(2), len(info_cmd(2)))
    frames = device_frames(lib)
    ctype, seq, payload = frames[0]
    assert ctype == TYPE_RSP_OK and seq == 2
    assert payload[:8] == DEFAULT_INFO_RADIO
    assert payload[8] == 0            # mode: ground station
    assert payload[9:11] == u32le(3700)[:2]   # vbat_mv
    assert payload[15] == 0           # fw_sel reserved
    assert len(payload) == 16


def test_radio_config_round_trip(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    f = radio_config_cmd(3, 434_500_000, 9, 3, 1)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_OK and frames[0][1] == 3

    f = radio_read_cmd(4)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    ctype, seq, payload = frames[0]
    assert ctype == TYPE_RSP_OK and seq == 4
    assert payload == u32le(434_500_000) + bytes([9, 3, 1, 22])
    assert lib.test_config_calls() == 1    # radio was re-applied


def test_radio_config_bad_args(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)

    # sf below the valid range (spec: 5..12)
    f = radio_config_cmd(5, 434_000_000, 4, 3, 1)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][2][0] == 3  # BAD_ARG

    # corrupt-prone envelope cell (SF11/BW62.5, Tsym 32.8 ms)
    f = radio_config_cmd(6, 434_500_000, 11, 3, 1)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][2][0] == 3  # BAD_ARG

    # wrong payload length
    f = encode_frame(TYPE_CMD, 7, bytes([0x03]) + u32le(1))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][2][0] == 1  # BAD_LEN

    # nothing applied
    assert lib.test_config_calls() == 0
