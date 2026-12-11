#!/usr/bin/env python3
"""Phase 2.4 bench verification: PAIR via SUBSCRIBE AUTO_PAIR + status events.

1. REBOOT unit B (binary REBOOT op) so it sits on the discovery channel.
2. A: SUBSCRIBE uid=B flags=AUTO_PAIR -> RSP_OK, then EVT_PAIR_STATUS
   ACKED within 8 s (delta recorded).
3. RADIO_READ reflects the dedicated channel (channel-first rule).
4. ~12 s of silence (B transmits nothing on the bench: no GPS fix) ->
   EVT_OFFLINE(uid=B, age>=10) exactly once.
5. B power-cycled on the hub -> reboots to discovery; A reboots (volatile
   settings) -> DISCOVER sees B again.
Transcript appended to tools/bench/phase2-framer.txt.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import (Decoder, build_cmd, encode_frame, hexs, open_port,  # noqa: E402
                     TYPE_CMD, TYPE_RSP_OK, TYPE_RSP_ERR, TYPE_EVT)

TRANSCRIPT = Path(__file__).resolve().parent / "phase2-framer.txt"
UHUBCTL = str(Path.home() / ".local" / "bin" / "uhubctl")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uid-a", default="d0f85e68")
    ap.add_argument("--uid-b", default="ecceb7e8")
    ap.add_argument("--b-port", type=int, default=2, help="hub port of unit B")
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
        return collect(wait)

    def collect(wait: float) -> list:
        buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < wait:
            n = ser.in_waiting
            if n:
                buf.extend(ser.read(n))
            time.sleep(0.02)
        return list(Decoder().feed(bytes(buf)))

    def uidb(s: str) -> bytes:
        return int(s, 16).to_bytes(4, "little")

    def evts(frames, ev_id=None):
        return [f for f in frames if f[0] == TYPE_EVT
                and (ev_id is None or f[2][0] == ev_id)]

    # reset B (tracker boot on discovery) AND A (clears the volatile pair
    # state: paired_valid/paired_uid are runtime-only since Phase 1.3)
    for p, label in ((args.b_port, "B"), (1, "A")):
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(p),
                        "-a", "off"], capture_output=True)
        time.sleep(2)
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(p),
                        "-a", "on"], capture_output=True)
    time.sleep(6)
    # A re-enumerates; reopen the by-id node (probe until HELLO answers)
    ser.close()
    for _ in range(40):
        try:
            ser = open_port(port, 115200)
            time.sleep(0.5)
            ser.write(encode_frame(TYPE_CMD, 1, bytes([0x00])))
            time.sleep(0.3)
            if ser.read(64):
                break
            ser.close()
        except Exception:
            pass
        time.sleep(0.5)

    # HELLO + REBOOT for A? A keeps state; just HELLO.
    fs = send(bytes([0x00]))
    check("HELLO", fs and fs[0][0] == TYPE_RSP_OK)

    # 1+2. SUBSCRIBE AUTO_PAIR -> PAIR_STATUS ACKED (early-break collect)
    seq += 1
    ser.reset_input_buffer()
    ser.write(encode_frame(TYPE_CMD, seq, build_cmd("SUBSCRIBE", [args.uid_b, 1])))
    buf = bytearray()
    pair = []
    t0 = time.time()
    while time.time() - t0 < 10.0:
        n = ser.in_waiting
        if n:
            buf.extend(ser.read(n))
            pair = [f for f in Decoder().feed(bytes(buf))
                    if f[0] == TYPE_EVT and f[2][0] == 0x03]
            if pair:
                break
        time.sleep(0.02)
    dt = time.time() - t0
    frames = list(Decoder().feed(bytes(buf)))
    log(f"--> seq{seq} SUBSCRIBE  <-- {len(buf)} B")
    if pair:
        log(f"    EVT_PAIR_STATUS after {dt:.1f}s: "
            f"uid={int.from_bytes(pair[0][2][1:5],'little'):08x} "
            f"status={'ACKED' if pair[0][2][5] == 0 else pair[0][2][5]}")
    check("SUBSCRIBE AUTO_PAIR -> RSP_OK", frames and frames[0][0] == TYPE_RSP_OK)
    check("EVT_PAIR_STATUS ACKED (<=8s)",
          len(pair) >= 1 and pair[0][2][5] == 0 and dt <= 8.5)

    # 3. RADIO_READ reflects the dedicated channel (GS settings were
    #    defaults: 434000000/9/4 - AUTO_PAIR targets the current settings)
    fs = send(bytes([0x04]))
    ch = fs[0][2] if fs and fs[0][0] == TYPE_RSP_OK else b""
    log(f"    RADIO_READ: freq={int.from_bytes(ch[0:4],'little')} "
        f"sf={ch[4]} bw={ch[5]}")
    check("RADIO_READ on dedicated channel",
          int.from_bytes(ch[0:4], "little") == 434000000 and ch[4] == 9
          and ch[5] == 4)

    # 4. silence -> EVT_OFFLINE exactly once (B transmits without a fix).
    # The event streams while we sleep - do NOT reset the input buffer,
    # just read what accumulated.
    log("# waiting ~14 s for the offline watcher...")
    time.sleep(14.0)
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < 1.0:
        n = ser.in_waiting
        if n:
            buf.extend(ser.read(n))
        time.sleep(0.02)
    fs = list(Decoder().feed(bytes(buf)))
    off = evts(fs, 0x07)
    if off:
        log(f"    EVT_OFFLINE uid={int.from_bytes(off[0][2][1:5],'little'):08x} "
            f"age={int.from_bytes(off[0][2][5:7],'little')}s")
    check("EVT_OFFLINE exactly once (age>=10)",
          len(off) == 1 and int.from_bytes(off[0][2][5:7], "little") >= 10)

    # 5. B power-cycle -> back to discovery; A reboots to defaults
    subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(args.b_port),
                    "-a", "off"], capture_output=True)
    time.sleep(2)
    subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(args.b_port),
                    "-a", "on"], capture_output=True)
    time.sleep(6)
    # REBOOT A (settings are volatile -> back to discovery defaults)
    fs = send(bytes([0x00]), wait=1.0)   # fresh HELLO after reboot
    check("A re-HELLOs after REBOOT", fs and fs[0][0] == TYPE_RSP_OK)
    fs = send(bytes([0x05]), wait=9.0)   # DISCOVER
    disc = evts(fs, 0x01)
    done = evts(fs, 0x02)
    check("fresh DISCOVER sees B again",
          len(disc) == 1 and disc[0][2][1:5] == uidb(args.uid_b)
          and len(done) == 1 and done[0][2][1] == 1)

    log(f"phase2.4 bench: "
        f"{sum(1 for _, o in results if o)}/{len(results)} checks passed")
    out.close()
    ser.close()
    sys.exit(0 if all(o for _, o in results) else 1)


if __name__ == "__main__":
    main()
