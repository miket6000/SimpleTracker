"""task_lora driver-level event handling in every mode.

Regression: task_lora used to gate all LoRa event handling on
MODE_GROUND_STATION, so a paired tracker (MODE_TRACKER) never re-armed its
5 s RX window and never read received frames — it went deaf after pairing.
"""

from __future__ import annotations

import ctypes

from fwtypes import Firmware

EVENT_LORA_RX = 4
EVENT_LORA_TX_DONE = 5
MODE_GROUND_STATION = 2
MODE_TRACKER = 1


def _context_with_lora(firmware: Firmware, mode: int):
    """AppContext wired to a real LoRa_t whose `events` field is settable."""
    ctx, _ = firmware.new_context()
    lora = firmware.lib.test_new_lora()
    ctx.lora = lora
    ctx.mode = mode
    return ctx, lora


def test_rx_timeout_rearms_in_tracker_mode(firmware: Firmware) -> None:
    ctx, lora = _context_with_lora(firmware, MODE_TRACKER)
    firmware.lib.test_set_lora_events(lora, 0x04)  # LORA_EVENT_TIMEOUT

    firmware.lib.task_lora(ctypes.byref(ctx), None)

    assert firmware.lib.test_get_lora_events(lora) == 0  # consumed
    assert firmware.lib.test_rx_calls() == 1  # LoRa_Receive re-armed


def test_rx_done_processed_and_event_pushed_in_tracker_mode(firmware: Firmware) -> None:
    ctx, lora = _context_with_lora(firmware, MODE_TRACKER)
    firmware.lib.test_set_lora_events(lora, 0x02)  # LORA_EVENT_RX_DONE
    firmware.lib.test_set_rx_packet(b"HELLO_TRACKER", len(b"HELLO_TRACKER"), -42)

    firmware.lib.task_lora(ctypes.byref(ctx), None)

    assert firmware.lib.test_rx_calls() == 1  # RX re-armed after the frame
    assert ctx.rssi == -42
    assert ctx.loraRxLen == 13
    event = firmware.pop_event()
    assert event is not None and event.type == EVENT_LORA_RX
    assert ctypes.string_at(event.data) == b"HELLO_TRACKER"


def test_tx_done_pushes_event_in_tracker_mode(firmware: Firmware) -> None:
    ctx, lora = _context_with_lora(firmware, MODE_TRACKER)
    firmware.lib.test_set_lora_events(lora, 0x01)  # LORA_EVENT_TX_DONE

    firmware.lib.task_lora(ctypes.byref(ctx), None)

    event = firmware.pop_event()
    assert event is not None and event.type == EVENT_LORA_TX_DONE


def test_ground_station_mode_still_processes_rx(firmware: Firmware) -> None:
    ctx, lora = _context_with_lora(firmware, MODE_GROUND_STATION)
    firmware.lib.test_set_lora_events(lora, 0x02)  # LORA_EVENT_RX_DONE
    firmware.lib.test_set_rx_packet(b"PLAINTEXT", 9, -60)

    firmware.lib.task_lora(ctypes.byref(ctx), None)

    assert firmware.lib.test_rx_calls() == 1
    event = firmware.pop_event()
    assert event is not None and event.type == EVENT_LORA_RX
