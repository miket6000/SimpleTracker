#!/usr/bin/env python3
"""Phase 2.3 bench verification: subscriptions + DISCOVER + VOLTAGE_REQ
(air still v1). Unit A = GS, unit B = tracker powered next to it.

1. SUBSCRIBE uid=B flags=0 -> RSP_OK, SUBS_READ -> 1 row.
2. UNSUBSCRIBE -> RSP_OK, SUBS_READ -> 0 rows; second UNSUBSCRIBE -> NO_SUB(7).
3. DISCOVER -> RSP_OK, EVT_DISCOVERED(uid=B, rssi), then
   EVT_DISCOVERY_DONE(count=1) within ~6 s.
4. DISCOVER_CANCEL variant: DONE with the partial count.
Transcript appended to tools/bench/phase2-framer.txt.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import (Decoder, build_cmd, encode_frame, hexs, open_port,  # noqa: E402
                     TYPE_CMD, TYPE_RSP_OK, TYPE_RSP_ERR, TYPE_EVT)

TRANSCRIPT = Path(__file__).resolve().parent / "phase2-framer.txt"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uid-a", default="d0f85e68")
    ap.add_argument("--uid-b", default="ecceb7e8")
    args = ap.parse_args()
    port = (f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_"
            f"SimpleTracker_{args.uid_a}-if00")
    ser = open_port(port, 115200)
    time.sleep(0.5)
    out = open(TRANSCRIPT, "a", encoding="utf-8")

    def log(m):
        print(m, flush=True)
        out.write(m + "\n")
        out.flush()

    seq = 0
    results = []

    def check(name, ok):
        results.append((name, bool(ok)))
        log(("PASS  " if ok else "FAIL  ") + name)

    def send(payload: bytes, wait: float = 2.0) -> list:
        nonlocal seq
        seq += 1
        ser.reset_input_buffer()
        ser.write(encode_frame(TYPE_CMD, seq, payload))
        buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < wait:
            n = ser.in_waiting
            if n:
                buf.extend(ser.read(n))
            time.sleep(0.02)
        frames = list(Decoder().feed(bytes(buf)))
        log(f"--> seq{seq} {payload[0]:02X}  <-- {len(buf)} B "
            f"({len(frames)} frames)")
        return frames

    def evt_frames(frames):
        return [f for f in frames if f[0] == TYPE_EVT]

    def cmd(name, *args):
        return build_cmd(name, list(args))

    def uidb(s: str) -> bytes:
        return int(s, 16).to_bytes(4, "little")

    # HELLO
    fs = send(bytes([0x00]))
    check("HELLO", fs and fs[0][0] == TYPE_RSP_OK)

    # 1. SUBSCRIBE / SUBS_READ
    fs = send(cmd("SUBSCRIBE", args.uid_b, 0))
    check("SUBSCRIBE -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)
    fs = send(bytes([0x0B]))  # SUBS_READ
    row = uidb(args.uid_b) + bytes([0])
    check("SUBS_READ shows 1 row",
          fs and fs[0][0] == TYPE_RSP_OK and fs[0][2] == bytes([1]) + row)

    # 2. UNSUBSCRIBE / NO_SUB
    fs = send(cmd("UNSUBSCRIBE", args.uid_b))
    check("UNSUBSCRIBE -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)
    fs = send(bytes([0x0B]))
    check("SUBS_READ empty after unsubscribe",
          fs and fs[0][2] == bytes([0]))
    fs = send(cmd("UNSUBSCRIBE", args.uid_b))
    check("second UNSUBSCRIBE -> NO_SUB(7)",
          fs and fs[0][0] == TYPE_RSP_ERR and fs[0][2][0] == 7)

    # 3. DISCOVER with B powered: stream + done
    t0 = time.time()
    fs = send(bytes([0x05]), wait=9.0)   # DISCOVER; collect the whole window
    dt = time.time() - t0
    evts = evt_frames(fs)
    disc = [f for f in evts if f[2][0] == 0x01]
    done = [f for f in evts if f[2][0] == 0x02]
    check(f"DISCOVER: RSP_OK streamed ({dt:.1f}s)",
          fs and fs[0][0] == TYPE_RSP_OK)
    if disc:
        log(f"    EVT_DISCOVERED: uid={int.from_bytes(disc[0][2][1:5],'little'):08x} "
            f"rssi={disc[0][2][5]-256}")
    check("EVT_DISCOVERED uid=B streamed",
          len(disc) == 1 and disc[0][2][1:5] == uidb(args.uid_b))
    check("EVT_DISCOVERY_DONE count=1",
          len(done) == 1 and done[0][2][1] == 1)

    # 4. DISCOVER_CANCEL: DONE with partial count
    fs = send(bytes([0x05]), wait=0.7)   # DISCOVER, then cancel quickly
    fs_cancel = send(bytes([0x06]), wait=1.5)  # DISCOVER_CANCEL
    evts = evt_frames(fs_cancel)
    done = [f for f in evts if f[2][0] == 0x02]
    check("DISCOVER_CANCEL -> DONE(partial) seen",
          len(done) >= 1 and done[0][2][1] <= 1)

    log(f"phase2.3 bench: "
        f"{sum(1 for _, o in results if o)}/{len(results)} checks passed")
    out.close()
    ser.close()
    sys.exit(0 if all(o for _, o in results) else 1)


if __name__ == "__main__":
    main()
