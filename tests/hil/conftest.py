"""HIL fixtures: switched hub power, USB CDC devices and tracker helpers."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable

import pytest

from .hub import UsbHub
from .serial_device import PYSERIAL_AVAILABLE, TrackerSerial, wait_for_serial

# Factory defaults plus a conservative TX power for bench tests (firmware
# default is 22 dBm, which is unnecessarily high when the devices are centimetres
# apart). Override any of these via configure(tracker, f=..., s=..., ...).
DEFAULT_SETTINGS: dict[str, int] = {
    "f": 434_000_000,
    "s": 9,
    "b": 4,
    "d": 14,
    "p": 8,
}
SETTING_ORDER = ("f", "s", "b", "d", "p")
DEFAULT_RECONNECT_TIMEOUT = 20.0

# Channel used after PAIR for the radio/GPS tests (discovery itself always
# happens on the firmware default 434000000 / SF9 / BW4).
PAIR_FREQ = 434_500_000
PAIR_SF = 9
PAIR_BW = 4


class TrackerHandle:
    """One powered tracker: its hub port, serial link, UID and helper methods."""

    def __init__(
        self,
        port: int,
        serial: TrackerSerial,
        uid: str,
        hub: UsbHub,
        *,
        test_build: bool,
        release_mode: bool,
        serial_timeout: float,
        reconnect_timeout: float,
    ) -> None:
        self.port = port
        self.serial = serial
        self.uid = uid
        self.hub = hub
        self.test_build = test_build
        self.release_mode = release_mode
        self.serial_timeout = serial_timeout
        self.reconnect_timeout = reconnect_timeout

    def __repr__(self) -> str:  # pragma: no cover - diagnostics only
        return (
            f"TrackerHandle(port={self.port}, uid={self.uid!r}, "
            f"test_build={self.test_build!r}, serial={self.serial.port!r})"
        )

    # -- basic command helpers ------------------------------------------------

    def send(self, command: str) -> None:
        self.serial.send(command)

    def expect(self, pattern: str, timeout: float | None = None) -> re.Match[str]:
        return self.serial.expect(pattern, timeout=timeout)

    def _query(self, command: str, wait_s: float = 0.25) -> str:
        """Send a query and collect the direct ``print()`` response."""
        self.serial.read_all()
        self.send(command)
        time.sleep(wait_s)
        return self.serial.read_all()

    def get(self, label: str) -> int:
        self.serial.read_all()
        self.send(f"GET {label}")
        match = self.expect(r"(-?\d+|ERR)", timeout=self.serial_timeout)
        if match.group(1) == "ERR":
            raise AssertionError(f"GET {label!r} returned ERR")
        return int(match.group(1))

    def set(self, label: str, value: int | str) -> None:
        self.serial.read_all()
        self.send(f"SET {label} {value}")
        match = self.expect(r"(OK|ERR)", timeout=max(self.serial_timeout, 2.0))
        if match.group(1) == "ERR":
            raise AssertionError(f"SET {label} {value} returned ERR")

    # -- lifecycle helpers ----------------------------------------------------

    def reconnect(self) -> None:
        """Reopen the CDC after a reboot/power cycle, keeping the traffic log."""
        old = self.serial
        log_path = old.log_path
        try:
            old.close()
        except Exception:  # pragma: no cover - best-effort cleanup
            pass
        replacement = wait_for_serial(
            self.hub.location,
            self.port,
            self.reconnect_timeout,
            serial_timeout=self.serial_timeout,
            log_path=log_path,
        )
        replacement.log_line(f"reconnected (uid {self.uid})")
        self.serial = replacement

    def factory_reset(self) -> None:
        self.serial.log_line("FACTORY")
        self.serial.read_all()
        self.send("FACTORY")
        try:
            self.expect("OK", timeout=min(0.5, self.serial_timeout))
        except Exception:
            pass  # the device reboots immediately; OK is often lost (or the
            # CDC read errors out while the device disconnects on reboot)
        self.reconnect()

    def require_test_build(self) -> None:
        if not self.test_build:
            pytest.skip(
                "this test needs TEST_BUILD firmware hooks (PING/PONG, MODE, GPSINJ); "
                "release builds have no GPS injection"
            )

    def set_mode(self, mode: int) -> None:
        self.require_test_build()
        self.serial.read_all()
        self.send(f"MODE {mode}")
        match = self.expect(r"(OK|ERR)", timeout=max(self.serial_timeout, 2.0))
        if match.group(1) == "ERR":
            raise AssertionError(f"MODE {mode} returned ERR")

    def inject_gps(self, sentence: str) -> None:
        """Feed a synthetic NMEA sentence to the GPS parser (TEST_BUILD only)."""
        self.require_test_build()
        self.serial.read_all()
        self.send(f"GPSINJ {sentence}")
        match = self.expect(r"(OK|ERR)", timeout=max(self.serial_timeout, 2.0))
        if match.group(1) == "ERR":
            raise AssertionError(f"GPSINJ returned ERR for {sentence!r}")

    # -- radio helpers --------------------------------------------------------

    def discover(self, peer_uid: str, timeout: float = 12.0) -> str:
        """Run SCAN and poll D until ``peer_uid`` shows up in the results."""
        self.serial.read_all()
        self.send("SCAN")
        match = self.expect(r"(OK|ERR)", timeout=max(self.serial_timeout, 2.0))
        if match.group(1) == "ERR":
            raise AssertionError("SCAN returned ERR")

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            reply = self._query("D", wait_s=0.2)
            if peer_uid in reply and not reply.startswith(("NONE", "WAIT")):
                return reply
            time.sleep(0.4)
        raise AssertionError(f"SCAN did not discover peer {peer_uid} within {timeout:g}s")

    def pair_with(
        self, peer_uid: str, freq: int, sf: int, bw: int, timeout: float = 12.0
    ) -> str:
        """Send PAIR and wait for the ACK to appear via R."""
        self.serial.read_all()
        self.send(f"PAIR {peer_uid} {freq} {sf} {bw}")
        match = self.expect(r"(OK|ERR)", timeout=max(self.serial_timeout, 2.0))
        if match.group(1) == "ERR":
            raise AssertionError("PAIR returned ERR")
        return self.wait_for_remote(
            rf"ACK|{re.escape(peer_uid)}", timeout=timeout
        )

    def wait_for_remote(self, *patterns: str, timeout: float = 12.0) -> str:
        """Poll R until every regex pattern appears in the last LoRa message."""
        deadline = time.monotonic() + timeout
        last = ""
        while time.monotonic() < deadline:
            last = self._query("R", wait_s=0.25)
            if last and all(re.search(pattern, last) for pattern in patterns):
                return last
            time.sleep(0.3)
        raise AssertionError(
            f"R did not show all of {patterns!r} within {timeout:g}s (last: {last!r})"
        )

    def wait_for_remote_text(self, text: str, timeout: float = 12.0) -> str:
        return self.wait_for_remote(
            re.escape(text), r"-?\d+\s*$", timeout=timeout
        )

    def wait_for_remote_nmea(self, fields: list[str], timeout: float = 15.0) -> str:
        return self.wait_for_remote(
            *(re.escape(field) for field in fields),
            r"-?\d+\s*$",
            timeout=timeout,
        )

    def wait_for_gps_fix(self, timeout: float) -> str:
        """Poll L until the local receiver reports a valid GNGGA fix."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            sentence = self._query("L", wait_s=0.25)
            fields = sentence.split(",")
            if (
                sentence.startswith("$GNGGA")
                and len(fields) > 6
                and fields[6] not in ("", "0")
            ):
                return sentence
            time.sleep(1.0)
        raise TimeoutError(f"no real GPS fix within {timeout:g}s")


