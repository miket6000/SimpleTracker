#!/usr/bin/env python3
"""Flash SimpleTracker units over the ROM DFU bootloader, hands-free.

Units running the Dec 2026 image carry the ``DFU`` serial command, which hands
the MCU to the ST ROM USB DFU bootloader (``0483:df11``) without a BOOT strap.
The F04x ROM bootloader never returns to the application after a download
(and it rejects ``dfu-util -e``), so the flow always ends with a VBUS power
cycle on the unit's CH335F hub port; the freshly written image then boots
normally.

Per unit:

1. send ``DFU`` over USB CDC (skipped when the unit already shows as df11 —
   e.g. after an interrupted download, when the CDC device is gone entirely
   and only the DFU device is on the bus),
2. wait for the DFU device at the same USB location,
3. ``dfu-util -a 0 -p <path> -D <bin> -s 0x08000000`` (-p targets the right
   chip when several units are in DFU at once; the ROM bootloader reports the
   same canned serial FFFFFFFFFFFE on every chip, so -S cannot disambiguate),
4. power-cycle the unit's hub port with ``uhubctl --force``,
5. wait for the CDC to come back and answer the ``UID`` probe.

A failed or interrupted download still recovers: the erased first flash word
makes the empty check enter DFU on the next power cycle, so simply re-running
this tool (or power-cycling the port) brings the unit back.

Examples::

    python3 tools/dfu_flash.py                          # all attached units
    python3 tools/dfu_flash.py --uid d0f85e68           # one unit
    python3 tools/dfu_flash.py --bin firmware/build/firmware.bin

Requires pyserial, ``dfu-util`` and ``uhubctl`` (see requirements-dev.txt).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Pattern

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover - depends on host environment
    serial = None  # type: ignore[assignment]
    list_ports = None  # type: ignore[assignment]

TRACKER_VID_PID = (0xCAFE, 0x4000)
DFU_VID_PID = (0x0483, 0xDF11)
DFU_ADDRESS = "0x08000000"
UID_PATTERN: Pattern[str] = re.compile(r"^[0-9a-f]{8}$")
SYSFS_USB = Path("/sys/bus/usb/devices")

# V2 binary DFU_BOOT frame (bench extension opcode 0xF0, v2proto.h). The v1
# ASCII "DFU" command died with the parser in Phase 2.0; units running a V2
# image are put into the ROM DFU with this frame instead.
V2_SYNC = b"\xA5\x5A"


def crc16_usb(data: bytes) -> int:
    crc = 0xFFFF
    tab = (0x0000, 0x1021, 0x2042, 0x3063, 0x4084, 0x50A5, 0x60C6, 0x70E7,
           0x8108, 0x9129, 0xA14A, 0xB16B, 0xC18C, 0xD1AD, 0xE1CE, 0xF1EF)
    for b in data:
        crc ^= b << 8
        for _ in range(2):
            crc = ((crc << 4) & 0xFFFF) ^ tab[(crc >> 12) & 0xF]
    return crc


def v2_hello_frame() -> bytes:
    """CMD frame, SEQ 0, payload [0x00] (HELLO) - safe liveness probe."""
    body = bytes([0x02, 0x01, 0x00, 0x00, 0x01, 0x00, 0x00])
    c = crc16_usb(body)
    return V2_SYNC + body + bytes([c & 0xFF, c >> 8])


def v2_dfu_boot_frame() -> bytes:
    """CMD frame, SEQ 0, payload [0xF0]. CRC covers VER..payload end."""
    body = bytes([0x02, 0x01, 0x00, 0x00, 0x01, 0x00, 0xF0])
    c = crc16_usb(body)
    return V2_SYNC + body + bytes([c & 0xFF, c >> 8])

_UHUBCTL_FALLBACKS = (
    str(Path.home() / ".local" / "bin" / "uhubctl"),
    "/usr/sbin/uhubctl",
    "/usr/local/sbin/uhubctl",
    "/usr/bin/uhubctl",
)


def log(message: str) -> None:
    print(message, flush=True)


def fail(message: str) -> None:
    sys.exit(f"dfu_flash: {message}")


def devpath(location: str | None) -> str:
    """USB device path (``1-1.2.2``) from a pyserial ``location`` attribute.

    The suffix after ``:`` (if any) identifies a CDC interface, not the device;
    the DFU bootloader exposes a different interface layout, so interface
    numbers must be stripped before comparing locations.
    """
    return (location or "").split(":")[0]


def hub_and_port(devpath_str: str) -> tuple[str, int]:
    """Split ``1-1.2.2`` into hub location ``1-1.2`` and port ``2``."""
    parts = devpath_str.split(".")
    if len(parts) < 2 or not parts[-1].isdigit():
        raise ValueError(f"cannot derive hub/port from USB path {devpath_str!r}")
    return ".".join(parts[:-1]), int(parts[-1])


def find_uhubctl() -> str:
    found = shutil.which("uhubctl")
    if found:
        return found
    for candidate in _UHUBCTL_FALLBACKS:
        path = Path(candidate)
        if path.is_file() and path.stat().st_mode & 0o111:
            return str(path)
    fail(
        "'uhubctl' was not found on PATH or in the usual locations "
        "(~/.local/bin, /usr/sbin); install it with `sudo apt install uhubctl`"
    )


def run_uhubctl(uhubctl: str, args: list[str], use_sudo: bool) -> None:
    command = (["sudo"] if use_sudo else []) + [uhubctl, "--force", *args]
    result = subprocess.run(
        command, check=False, capture_output=True, text=True, timeout=30
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        fail(f"uhubctl failed ({result.returncode}): {' '.join(command)}\n{detail}")


def ports_of(vid_pid: tuple[int, int]) -> list[object]:
    return [p for p in list_ports.comports() if (p.vid, p.pid) == vid_pid]


def find_dfu_devices() -> list[tuple[str, str]]:
    """All DFU bootloaders on the bus as ``(usb device path, serial)``.

    ``0483:df11`` creates no tty node, so it never shows up in pyserial's
    ``list_ports``; scan sysfs like ``tests/hil/hub.py`` does instead.
    """
    devices: list[tuple[str, str]] = []
    for entry in sorted(SYSFS_USB.glob("*")):
        if ":" in entry.name:
            continue  # interface directories, not devices
        try:
            vendor = (entry / "idVendor").read_text().strip().lower()
            product = (entry / "idProduct").read_text().strip().lower()
            serial_str = (entry / "serial").read_text().strip()
        except OSError:
            continue
        if vendor == f"{DFU_VID_PID[0]:04x}" and product == f"{DFU_VID_PID[1]:04x}":
            devices.append((entry.name, serial_str))
    return devices


def wait_for_dfu(path: str, timeout: float) -> str | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for dfu_path, serial_str in find_dfu_devices():
            if dfu_path == path:
                return serial_str
        time.sleep(0.2)
    return None


def wait_for_port(
    vid_pid: tuple[int, int], path: str, timeout: float
) -> object | None:
    """Poll for any port of ``vid_pid`` at USB device path ``path``."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for port in ports_of(vid_pid):
            if devpath(getattr(port, "location", None)) == path:
                return port
        time.sleep(0.2)
    return None


