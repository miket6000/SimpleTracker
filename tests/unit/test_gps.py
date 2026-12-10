"""GNGGA pack/unpack and parser tests."""

from __future__ import annotations

import ctypes

from fwtypes import Firmware, GpsPacket

NORTH_EAST = b"$GNGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
SOUTH_WEST = b"$GNGGA,000000,4807.038,S,01131.000,W,0,00,9.9,-12.3,M,-5.5,M,,*00"


def nmea_checksum(sentence: str) -> str:
    body = sentence[1 : sentence.index("*")]
    checksum = 0
    for ch in body:
        checksum ^= ord(ch)
    return f"{checksum:02X}"


def test_gps_get_field_splits_commas_and_star(firmware: Firmware) -> None:
    field = ctypes.string_at(firmware.lib.gps_get_field(NORTH_EAST, 2)).decode()
    assert field == "4807.038"
    assert ctypes.string_at(firmware.lib.gps_get_field(NORTH_EAST, 15)).decode() == "47"


def test_pack_known_nmea(firmware: Firmware) -> None:
    packet = GpsPacket()
    assert firmware.lib.gps_pack_sentence(NORTH_EAST, ctypes.byref(packet)) == 1
    assert packet.time_s == 45319
    assert packet.latitude == 480703800
    assert packet.longitude == 113100000
    assert packet.flags == 1
    assert packet.satellites == 8
    assert packet.hdop == 9
    assert packet.altitude == 545
    assert packet.geoid_sep == 469


def test_pack_negative_hemispheres_and_altitudes(firmware: Firmware) -> None:
    packet = GpsPacket()
    firmware.lib.gps_pack_sentence(SOUTH_WEST, ctypes.byref(packet))
    assert packet.latitude == -480703800
    assert packet.longitude == -113100000
    assert packet.flags == 0
    assert packet.altitude == -12
    assert packet.geoid_sep == -55


def test_unpack_round_trip_and_checksum(firmware: Firmware) -> None:
    packet = GpsPacket()
    firmware.lib.gps_pack_sentence(NORTH_EAST, ctypes.byref(packet))
    buf = ctypes.create_string_buffer(83)
    length = firmware.lib.gps_unpack_to_nmea(ctypes.byref(packet), buf, len(buf))
    sentence = buf.value.decode()

    assert 0 < length < len(buf)
    assert sentence.startswith("$GNGGA,")
    assert "123519.00" in sentence
    assert "4807.03800,N" in sentence
    assert "01131.00000,E" in sentence
    assert ",1,08,0.9,545.0,M,46.9,M" in sentence
    assert nmea_checksum(sentence) == sentence[-2:]


def test_unpack_handles_small_buffer_without_overrun(firmware: Firmware) -> None:
    packet = GpsPacket()
    firmware.lib.gps_pack_sentence(NORTH_EAST, ctypes.byref(packet))
    buf = ctypes.create_string_buffer(12)
    length = firmware.lib.gps_unpack_to_nmea(ctypes.byref(packet), buf, len(buf))
    assert length <= 11
    assert buf.value.startswith(b"$GNGGA,")


def test_test_build_sentence_injection(firmware: Firmware) -> None:
    ready = ctypes.c_uint8.in_dll(firmware.lib, "sentenceReady")
    assert ready.value == 0
    firmware.lib.gps_inject_sentence(b"$GNGGA,123519,N")
    assert ready.value == 1