@pytest.fixture(scope="session")
def artifact_dir() -> Path:
    directory = Path(__file__).resolve().parents[2] / "artifacts" / "hil"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


@pytest.fixture(scope="session")
def hub(request: pytest.FixtureRequest) -> UsbHub:
    instance = UsbHub(
        location=request.config.getoption("--hub-location"),
        vid_pid=request.config.getoption("--hub-vid-pid"),
        use_sudo=bool(request.config.getoption("--hub-use-sudo")),
    )
    instance.resolve_location()  # fail early with a clear message if missing
    return instance


@pytest.fixture(scope="session")
def hub_ports(request: pytest.FixtureRequest) -> list[int]:
    raw = str(request.config.getoption("--hub-ports"))
    ports: list[int] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            port = int(item)
        except ValueError as exc:
            raise pytest.UsageError(f"--hub-ports contains a non-integer: {item!r}") from exc
        if port < 1:
            raise pytest.UsageError(f"--hub-ports must be positive integers, got {port}")
        if port not in ports:
            ports.append(port)
    if not ports:
        raise pytest.UsageError("--hub-ports must contain at least one port")
    return ports


@pytest.fixture(scope="session")
def release_mode(request: pytest.FixtureRequest) -> bool:
    return bool(request.config.getoption("--release"))


