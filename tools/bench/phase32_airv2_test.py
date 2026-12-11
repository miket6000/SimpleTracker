#!/usr/bin/env python3
"""Phase 3.2 bench verification: discovery over air V2 + pairing (lockstep).

Both units run the same v2 image (binary air, SX1262 packet CRC ON).
1. REBOOT both (A clears volatile pair state, B boots to discovery).
2. DISCOVER x5 in a row: each must find B; success count logged to
   tools/bench/phase3-discovery.txt (plan 3.2 verify).
3. SUBSCRIBE AUTO_PAIR -> EVT_PAIR_STATUS ACKED -> RADIO_READ dedicated.
4. B power-cycled mid-test -> A must not wedge (RX re-arms, next DISCOVER
   works after B returns).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import (Decoder, build_cmd, encode_frame, open_port,  # noqa: E402
                     TYPE_CMD, TYPE_RSP_OK, TYPE_RSP_ERR, TYPE_EVT)

TRANSCRIPT = Path(__file__).resolve().parent / "phase3-discovery.txt"
UHUBCTL = str(Path.home() / ".local" / "bin" / "uhubctl")
GS_UID = 0xD0F85E68


def open_and_hello(port: str) -> object:
    for _ in range(40):
        try:
            ser = open_port(port, 115200)
            time.sleep(0.5)
            ser.write(encode_frame(TYPE_CMD, 1, bytes([0x00])))
            time.sleep(0.3)
            if ser.read(64):
                ser.read(512)
                return ser
            ser.close()
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"no HELLO from {port}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uid-a", default="d0f85e68")
    ap.add_argument("--uid-b", default="ecceb7e8")
    ap.add_argument("--b-port", type=int, default=2)
    args = ap.parse_args()
    port = (f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_"
            f"SimpleTracker_{args.uid_a}-if00")
    out = open(TRANSCRIPT, "a", encoding="utf-8")

    def log(m):
        print(m, flush=True)
        out.write(m + "\n")
        out.flush()

    results = []

    def check(name, ok):
        results.append((name, bool(ok)))
        log(("PASS  " if ok else "FAIL  ") + name)

    def uidb(s): return int(s, 16).to_bytes(4, "little")

    # 1. reboot both units
    for p in (args.b_port, 1):
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(p),
                        "-a", "off"], capture_output=True)
        time.sleep(2)
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(p),
                        "-a", "on"], capture_output=True)
    time.sleep(6)
    ser = open_and_hello(port)

    seq = [1]

    def exchange(payload: bytes, wait: float, stop_evt: int | None = None):
        seq[0] += 1
        ser.reset_input_buffer()
        ser.write(encode_frame(TYPE_CMD, seq[0], payload))
        buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < wait:
            try:
                n = ser.in_waiting
                if n:
                    buf.extend(ser.read(n))
                    if stop_evt is not None:
                        frames = list(Decoder().feed(bytes(buf)))
                        if any(f[0] == TYPE_EVT and f[2][0] == stop_evt
                               for f in frames):
                            break
            except Exception:
                break
            time.sleep(0.02)
        return list(Decoder().feed(bytes(buf)))

    def send(payload, wait=2.0, stop_evt=None):
        return exchange(payload, wait, stop_evt)

    # 2. DISCOVER x5 (window 7000 ms: the spec-default 6 s window is
    #    geometrically marginal at SF9/BW62.5 - slot 5.0 s + INQ_REP
    #    airtime can end past the window; see session log)
    ok_runs = 0
    for run in range(5):
        t0 = time.time()
        seq[0] += 1
        ser.reset_input_buffer()
        ser.write(encode_frame(TYPE_CMD, seq[0],
                               build_cmd("DISCOVER", [7000, 10])))
        buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < 10.0:
            n = ser.in_waiting
            if n:
                buf.extend(ser.read(n))
                frames = list(Decoder().feed(bytes(buf)))
                if any(f[0] == TYPE_EVT and f[2][0] == 0x02 for f in frames):
                    break
            time.sleep(0.02)
        fs = list(Decoder().feed(bytes(buf)))
        dt = time.time() - t0
        disc = [f for f in fs if f[0] == TYPE_EVT and f[2][0] == 0x01]
        done = [f for f in fs if f[0] == TYPE_EVT and f[2][0] == 0x02]
        found = any(f[2][1:5] == uidb(args.uid_b) for f in disc)
        log(f"    DISCOVER run {run + 1}: {'FOUND' if found else 'MISS'} "
            f"({dt:.1f}s, done={bool(done)})")
        if found and done:
            ok_runs += 1
        time.sleep(0.5)
    check(f"DISCOVER x5 on air V2: {ok_runs}/5 found B", ok_runs == 5)

    # 3. pairing
    t0 = time.time()
    seq[0] += 1
    ser.reset_input_buffer()
    ser.write(encode_frame(TYPE_CMD, seq[0],
                           build_cmd("SUBSCRIBE", [args.uid_b, 1])))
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
    status = pair[0][2][5] if pair else -1
    log(f"    EVT_PAIR_STATUS after {dt:.1f}s: status={status}")
    check("SUBSCRIBE AUTO_PAIR -> EVT_PAIR_STATUS ACKED",
          len(pair) == 1 and status == 0 and dt <= 8.5)

    fs = send(bytes([0x04]))  # RADIO_READ
    ch = fs[0][2] if fs and fs[0][0] == TYPE_RSP_OK else b""
    check("RADIO_READ on the paired channel",
          int.from_bytes(ch[0:4], "little") == 434000000 and ch[4] == 9
          and ch[5] == 4)

    # 4. kill B mid-link: A must not wedge (RX keeps re-arming; after B
    #    returns and both reboot, discovery works again)
    subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(args.b_port),
                    "-a", "off"], capture_output=True)
    time.sleep(3)
    subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(args.b_port),
                    "-a", "on"], capture_output=True)
    time.sleep(6)
    # A's radio: no RX for a while - send a RADIO_READ to prove liveness,
    # then a fresh DISCOVER
    fs = send(bytes([0x04]), wait=1.5)
    check("A responsive after B power loss", fs and fs[0][0] == TYPE_RSP_OK)
    fs = send(bytes([0x05]), wait=9.0, stop_evt=0x02)
    disc = [f for f in fs if f[0] == TYPE_EVT and f[2][0] == 0x01]
    check("DISCOVER still works after B power cycle (no wedge)",
          any(f[2][1:5] == uidb(args.uid_b) for f in disc))

    log(f"phase3.2 bench: {sum(1 for _, o in results if o)}"
        f"/{len(results)} checks passed; DISCOVER success {ok_runs}/5")
    out.close()
    ser.close()
    sys.exit(0 if all(o for _, o in results) else 1)


if __name__ == "__main__":
    main()
