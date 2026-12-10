"""Settings table and append-only flash filesystem tests."""

from __future__ import annotations

import ctypes

from fwtypes import Firmware


def test_setting_lookup_defaults_and_reset(firmware: Firmware) -> None:
    freq = firmware.lib.setting(ord("f"))
    assert freq and freq.contents.value == 434000000
    assert not firmware.lib.setting(ord("z"))

    freq.contents.value = 1
    firmware.lib.setting_reset()
    assert firmware.lib.setting(ord("f")).contents.value == 434000000


def test_c_label_is_coding_rate_not_crc(firmware: Firmware) -> None:
    coding_rate = firmware.lib.setting(ord("c"))
    assert coding_rate and coding_rate.contents.value == 1  # LORA_CR_4_5


def test_config_save_read_and_reinit(firmware: Firmware) -> None:
    assert firmware.lib.fs_init() == 0
    value = ctypes.c_uint32(0)
    assert firmware.lib.fs_read_config(ord("f"), ctypes.byref(value)) == 0
    assert value.value == 0  # blank flash returns no stored value

    new_value = ctypes.c_uint32(123456)
    assert firmware.lib.fs_save_config(ord("f"), ctypes.byref(new_value)) == 0

    value.value = 0
    firmware.lib.fs_read_config(ord("f"), ctypes.byref(value))
    assert value.value == 123456

    # Re-scan the log as if the device had just booted.
    firmware.lib.unit_test_reset_filesystem()
    assert firmware.lib.fs_init() == 0
    value.value = 0
    firmware.lib.fs_read_config(ord("f"), ctypes.byref(value))
    assert value.value == 123456


def test_flash_writes_are_halfword_aligned(firmware: Firmware) -> None:
    firmware.lib.fs_init()
    value = ctypes.c_uint32(42)
    firmware.lib.fs_save_config(ord("s"), ctypes.byref(value))
    assert firmware.lib.test_flash_last_write_address() % 2 == 0
    assert firmware.lib.test_flash_writes() >= 3


def test_filesystem_full_and_erase(firmware: Firmware) -> None:
    firmware.lib.fs_init()
    value = ctypes.c_uint32(9)
    writes = 0
    while firmware.lib.fs_save_config(ord("p"), ctypes.byref(value)) == 0:
        writes += 1
        assert writes < 500

    assert writes > 100
    assert firmware.lib.fs_erase() == 0

    readback = ctypes.c_uint32(0)
    firmware.lib.fs_read_config(ord("p"), ctypes.byref(readback))
    assert readback.value == 0
