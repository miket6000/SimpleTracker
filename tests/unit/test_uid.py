"""UID formatting tests."""

from __future__ import annotations

from fwtypes import Firmware


def test_uid_string_is_eight_lowercase_hex_chars(firmware: Firmware) -> None:
    firmware.lib.test_set_uid(0x12345678, 0, 0)
    value = firmware.lib.UID_GetString().decode()
    assert len(value) == 8
    assert all(ch in "0123456789abcdef" for ch in value)


def test_same_uid_words_are_stable(firmware: Firmware) -> None:
    firmware.lib.test_set_uid(0xDEADBEEF, 0xCAFEBABE, 0x01234567)
    first = firmware.lib.UID_Get()
    second = firmware.lib.UID_Get()
    assert first == second != 0
    assert firmware.lib.UID_GetString().decode() == f"{first:08x}"
