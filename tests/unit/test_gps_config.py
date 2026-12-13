"""LC86G higher-dynamic (Balloon mode) configuration tests.

The firmware re-applies the module's navigation profile ($PAIR080,3 =
Balloon mode) over the GPS UART after boot: the factory Normal mode damps
position through boost and carries a 10 km altitude ceiling, while Balloon
mode tracks the boost and raises the ceiling to 80 km (500 m/s cap stays).
"""

from __future__ import annotations

import ctypes

import pytest
from fwtypes import Firmware

PAIR080_BALLOON = b"$PAIR080,3*2D\r\n"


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


def test_build_pair_sentence_bytes(gps: Firmware) -> None:
    buf = ctypes.create_string_buffer(32)
    n = gps.lib.gps_build_pair_sentence(buf, 32)
    sentence = buf.raw[:n]
    assert sentence == PAIR080_BALLOON
    # independent checksum check
    body = sentence[1 : sentence.index(b"*")]
    cs = 0
    for b in body:
        cs ^= b
    assert sentence[sentence.index(b"*") + 1 : sentence.index(b"*") + 3] == f"{cs:02X}".encode()


def test_build_pair_sentence_rejects_short_buffer(gps: Firmware) -> None:
    buf = ctypes.create_string_buffer(10)
    assert gps.lib.gps_build_pair_sentence(buf, 10) == 0


def test_config_poll_sends_before_first_attempt_time(gps: Firmware) -> None:
    gps.lib.test_set_tick(2499)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 0


def test_config_poll_retry_schedule(gps: Firmware) -> None:
    # attempt 1 at 2500 ms
    gps.lib.test_set_tick(2500)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 1
    assert gps.lib.test_gps_tx_len() == len(PAIR080_BALLOON)
    assert gps.lib.test_gps_tx_buffer()[: len(PAIR080_BALLOON)] == PAIR080_BALLOON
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


def test_config_poll_independent_of_gps_sentences(gps: Firmware) -> None:
    """The schedule is time-based; a silent (antenna-less) module is
    configured anyway, and NMEA traffic does not change the schedule."""
    gps.lib.test_set_tick(2500)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 1
    gps.lib.gps_inject_sentence(b"$GNGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47")
    gps.lib.test_set_tick(2501)
    _poll(gps)
    assert gps.lib.test_gps_tx_count() == 1  # still inside the retry spacing
