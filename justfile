# SimpleTracker developer workflow.
#
# Requires `just` (https://github.com/casey/just). Most firmware recipes wrap
# the existing Makefile; test recipes wrap pytest.

default:
    @just --list

# Install the ARM toolchain and programming/debugging tools (Debian/Ubuntu).
setup:
    cd firmware && make setup

# Build release firmware. TEST=1 adds build-gated HIL commands.
build test="0":
    cd firmware && make clean && make TEST={{test}}

# Build and flash release firmware over DFU.
flash test="0": (build test)
    cd firmware && make program

# Build and flash a TEST_BUILD image over DFU.
flash-test: (build "1")
    cd firmware && make program

# Install Python test dependencies.
test-setup:
    python3 -m pip install --user -r requirements-dev.txt

# Build the host-side unit test library.
unit-build:
    cd tests/unit && make clean && make

# Run host unit tests (no hardware required).
test: unit-build
    python3 -m pytest tests/unit -q

# Run HIL smoke/persistence tests.
# Example: just test-hil --hub-location=1-2 --hub-ports=1,2
test-hil *args:
    python3 -m pytest tests/hil -q -m hil {{args}}

# Run LoRa radio link tests between two devices.
test-radio *args:
    python3 -m pytest tests/hil -q -m radio {{args}}

# Run real-GPS forwarding tests against release firmware.
test-gps *args:
    python3 -m pytest tests/hil -q -m gps --release {{args}}

# Stream USB serial output and log it.
serial port="/dev/ttyACM0":
    cd firmware && make serial PORT={{port}}

# Debug over ST-Link/OpenOCD (port 3333).
debug:
    cd firmware && make debug

# Debug via J-Link/tmux.
debug-fancy:
    cd firmware && make debug_fancy

# Remove firmware, host-test-library, and pytest artifacts.
clean:
    cd firmware && make clean
    cd tests/unit && make clean
    rm -rf .pytest_cache artifacts
