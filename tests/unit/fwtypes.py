"""ctypes bindings and helpers for the host-compiled firmware library."""

from __future__ import annotations

import ctypes
from typing import Any


class Event(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("data", ctypes.c_void_p)]


class GpsPacket(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("time_s", ctypes.c_uint32),
        ("latitude", ctypes.c_int32),
        ("longitude", ctypes.c_int32),
        ("altitude", ctypes.c_int16),
        ("geoid_sep", ctypes.c_int16),
        ("satellites", ctypes.c_uint8),
        ("hdop", ctypes.c_uint8),
        ("flags", ctypes.c_uint8),
    ]


class Setting(ctypes.Structure):
    _fields_ = [
        ("label", ctypes.c_char),
        ("value", ctypes.c_uint32),
        ("initial", ctypes.c_uint32),
    ]


class AppContext(ctypes.Structure):
    _fields_ = [
        ("uid", ctypes.c_uint32),
        ("uidStr", ctypes.c_char * 9),
        ("remoteUid", ctypes.c_uint32),
        ("remoteUidStr", ctypes.c_char * 9),
        ("gpsFix", ctypes.c_bool),
        ("led", ctypes.c_void_p),
        ("lora", ctypes.c_void_p),
        ("lastGpsSentence", ctypes.c_void_p),
        ("lastLoraMessage", ctypes.c_void_p),
        ("rssi", ctypes.c_int16),
        ("loraRxLen", ctypes.c_uint8),
        ("mode", ctypes.c_uint8),
        ("usb", ctypes.c_void_p),
        ("voltage", ctypes.c_uint16),
        ("pendingFreq", ctypes.c_uint32),
        ("pendingSF", ctypes.c_uint8),
        ("pendingBW", ctypes.c_uint8),
        ("pendingConfigSwitch", ctypes.c_bool),
    ]


