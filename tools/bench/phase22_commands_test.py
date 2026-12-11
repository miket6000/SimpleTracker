#!/usr/bin/env python3
"""Phase 2.2 bench verification: HELLO/INFO/RADIO_CONFIG/RADIO_READ.

1. HELLO -> RSP_OK (fw/caps/uid).
2. INFO -> 16-byte payload, structurally checked.
3. RADIO_CONFIG 434500000 9 3 1 22 -> RSP_OK, then RADIO_READ echoes it.
4. RADIO_CONFIG sf=4 -> RSP_ERR BAD_ARG; sf=11/bw=3 (corrupt cell) -> BAD_ARG.
5. v1 ASCII garbage ("SET f\n") after HELLO -> silently dropped (no reply).
Transcript appended to tools/bench/phase2-framer.txt.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import (Decoder, TYPE_CMD, TYPE_RSP_OK, TYPE_RSP_ERR,  # noqa: E402
                     encode_frame, hexs, open_port, build_cmd)

TRANSCRIPT = Path(__file__).resolve().parent / "phase2-framer.txt"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uid", default="d0f85e68")
    args = ap.parse_args()
    port = (f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_"
            f"SimpleTracker_{args.uid}-if00")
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

    def exchange(cmd_bytes: bytes, wait: float = 1.5):
        nonlocal seq
        ser.reset_input_buffer()
        ser.write(cmd_bytes)
        ser.flush()
        buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < wait:
            n = ser.in_waiting
            if n:
                buf.extend(ser.read(n))
                if len(list(Decoder().feed(bytes(buf)))):
                    time.sleep(0.05)
                    n = ser.in_waiting
                    if n:
                        buf.extend(ser.read(n))
                    break
            time.sleep(0.02)
        log(f"--> {hexs(cmd_bytes)}")
        log(f"<-- {hexs(bytes(buf))}")
        return list(Decoder().feed(bytes(buf)))

    # 1. HELLO
    seq += 1
    fs = exchange(encode_frame(TYPE_CMD, seq, bytes([0x00])))
    hello = fs[0] if fs else (None, None, b"")
    check("HELLO -> RSP_OK fw2.0 caps3",
          hello[0] == TYPE_RSP_OK and hello[2][:4] == bytes([2, 0, 3, 0]))

    # 2. INFO
    seq += 1
    fs = exchange(encode_frame(TYPE_CMD, seq, bytes([0x01])))
    info = fs[0] if fs else (None, None, b"")
    check("INFO -> 16B payload (radio prefix + mode/vbat/uptime)",
          info[0] == TYPE_RSP_OK and len(info[2]) == 16
          and info[2][8] == 0 and info[2][15] == 0)

    # 3. RADIO_CONFIG -> RADIO_READ echo
    seq += 1
    fs = exchange(build_cmd_bytes("RADIO_CONFIG", [434500000, 9, 3, 1, 22], seq))
    check("RADIO_CONFIG -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)
    seq += 1
    fs = exchange(encode_frame(TYPE_CMD, seq, bytes([0x04])))
    check("RADIO_READ echoes new params",
          fs and fs[0][0] == TYPE_RSP_OK
          and fs[0][2] == (434500000).to_bytes(4, "little") + bytes([9, 3, 1, 22]))

    # restore discovery-channel defaults via RADIO_CONFIG
    seq += 1
    fs = exchange(build_cmd_bytes("RADIO_CONFIG", [434000000, 9, 4, 1, 22], seq))
    check("RADIO_CONFIG restore defaults -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)

    # 4. BAD_ARG cases
    seq += 1
    fs = exchange(build_cmd_bytes("RADIO_CONFIG", [434000000, 4, 3, 1, 22], seq))
    check("RADIO_CONFIG sf=4 -> BAD_ARG",
          fs and fs[0][0] == TYPE_RSP_ERR and fs[0][2][0] == 3)
    seq += 1
    fs = exchange(build_cmd_bytes("RADIO_CONFIG", [434500000, 11, 3, 1, 22], seq))
    check("RADIO_CONFIG sf11/bw62.5 (corrupt cell) -> BAD_ARG",
          fs and fs[0][0] == TYPE_RSP_ERR and fs[0][2][0] == 3)

    # 5. v1 ASCII garbage after HELLO: silently dropped
    ser.reset_input_buffer()
    ser.write(b"SET f 434000000\n")
    ser.flush()
    time.sleep(1.0)
    silent = ser.read(256)
    log(f"--> ASCII 'SET f 434000000\\n'  <-- {len(silent)} bytes (expect 0)")
    check("v1 ASCII garbage silently dropped", len(silent) == 0)

    log(f"phase2.2 bench: "
        f"{sum(1 for _, o in results if o)}/{len(results)} checks passed")
    out.close()
    ser.close()
    sys.exit(0 if all(o for _, o in results) else 1)


def build_cmd_bytes(name, args, seq):
    payload = build_cmd(name, args)
    return encode_frame(TYPE_CMD, seq, payload)


if __name__ == "__main__":
    main()