@pytest.fixture
def tracker(
    request: pytest.FixtureRequest,
    hub: UsbHub,
    hub_ports: list[int],
    artifact_dir: Path,
    release_mode: bool,
) -> Callable[..., TrackerHandle]:
    """Factory fixture: power on a hub port and return a ready TrackerHandle."""
    if not PYSERIAL_AVAILABLE:
        pytest.skip("pyserial is required for HIL tests (pip install -r requirements-dev.txt)")

    serial_timeout = float(request.config.getoption("--serial-timeout"))
    reconnect_timeout = DEFAULT_RECONNECT_TIMEOUT
    created: list[TrackerHandle] = []
    safe_name = re.sub(r"[^\w.-]+", "_", request.node.name)

    def _make(port: int | None = None) -> TrackerHandle:
        if port is None:
            port = hub_ports[0]
        port = int(port)
        if port not in hub_ports:
            raise pytest.UsageError(
                f"hub port {port} is not in --hub-ports ({hub_ports}); "
                "add it to the option so teardown can power it off"
            )
        if any(handle.port == port for handle in created):
            raise RuntimeError(f"port {port} already has a tracker in this test")

        pending_log = artifact_dir / f"{safe_name}_p{port}_pending.log"
        hub.set_port(port, False)
        time.sleep(0.2)
        hub.set_port(port, True)
        link = wait_for_serial(
            hub.location,
            port,
            reconnect_timeout,
            serial_timeout=serial_timeout,
            log_path=pending_log,
        )
        uid = link.uid()
        final_log = artifact_dir / f"{safe_name}_{uid}.log"
        link.rename_log(final_log)

        # TEST_BUILD images answer PING with PONG; release builds ignore it.
        link.read_all()
        link.send("PING")
        try:
            link.expect(r"PONG", timeout=min(0.5, serial_timeout))
            test_build = True
        except TimeoutError:
            test_build = False
        link.read_all()
        link.log_line(
            f"tracker {uid} on hub {hub.location}.{port} "
            f"({'TEST_BUILD' if test_build else 'release'})"
        )

        handle = TrackerHandle(
            port,
            link,
            uid,
            hub,
            test_build=test_build,
            release_mode=release_mode,
            serial_timeout=serial_timeout,
            reconnect_timeout=reconnect_timeout,
        )
        created.append(handle)
        return handle

    yield _make

    for handle in reversed(created):
        try:
            handle.serial.close()
        except Exception:  # pragma: no cover - best-effort cleanup
            pass
        try:
            handle.hub.set_port(handle.port, False)
        except Exception:  # pragma: no cover - best-effort cleanup
            pass


@pytest.fixture
def pair(tracker: Callable[..., TrackerHandle], hub_ports: list[int]) -> tuple[TrackerHandle, ...]:
    if len(hub_ports) < 2:
        pytest.skip("radio tests need at least two ports in --hub-ports")
    return tracker(hub_ports[0]), tracker(hub_ports[1])


@pytest.fixture
def linked_pair(
    pair: tuple[TrackerHandle, ...], configure: Callable[..., TrackerHandle]
) -> tuple[TrackerHandle, TrackerHandle]:
    """Two trackers configured, discovered and paired on the test channel.

    Radio tests that are not specifically about discovery use this fixture;
    the discovery test itself performs the steps explicitly.
    """
    station, remote = pair
    configure(station)
    configure(remote)
    station.discover(remote.uid, timeout=12.0)
    station.pair_with(remote.uid, PAIR_FREQ, PAIR_SF, PAIR_BW, timeout=12.0)
    return station, remote


@pytest.fixture
def configure() -> Callable[..., TrackerHandle]:
    """Reset a tracker to known settings and reboot it into a clean state."""

    def _configure(tracker: TrackerHandle, **settings: int) -> TrackerHandle:
        values = dict(DEFAULT_SETTINGS)
        unknown = set(settings) - set(DEFAULT_SETTINGS)
        if unknown:
            raise pytest.UsageError(
                f"unsupported configure() settings {sorted(unknown)}; "
                f"expected a subset of {sorted(DEFAULT_SETTINGS)}"
            )
        values.update(settings)

        tracker.factory_reset()
        for label in SETTING_ORDER:
            tracker.set(label, values[label])

        tracker.serial.read_all()
        tracker.send("REBOOT")
        try:
            tracker.expect("OK", timeout=min(0.5, tracker.serial_timeout))
        except Exception:
            pass  # reboot can cut the response short, or the CDC read errors
            # out while the device disconnects on reboot
        tracker.reconnect()
        return tracker

    return _configure
