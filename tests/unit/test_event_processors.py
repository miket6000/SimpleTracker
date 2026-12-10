"""Event processor tests: UID framing, discovery replies, GPS forwarding."""

from __future__ import annotations

import ctypes

from fwtypes import Firmware, GpsPacket

EVENT_LORA_TX = 2
EVENT_LORA_TX_GPS = 3
MODE_TRACKER = 1

NMEA = b"$GNGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"


def test_lora_tx_prefixes_uid(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    firmware.lib.processLoRaTx(ctx_ptr, b"HELLO")
    assert firmware.tx == b"12345678 HELLO"


def test_binary_gps_tx_is_uid_space_packet(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    packet = GpsPacket(time_s=45319, latitude=480703800, longitude=113100000, flags=1)
    firmware.lib.processLoRaGpsTx(ctx_ptr, ctypes.byref(packet))
    expected = b"12345678 " + bytes(packet)
    assert firmware.tx == expected


def test_discovery_uid_request_collects_response(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    firmware.lib.discovery_start()
    message = firmware.rx_message(sender=b"aaaaaaaa", dest=b"12345678", command=b"U")

    firmware.lib.processLoRaRx(ctx_ptr, message, len(message))
    assert firmware.lib.discovery_get_count() == 1

    buf = ctypes.create_string_buffer(64)
    firmware.lib.discovery_get_results(buf, len(buf))
    assert b"aaaaaaaa" in buf.value


def test_addressed_command_for_other_uid_is_ignored(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    firmware.lib.discovery_start()
    message = firmware.rx_message(sender=b"aaaaaaaa", dest=b"87654321", command=b"U")

    firmware.lib.processLoRaRx(ctx_ptr, message, len(message))
    assert firmware.lib.discovery_get_count() == 0


def test_binary_gps_rx_rebuilds_nmea_with_rssi(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    packet = GpsPacket(time_s=45319, latitude=480703800, longitude=113100000, flags=1)
    # The real LoRa RX buffer is LORA_MAX_MSG_LEN (100); unpack writes a full NMEA.
    message = ctypes.create_string_buffer(b"12345678 " + bytes(packet), 100)

    firmware.lib.processLoRaRx(ctx_ptr, message, 9 + ctypes.sizeof(packet))
    reported = ctypes.string_at(ctx.lastLoraMessage).decode(errors="replace")

    assert reported.startswith("12345678 $GNGGA,")
    assert "123519.00" in reported
    assert "4807.03800,N" in reported
    assert reported.endswith(" -60")


def test_gps_update_marks_fix_and_queues_every_second_packet(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    ctx.mode = MODE_TRACKER
    sentence = ctypes.create_string_buffer(NMEA)

    firmware.lib.processGPSData(ctx_ptr, sentence)
    assert ctx.gpsFix is True
    event = firmware.pop_event()
    assert event is not None and event.type == EVENT_LORA_TX_GPS

    firmware.lib.processGPSData(ctx_ptr, sentence)
    assert firmware.pop_event() is None
