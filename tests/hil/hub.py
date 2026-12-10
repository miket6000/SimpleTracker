"""Helpers for the WCH CH335F 4-port USB hub used by the HIL tests.

The hub exposes per-port VBUS switching through ``uhubctl``. CH335F is a USB2
hub, so there is no USB3 "duality" to worry about: the sysfs location directly
identifies the upstream port and the ``-p <port>`` argument selects the
downstream port.

The board leaves PGANG pulled high, so its descriptor advertises ganged power
switching even though the AP2161 per-port switches are real; ``uhubctl``
refuses such hubs without ``--force``, which is always passed here.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

SYSFS_USB_DEVICES = Path("/sys/bus/usb/devices")


def _normalise_vid_pid(vid_pid: str) -> tuple[str, str]:
    parts = vid_pid.strip().lower().split(":")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 4:
        raise ValueError(f"invalid VID:PID {vid_pid!r}; expected e.g. '1a86:8094'")
    try:
        int(parts[0], 16)
        int(parts[1], 16)
    except ValueError as exc:
        raise ValueError(f"invalid VID:PID {vid_pid!r}; expected hexadecimal") from exc
    return parts[0], parts[1]


def _read_attr(device: Path, name: str) -> str | None:
    try:
        return (device / name).read_text(encoding="ascii").strip().lower()
    except (OSError, UnicodeError):
        return None


def discover_hub_location(vid_pid: str) -> str | None:
    """Return the sysfs basename (e.g. ``"1-2"``) of the first matching hub.

    ``None`` is returned when no USB device with that VID:PID is present.
    """
    vid, pid = _normalise_vid_pid(vid_pid)
    if not SYSFS_USB_DEVICES.is_dir():
        return None

    for device in sorted(SYSFS_USB_DEVICES.glob("*")):
        if _read_attr(device, "idVendor") != vid:
            continue
        if _read_attr(device, "idProduct") != pid:
            continue
        return device.name
    return None


class UsbHub:
    """Small wrapper around ``uhubctl`` for one switched hub."""

    def __init__(
        self,
        location: str | None = None,
        vid_pid: str = "1a86:8094",
        use_sudo: bool = False,
        command_timeout: float = 15.0,
    ) -> None:
        self.vid_pid = vid_pid
        self.location = location
        self.use_sudo = use_sudo
        self.command_timeout = command_timeout

    def __repr__(self) -> str:  # pragma: no cover - diagnostics only
        return (
            f"UsbHub(location={self.location!r}, vid_pid={self.vid_pid!r}, "
            f"use_sudo={self.use_sudo!r})"
        )

    def resolve_location(self) -> str:
        """Return the hub location, discovering it from sysfs when necessary."""
        if self.location:
            return self.location

        location = discover_hub_location(self.vid_pid)
        if location is None:
            raise RuntimeError(
                f"could not find USB hub {self.vid_pid} in {SYSFS_USB_DEVICES}; "
                "check the wiring or pass --hub-location/<SIMPLETRACKER_HUB_LOCATION> "
                "explicitly (use `ls /sys/bus/usb/devices` to find it)"
            )
        self.location = location
        return location

    def _run(self, *args: str) -> str:
        uhubctl = shutil.which("uhubctl")
        if uhubctl is None:
            raise RuntimeError(
                "'uhubctl' was not found on PATH; install it with "
                "`sudo apt install uhubctl` (or use a host that has it)"
            )

        command = [uhubctl, "--force"]
        if self.use_sudo:
            if shutil.which("sudo") is None:
                raise RuntimeError("'sudo' was not found on PATH but --hub-use-sudo was given")
            command.insert(0, "sudo")
        command.extend(args)

        try:
            completed = subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                timeout=self.command_timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"uhubctl timed out after {self.command_timeout:g}s: {' '.join(command)}"
            ) from exc
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or exc.stdout or "").strip()
            raise RuntimeError(
                f"uhubctl failed with exit code {exc.returncode}: {' '.join(command)}"
                + (f"\n{detail}" if detail else "")
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"could not execute {' '.join(command)}: {exc}") from exc
        return completed.stdout

    def set_port(self, port: int, on: bool) -> None:
        """Switch VBUS on one downstream port on or off."""
        location = self.resolve_location()
        action = "on" if on else "off"
        self._run("-l", location, "-p", str(port), "-a", action)

    def cycle_port(self, port: int, off_s: float = 0.4, on_s: float = 1.0) -> None:
        """Power-cycle one downstream port and allow the device to re-enumerate."""
        self.set_port(port, False)
        time.sleep(max(0.0, off_s))
        self.set_port(port, True)
        time.sleep(max(0.0, on_s))
