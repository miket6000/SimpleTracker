#!/usr/bin/env python3
"""Phase 3.4 bench verification: the two verified-clean floor cells carry
200 frames each with <1% loss and zero corruption (both directions).

Requires BOTH units on the linktest build (tools/dfu_flash.py
--bin firmware/build_linktest/firmware_lt.bin). Cells:
  SF10 / BW62.5 (b=3)   Tsym 16.38 ms
  SF11 / BW125 (b=4)    Tsym 16.38 ms
Loss = STAT txreq-rx; corruption = MAP over the capture ring (last 8
frames, same methodology as the 2026-12-11 matrix). Results appended to
tools/bench/phase3-discovery.txt.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import open_port  # noqa: E402

TRANSCRIPT = Path(__file__).resolve().parent / "phase3-discovery.txt"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uid-a", default="d0f85e68")
    ap.add_argument("--uid-b", default="ecceb7e8")
    args = ap.parse_args()
    out = open(TRANSCRIPT, "a", encoding="utf-8")

    def log(m):
        print(m, flush=True)
        out.write(m + "\n")
        out.flush()

    def open_lt(uid):
        ser = open_port(f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_"
                        f"SimpleTracker_{uid}-if00", 115200)
        time.sleep(0.6)
        return ser

    def step(ser, cmd, wait=0.4):
        ser.reset_input_buffer()
        ser.write(cmd.encode() + b"\n")
        time.sleep(wait)
        try:
            return ser.read(8192).decode("ascii", "replace")
        except Exception:
            return ""

    def stat_val(text: str, key: str) -> int:
        m = re.search(rf"{key}=(\d+)", text)
        return int(m.group(1)) if m else -1

    a = open_lt(args.uid_a)
    b = open_lt(args.uid_b)

    all_ok = True
    for cell, sf, bw in (("SF10/BW62.5", 10, 3), ("SF11/BW125", 11, 4)):
        for direction, (tx, rx) in (("A->B", (a, b)), ("B->A", (b, a))):
            log(f"--- cell {cell} {direction}: 200 frames, gap 100 ms ---")
            for ser in (a, b):
                step(ser, "CFG f 434000000")
                step(ser, f"CFG s {sf}")
                step(ser, f"CFG b {bw}")
                step(ser, "CFG c 1")
                step(ser, "CFG d 14")
            step(rx, "CLEAR", 0.3)
            step(tx, "CLEAR", 0.3)
            step(rx, "CAP on", 0.3)
            step(tx, "TXTEST 200 100", 0.5)
            # 200 frames * (airtime ~1.6 s + gap 0.1 s) ~ 6 min
            time.sleep(200 * 1.75)
            stat_tx = step(tx, "STAT", 0.5)
            stat_rx = step(rx, "STAT", 0.5)
            step(rx, "CAP off", 0.2)
            map_out = step(rx, "MAP", 0.5)

            tx_req = stat_val(stat_tx, "txreq")
            rx_count = stat_val(stat_rx, "rx")
            m = re.search(r"corrupt=(\d+)", map_out)
            corrupt = int(m.group(1)) if m else -1
            loss = tx_req - rx_count
            loss_pct = 100.0 * loss / max(tx_req, 1)
            log(f"    tx: {stat_tx.strip()[:120]}")
            log(f"    rx: {stat_rx.strip()[:120]}")
            log(f"    MAP: {map_out.strip()[:160]}")
            ok = (tx_req == 200 and rx_count >= 199
                  and loss_pct < 1.0 and corrupt == 0)
            if not ok:
                all_ok = False
            log(f"    {'PASS' if ok else 'FAIL'}: req={tx_req} rx={rx_count} "
                f"loss={loss_pct:.2f}% corrupt={corrupt}")

    log(f"phase3.4 floor cells: {'PASS' if all_ok else 'FAIL'}")
    out.close()
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