def probe_uid(port_path: str, timeout: float = 2.0) -> str | None:
    """Send ``UID`` and return the reply, or None on any failure."""
    try:
        with serial.Serial(port_path, timeout=timeout) as ser:
            ser.reset_input_buffer()
            ser.write(b"UID\n")
            ser.flush()
            reply = ser.read(64).decode("ascii", errors="replace").strip()
        return reply if UID_PATTERN.match(reply) else None
    except Exception:
        return None


def cdc_is_live(port) -> bool:
    """True when the CDC node answers a probe.

    The kernel can keep a stale tty node after a hub VBUS cut or HIL teardown
    (still VID:PID+location, opens fine, reads EOF) — a liveness probe stops
    the tool writing a firmware image into a corpse node. V2 images answer a
    binary HELLO frame; pre-2.0 images answer the ASCII ``UID`` command.
    """
    try:
        with serial.Serial(str(getattr(port, "device", "")), timeout=1.0) as ser:
            ser.reset_input_buffer()
            ser.write(v2_hello_frame())
            ser.flush()
            if ser.read(64).strip():
                return True
            ser.reset_input_buffer()
            ser.write(b"UID\n")
            ser.flush()
            if ser.read(64).strip():
                return True
            ser.reset_input_buffer()
            ser.write(b"VER\n")   # linktest bench build
            ser.flush()
            return bool(ser.read(64).strip())
    except Exception:
        return False


