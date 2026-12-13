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

from fwtypes import Firmware, Event, AppContext, V2AirTx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from v2bench import Decoder, encode_frame  # noqa: E402

TYPE_CMD, TYPE_RSP_OK, TYPE_RSP_ERR, TYPE_EVT = 1, 2, 3, 4
EVENT_LORA_TX_AIR = 6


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
    assert payload[2:4] == (0x000B).to_bytes(2, "little")  # caps EVENTS|SUBSCRIBE|LOCAL_FIX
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


def test_hello_advertises_local_fix_cap(v2) -> None:
    """Gap-L closure: caps = EVENTS|SUBSCRIBE|LOCAL_FIX_STREAM (0x000B)."""
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    frames = device_frames(lib)
    assert frames[0][2][2:4] == (0x000B).to_bytes(2, "little")


def test_local_fix_stream_subscription_and_events(v2) -> None:
    """Gap-L closure: SUBSCRIBE uid=0 flags bit1 turns the GS's own fix
    stream on; each local fix emits EVT_LOCAL_FIX [pkt 19B]; flag bit1
    off (or no bit) turns it back off; the pseudo-row never goes
    offline."""
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    lib.test_set_tick(10000)

    # SUBSCRIBE uid=0 flags=0x02 (LOCAL_FIX_STREAM only)
    f = encode_frame(TYPE_CMD, 2, bytes([0x09]) + bytes(4) + bytes([0x02]))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK

    # a local fix arrives (GS mode, processGPSData packs it)
    from fwtypes import AppContext
    ctx = ctypes.cast(ctx_ptr, ctypes.POINTER(AppContext)).contents
    ctx.mode = 2  # ground station
    sentence = ctypes.create_string_buffer(
        b"$GNGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47")
    lib.processGPSData(ctx_ptr, sentence)
    frames = device_frames(lib)
    local = [fr for fr in frames if fr[0] == TYPE_EVT and fr[2][0] == 0x09]
    assert len(local) == 1 and len(local[0][2]) == 20  # ev + 19 B packet

    # turning it off: SUBSCRIBE uid=0 flags=0
    f = encode_frame(TYPE_CMD, 3, bytes([0x09]) + bytes(4) + bytes([0x00]))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    device_frames(lib)
    lib.processGPSData(ctx_ptr, sentence)
    frames = device_frames(lib)
    assert not [fr for fr in frames if fr[0] == TYPE_EVT and fr[2][0] == 0x09]

    # the pseudo-row never goes offline
    lib.test_set_tick(10000 + 30000)
    lib.v2_poll(ctx_ptr)
    frames = device_frames(lib)
    assert not [fr for fr in frames if fr[0] == TYPE_EVT and fr[2][0] == 0x07]


def test_unknown_opcode_gets_bad_opcode(v2) -> None:
    """Phase 3.3 gate fix: all spec'd opcodes implemented -> an unknown
    opcode is BAD_OPCODE(2) (spec §3.2), not NOT_SUPPORTED."""
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    f = encode_frame(TYPE_CMD, 2, bytes([0x77]))   # unassigned opcode
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_ERR and frames[0][2][0] == 2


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


# ---- Phase 2.3: subscriptions + DISCOVER + VOLTAGE_REQ ------------------

def subs_cmd(seq: int, op: int, uid: int, flags: int | None = None) -> bytes:
    payload = bytes([op]) + uid_bytes(uid)
    if flags is not None:
        payload += bytes([flags])
    return encode_frame(TYPE_CMD, seq, payload)


def test_subscribe_round_trip(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    uid_b = 0xECCEB7E8

    f = subs_cmd(2, 0x09, uid_b, 0)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK

    f = subs_cmd(3, 0x0B, 0)  # SUBS_READ
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    _, _, payload = device_frames(lib)[0]
    assert payload == bytes([1]) + uid_bytes(uid_b) + bytes([0])

    f = subs_cmd(4, 0x0A, uid_b)  # UNSUBSCRIBE
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK

    f = subs_cmd(5, 0x0B, 0)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][2] == bytes([0])

    f = subs_cmd(6, 0x0A, uid_b)  # unsubscribe again -> NO_SUB(7)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_ERR and frames[0][2][0] == 7


