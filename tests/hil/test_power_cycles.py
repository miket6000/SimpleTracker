"""Repeated VBUS power-cycle recovery (no serial port name assumptions)."""

from __future__ import annotations

import os
import re

import pytest

from .conftest import TrackerHandle

POWER_CYCLES = int(os.environ.get("SIMPLETRACKER_POWER_CYCLES", "5"))
DEFAULT_FREQ = 434_000_000

pytestmark = [pytest.mark.hil, pytest.mark.slow]


@pytest.mark.hil
@pytest.mark.slow
@pytest.mark.parametrize("cycle", range(POWER_CYCLES))
def test_power_cycle_recovery(tracker, cycle: int) -> None:
    device: TrackerHandle = tracker()
    device.factory_reset()

    device.hub.cycle_port(device.port, off_s=0.5, on_s=1.5)
    device.reconnect()

    uid = device.serial.uid()
    assert re.fullmatch(r"[0-9a-f]{8}", uid)
    assert uid == device.uid
    assert device.get("f") == DEFAULT_FREQ