class Firmware:
    def __init__(self, lib: ctypes.CDLL) -> None:
        self.lib = lib
        self._callbacks: list[Any] = []
        self._configure_prototypes()
        self.reset()

    def _configure_prototypes(self) -> None:
        lib = self.lib

        lib.test_set_tick.argtypes = [ctypes.c_uint32]
        lib.test_set_uid.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
        lib.test_reset_hal.argtypes = []
        lib.test_flash_reset.argtypes = []
        lib.test_print_clear.argtypes = []
        lib.test_print_output.argtypes = []
        lib.test_print_output.restype = ctypes.c_char_p
        lib.test_tx_data.argtypes = []
        lib.test_tx_data.restype = ctypes.POINTER(ctypes.c_uint8)
        lib.test_tx_length.argtypes = []
        lib.test_tx_length.restype = ctypes.c_uint8
        lib.test_tx_calls.argtypes = []
        lib.test_tx_calls.restype = ctypes.c_int
        lib.test_tx_freq.argtypes = []
        lib.test_tx_freq.restype = ctypes.c_uint32
        lib.test_tx_sf.argtypes = []
        lib.test_tx_sf.restype = ctypes.c_uint8
        lib.test_tx_bw.argtypes = []
        lib.test_tx_bw.restype = ctypes.c_uint8
        lib.test_config_calls.argtypes = []
        lib.test_config_calls.restype = ctypes.c_int
        lib.test_rx_calls.argtypes = []
        lib.test_rx_calls.restype = ctypes.c_int
        lib.test_set_rx_packet.argtypes = [ctypes.c_char_p, ctypes.c_uint8, ctypes.c_int8]
        lib.test_set_rx_packet.restype = None
        lib.test_new_lora.argtypes = []
        lib.test_new_lora.restype = ctypes.c_void_p
        lib.test_set_lora_events.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.test_set_lora_events.restype = None
        lib.test_get_lora_events.argtypes = [ctypes.c_void_p]
        lib.test_get_lora_events.restype = ctypes.c_uint32
        lib.test_led_sequence_calls.argtypes = []
        lib.test_led_sequence_calls.restype = ctypes.c_int
        lib.test_reboot_count.argtypes = []
        lib.test_reboot_count.restype = ctypes.c_int
        lib.test_dfu_calls.argtypes = []
        lib.test_dfu_calls.restype = ctypes.c_int
        lib.test_flash_last_write_address.argtypes = []
        lib.test_flash_last_write_address.restype = ctypes.c_uint32
        lib.test_flash_writes.argtypes = []
        lib.test_flash_writes.restype = ctypes.c_int
        lib.test_cdc_reset.argtypes = [ctypes.c_bool]
        lib.test_cdc_reset.restype = None
        lib.test_cdc_fifo_len.argtypes = []
        lib.test_cdc_fifo_len.restype = ctypes.c_uint16
        lib.test_cdc_read.argtypes = [ctypes.c_char_p, ctypes.c_uint16]
        lib.test_cdc_read.restype = ctypes.c_uint16

        for name in (
            "unit_test_reset_task",
            "unit_test_reset_event",
            "unit_test_reset_command",
            "unit_test_reset_discovery",
            "unit_test_reset_arbitration",
            "unit_test_reset_gps",
            "unit_test_reset_filesystem",
        ):
            getattr(lib, name).argtypes = []
            getattr(lib, name).restype = None

        lib.task_build.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
        lib.task_build.restype = ctypes.c_void_p
        lib.task_run.argtypes = []
        lib.eventQueue_push.argtypes = [Event]
        lib.eventQueue_push.restype = ctypes.c_uint8
        lib.eventQueue_pop.argtypes = [ctypes.POINTER(Event)]
        lib.eventQueue_pop.restype = ctypes.c_uint8

        lib.cmd_add.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p]
        lib.cmd_read_input.argtypes = [ctypes.c_char_p, ctypes.c_uint8]
        lib.cmd_get_param.argtypes = []
        lib.cmd_get_param.restype = ctypes.c_char_p
        lib.cmd_set_interactive.argtypes = [ctypes.c_void_p]
        lib.cmd_unset_interactive.argtypes = [ctypes.c_void_p]
        lib.cmd_set_print_function.argtypes = [ctypes.c_void_p]
        lib.cmd_get_num_commands.argtypes = []
        lib.cmd_get_num_commands.restype = ctypes.c_int

        lib.gps_pack_sentence.argtypes = [ctypes.c_char_p, ctypes.POINTER(GpsPacket)]
        lib.gps_pack_sentence.restype = ctypes.c_uint8
        lib.gps_unpack_to_nmea.argtypes = [ctypes.POINTER(GpsPacket), ctypes.c_char_p, ctypes.c_uint8]
        lib.gps_unpack_to_nmea.restype = ctypes.c_uint8
        lib.gps_get_field.argtypes = [ctypes.c_char_p, ctypes.c_uint8]
        lib.gps_get_field.restype = ctypes.c_char_p
        lib.gps_inject_sentence.argtypes = [ctypes.c_char_p]
        lib.gps_inject_sentence.restype = None

        lib.setting.argtypes = [ctypes.c_char]
        lib.setting.restype = ctypes.POINTER(Setting)
        lib.setting_reset.argtypes = []
        lib.setting_reset.restype = None
        lib.fs_init.argtypes = []
        lib.fs_init.restype = ctypes.c_int
        lib.fs_save_config.argtypes = [ctypes.c_char, ctypes.c_void_p]
        lib.fs_save_config.restype = ctypes.c_int
        lib.fs_read_config.argtypes = [ctypes.c_char, ctypes.POINTER(ctypes.c_uint32)]
        lib.fs_read_config.restype = ctypes.c_int
        lib.fs_erase.argtypes = []
        lib.fs_erase.restype = ctypes.c_int

        lib.lora_seed_prng.argtypes = [ctypes.c_uint32]
        lib.lora_calculate_random_delay.argtypes = []
        lib.lora_calculate_random_delay.restype = ctypes.c_uint32
        lib.lora_schedule_delayed_response.argtypes = [ctypes.c_void_p, ctypes.c_uint16]
        lib.lora_process_delayed_response.argtypes = [ctypes.c_void_p]
        lib.discovery_start.argtypes = []
        lib.discovery_add_response.argtypes = [ctypes.c_char_p, ctypes.c_int16]
        lib.discovery_add_response.restype = ctypes.c_bool
        lib.discovery_is_complete.argtypes = []
        lib.discovery_is_complete.restype = ctypes.c_bool
        lib.discovery_is_active.argtypes = []
        lib.discovery_is_active.restype = ctypes.c_bool
        lib.discovery_get_count.argtypes = []
        lib.discovery_get_count.restype = ctypes.c_uint8
        lib.discovery_get_results.argtypes = [ctypes.c_char_p, ctypes.c_uint16]

        lib.processLoRaTx.argtypes = [ctypes.POINTER(AppContext), ctypes.c_char_p]
        lib.processLoRaGpsTx.argtypes = [ctypes.POINTER(AppContext), ctypes.POINTER(GpsPacket)]
        lib.processLoRaRx.argtypes = [ctypes.POINTER(AppContext), ctypes.c_char_p, ctypes.c_uint8]
        lib.processGPSData.argtypes = [ctypes.POINTER(AppContext), ctypes.c_char_p]
        lib.task_lora.argtypes = [ctypes.POINTER(AppContext), ctypes.c_void_p]
        for name in (
            "set_config",
            "get_config",
            "pair",
            "channel_switch",
            "scan",
            "transmit",
            "factory_reset",
            "set_mode",
            "dfu",
            "ping_test",
            "gps_inject_command",
            "help",
        ):
            getattr(lib, name).argtypes = [ctypes.c_void_p]

        lib.UID_Get.argtypes = []
        lib.UID_Get.restype = ctypes.c_uint32
        lib.UID_GetString.argtypes = []
        lib.UID_GetString.restype = ctypes.c_char_p

    def reset(self) -> None:
        self.lib.test_reset_hal()
        self.lib.setting_reset()
        self.lib.unit_test_reset_task()
        self.lib.unit_test_reset_event()
        self.lib.unit_test_reset_command()
        self.lib.unit_test_reset_discovery()
        self.lib.unit_test_reset_arbitration()
        self.lib.unit_test_reset_gps()
        self.lib.unit_test_reset_filesystem()
        self.lib.test_flash_reset()
        self.lib.test_print_clear()
        self.lib.test_cdc_reset(True)
        self._callbacks.clear()

    def tick(self, ms: int) -> None:
        self.lib.test_set_tick(ms)

    @property
    def printed(self) -> str:
        return ctypes.string_at(self.lib.test_print_output()).decode(errors="replace")

    @property
    def tx(self) -> bytes:
        length = self.lib.test_tx_length()
        return bytes(ctypes.string_at(self.lib.test_tx_data(), length)) if length else b""

    @property
    def dfu_calls(self) -> int:
        return self.lib.test_dfu_calls()

    def keep(self, callback: Any) -> Any:
        self._callbacks.append(callback)
        return callback

    def cb_void(self, fn: Any) -> Any:
        return self.keep(ctypes.CFUNCTYPE(None, ctypes.c_void_p)(fn))

    def cb_str(self, fn: Any) -> Any:
        return self.keep(ctypes.CFUNCTYPE(None, ctypes.c_char_p)(fn))

    def add_command(self, name: bytes, callback: Any, param: Any = None) -> None:
        self.lib.cmd_add(name, ctypes.cast(callback, ctypes.c_void_p), param)

    def pop_event(self) -> Event | None:
        event = Event()
        if self.lib.eventQueue_pop(ctypes.byref(event)):
            return event
        return None

    def new_context(self, uid: bytes = b"12345678") -> tuple[AppContext, Any]:
        ctx = AppContext()
        ctx.uidStr = uid[:8].ljust(8, b"0")
        ctx.mode = 2
        ctx.rssi = -60
        ctx.voltage = 3700
        return ctx, ctypes.byref(ctx)

    def rx_message(
        self,
        sender: bytes = b"aaaaaaaa",
        dest: bytes = b"12345678",
        command: bytes = b"U",
        payload: bytes = b"",
    ) -> bytes:
        return (
            sender[:8].ljust(8, b"0")
            + b" "
            + b"&"
            + dest[:8].ljust(8, b"0")
            + command[:1]
            + payload
        )