def test_subscribe_table_full(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    seq = 2
    for uid in (0x11111111, 0x22222222, 0x33333333, 0x44444444):
        f = subs_cmd(seq, 0x09, uid, 0)
        lib.v2_usb_rx(ctx_ptr, f, len(f))
        assert device_frames(lib)[0][0] == TYPE_RSP_OK
        seq += 1
    f = subs_cmd(seq, 0x09, 0x55555555, 0)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    _, _, payload = device_frames(lib)[0]
    assert payload[0] == 3 and payload[1:] == b"SUBS_FULL"


def test_discover_streams_events(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    lib.test_set_tick(1000)

    f = encode_frame(TYPE_CMD, 2, bytes([0x05]))  # DISCOVER defaults
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK
    # the v2 air INQ_REQ broadcast frame was queued
    ev = firmware_event(lib)
    assert ev is not None and ev.type == EVENT_LORA_TX_AIR
    pkt = ctypes.cast(ev.data, ctypes.POINTER(V2AirTx)).contents
    assert bytes(pkt.frame[:pkt.len]) == GS_UID.to_bytes(4, "little") \
        + b"\xff\xff\xff\xff" + bytes([0x01, 0])

    # a tracker answers: INQ_REP full frame (src=B, dst=GS)
    msg = ctypes.create_string_buffer(
        (0xECCEB7E8).to_bytes(4, "little") + GS_UID.to_bytes(4, "little")
        + bytes([0x02, 0]), 64)
    lib.processLoRaRx(ctx_ptr, msg, 10)
    lib.v2_poll(ctx_ptr)  # events stream from the poll/tick
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_EVT and frames[0][2] == bytes([0x01]) \
        + uid_bytes(0xECCEB7E8) + bytes([256 - 60 & 0xFF])

    # window elapses -> EVT_DISCOVERY_DONE count=1
    lib.test_set_tick(7000)
    lib.v2_poll(ctx_ptr)
    frames = device_frames(lib)
    assert frames[-1][0] == TYPE_EVT and frames[-1][2] == bytes([0x02, 1])


def firmware_event(lib):
    import ctypes
    ev = Event()
    if lib.eventQueue_pop(ctypes.byref(ev)):
        return ev
    return None


def test_discover_cancel_reports_partial(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)

    f = encode_frame(TYPE_CMD, 2, bytes([0x05]))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    device_frames(lib)
    f = encode_frame(TYPE_CMD, 3, bytes([0x06]))  # DISCOVER_CANCEL
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK
    lib.v2_poll(ctx_ptr)
    frames = device_frames(lib)
    assert frames[-1][0] == TYPE_EVT and frames[-1][2] == bytes([0x02, 0])


def test_voltage_req_and_reply(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    uid_b = 0xECCEB7E8

    f = encode_frame(TYPE_CMD, 2, bytes([0x0D]) + uid_bytes(uid_b))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK
    frame = air_tx_frame(lib)
    assert frame == GS_UID.to_bytes(4, "little") + uid_bytes(uid_b) \
        + bytes([0x05, 0])

    # tracker replies with a VOLT_REP frame [src=B][dst=GS][06][02][mv]
    msg = ctypes.create_string_buffer(
        uid_bytes(uid_b) + GS_UID.to_bytes(4, "little")
        + bytes([0x06, 2]) + (3850).to_bytes(2, "little"), 64)
    lib.processLoRaRx(ctx_ptr, msg, 12)
    lib.v2_poll(ctx_ptr)
    frames = device_frames(lib)
    assert frames[-1][0] == TYPE_EVT
    # EVT_VOLTAGE: [ev][uid u32][mv u16le][rssi i8]; mv 3850 = 0x0F0E
    assert frames[-1][2] == bytes([0x05]) + uid_bytes(uid_b) \
        + (3850).to_bytes(2, "little") + bytes([256 - 60 & 0xFF])

    # a stale reply (no pending request) is ignored, not re-answered
    msg = ctypes.create_string_buffer(
        uid_bytes(uid_b) + GS_UID.to_bytes(4, "little")
        + bytes([0x06, 2]) + (3850).to_bytes(2, "little"), 64)
    lib.processLoRaRx(ctx_ptr, msg, 12)
    assert firmware_event(lib) is None


# ---- Phase 2.4: PAIR + AUTO_PAIR + PAIR_STATUS/TELEMETRY/OFFLINE --------

def pair_cmd(seq: int, uid: int, freq: int, sf: int, bw: int) -> bytes:
    return encode_frame(TYPE_CMD, seq,
                        bytes([0x07]) + uid_bytes(uid) + u32le(freq)
                        + bytes([sf, bw]))


GS_UID = 0xD0F85E68   # the v2 fixture's ctx.uid


def pair_ack_frame(sender_uid: int) -> bytes:
    # v2 air PAIR_ACK: full frame [src=tracker][dst=GS][04][00]
    return sender_uid.to_bytes(4, "little") + GS_UID.to_bytes(4, "little") \
        + bytes([0x04, 0])


def air_tx_frame(lib) -> bytes | None:
    """Pop the queued EVENT_LORA_TX_AIR and return its frame bytes."""
    ev = firmware_event(lib)
    if ev is None or ev.type != EVENT_LORA_TX_AIR:
        return None
    pkt = ctypes.cast(ev.data, ctypes.POINTER(V2AirTx)).contents
    return bytes(pkt.frame[:pkt.len])


def test_pair_flow_and_blocked(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    uid_b = 0xECCEB7E8

    f = pair_cmd(2, uid_b, 434_500_000, 9, 4)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_OK
    # the v2 air PAIR_CMD frame was queued
    frame = air_tx_frame(lib)
    assert frame == GS_UID.to_bytes(4, "little") + uid_bytes(uid_b) \
        + bytes([0x03, 6]) + (434_500_000).to_bytes(4, "little") + bytes([9, 4])
    # v1 pending-config logic
    ctx = ctypes.cast(ctx_ptr, ctypes.POINTER(AppContext)).contents
    assert ctx.pendingFreq == 434_500_000 and ctx.pendingSF == 9 \
        and ctx.pendingBW == 4

    # ACK arrives on the discovery channel -> EVT_PAIR_STATUS ACKED,
    # GS applies the channel, uid marked paired
    msg = ctypes.create_string_buffer(pair_ack_frame(uid_b), 64)
    lib.processLoRaRx(ctx_ptr, msg, 10)
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_EVT and frames[0][2][0] == 0x03
    assert frames[0][2][1:5] == uid_bytes(uid_b)
    assert frames[0][2][5] == 0          # ACKED
    assert ctx.pendingFreq == 0          # consumed
    assert lib.test_config_calls() == 1  # channel switch applied

    # PAIR again for the paired uid -> BLOCKED(8)
    f = pair_cmd(3, uid_b, 434_500_000, 9, 4)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_ERR and frames[0][2][0] == 8


def test_pair_timeout(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    lib.test_set_tick(10000)

    f = pair_cmd(2, 0xECCEB7E8, 434_500_000, 9, 4)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    device_frames(lib)
    lib.test_set_tick(10000 + 9000)
    lib.v2_poll(ctx_ptr)
    frames = device_frames(lib)
    assert frames[-1][0] == TYPE_EVT and frames[-1][2][0] == 0x03
    assert frames[-1][2][5] == 1         # TIMEOUT


def test_subscribe_auto_pair(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    uid_b = 0xECCEB7E8

    # AUTO_PAIR for a fresh uid runs the pair flow with the current GS
    # settings (434000000/9/4 defaults)
    f = subs_cmd(2, 0x09, uid_b, 1)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_OK
    frame = air_tx_frame(lib)
    assert frame == GS_UID.to_bytes(4, "little") + uid_bytes(uid_b) \
        + bytes([0x03, 6]) + (434_000_000).to_bytes(4, "little") + bytes([9, 4])

    # simulate the ACK; then a second AUTO_PAIR subscribe must NOT re-issue
    msg = ctypes.create_string_buffer(pair_ack_frame(uid_b), 64)
    lib.processLoRaRx(ctx_ptr, msg, 10)
    device_frames(lib)
    f = subs_cmd(3, 0x09, uid_b, 1)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK
    assert air_tx_frame(lib) is None   # no new pair command queued


def test_telemetry_and_offline_events(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    uid_b = 0xECCEB7E8

    f = subs_cmd(2, 0x09, uid_b, 0)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    device_frames(lib)
    lib.test_set_tick(100000)

    # telemetry from the subscribed uid -> EVT_TELEMETRY [uid][rssi][pkt19]
    pkt = bytes(19)
    pkt = pkt[:2] + (1).to_bytes(2, "little") + pkt[4:]  # time_s = 1
    msg = ctypes.create_string_buffer(
        uid_bytes(uid_b) + bytes([0x20, 19]) + pkt, 128)
    lib.processLoRaRx(ctx_ptr, msg, 25)
    frames = device_frames(lib)
    assert frames[-1][0] == TYPE_EVT and frames[-1][2][0] == 0x04
    assert frames[-1][2][1:5] == uid_bytes(uid_b)
    assert frames[-1][2][6:25] == pkt

    # 10 s of silence -> EVT_OFFLINE age>=10, exactly once
    lib.test_set_tick(100000 + 12000)
    lib.v2_poll(ctx_ptr)
    frames = device_frames(lib)
    assert frames[-1][0] == TYPE_EVT and frames[-1][2][0] == 0x07
    assert frames[-1][2][1:5] == uid_bytes(uid_b)
    assert int.from_bytes(frames[-1][2][5:7], "little") == 12
    lib.v2_poll(ctx_ptr)
    assert len(device_frames(lib)) == 0  # exactly once

    # new telemetry re-arms the watcher
    msg = ctypes.create_string_buffer(
        uid_bytes(uid_b) + bytes([0x20, 19]) + bytes(19), 128)
    lib.processLoRaRx(ctx_ptr, msg, 25)
    device_frames(lib)
    lib.test_set_tick(100000 + 30000)
    lib.v2_poll(ctx_ptr)
    frames = device_frames(lib)
    assert frames[-1][0] == TYPE_EVT and frames[-1][2][0] == 0x07

    # telemetry from an unsubscribed uid is dropped
    msg = ctypes.create_string_buffer(
        (0x11111111).to_bytes(4, "little") + bytes([0x20, 19]) + bytes(19), 128)
    lib.processLoRaRx(ctx_ptr, msg, 25)
    assert len(device_frames(lib)) == 0


# ---- Phase 2.5: DBG + SETTINGS + FACTORY --------------------------------

def settings_get(lib, ctx_ptr, seq: int) -> bytes:
    f = encode_frame(TYPE_CMD, seq, bytes([0x0E]))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    return frames[0][2]


def test_debug_mode_gates_dbg_frames(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    lib.test_set_tick(5000)

    # air RX with debug OFF: no DBG frames (an INQ_REP frame from B)
    msg = ctypes.create_string_buffer(
        (0xECCEB7E8).to_bytes(4, "little") + GS_UID.to_bytes(4, "little")
        + bytes([0x02, 0]), 64)
    lib.processLoRaRx(ctx_ptr, msg, 10)
    assert len(device_frames(lib)) == 0

    # DEBUG_MODE 1 -> RSP_OK; air RX now streams DBG lines
    f = encode_frame(TYPE_CMD, 2, bytes([0x14, 1]))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    device_frames(lib)
    lib.processLoRaRx(ctx_ptr, msg, 10)
    frames = device_frames(lib)
    dbg = [fr for fr in frames if fr[0] == 5]
    assert len(dbg) == 1 and dbg[0][2] == b"RX len=10 rssi=-60\n"
    # DEBUG_MODE 0 -> silent again
    f = encode_frame(TYPE_CMD, 3, bytes([0x14, 0]))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    device_frames(lib)
    lib.processLoRaRx(ctx_ptr, msg, 10)
    assert len(device_frames(lib)) == 0


def test_settings_get_set(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)

    payload = settings_get(lib, ctx_ptr, 2)
    n = payload[0]
    assert n == 8   # f s b c d o p m
    table = {payload[1 + i * 5]: int.from_bytes(payload[2 + i * 5:6 + i * 5],
                                               "little") for i in range(n)}
    assert table == {ord('f'): 434000000, ord('s'): 9, ord('b'): 4,
                     ord('c'): 1, ord('d'): 22, ord('o'): 150,
                     ord('p'): 8, ord('m'): 1}

    # SET b 2 -> radio re-applied, GET shows it
    before = lib.test_config_calls()
    f = encode_frame(TYPE_CMD, 3, bytes([0x0F]) + b'b' + u32le(2))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK
    assert lib.test_config_calls() == before + 1
    payload = settings_get(lib, ctx_ptr, 4)
    assert int.from_bytes(payload[2 + 2 * 5:6 + 2 * 5], "little") == 2

    # corrupt-prone envelope cell -> BAD_ARG, value not applied
    f = encode_frame(TYPE_CMD, 5, bytes([0x0F]) + b's' + u32le(11))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][2][0] == 3
    payload = settings_get(lib, ctx_ptr, 6)
    assert int.from_bytes(payload[2 + 1 * 5:6 + 1 * 5], "little") == 9

    # unknown label -> BAD_ARG
    f = encode_frame(TYPE_CMD, 7, bytes([0x0F]) + b'z' + u32le(1))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][2][0] == 3


def test_evt_lora_rx_for_paired_unsubscribed(v2) -> None:
    """Phase 4: telemetry from the PAIRED uid while not subscribed
    streams as EVT_LORA_RX [uid][rssi][len][payload] (spec §6.1, narrowed
    trigger per the plan; payload = the packet verbatim)."""
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    # pair without subscribing (direct PAIR + ACK)
    f = pair_cmd(2, 0xECCEB7E8, 434_500_000, 9, 4)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    device_frames(lib)
    msg = ctypes.create_string_buffer(pair_ack_frame(0xECCEB7E8), 64)
    lib.processLoRaRx(ctx_ptr, msg, 10)
    device_frames(lib)  # drain the PAIR_STATUS

    pkt = bytes(19)
    msg = ctypes.create_string_buffer(
        uid_bytes(0xECCEB7E8) + bytes([0x20, 19]) + pkt, 128)
    lib.processLoRaRx(ctx_ptr, msg, 25)
    frames = device_frames(lib)
    # spec §6.1 layout: [ev][uid][rssi][len][payload]
    assert frames[-1][0] == TYPE_EVT and frames[-1][2][0] == 0x06
    assert frames[-1][2][1:5] == uid_bytes(0xECCEB7E8)
    assert frames[-1][2][5] == 256 - 60 & 0xFF   # rssi
    assert frames[-1][2][6] == 19                # len
    assert frames[-1][2][7:26] == pkt            # packet verbatim

    # telemetry from an UNKNOWN uid stays silent
    msg = ctypes.create_string_buffer(
        (0x99999999).to_bytes(4, "little") + bytes([0x20, 19]) + pkt, 128)
    lib.processLoRaRx(ctx_ptr, msg, 25)
    assert len(device_frames(lib)) == 0


def test_subscribe_auto_pair_rejects_invalid(v2) -> None:
    """Phase 4: AUTO_PAIR propagates start_pair() failure (uid=0) as
    BAD_ARG with no row created - the host's pair-status contract holds."""
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    f = subs_cmd(2, 0x09, 0, 1)   # uid 0 + AUTO_PAIR
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    frames = device_frames(lib)
    assert frames[0][0] == TYPE_RSP_ERR and frames[0][2][0] == 3
    f = subs_cmd(3, 0x0B, 0)      # SUBS_READ: no row
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][2] == bytes([0])
    assert air_tx_frame(lib) is None   # no pair command went out


def test_discover_window_only_args(v2) -> None:
    """Phase 4: DISCOVER with the window alone (len 3) is legal."""
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    f = encode_frame(TYPE_CMD, 2, bytes([0x05, 0x58, 0x02]))  # 600 ms
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    assert device_frames(lib)[0][0] == TYPE_RSP_OK
    lib.v2_send_evt(0x01, uid_bytes(0xECCEB7E8) + bytes([200]), 5)
    device_frames(lib)


def test_offline_fires_for_never_heard(v2) -> None:
    """Phase 4: a subscribed uid that is NEVER heard reports EVT_OFFLINE
    ~10 s after subscription (spec §6.1)."""
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    lib.test_set_tick(50000)
    f = subs_cmd(2, 0x09, 0xECCEB7E8, 0)
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    device_frames(lib)
    lib.test_set_tick(50000 + 12000)
    lib.v2_poll(ctx_ptr)
    frames = device_frames(lib)
    assert frames[-1][0] == TYPE_EVT and frames[-1][2][0] == 0x07
    assert int.from_bytes(frames[-1][2][5:7], "little") == 12


def test_factory_and_persistence_stubs(v2) -> None:
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    for op in (0x10, 0x11, 0x13):   # SAVE / RELOAD / FACTORY
        f = encode_frame(TYPE_CMD, 2, bytes([op]))
        lib.v2_usb_rx(ctx_ptr, f, len(f))
        frames = device_frames(lib)
        assert frames[0][0] == TYPE_RSP_ERR and frames[0][2][0] == 5, hex(op)


# ---- Gate-review blocking fixes -----------------------------------------

def send_air_cmd(seq: int, dst: int, atype: int, payload: bytes = b"") -> bytes:
    return encode_frame(TYPE_CMD, seq, bytes([0x0C]) + uid_bytes(dst)
                        + bytes([atype]) + payload)


def test_two_air_tx_commands_in_one_tick_both_transmit(v2) -> None:
    """Blocking fix 1: the old single staging buffer lost the first of two
    back-to-back air TX commands (both events pointed at one buffer)."""
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)
    # both commands in one 64-byte CDC read (legal per spec §2.1)
    stream = send_air_cmd(2, 0x11111111, 0x01) + send_air_cmd(3, 0x22222222, 0x01)
    lib.v2_usb_rx(ctx_ptr, stream, len(stream))
    frames = [air_tx_frame(lib) for _ in range(2)]
    assert all(f is not None for f in frames)
    assert frames[0] == GS_UID.to_bytes(4, "little") \
        + (0x11111111).to_bytes(4, "little") + bytes([0x01, 0])
    assert frames[1] == GS_UID.to_bytes(4, "little") \
        + (0x22222222).to_bytes(4, "little") + bytes([0x01, 0])


def test_ring_backpressure_stays_frame_aligned(v2) -> None:
    """Blocking fix 2: under host backpressure the eviction must keep the
    USB stream frame-aligned (the old design compacted a partially flushed
    remainder mid-frame - eviction then read garbage), report evictions
    via EVT_OVERFLOW, and never evict frames already in the CDC FIFO."""
    import time
    lib, ctx_ptr = v2
    lib.v2_usb_rx(ctx_ptr, hello_cmd(1), len(hello_cmd(1)))
    device_frames(lib)  # drain the HELLO response

    # Host not reading: total sink capacity is CDC FIFO 64 + tail 138 +
    # ring 256 = 458 B. Queue ~736 B (16 x [RSP 11 B + EVT 35 B]) to force
    # multiple evictions of queued events.
    for i in range(16):
        payload = bytes([i]) * 24
        f = encode_frame(TYPE_CMD, 10 + i, bytes([0x01]))
        lib.v2_usb_rx(ctx_ptr, f, len(f))
        # queue an EVT directly through v2_send_evt (24-byte data)
        lib.v2_send_evt(0x04, payload, 24)

    # now drain the fake CDC completely, flushing as space frees
    out = bytearray()
    for _ in range(64):
        chunk = (ctypes.c_char * 256)()
        got = lib.test_cdc_read(chunk, 256)
        out.extend(chunk[:got])
        lib.v2_flush()

    # everything that came out must decode with ZERO drops (frame-aligned)
    dec = Decoder()
    frames = dec.feed(bytes(out))
    assert dec.drop_count == 0, f"stream corrupt: drop_count={dec.drop_count}"
    evts = [f for f in frames if f[0] == TYPE_EVT]
    overflows = [f for f in evts if f[2][0] == 0x08]
    assert len(overflows) >= 1          # evictions were reported
    # every EVT that survived carries the right event id and full payload
    for f in evts:
        if f[2][0] != 0x08:
            assert f[2][0] == 0x04 and len(f[2]) == 25
