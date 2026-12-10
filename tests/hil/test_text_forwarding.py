"""End-to-end forwarding of a short text payload between paired trackers."""

from __future__ import annotations

import pytest

from .conftest import TrackerHandle

pytestmark = [pytest.mark.hil, pytest.mark.radio]

TEXT = "HELLO_WORLD_123"


@pytest.mark.hil
@pytest.mark.radio
def test_text_forwarding(linked_pair) -> None:
    station: TrackerHandle
    remote: TrackerHandle
    station, remote = linked_pair

    # T is routed through EVENT_LORA_TX, which prefixes the sender UID.
    station.serial.read_all()
    station.send(f"T {TEXT}")
    assert station.expect(r"OK", timeout=max(2.0, station.serial_timeout)).group(0) == "OK"

    # The receiver appends an RSSI suffix to the stored message.
    reply = remote.wait_for_remote_text(TEXT, timeout=15.0)
    assert TEXT in reply
    assert reply.rstrip().split()[-1].lstrip("-").isdigit()