def enter_dfu(port_path: str, device_path: str) -> str:
    """Put a unit into ROM DFU.

    V2 images answer the binary DFU_BOOT frame; pre-2.0 images (linktest
    bench build, v1) answer the ASCII ``DFU`` command. The build kind is
    probed first: sending the binary frame to an ASCII parser leaves
    garbage tokens that then swallow the DFU command.
    """
    try:
        with serial.Serial(port_path, timeout=2.0) as ser:
            ser.reset_input_buffer()
            ser.write(v2_hello_frame())
            ser.flush()
            time.sleep(0.4)
            is_v2 = bool(ser.read(64).strip())

            if is_v2:
                ser.reset_input_buffer()
                ser.write(v2_dfu_boot_frame())
                ser.flush()
                return ser.read(16).decode("ascii", errors="replace").strip()

            # ASCII build (linktest bench build / v1 image)
            for _ in range(3):
                ser.reset_input_buffer()
                ser.write(b"DFU\n")
                ser.flush()
                time.sleep(0.5)
                if wait_for_dfu(device_path, 0.5) is not None:
                    return ""
            return ""
    except Exception as exc:
        log(f"  serial read failed after DFU ({type(exc).__name__}) — expected")
        return ""


def power_cycle(uhubctl: str, hub: str, port: int, use_sudo: bool) -> None:
    """Cut VBUS long enough for the MCU to see a real power-on reset."""
    log(f"  power-cycling hub {hub} port {port}")
    run_uhubctl(uhubctl, ["-l", hub, "-p", str(port), "-a", "off"], use_sudo)
    time.sleep(1.5)
    run_uhubctl(uhubctl, ["-l", hub, "-p", str(port), "-a", "on"], use_sudo)


@dataclass
class Target:
    """One unit to flash, identified by its USB location on the bench hub."""

    device_path: str  # e.g. "1-1.2.2"
    hub: str  # e.g. "1-1.2"
    port: int  # e.g. 2
    uid: str | None  # CDC serial string; None when the unit is already in DFU
    cdc_device: str | None  # tty node, if the CDC device is currently present


def targets_from_cdc() -> list[Target]:
    targets = []
    for port in ports_of(TRACKER_VID_PID):
        path = devpath(getattr(port, "location", None))
        if not path:
            continue
        if not cdc_is_live(port):
            log(
                f"ignoring stale CDC node {port.device} "
                f"(UID probe failed — likely a corpse node after a VBUS cut)"
            )
            continue
        hub, port_num = hub_and_port(path)
        targets.append(
            Target(
                device_path=path,
                hub=hub,
                port=port_num,
                uid=getattr(port, "serial_number", None),
                cdc_device=str(getattr(port, "device", "")),
            )
        )
    return targets


def targets_from_dfu() -> list[Target]:
    """Units currently sitting in DFU mode (no CDC device to talk to)."""
    targets = []
    for path, _serial in find_dfu_devices():
        try:
            hub, port_num = hub_and_port(path)
        except ValueError:
            continue
        targets.append(
            Target(device_path=path, hub=hub, port=port_num, uid=None, cdc_device=None)
        )
    return targets


