"""Settings-table tests (Phase 1.3 deleted the flash filesystem; settings
are volatile and fall back to the compiled defaults on boot)."""

from __future__ import annotations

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
