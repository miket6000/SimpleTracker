"""USB CDC discovery and serial helpers for SimpleTracker HIL tests.

The device enumerates as VID:PID ``cafe:4000``. The USB CDC class ignores the
baud rate, but 115200 is used conventionally. Interactive mode is deliberately
left off: command responses are direct ``print()`` calls and do not always end
in a newline.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path
from typing import Pattern

try:  # Keep pytest collection working even on hosts without pyserial.
    import serial
    from serial.tools import list_ports

    PYSERIAL_AVAILABLE = True
except ImportError:  # pragma: no cover - depends on host environment
    serial = None  # type: ignore[assignment]
    list_ports = None  # type: ignore[assignment]
    PYSERIAL_AVAILABLE = False

try:  # termios.error (not an OSError) surfaces when a CDC node vanishes
    # between list_ports and open() — seen with per-port VBUS switching.
    import termios

    _OPEN_ERRORS: tuple[type[BaseException], ...] = (RuntimeError, OSError, termios.error)
except ImportError:  # pragma: no cover - non-POSIX hosts
    _OPEN_ERRORS = (RuntimeError, OSError)

TRACKER_VID = 0xCAFE
TRACKER_PID = 0x4000
DEFAULT_BAUDRATE = 115200
_POLL_INTERVAL = 0.1


def _require_pyserial() -> None:
    if not PYSERIAL_AVAILABLE:
        raise RuntimeError(
            "pyserial is required for HIL tests; install it with "
            "`pip install -r requirements-dev.txt`"
        )


def _port_ids(port: object) -> tuple[int | None, int | None]:
    return getattr(port, "vid", None), getattr(port, "pid", None)


def _describe(port: object) -> str:
    return (
        f"{getattr(port, 'device', '?')} "
        f"(vid:pid={getattr(port, 'vid', None)!r}:{getattr(port, 'pid', None)!r}, "
        f"location={getattr(port, 'location', None)!r}, "
        f"serial={getattr(port, 'serial_number', None)!r})"
    )


def find_tracker_serial(hub_location: str, hub_port: int, timeout: float) -> object:
    """Poll for the tracker CDC attached to ``hub_location.hub_port``.

    Prefers a port whose sysfs location contains ``<hub_location>.<hub_port>``.
    If no location information is available, a single tracker CDC anywhere is
    accepted; more than one candidate is an error because we cannot tell which
    physical device is under test.
    """
    _require_pyserial()
    assert list_ports is not None

    expected_location = f"{hub_location}.{hub_port}"
    deadline = time.monotonic() + max(0.0, timeout)
    last_snapshot: list[object] = []

    while True:
        last_snapshot = list(list_ports.comports())
        candidates = [
            port for port in last_snapshot if _port_ids(port) == (TRACKER_VID, TRACKER_PID)
        ]

        located = [
            port
            for port in candidates
            if getattr(port, "location", None) and expected_location in str(port.location)
        ]
        if located:
            return sorted(located, key=lambda p: str(p.device))[0]

        if candidates and not any(
            getattr(p, "location", None) for p in candidates
        ):
            # No sysfs location is exposed (e.g. a fake backend or unusual
            # platform). A single tracker is unambiguous; several are not.
            if len(candidates) == 1:
                return candidates[0]
            raise RuntimeError(
                "found multiple SimpleTracker CDC devices but their sysfs locations "
                f"are unavailable, so the device on hub port {hub_port} is ambiguous: "
                + ", ".join(_describe(p) for p in candidates)
            )
        # Other trackers may already be powered on. Keep polling until the
        # requested port's device appears rather than failing on the first scan.

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            seen = ", ".join(_describe(p) for p in last_snapshot) or "none"
            raise RuntimeError(
                f"no USB serial device with VID:PID {TRACKER_VID:04x}:{TRACKER_PID:04x} "
                f"appeared within {timeout:g}s (expected hub location "
                f"{expected_location!r}); visible ports: {seen}"
            )
        time.sleep(min(_POLL_INTERVAL, remaining))


def wait_for_serial(
    hub_location: str,
    hub_port: int,
    timeout: float,
    *,
    serial_timeout: float = 2.0,
    log_path: Path | None = None,
    poll_interval: float = 0.2,
) -> "TrackerSerial":
    """Wait for a tracker CDC to appear and successfully open it.

    Used after power cycles, ``FACTORY`` and ``REBOOT``, where the old file
    descriptor stops working and the port can briefly disappear from sysfs.

    Note: when the hub cuts VBUS through its AP2161 switch the kernel does not
    reap the old sysfs entry, so a stale CDC node keeps matching VID:PID and
    location and can still be opened (reads return no data). Candidates are
    therefore verified by probing the ``UID`` command before being returned.
    """
    _require_pyserial()
    deadline = time.monotonic() + max(0.0, timeout)
    last_error: Exception | None = None

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(
                f"tracker on hub port {hub_port} did not become ready within "
                f"{timeout:g}s (last error: {last_error})"
            ) from last_error
        try:
            info = find_tracker_serial(
                hub_location, hub_port, timeout=min(remaining, 1.0)
            )
            device = str(getattr(info, "device", ""))
            if not device:
                raise RuntimeError(f"serial port has no device path: {info!r}")
            tracker_serial = TrackerSerial(
                device, timeout=serial_timeout, log_path=log_path
            )
            try:
                tracker_serial.read_all()  # discard boot-time noise
                tracker_serial.uid(  # probe: stale nodes answer nothing
                    timeout=max(serial_timeout, 2.0)
                )
            except (serial.SerialException, TimeoutError) as exc:
                last_error = exc
                tracker_serial.close()
                raise RuntimeError(f"opened {device} but it is not alive: {exc}") from exc
            return tracker_serial
        except _OPEN_ERRORS as exc:
            last_error = exc
            time.sleep(min(poll_interval, max(0.0, deadline - time.monotonic())))


class TrackerSerial:
    """Thin wrapper around :class:`serial.Serial` with regex-based expectations."""

    def __init__(
        self,
        port: str,
        *,
        timeout: float = 2.0,
        baudrate: int = DEFAULT_BAUDRATE,
        log_path: Path | None = None,
    ) -> None:
        _require_pyserial()
        assert serial is not None

        self.default_timeout = float(timeout)
        self.log_path = Path(log_path) if log_path is not None else None
        self._log_handle = None
        self._buffer = ""
        # Non-blocking reads let expect() enforce its own deadline precisely.
        self._ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0,
            write_timeout=max(1.0, self.default_timeout),
        )
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_handle = self.log_path.open("a", encoding="utf-8")
            self.log_line(f"opened {port} at {baudrate} baud")

    @property
    def port(self) -> str:
        return str(self._ser.port)

    @property
    def is_open(self) -> bool:
        return bool(getattr(self._ser, "is_open", False))

    def log_line(self, message: str) -> None:
        if self._log_handle is None:
            return
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self._log_handle.write(f"[{stamp}] NOTE {message}\n")
        self._log_handle.flush()

    def _log_traffic(self, direction: str, text: str) -> None:
        if self._log_handle is None or not text:
            return
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self._log_handle.write(f"[{stamp}] {direction} {text!r}\n")
        self._log_handle.flush()

    def _read_available(self) -> str:
        chunks = bytearray()
        while len(chunks) < 65536:
            chunk = self._ser.read(4096)
            if not chunk:
                break
            chunks.extend(chunk)
        return bytes(chunks).decode("utf-8", errors="replace")

    def send(self, command: str) -> None:
        """Write one newline-terminated command (interactive mode stays off)."""
        payload = command.encode("utf-8") + b"\n"
        self._ser.write(payload)
        self._ser.flush()
        self._log_traffic("TX", payload.decode("utf-8", errors="replace"))

    def expect(self, pattern: str | Pattern[str], timeout: float | None = None) -> re.Match[str]:
        """Read until ``pattern`` matches; consume through the match.

        Raises ``TimeoutError`` if the pattern does not match before the
        deadline. Unmatched text is retained so partial lines can span calls.
        """
        regex = re.compile(pattern) if isinstance(pattern, str) else pattern
        limit = float(self.default_timeout if timeout is None else timeout)
        deadline = time.monotonic() + max(0.0, limit)

        while True:
            match = regex.search(self._buffer)
            if match is not None:
                self._buffer = self._buffer[match.end() :]
                return match

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"timed out after {limit:g}s waiting for {regex.pattern!r}; "
                    f"buffer={self._buffer!r}"
                )

            text = self._read_available()
            if text:
                self._log_traffic("RX", text)
                self._buffer = (self._buffer + text)[-65536:]
            else:
                time.sleep(min(0.01, remaining))

    def read_all(self) -> str:
        """Drain and return all pending text, also clearing expect()'s buffer."""
        text = self._read_available()
        if text:
            self._log_traffic("RX", text)
        self._buffer = ""
        return text

    def uid(self, timeout: float | None = None) -> str:
        """Read the 8-character lowercase UID reported by the ``UID`` command."""
        self.read_all()
        self.send("UID")
        match = self.expect(r"([0-9a-fA-F]{8})", timeout=timeout)
        return match.group(1).lower()

    def rename_log(self, new_path: Path) -> None:
        """Move the traffic log (used once the device UID is known)."""
        new_path = Path(new_path)
        if self._log_handle is not None:
            self._log_handle.close()
            self._log_handle = None
        if self.log_path is not None and self.log_path.exists():
            new_path.parent.mkdir(parents=True, exist_ok=True)
            self.log_path.replace(new_path)
        self.log_path = new_path
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_handle = self.log_path.open("a", encoding="utf-8")
            self.log_line(f"continued log for {self.port}")

    def close(self) -> None:
        if self._log_handle is not None:
            self._log_handle.write("[closed]\n")
            self._log_handle.close()
            self._log_handle = None
        if getattr(self._ser, "is_open", False):
            self._ser.close()

    def __enter__(self) -> "TrackerSerial":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
