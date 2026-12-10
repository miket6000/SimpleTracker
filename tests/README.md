# SimpleTracker tests

Unit tests need no hardware. HIL tests drive real trackers through USB CDC and
switch their VBUS with a WCH CH335F 4-port hub (`1a86:8094`) controlled by
`uhubctl`. They never assume `/dev/ttyACM0`: devices are found by VID:PID
(`cafe:4000`) and by their sysfs location under the hub.

## Install

```sh
pip install -r requirements-dev.txt
sudo apt install uhubctl        # CLI used to switch hub port VBUS
```

A udev rule avoids needing root for the CDC device and (on some systems) the
hub. Create `/etc/udev/rules.d/99-simpletracker.rules`:

```udev
# SimpleTracker USB CDC (VID cafe, PID 4000)
SUBSYSTEM=="usb", ATTR{idVendor}=="cafe", ATTR{idProduct}=="4000", MODE="0666", GROUP="dialout"

# WCH CH335F switched hub (VID 1a86, PID 8094)
SUBSYSTEM=="usb", ATTR{idVendor}=="1a86", ATTR{idProduct}=="8094", MODE="0666"

# ST ROM DFU bootloader (VID 0483, PID df11) — used by tools/dfu_flash.py
SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="df11", MODE="0666", GROUP="dialout"
SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="df11", ENV{ID_MM_DEVICE_IGNORE}="1"
```

Then `sudo udevadm control --reload-rules && sudo udevadm trigger`. If your
`uhubctl` still needs root, pass `--hub-use-sudo`.

Verify the hub and its ports before running tests:

```sh
uhubctl                        # shows the hub location, e.g. 1-2
uhubctl -l 1-2 -a on           # all ports on
uhubctl -l 1-2 -p 1 -a off     # switch only port 1 VBUS off
uhubctl -l 1-2 -p 1 -a on
```

The hub location is auto-discovered from `/sys/bus/usb/devices` using
`--hub-vid-pid` (default `1a86:8094`, override with
`SIMPLETRACKER_HUB_VID_PID`). Pass `--hub-location=1-2` (or set
`SIMPLETRACKER_HUB_LOCATION`) if auto-discovery is ambiguous. Ports default to
`1,2` (`--hub-ports` / `SIMPLETRACKER_HUB_PORTS`).

## Run

By default pytest runs only unit tests; HIL, radio and GPS markers are
deselected in `pyproject.toml`. Explicitly opt in:

```sh
pytest tests/unit -q                                          # no hardware

pytest tests/hil -q -m hil --hub-location=1-2 --hub-ports=1,2  # smoke + power cycles
pytest tests/hil -q -m radio --hub-location=1-2 --hub-ports=1,2 # LoRa link tests
pytest tests/hil -q -m gps --hub-location=1-2 --hub-ports=1,2 --release
```

Useful extras:

- `--hub-use-sudo` — run `uhubctl` through sudo.
- `--serial-timeout=2` — default USB CDC command read timeout (seconds).
- `--gps-fix-timeout=120` — how long to wait for a real GNSS fix.
- `SIMPLETRACKER_POWER_CYCLES=10` — override the power-cycle test count (default 5).
- `--release` — firmware has no TEST_BUILD hooks; real GPS is required.

Traffic logs are written to `artifacts/hil/<test>_<uid>.log`.

## TEST_BUILD vs release firmware

- **TEST_BUILD** images answer `PING` with `PONG` and provide extra commands
  used by the tests: `MODE <1|2>` to select tracker/ground-station mode and
  `GPSINJ <sentence>` to feed a synthetic `$GNGGA` into the GPS parser. The HIL
  framework detects this automatically; `PING` timing out means release.
  Injection tests skip themselves on release builds.
- **Release** images have those hooks removed. Pass `--release` to run
  `test_real_gps_forwarding`; it pairs two devices and waits up to
  `--gps-fix-timeout` for a real satellite fix before checking the ground
  station's `R` output. This test needs the receivers to have a clear sky view
  and will skip if no fix is acquired.

All other commands (`UID`, `GET`, `SET`, `FACTORY`, `REBOOT`, `SCAN`, `D`,
`PAIR`, `T`, `R`, `L`, `C`) work in both builds. Interactive mode (`I`) is never
enabled by the framework: responses are direct `print()` calls and do not
always end with a newline.
