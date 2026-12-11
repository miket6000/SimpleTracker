"""Serial command parser and registered command tests."""

from __future__ import annotations

import ctypes

import pytest

from fwtypes import Firmware


def _register_parser(firmware: Firmware) -> list[str]:
    output: list[str] = []
    print_cb = firmware.cb_str(lambda text: output.append(text.decode(errors="replace")))
    firmware.lib.cmd_set_print_function(ctypes.cast(print_cb, ctypes.c_void_p))
    return output


def test_command_newline_and_tokenization(firmware: Firmware) -> None:
    seen: list[str | None] = []

    def callback(_: int) -> None:
        seen.append(
            value.decode() if (value := firmware.lib.cmd_get_param()) is not None else None
        )

    cb = firmware.cb_void(callback)
    firmware.add_command(b"TEST", cb)
    firmware.lib.cmd_read_input(b"TEST alpha beta\n", len(b"TEST alpha beta\n"))

    assert seen == ["alpha"]
    assert firmware.lib.cmd_get_num_commands() == 1


@pytest.mark.xfail(strict=True, reason="command.c backspace leaves the deleted character in rx_buffer")
def test_command_unknown_and_backspace(firmware: Firmware) -> None:
    output = _register_parser(firmware)
    seen: list[str] = []
    cb = firmware.cb_void(lambda _: seen.append("called"))
    firmware.add_command(b"OK", cb)

    firmware.lib.cmd_read_input(b"NOPE\n", 5)
    assert seen == []

    firmware.lib.cmd_read_input(b"OKx\b\n", 5)
    assert seen == ["called"]


def test_interactive_toggles_echo(firmware: Firmware) -> None:
    output = _register_parser(firmware)
    cb = firmware.cb_void(lambda _: None)
    firmware.add_command(b"PING", cb)

    firmware.lib.cmd_read_input(b"PING\n", 5)
    assert output == []

    firmware.lib.cmd_set_interactive(None)
    firmware.lib.cmd_read_input(b"PING\n", 5)
    assert "PING" in "".join(output)
    assert "> " in "".join(output)

    firmware.lib.cmd_unset_interactive(None)
    output.clear()
    firmware.lib.cmd_read_input(b"PING\n", 5)
    assert output == []


def test_command_table_capacity(firmware: Firmware) -> None:
    cb = firmware.cb_void(lambda _: None)
    ptr = ctypes.cast(cb, ctypes.c_void_p)
    for index in range(24):
        firmware.add_command(f"C{index}".encode(), ptr)
    assert firmware.lib.cmd_get_num_commands() == 24

    firmware.add_command(b"EXTRA", ptr)
    assert firmware.lib.cmd_get_num_commands() == 24


def test_set_and_get_config_round_trip(firmware: Firmware) -> None:
    _register_parser(firmware)
    firmware.add_command(
        b"SET", ctypes.cast(firmware.lib.set_config, ctypes.c_void_p)
    )
    firmware.add_command(
        b"GET", ctypes.cast(firmware.lib.get_config, ctypes.c_void_p)
    )

    firmware.lib.cmd_read_input(b"SET f 123456\n", 13)
    assert "OK" in firmware.printed

    firmware.lib.cmd_read_input(b"GET f\n", 6)
    assert "123456" in firmware.printed

    firmware.lib.cmd_read_input(b"GET z\n", 6)
    assert "ERR" in firmware.printed


def test_set_get_missing_tokens_reply_nak(firmware: Firmware) -> None:
    """Phase 1.5 (v1 M3): missing/short tokens NAK instead of crashing."""
    _register_parser(firmware)
    firmware.add_command(
        b"SET", ctypes.cast(firmware.lib.set_config, ctypes.c_void_p)
    )
    firmware.add_command(
        b"GET", ctypes.cast(firmware.lib.get_config, ctypes.c_void_p)
    )

    firmware.lib.cmd_read_input(b"SET\n", 4)
    assert "NAK" in firmware.printed
    firmware.lib.cmd_read_input(b"SET f\n", 6)
    assert "NAK" in firmware.printed
    firmware.lib.cmd_read_input(b"GET\n", 4)
    assert "NAK" in firmware.printed


