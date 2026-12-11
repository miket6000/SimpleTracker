#!/usr/bin/env python3
"""Phase 0.2 baseline re-capture (V2_MIGRATION_PLAN.md) — full v1 happy path.

Runs on current `main` firmware and appends a transcript to
tools/bench/v1-baseline.txt so Phase-1 "v1 semantics preserved exactly"
diffs against correct behaviour (the stored Nov-2026 capture predates the
radio-integrity fixes and contains corrupt ACKs / dead-link behaviour).

Battery (two units: A = GS under test, B = tracker):
  1. REBOOT both (clear any pairing state; resyncs channel state).
  2. v1smoke core (UID / GET / SET / GET / invalid label) on A.
  3. SCAN on A -> D shows B (byte-checked uid,rssi).
  4. PAIR <B> -> A's R shows a clean ACK (<tracker_uid> &<gs_uid>TACK),
     byte-verified (the Nov capture's ACK was MISSING / corrupt).
  5. Text round-trip both directions: A `T HELLO_FROM_A_1` -> B's R contains
     it + RSSI suffix; B `T HELLO_FROM_B_2` -> A's R contains it + RSSI.
  6. REBOOT both (leave units in the default discovery state).

Usage: python3 tools/bench/phase02_recapture.py [--a <uid>] [--b <uid>]
Requires pyserial. Exit 0 = all checks passed.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import open_port, v1smoke  # noqa: E402

PAIR_FREQ = 434_500_000
PAIR_SF = 9
PAIR_BW = 4
TEXT_A = "HELLO_FROM_A_1"
TEXT_B = "HELLO_FROM_B_2"

TRANSCRIPT = Path(__file__).resolve().parents[1] / "bench" / "v1-baseline.txt"


def log(msg: str) -> None:
    print(msg, flush=True)


class Unit:
    def __init__(self, uid: str):
        self.uid = uid
        path = f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_SimpleTracker_{uid}-if00"
        deadline = time.monotonic() + 20.0
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            try:
                ser = open_port(path, 115200)
                time.sleep(0.5)
                ser.reset_input_buffer()
                ser.write(b"UID\n")
                time.sleep(0.4)
                reply = ser.read(64).decode("ascii", errors="replace").strip()
                if reply == uid:
                    break
                ser.close()
            except Exception as exc:  # stale node / not yet re-enumerated
                last_err = exc
            time.sleep(0.5)
        else:
            raise RuntimeError(f"unit {uid} not answering UID probe: {last_err}")
        self.ser = ser
        self.results: list[tuple[str, bool]] = []
        log(f"# unit {uid} on {path}")

    def close(self) -> None:
        self.ser.close()

    def step(self, cmd: str, wait_s: float = 0.3) -> str:
        self.ser.reset_input_buffer()
        self.ser.write(cmd.encode() + b"\n")
        time.sleep(wait_s)
        try:
            return self.ser.read(256).decode("ascii", errors="replace").strip()
        except Exception:
            return ""  # CDC detached mid-read (REBOOT) — expected race

    def reopen(self, settle_s: float = 1.0) -> None:
        """Re-open the by-id node after a reboot, probing until UID answers."""
        path = f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_SimpleTracker_{self.uid}-if00"
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            try:
                ser = open_port(path, 115200)
                time.sleep(settle_s)
                ser.reset_input_buffer()
                ser.write(b"UID\n")
                time.sleep(0.4)
                reply = ser.read(64).decode("ascii", errors="replace").strip()
                if reply == self.uid:
                    self.ser = ser
                    return
                ser.close()
            except Exception:
                pass
            time.sleep(0.5)
        raise RuntimeError(f"unit {self.uid} did not answer UID after reopen")

    def check(self, label: str, ok: bool) -> None:
        self.results.append((label, bool(ok)))
        log(("PASS  " if ok else "FAIL  ") + label)

    def poll_r(self, patterns: list[str], timeout: float = 15.0) -> str:
        """Poll R until every regex pattern appears in the last LoRa message."""
        deadline = time.monotonic() + timeout
        last = ""
        while time.monotonic() < deadline:
            last = self.step("R", 0.25)
            if last and all(re.search(p, last) for p in patterns):
                return last
            time.sleep(0.3)
        return last

    def verdict(self) -> bool:
        fails = [n for n, ok in self.results if not ok]
        log(f"phase02: {len(self.results) - len(fails)}/{len(self.results)} "
            "checks passed" + (f", FAILED: {', '.join(fails)}" if fails else ""))
        return not fails


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--a", default="d0f85e68", help="GS unit UID (default %(default)s)")
    ap.add_argument("--b", default="ecceb7e8", help="tracker unit UID")
    ap.add_argument("--no-transcript", action="store_true")
    args = ap.parse_args()

    out = None if args.no_transcript else open(TRANSCRIPT, "a", encoding="utf-8")

    def tlog(msg: str) -> None:
        log(msg)
        if out:
            out.write(msg + "\n")
            out.flush()

    tlog(f"\n===== PHASE 0.2 re-capture (v1, post-fix main) "
         f"{time.ctime()} =====")

    a = Unit(args.a)
    b = Unit(args.b)
    try:
        # 1. FACTORY both: settings persist in the v1 flash filesystem, so a
        # plain REBOOT keeps e.g. b=4 from a previous HIL session; the smoke's
        # H1 check needs factory defaults.
        tlog("# --- FACTORY both units (restore defaults, resync state) ---")
        for unit in (a, b):
            r = unit.step("FACTORY", 0.3)
            unit.close()
            tlog(f"  {unit.uid}: FACTORY -> {r!r}")
        time.sleep(4.0)  # both units re-enumerate
        a = Unit(args.a)
        b = Unit(args.b)
        time.sleep(2.0)

        # 2. v1smoke core on A (includes SCAN + D; unit B is powered).
        tlog("# --- v1smoke core on A ---")
        if not v1smoke(a.ser, scan=True, out=out):
            a.check("v1smoke core on A", False)
        else:
            tlog("v1smoke core: OK")

        # 3. PAIR: expect byte-clean ACK on the discovery channel.
        tlog(f"# --- PAIR {args.b} {PAIR_FREQ} {PAIR_SF} {PAIR_BW} ---")
        r = a.step(f"PAIR {args.b} {PAIR_FREQ} {PAIR_SF} {PAIR_BW}", 0.5)
        tlog(f">>> PAIR ... <<< {r!r}")
        a.check("PAIR -> OK", r == "OK")
        want_ack = f"&{args.a}TACK"
        ack = a.poll_r([r"ACK", re.escape(want_ack)], timeout=12.0)
        tlog(f"<<< A R: {ack!r}")
        # Byte-clean ACK: <tracker_uid> &<gs_uid>TACK, exactly.
        clean_ack = re.fullmatch(
            rf"{re.escape(args.b)} {re.escape(want_ack)}( -?\d+)?", ack or ""
        )
        a.check(f"PAIR ACK byte-clean ({want_ack})", bool(clean_ack))

        # 4. Text round-trip, both directions (payload >= 10 chars).
        tlog("# --- text round-trip ---")
        r = a.step(f"T {TEXT_A}", 0.5)
        tlog(f">>> A T {TEXT_A} <<< {r!r}")
        a.check("A T -> OK", r == "OK")
        got_b = b.poll_r([re.escape(TEXT_A), r"-?\d+\s*$"], timeout=15.0)
        tlog(f"<<< B R: {got_b!r}")
        b.check(f"B R shows A text byte-clean", bool(got_b and TEXT_A in got_b
                                                     and re.search(r"-?\d+\s*$", got_b)))

        r = b.step(f"T {TEXT_B}", 0.5)
        tlog(f">>> B T {TEXT_B} <<< {r!r}")
        b.check("B T -> OK", r == "OK")
        got_a = a.poll_r([re.escape(TEXT_B), r"-?\d+\s*$"], timeout=15.0)
        tlog(f"<<< A R: {got_a!r}")
        a.check("A R shows B text byte-clean", bool(got_a and TEXT_B in got_a
                                                    and re.search(r"-?\d+\s*$", got_a)))

        ok_a = a.verdict()
        ok_b = b.verdict()
        tlog(f"phase02 verdict: {'PASS' if (ok_a and ok_b) else 'FAIL'}")

        # 5. Leave both units in the default discovery state.
        tlog("# --- REBOOT both (unpair / defaults) ---")
        for unit in (a, b):
            unit.step("REBOOT", 0.3)
            unit.close()
        time.sleep(5.0)
    finally:
        for unit in (a, b):
            try:
                unit.close()
            except Exception:
                pass
        if out:
            out.close()

    sys.exit(0 if (ok_a and ok_b) else 1)


if __name__ == "__main__":
    main()
