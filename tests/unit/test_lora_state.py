"""LoRa arbitration and discovery state machine tests."""

from __future__ import annotations

import ctypes

from fwtypes import Firmware, Event

EVENT_LORA_TX = 2
DISCOVERY_WINDOW_MS = 6000


def test_prng_delay_is_seeded_deterministic_and_in_range(firmware: Firmware) -> None:
    firmware.lib.lora_seed_prng(1234)
    first = firmware.lib.lora_calculate_random_delay()
    firmware.lib.lora_seed_prng(1234)
    assert firmware.lib.lora_calculate_random_delay() == first
    assert 0 <= first <= 5000
    assert first % 500 == 0


def test_delayed_response_waits_then_queues_tx_event(firmware: Firmware) -> None:
    payload = ctypes.create_string_buffer(b"&aaaaaaaaU12345678")
    firmware.tick(1000)
    firmware.lib.lora_seed_prng(2)  # 3000 ms delay with the firmware's LCG
    firmware.lib.lora_schedule_delayed_response(
        ctypes.cast(payload, ctypes.c_void_p), len(b"&aaaaaaaaU12345678")
    )

    event = firmware.pop_event()
    assert event is None

    firmware.lib.lora_process_delayed_response(None)
    assert firmware.pop_event() is None

    firmware.tick(7000)
    firmware.lib.lora_process_delayed_response(None)
    event = firmware.pop_event()
    assert event is not None and event.type == EVENT_LORA_TX
    assert ctypes.string_at(event.data) == b"&aaaaaaaaU12345678"

    firmware.tick(8000)
    firmware.lib.lora_process_delayed_response(None)
    assert firmware.pop_event() is None


def test_discovery_dedupes_and_formats_results(firmware: Firmware) -> None:
    firmware.tick(0)
    firmware.lib.discovery_start()
    assert firmware.lib.discovery_is_active()

    assert firmware.lib.discovery_add_response(b"aaaaaaaa", -60) is True
    assert firmware.lib.discovery_add_response(b"aaaaaaaa", -59) is False
    assert firmware.lib.discovery_add_response(b"bbbbbbbb", -71) is True
    assert firmware.lib.discovery_get_count() == 2

    firmware.tick(DISCOVERY_WINDOW_MS - 1)
    assert firmware.lib.discovery_is_complete() is False
    firmware.tick(DISCOVERY_WINDOW_MS)
    assert firmware.lib.discovery_is_complete() is True

    buf = ctypes.create_string_buffer(128)
    firmware.lib.discovery_get_results(buf, len(buf))
    assert buf.value == b"2 aaaaaaaa,-60 bbbbbbbb,-71"
    assert firmware.lib.discovery_is_active() is False
    assert firmware.lib.discovery_get_count() == 0


def test_discovery_caps_at_ten_responses(firmware: Firmware) -> None:
    firmware.lib.discovery_start()
    for index in range(12):
        uid = f"{index:08x}".encode()
        assert firmware.lib.discovery_add_response(uid, index) is (index < 10)
    assert firmware.lib.discovery_get_count() == 10
