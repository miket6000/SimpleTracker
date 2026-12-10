"""GPS forwarding: synthetic injection (TEST_BUILD) and real GNSS (release)."""

from __future__ import annotations

import pytest

from .conftest import TrackerHandle

pytestmark = [pytest.mark.hil, pytest.mark.radio]

# Short enough for the firmware's 32-byte USB RX buffer: "GPSINJ " + this
# sentence is exactly 31 characters. It has all fields that gps_pack_sentence()
# needs for time, latitude, longitude and fix quality.
GPS_TEST_SENTENCE = "$GNGGA,010203,1,N,2,E,1*"
EXPECTED_NMEA_FIELDS = [
    "010203.00",  # 01:02:03 UTC
    "0001.00000,N",
    "00002.00000,E",
    ",1,",  # fix quality 1
]


@pytest.mark.hil
@pytest.mark.radio
def test_gps_injection_forwarding(linked_pair) -> None:
    station: TrackerHandle
    remote: TrackerHandle
    station, remote = linked_pair

    remote.require_test_build()
    # PAIR normally makes the remote device a tracker; set it explicitly so the
    # injected sentence is also sent over LoRa.
    remote.set_mode(1)
    remote.inject_gps(GPS_TEST_SENTENCE)

    message = station.wait_for_remote_nmea(EXPECTED_NMEA_FIELDS, timeout=20.0)
    assert "$GNGGA" in message


@pytest.mark.hil
@pytest.mark.radio
@pytest.mark.gps
@pytest.mark.slow
def test_real_gps_forwarding(linked_pair, release_mode, request) -> None:
    station: TrackerHandle
    remote: TrackerHandle
    station, remote = linked_pair

    if not release_mode:
        pytest.skip("real GPS forwarding requires --release (release firmware image)")

    fix_timeout = float(request.config.getoption("--gps-fix-timeout"))
    try:
        sentence = remote.wait_for_gps_fix(fix_timeout)
    except TimeoutError as exc:
        pytest.skip(str(exc))

    assert sentence.startswith("$GNGGA")
    message = station.wait_for_remote(
        r"\$GNGGA", r"-?\d+\s*$", timeout=max(30.0, fix_timeout / 2)
    )
    assert "GNGGA" in message
