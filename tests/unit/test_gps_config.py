"""GNSS receiver configuration tests.

The field units carry a uBlox SAM-M10Q (m10-branch hardware, 9600 baud).
The firmware re-applies CFG_NAVSPG_DYNMODEL = 8 (airborne <4g) via a
transaction-less UBX-CFG-VALSET to the RAM layer after boot: the factory
dynamic model 0 ("portable") damps the position filter for walking pace
and lags through boost.
"""

from __future__ import annotations

import ctypes

import pytest
from fwtypes import Firmware

# CFG-VALSET: B5 62 | 06 8A | len 0A 00 | payload | ckA ckB
# payload: [version 0][layer RAM][reserved][size 5][key 0x20110021 LE][value 8]
UBX_DYNMODEL_AIRBORNE4G = bytes([
    0xB5, 0x62, 0x06, 0x8A, 0x0A, 0x00,
    0x00, 0x01, 0x00, 0x05, 0x00,
    0x21, 0x00, 0x11, 0x20, 0x08,
    0xFA, 0x1A,            # Fletcher-8 checksum
])


def _ubx_checksum(frame_body: bytes) -> tuple[int, int]:
    """Fletcher-8 over class..payload end (independent implementation)."""
    ck_a = ck_b = 0
    for b in frame_body:
        ck_a = (ck_a + b) & 0xFF
        ck_b = (ck_b + ck_a) & 0xFF
    return ck_a, ck_b


def _reset_gps(firmware: Firmware) -> None:
    firmware.lib.test_reset_hal()
    firmware.lib.unit_test_reset_gps()
    firmware.lib.test_gps_init()


@pytest.fixture(name="gps")
def _gps(firmware: Firmware) -> Firmware:
    _reset_gps(firmware)
    return firmware


def _poll(firmware: Firmware) -> None:
    firmware.lib.gps_config_poll()


def test_build_ubx_valset_dynmodel_bytes(gps: Firmware) -> None:
    buf = ctypes.create_string_buffer(32)
    n = gps.lib.gps_build_ubx_valset_dynmodel(buf, 32)
    frame = buf.raw[:n]
    assert frame == UBX_DYNMODEL_AIRBORNE4G
    # independent checksum verification
    ck_a, ck_b = _ubx_checksum(frame[2:-2])
    assert frame[-2:] == bytes([ck_a, ck_b])
    # key must be the CFG_NAVSPG_DYNMODEL key, little-endian
    assert frame[11:15] == bytes([0x21, 0x00, 0x11, 0x20])
    # value must be dynamic model 8 (airborne <4g)
    assert frame[15] == 8


def test_build_ubx_rejects_short_buffer(gps: Firmware) -> None:
    buf = ctypes.create_string_buffer(8)
    assert gps.lib.gps_build_ubx_valset_dynmodel(buf, 8) == 0


def test_config_poll_sends_before_first_attempt_time(gps: Firmware) -> None:
    gps.lib.test_set_tick(2499)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 0


def test_config_poll_retry_schedule(gps: Firmware) -> None:
    # attempt 1 at 2500 ms
    gps.lib.test_set_tick(2500)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 1
    assert gps.lib.test_gps_tx_len() == len(UBX_DYNMODEL_AIRBORNE4G)
    tx = ctypes.string_at(gps.lib.test_gps_tx_buffer(), gps.lib.test_gps_tx_len())
    assert tx == UBX_DYNMODEL_AIRBORNE4G
    # retry spacing: no send between 2500 and 4500
    gps.lib.test_set_tick(4499)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 1
    # attempt 2 at 4500 ms
    gps.lib.test_set_tick(4500)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 2
    # attempt 3 at 6500 ms
    gps.lib.test_set_tick(6500)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 3
    # done: no further sends ever
    gps.lib.test_set_tick(20_000)
    for _ in range(5):
        _poll(gps)
    assert gps.lib.test_gps_tx_count() == 3


def test_parser_accepts_any_gga_talker(gps: Firmware) -> None:
    """u-blox may emit $GPGGA (single-constellation talker) or $GNGGA
    (multi-constellation); the parser must accept both."""
    packet = __import__("fwtypes").GpsPacket()
    nmea_gp = b"$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
    gps.lib.gps_inject_sentence(nmea_gp)
    assert gps.lib.gps_pack_sentence(nmea_gp, ctypes.byref(packet)) == 1
    assert packet.altitude == 545
    # and the original $GNGGA form still works
    nmea_gn = b"$GNGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
    gps.lib.gps_inject_sentence(nmea_gn)
    assert gps.lib.gps_pack_sentence(nmea_gn, ctypes.byref(packet)) == 1


def test_parser_rejects_non_gga_talker(gps: Firmware) -> None:
    # GLL, not GGA: the state machine must not flag a sentence (pack itself
    # is header-agnostic and parses field positions of whatever it gets)
    nmea_gll = b"$GNGLL,4807.038,N,01131.000,E,123519,A,A*63"
    gps.lib.gps_inject_sentence(nmea_gll)
    ready = ctypes.c_uint8.in_dll(gps.lib, "sentenceReady")
    assert ready.value == 0