def test_set_modulation_envelope(firmware: Firmware) -> None:
    """Phase 1.6: SET refuses symbol-time cells proven to corrupt
    (>= 32.8 ms) while keeping the verified-clean floor cells."""
    _register_parser(firmware)
    firmware.add_command(
        b"SET", ctypes.cast(firmware.lib.set_config, ctypes.c_void_p)
    )

    # defaults: s=9, b=4 (125 kHz)
    firmware.lib.cmd_read_input(b"SET b 3\n", 8)  # sf9/62.5k = 12.8 ms
    assert "OK" in firmware.printed
    firmware.lib.test_print_clear()

    firmware.lib.cmd_read_input(b"SET s 11\n", 9)  # sf11/62.5k = 32.8 ms
    assert "ERR" in firmware.printed
    firmware.lib.test_print_clear()

    firmware.lib.cmd_read_input(b"SET s 10\n", 9)  # sf10/62.5k = 16.4 ms (clean floor)
    assert "OK" in firmware.printed
    firmware.lib.test_print_clear()

    firmware.lib.cmd_read_input(b"SET s 12\n", 9)  # sf12/62.5k = 65.5 ms
    assert "ERR" in firmware.printed
    firmware.lib.test_print_clear()

    firmware.lib.cmd_read_input(b"SET b 5\n", 8)  # sf10/250k = 4.1 ms
    assert "OK" in firmware.printed
    firmware.lib.test_print_clear()

    firmware.lib.cmd_read_input(b"SET s 12\n", 9)  # sf12/250k = 16.4 ms (clean)
    assert "OK" in firmware.printed
    firmware.lib.test_print_clear()

    firmware.lib.cmd_read_input(b"SET b 4\n", 8)  # sf12/125k = 32.8 ms (corrupt cell)
    assert "ERR" in firmware.printed
    firmware.lib.test_print_clear()


def test_dfu_command_replies_ok_and_requests_bootloader(firmware: Firmware) -> None:
    firmware.add_command(b"DFU", ctypes.cast(firmware.lib.dfu, ctypes.c_void_p))

    command = b"DFU\n"
    firmware.lib.cmd_read_input(command, len(command))

    assert firmware.printed == "OK"
    assert firmware.dfu_calls == 1


def test_pair_builds_expected_over_air_payload(firmware: Firmware) -> None:
    _, ctx_ptr = firmware.new_context()
    firmware.lib.cmd_add(b"PAIR", ctypes.cast(firmware.lib.pair, ctypes.c_void_p), ctx_ptr)

    command = b"PAIR 87654321 434000000 9 4\n"
    firmware.lib.cmd_read_input(command, len(command))
    assert "OK" in firmware.printed

    event = firmware.pop_event()
    assert event is not None and event.type == 2  # EVENT_LORA_TX
    payload = ctypes.string_at(event.data).decode()
    assert payload == "&87654321T434000000,9,4"


def test_test_build_commands(firmware: Firmware) -> None:
    ctx, ctx_ptr = firmware.new_context()
    firmware.add_command(b"PING", ctypes.cast(firmware.lib.ping_test, ctypes.c_void_p))
    firmware.add_command(b"MODE", ctypes.cast(firmware.lib.set_mode, ctypes.c_void_p), ctx_ptr)
    firmware.add_command(
        b"GPSINJ", ctypes.cast(firmware.lib.gps_inject_command, ctypes.c_void_p)
    )
    firmware.add_command(b"HELP", ctypes.cast(firmware.lib.help, ctypes.c_void_p))

    for command in (b"PING\n", b"MODE 1\n", b"GPSINJ $GNGGA,123519,N\n", b"HELP\n"):
        firmware.lib.cmd_read_input(command, len(command))

    assert "PONG" in firmware.printed
    assert firmware.printed.count("OK") == 2
    assert "PING" in firmware.printed  # HELP must tolerate NULL descriptions
    assert ctx.mode == 1
    assert ctypes.c_uint8.in_dll(firmware.lib, "sentenceReady").value == 1