def flash_unit(target: Target, binary: Path, uhubctl: str, use_sudo: bool) -> None:
    uid = target.uid or f"DFU@{target.device_path}"
    log(f"unit {uid} ({target.cdc_device or 'in DFU mode'} at {target.device_path})")

    dfu_serial = wait_for_dfu(target.device_path, 0.5)
    if dfu_serial is None:
        if target.cdc_device is None or target.uid is None:
            raise RuntimeError(f"unit at {target.device_path} is neither DFU nor CDC")
        # Re-resolve the CDC node here: another unit's flash cycle in the same
        # run may have renumbered the tty devices since the snapshot was taken.
        fresh = [p for p in ports_of(TRACKER_VID_PID) if p.serial_number == target.uid]
        fresh = [p for p in fresh if cdc_is_live(p)]
        if not fresh:
            raise RuntimeError(
                f"unit {target.uid} has no live CDC node to receive the DFU command"
            )
        log("  sending DFU command")
        reply = enter_dfu(str(fresh[0].device), target.device_path)
        if reply:
            log(f"  DFU reply: {reply!r}")
        dfu_serial = wait_for_dfu(target.device_path, 10.0)
        if dfu_serial is None:
            raise RuntimeError(
                f"unit {target.uid} did not enter DFU within 10s — is it running "
                "the Dec 2026 image (send `UID` to check)? BOOT strap + replug "
                "is the one-time fallback"
            )

    result = subprocess.run(
        ["dfu-util", "-a", "0", "-p", target.device_path, "-D", str(binary), "-s", DFU_ADDRESS],
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"dfu-util failed for {uid} (exit {result.returncode}); the unit "
            "remains in DFU — re-run this tool to retry, or power-cycle hub "
            f"{target.hub} port {target.port} to recover"
        )

    power_cycle(uhubctl, target.hub, target.port, use_sudo)

    app = wait_for_port(TRACKER_VID_PID, target.device_path, 15.0)
    deadline = time.monotonic() + 10.0
    while app is not None and probe_uid(str(app.device)) is None:
        if time.monotonic() > deadline:
            break
        time.sleep(0.3)
        app = wait_for_port(TRACKER_VID_PID, target.device_path, 1.0)
    if app is None:
        raise RuntimeError(
            f"unit at {target.device_path} did not re-enumerate as CDC after "
            "the power cycle"
        )
    log(f"  done: {app.device} back (UID probe OK)")


def main() -> None:
    if serial is None:
        fail("pyserial is required; install it with `pip install -r requirements-dev.txt`")

    parser = argparse.ArgumentParser(
        description="Flash SimpleTracker unit(s) over ROM DFU (DFU command + "
        "dfu-util + hub power cycle). Default: every attached unit."
    )
    parser.add_argument(
        "--bin",
        type=Path,
        default=Path("firmware/build/firmware.bin"),
        help="firmware binary to download (default: %(default)s)",
    )
    parser.add_argument(
        "--uid",
        action="append",
        default=[],
        help="flash only the unit(s) with this USB serial string; repeatable",
    )
    parser.add_argument(
        "--use-sudo",
        action="store_true",
        help="run uhubctl through sudo",
    )
    args = parser.parse_args()

    binary = args.bin if args.bin.is_absolute() else Path.cwd() / args.bin
    if not binary.is_file():
        fail(f"firmware binary not found: {args.bin} (build it with `just build`)")

    targets = targets_from_cdc()
    # Units can also be stuck in DFU (interrupted download, silent V2-DFU
    # frame) while OTHER units still enumerate as CDC - the recovery branch
    # below only ran when no CDC units existed at all. Merge DFU targets
    # whose USB path no CDC unit covers.
    dfu_targets = targets_from_dfu()
    cdc_paths = {t.device_path for t in targets}
    extra_dfu = [t for t in dfu_targets if t.device_path not in cdc_paths]
    if extra_dfu:
        log(f"{len(extra_dfu)} unit(s) currently in DFU mode (no CDC node)")
        targets += extra_dfu
    if not targets:
        fail(
            "no SimpleTracker unit(s) attached "
            f"(looking for CDC {TRACKER_VID_PID[0]:04x}:{TRACKER_VID_PID[1]:04x} "
            f"or DFU {DFU_VID_PID[0]:04x}:{DFU_VID_PID[1]:04x})"
        )
    if args.uid:
        wanted = set(args.uid)
        targets = [t for t in targets if t.uid in wanted]
        if not targets:
            attached = sorted(p.serial_number for p in ports_of(TRACKER_VID_PID))
            fail(f"no attached unit(s) with UID {sorted(wanted)}; attached: {attached}")

    uhubctl = find_uhubctl()
    failures = []
    for target in targets:
        try:
            flash_unit(target, binary, uhubctl, args.use_sudo)
        except Exception as exc:  # keep flashing the remaining units
            log(f"  {getattr(target, 'uid', target.device_path)} failed: {exc}")
            failures.append(target.uid or target.device_path)

    if failures:
        fail(f"unit(s) {failures} failed")
    log(f"all {len(targets)} unit(s) flashed with {binary.name}")


if __name__ == "__main__":
    main()
