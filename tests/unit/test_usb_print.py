"""H2 regression test: print() must not truncate long responses (Phase 1.2).

The real usb.c print() logic is compiled against a fake 64-byte CDC TX FIFO
(fakes.c). Before the fix, tud_cdc_write()'s return value was ignored, so a
response longer than the FIFO was silently truncated; now the remainder is
staged and drained by print_flush() (the task_usb tick) without busy-waiting.
"""

from __future__ import annotations

import ctypes

import pytest

from fwtypes import Firmware


@pytest.fixture()
def cdc(firmware: Firmware):
    lib = firmware.lib
    lib.test_cdc_reset(True)
    yield lib
    lib.test_cdc_reset(True)


def _read(lib, n: int) -> bytes:
    out = (ctypes.c_char * 256)()
    got = lib.test_cdc_read(out, n)
    return bytes(out[:got])


def test_short_response_still_single_flush(cdc) -> None:
    cdc.print(b"OK")
    assert _read(cdc, 256) == b"OK"


def test_long_response_survives_full_fifo(cdc) -> None:
    # 120 B: bigger than the 64 B CDC FIFO but small enough that hold+fifo
    # (64+64 on host, 256+256 on target) can stage it; >512 B single prints
    # are outside v1's response sizes and Phase 2's TX ring takes over.
    payload = (b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" * 3)[:120]

    cdc.print(payload)

    # FIFO accepted the first 64 bytes; everything else must be queued.
    # Old code dropped bytes 65.. -> this assert is the regression.
    assert _read(cdc, 64) == payload[0:64]

    cdc.print_flush()
    assert _read(cdc, 64) == payload[64:120]
    assert cdc.test_cdc_fifo_len() == 0


def test_multiple_prints_preserve_order(cdc) -> None:
    sentence = b"$GNGGA,123456.00,5113.1234,N,00012.3456,W,1,08,1.0,100.0,M,47.0,M,,*5F"
    for piece in (sentence[0:20], sentence[20:50], sentence[50:]):
        cdc.print(piece)
    got = b""
    while True:
        chunk = _read(cdc, 64)
        cdc.print_flush()
        got += chunk
        if not chunk and cdc.test_cdc_fifo_len() == 0:
            break
    got += _read(cdc, 256)  # anything staged after the final flush
    assert got == sentence


def test_print_while_disconnected_does_not_replay(cdc) -> None:
    cdc.print(b"stale data that must vanish")
    cdc.test_cdc_reset(True)  # reconnect later
    cdc.print_flush()
    assert cdc.test_cdc_fifo_len() == 0
