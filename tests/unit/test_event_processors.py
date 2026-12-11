"""Event processor tests: v2 air frames (Phase 3.2), GPS forwarding."""

from __future__ import annotations

import ctypes

from fwtypes import Firmware, GpsPacket, AppContext

EVENT_LORA_TX_GPS = 2
EVENT_LORA_TX_AIR = 6
EVENT_LORA_RX = 3
MODE_TRACKER = 1
MODE_GROUND_STATION = 2

NMEA = b"$GNGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"

GS = 0x12345678          # the test context's uid (uidStr "12345678")
B = 0xECCEB7E8

V2AIR_PAIR_ACK = 0x04
V2AIR_TELEMETRY = 0x20
V2AIR_INQ_REP = 0x02
V2AIR_BROADCAST = 0xFFFFFFFF


def air_frame(src: int, dst: int, t: int, payload: bytes = b"") -> bytes:
    if t >= 0x20:
        return src.to_bytes(4, "little") + bytes([t, len(payload)]) + payload
    return (src.to_bytes(4, "little") + dst.to_bytes(4, "little")
            + bytes([t, len(payload)]) + payload)


def test_gps_tx_is_compact_telemetry_frame(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    ctx.uid = GS
    pkt = GpsPacket(time_s=45319)
    firmware.lib.processLoRaGpsTx(ctx_ptr, ctypes.byref(pkt))
    data = firmware.tx
    # compact: [src u32][type 0x20][len 19][19B packet]
    assert data == GS.to_bytes(4, "little") + bytes([V2AIR_TELEMETRY, 19]) \
        + bytes(GpsPacket(time_s=45319))


def test_inq_rep_collected_during_discovery(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    ctx.uid = GS
    firmware.lib.discovery_start()

    msg = ctypes.create_string_buffer(air_frame(B, GS, V2AIR_INQ_REP), 64)
    firmware.lib.processLoRaRx(ctx_ptr, msg, 10)
    assert firmware.lib.discovery_get_count() == 1


def test_inq_rep_for_another_gs_is_ignored(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    ctx.uid = GS
    firmware.lib.discovery_start()

    # rep addressed to a different GS uid
    msg = ctypes.create_string_buffer(
        air_frame(B, 0x99999999, V2AIR_INQ_REP), 64)
    firmware.lib.processLoRaRx(ctx_ptr, msg, 10)
    assert firmware.lib.discovery_get_count() == 0


def test_telemetry_from_unsubscribed_uid_is_dropped(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    ctx.uid = GS
    pkt = bytes(19)
    msg = ctypes.create_string_buffer(air_frame(B, 0, V2AIR_TELEMETRY, pkt), 64)
    firmware.lib.processLoRaRx(ctx_ptr, msg, 25)
    assert firmware.lib.test_tx_length() == 0


def test_gps_update_marks_fix_and_queues_every_second_packet(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    ctx.mode = MODE_TRACKER
    ctx.uid = GS
    sentence = ctypes.create_string_buffer(NMEA)

    firmware.lib.processGPSData(ctx_ptr, sentence)
    assert ctx.gpsFix is True
    event = firmware.pop_event()
    assert event is not None and event.type == EVENT_LORA_TX_GPS

    firmware.lib.processGPSData(ctx_ptr, sentence)
    assert firmware.pop_event() is None
