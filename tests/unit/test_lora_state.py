"""LoRa arbitration and discovery state machine tests (v2 air, Phase 3.2)."""

from __future__ import annotations

import ctypes

from fwtypes import Firmware, Event, V2AirTx

EVENT_LORA_TX_AIR = 6
DISCOVERY_WINDOW_MS = 6000


def test_prng_delay_is_seeded_deterministic_and_in_range(firmware: Firmware) -> None:
    firmware.lib.lora_seed_prng(1234)
    first = firmware.lib.lora_calculate_random_delay()
    firmware.lib.lora_seed_prng(1234)
    assert firmware.lib.lora_calculate_random_delay() == first
    assert 0 <= first <= 5000
    assert first % 500 == 0


def test_delayed_response_waits_then_queues_air_tx(firmware: Firmware) -> None:
    # a complete INQ_REP frame (src only, dst = the GS)
    frame = (0xAAAAAAAA).to_bytes(4, "little") \
        + (0x12345678).to_bytes(4, "little") + bytes([0x02, 0])
    buf = (ctypes.c_ubyte * 34)()
    for i, b in enumerate(frame):
        buf[i] = b
    firmware.tick(1000)
    firmware.lib.lora_seed_prng(2)  # 3000 ms delay with the firmware's LCG
    firmware.lib.lora_schedule_delayed_response(
        ctypes.cast(buf, ctypes.c_void_p), len(frame)
    )

    event = firmware.pop_event()
    assert event is None

    firmware.lib.lora_process_delayed_response(None)
    assert firmware.pop_event() is None

    firmware.tick(7000)
    firmware.lib.lora_process_delayed_response(None)
    event = firmware.pop_event()
    assert event is not None and event.type == EVENT_LORA_TX_AIR
    pkt = ctypes.cast(event.data, ctypes.POINTER(V2AirTx)).contents
    assert pkt.len == len(frame)
    assert bytes(pkt.frame[:pkt.len]) == frame

    firmware.tick(8000)
    firmware.lib.lora_process_delayed_response(None)
    assert firmware.pop_event() is None


def test_discovery_dedupes_by_uid(firmware: Firmware) -> None:
    firmware.tick(0)
    firmware.lib.discovery_start()
    assert firmware.lib.discovery_is_active()

    assert firmware.lib.discovery_add_response(0xAAAAAAAA, -60) is True
    assert firmware.lib.discovery_add_response(0xAAAAAAAA, -59) is False
    assert firmware.lib.discovery_add_response(0xBBBBBBBB, -71) is True
    assert firmware.lib.discovery_get_count() == 2

    uid = ctypes.c_uint32()
    rssi = ctypes.c_int16()
    assert firmware.lib.discovery_get_row(0, ctypes.byref(uid),
                                          ctypes.byref(rssi))
    assert uid.value == 0xAAAAAAAA and rssi.value == -60
    assert not firmware.lib.discovery_get_row(2, ctypes.byref(uid),
                                              ctypes.byref(rssi))

    firmware.tick(DISCOVERY_WINDOW_MS - 1)
    assert firmware.lib.discovery_is_complete() is False
    firmware.tick(DISCOVERY_WINDOW_MS)
    assert firmware.lib.discovery_is_complete() is True


def test_discovery_caps_at_ten_responses(firmware: Firmware) -> None:
    firmware.lib.discovery_start()
    for index in range(1, 13):   # uid 0 is not a valid device UID
        uid = int(f"{index:08x}", 16)
        assert firmware.lib.discovery_add_response(uid, index) is (index <= 10)
    assert firmware.lib.discovery_get_count() == 10
