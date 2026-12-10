"""Basic USB command and persistence checks on one tracker."""

from __future__ import annotations

import re

import pytest

from .conftest import TrackerHandle

pytestmark = pytest.mark.hil

DEFAULT_FREQ = 434_000_000


@pytest.mark.hil
def test_enumerate_and_uid(tracker) -> None:
    device: TrackerHandle = tracker()
    assert device.serial.is_open
    assert re.fullmatch(r"[0-9a-f]{8}", device.uid)
    # A second UID query proves the CDC link is still alive after enumeration.
    assert device.serial.uid() == device.uid


@pytest.mark.hil
def test_command_smoke(tracker) -> None:
    device: TrackerHandle = tracker()
    device.factory_reset()

    # GET defaults (factory image values from firmware/Core/Inc/setting.h).
    assert device.get("f") == DEFAULT_FREQ
    assert device.get("s") == 9
    assert device.get("b") == 4
    assert device.get("d") == 22
    assert device.get("p") == 8

    # SET returns OK and the value survives in RAM.
    distinctive = 433_123_456
    device.set("f", distinctive)
    assert device.get("f") == distinctive

    # Invalid label and unknown command must not take down the interpreter.
    device.serial.read_all()
    device.send("SET Z 1")
    assert device.expect(r"ERR", timeout=device.serial_timeout).group(0) == "ERR"
    device.serial.read_all()
    device.send("THIS_IS_NOT_A_COMMAND")
    assert device.serial.uid() == device.uid

    device.factory_reset()


@pytest.mark.hil
def test_persistence(tracker) -> None:
    device: TrackerHandle = tracker()
    device.factory_reset()

    distinctive = 433_987_654
    device.set("f", distinctive)
    assert device.get("f") == distinctive

    # VBUS cycle: settings are in flash, so the value must survive.
    device.hub.cycle_port(device.port, off_s=0.5, on_s=1.5)
    device.reconnect()
    assert device.serial.uid() == device.uid
    assert device.get("f") == distinctive

    device.factory_reset()
    assert device.get("f") == DEFAULT_FREQ
