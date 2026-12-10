"""Build and load the host-side firmware test library."""

from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path

import pytest

from fwtypes import Firmware

HERE = Path(__file__).resolve().parent
LIB_PATH = HERE / "build" / "libsimpletracker_test.so"


@pytest.fixture(scope="session")
def firmware() -> Firmware:
    if not LIB_PATH.exists():
        subprocess.run(["make", "-C", str(HERE)], check=True)
    return Firmware(ctypes.CDLL(str(LIB_PATH)))


@pytest.fixture(autouse=True)
def reset_firmware(firmware: Firmware) -> None:
    firmware.reset()
