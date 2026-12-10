"""Shared pytest configuration for SimpleTracker.

Hardware-in-the-loop fixtures live in ``tests/hil/conftest.py``; this file only
owns command-line options and marker registration so that unit tests can run
without any hardware attached.
"""

from __future__ import annotations

import os
import sys

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("simpletracker", "SimpleTracker HIL options")

    group.addoption(
        "--hub-location",
        action="store",
        default=os.environ.get("SIMPLETRACKER_HUB_LOCATION"),
        metavar="LOCATION",
        help=(
            "sysfs hub location for uhubctl, e.g. 1-2 "
            "[env: SIMPLETRACKER_HUB_LOCATION; default: auto-discover by VID:PID]"
        ),
    )
    group.addoption(
        "--hub-vid-pid",
        action="store",
        default=os.environ.get("SIMPLETRACKER_HUB_VID_PID", "1a86:8094"),
        metavar="VID:PID",
        help="USB hub VID:PID used for sysfs discovery [env: SIMPLETRACKER_HUB_VID_PID]",
    )
    group.addoption(
        "--hub-ports",
        action="store",
        default=os.environ.get("SIMPLETRACKER_HUB_PORTS", "1,2"),
        metavar="PORTS",
        help="comma-separated hub port numbers [env: SIMPLETRACKER_HUB_PORTS]",
    )
    group.addoption(
        "--hub-use-sudo",
        action="store_true",
        default=False,
        help="run uhubctl through sudo",
    )
    group.addoption(
        "--release",
        action="store_true",
        default=False,
        help=(
            "firmware under test is a release build (no TEST_BUILD hooks such as "
            "PING / MODE / GPSINJ); GPS tests require real satellites"
        ),
    )
    group.addoption(
        "--gps-fix-timeout",
        action="store",
        type=float,
        default=float(os.environ.get("SIMPLETRACKER_GPS_FIX_TIMEOUT", "120")),
        metavar="SECONDS",
        help="seconds to wait for a real GNSS fix in release GPS tests [default: 120]",
    )
    group.addoption(
        "--serial-timeout",
        action="store",
        type=float,
        default=float(os.environ.get("SIMPLETRACKER_SERIAL_TIMEOUT", "2")),
        metavar="SECONDS",
        help="default per-command USB CDC read timeout [default: 2]",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    # The default -m expression in pyproject.toml deselects HIL tests during a
    # normal run. A bare `--collect-only` is a syntax check, though: let it list
    # the hardware tests instead of reporting "no tests collected". An explicit
    # -m from the caller is always respected.
    if not config.getoption("--collect-only", default=False):
        return

    args = list(getattr(config.invocation_params, "args", ())) + sys.argv[1:]
    explicit_marker = any(
        arg == "-m" or arg.startswith("-m") or arg.startswith("--markexpr")
        for arg in args
    )
    if not explicit_marker:
        config.option.markexpr = None
