"""Task scheduler and event queue tests."""

from __future__ import annotations

import ctypes

from fwtypes import Event, Firmware


def test_event_queue_fifo_and_empty(firmware: Firmware) -> None:
    lib = firmware.lib
    assert lib.eventQueue_pop(ctypes.byref(Event())) == 0
    for value in (1, 2, 3):
        event = Event(type=value, data=ctypes.c_void_p(value))
        assert lib.eventQueue_push(event) == 1

    for expected in (1, 2, 3):
        event = Event()
        assert lib.eventQueue_pop(ctypes.byref(event)) == 1
        assert event.type == expected
    assert lib.eventQueue_pop(ctypes.byref(Event())) == 0


def test_event_queue_drops_when_full(firmware: Firmware) -> None:
    lib = firmware.lib
    for value in range(5):
        assert lib.eventQueue_push(Event(type=value, data=None)) == 1
    assert lib.eventQueue_push(Event(type=99, data=None)) == 0
    for _ in range(5):
        assert lib.eventQueue_pop(ctypes.byref(Event())) == 1
    assert lib.eventQueue_pop(ctypes.byref(Event())) == 0


def test_event_queue_wraps_around(firmware: Firmware) -> None:
    lib = firmware.lib
    for _ in range(20):
        assert lib.eventQueue_push(Event(type=7, data=None)) == 1
        popped = Event()
        assert lib.eventQueue_pop(ctypes.byref(popped)) == 1
        assert popped.type == 7


def test_task_runs_on_period_boundary_only(firmware: Firmware) -> None:
    calls: list[int] = []

    def callback(_: int) -> None:
        calls.append(firmware.lib.HAL_GetTick())

    cb = firmware.cb_void(callback)
    assert firmware.lib.task_build(100, 100, ctypes.cast(cb, ctypes.c_void_p), None)

    firmware.tick(99)
    firmware.lib.task_run()
    assert calls == []

    firmware.tick(100)
    firmware.lib.task_run()
    assert calls == [100]

    firmware.tick(199)
    firmware.lib.task_run()
    assert calls == [100]

    firmware.tick(200)
    firmware.lib.task_run()
    assert calls == [100, 200]


def test_one_shot_task_slot_is_reused_after_500ms(firmware: Firmware) -> None:
    # period == 0 does not deregister a task; the slot becomes reusable once
    # 500 ms have elapsed since its last run.
    calls = []
    cb = firmware.cb_void(lambda _: calls.append(1))
    first = firmware.lib.task_build(10, 0, ctypes.cast(cb, ctypes.c_void_p), None)
    assert first

    firmware.tick(10)
    firmware.lib.task_run()
    assert len(calls) == 1

    firmware.tick(20)
    firmware.lib.task_run()
    assert len(calls) == 2

    firmware.tick(600)
    second = firmware.lib.task_build(0, 0, ctypes.cast(cb, ctypes.c_void_p), None)
    assert second == first
    firmware.lib.task_run()
    assert len(calls) == 3


def test_task_table_full_returns_null(firmware: Firmware) -> None:
    cb = firmware.cb_void(lambda _: None)
    ptr = ctypes.cast(cb, ctypes.c_void_p)
    for _ in range(6):
        assert firmware.lib.task_build(0, 100, ptr, None)
    assert firmware.lib.task_build(0, 100, ptr, None) is None
