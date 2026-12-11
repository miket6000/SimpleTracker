#!/usr/bin/env python3
"""Phase 2.1 bench verification: v2 framer on real hardware (migration plan).

Sends HELLO x10 back-to-back with a deliberately corrupted frame sandwiched
between #5 and #6; expects exactly 10 clean RSP_OK frames, nothing confused.
Every byte both ways is hex-dumped into tools/bench/phase2-framer.txt.

Usage: python3 tools/bench/phase2_framer_test.py [--port <dev>] [--uid <serial>]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import Decoder, encode_frame, hexs  # noqa: E402
from v2bench import TYPE_CMD, TYPE_RSP_OK, open_port  # noqa: E402

TRANSCRIPT = Path(__file__).resolve().parent / "phase2-framer.txt"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default=None)
    ap.add_argument("--uid", default="d0f85e68")
    args = ap.parse_args()

    port = args.port or (f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_"
                         f"SimpleTracker_{args.uid}-if00")
    ser = open_port(port, 115200)
    time.sleep(0.5)

    out = open(TRANSCRIPT, "a", encoding="utf-8")

    def log(msg: str) -> None:
        print(msg, flush=True)
        out.write(msg + "\n")
        out.flush()

    log(f"\n===== phase2 framer test {time.ctime()} on {port} =====")

    # 10 HELLO frames, SEQ 1..10, corrupt CRC frame between #5 and #6
    frames = [encode_frame(TYPE_CMD, i + 1, bytes([0x00])) for i in range(10)]
    corrupt = bytearray(encode_frame(TYPE_CMD, 0xBEEF, bytes([0x00])))
    corrupt[-1] ^= 0xFF
    burst = b"".join(frames[:5]) + bytes(corrupt) + b"".join(frames[5:])
    log(f"--> {len(burst)} bytes (10 good + 1 corrupt): {hexs(burst)}")

    dec = Decoder()
    rx_raw = bytearray()
    deadline = time.time() + 5.0
    ser.write(burst)
    ser.flush()
    while time.time() < deadline:
        n = ser.in_waiting
        if n:
            chunk = ser.read(n)
            rx_raw.extend(chunk)
            dec.feed(chunk)
            if len(dec.feed(b"")) or True:
                pass
        # stop once we've seen 10 responses (or timed out)
        if len(dec.feed(b"")) >= 10 or len(rx_raw) > 10 * 18 + 32:
            break
        time.sleep(0.02)

    # final drain
    time.sleep(0.2)
    n = ser.in_waiting
    if n:
        rx_raw.extend(ser.read(n))

    log(f"<-- {len(rx_raw)} bytes: {hexs(bytes(rx_raw))}")
    parsed = list(Decoder().feed(bytes(rx_raw)))
    ok = True
    log(f"decoded {len(parsed)} frames:")
    for ctype, seq, payload in parsed:
        log(f"    type={ctype} seq={seq} payload={hexs(payload)}")
    good = [f for f in parsed if f[0] == TYPE_RSP_OK]
    if len(good) != 10:
        log(f"FAIL  expected 10 RSP_OK, got {len(good)}")
        ok = False
    if [f[1] for f in good] != list(range(1, 11)):
        log(f"FAIL  seq mismatch: {[f[1] for f in good]}")
        ok = False
    for ctype, seq, payload in good:
        if payload[:4] != bytes([2, 0, 3, 0]):
            log(f"FAIL  HELLO payload wrong: {hexs(payload)}")
            ok = False
            break
    log("phase2 framer: PASS" if ok else "phase2 framer: FAIL")
    out.close()
    ser.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
