"""Discovery and pairing over the LoRa link."""

from __future__ import annotations

import pytest

from .conftest import PAIR_BW, PAIR_FREQ, PAIR_SF, TrackerHandle

pytestmark = [pytest.mark.hil, pytest.mark.radio]


@pytest.mark.hil
@pytest.mark.radio
def test_discovery_and_pairing(pair, configure) -> None:
    station: TrackerHandle
    remote: TrackerHandle
    station, remote = pair

    # Both devices boot on the default discovery channel after FACTORY.
    configure(station)
    configure(remote)

    results = station.discover(remote.uid, timeout=12.0)
    assert remote.uid in results

    ack = station.pair_with(remote.uid, PAIR_FREQ, PAIR_SF, PAIR_BW, timeout=12.0)
    assert "ACK" in ack or remote.uid in ack
