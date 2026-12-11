#!/usr/bin/env python3
"""Phase 2.5 bench verification: DEBUG_MODE/DBG + SETTINGS + REBOOT.

1. DEBUG_MODE 1 -> RSP_OK; a SUBSCRIBE AUTO_PAIR (unit B powered) generates
   air traffic whose DBG lines appear.
2. SETTINGS_SET b 2 -> RSP_OK; SETTINGS_GET shows b=2.
3. SETTINGS_SAVE / SETTINGS_RELOAD / FACTORY -> NOT_SUPPORTED (caps bit 2=0).
4. REBOOT -> re-enumerate; first non-HELLO command -> NOT_SUPPORTED; HELLO
   succeeds; SETTINGS_GET shows defaults (b back to 4, the compiled default).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import (Decoder, build_cmd, encode_frame, hexs, open_port,  # noqa: E402
                     TYPE_CMD, TYPE_RSP_OK, TYPE_RSP_ERR, TYPE_EVT, TYPE_DBG)

TRANSCRIPT = Path(__file__).resolve().parent / "phase2-framer.txt"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uid-a", default="d0f85e68")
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

    def open_and_hello():
        ser = open_port(port, 115200)
        time.sleep(0.5)
        ser.write(encode_frame(TYPE_CMD, 1, bytes([0x00])))
        time.sleep(0.6)
        ser.read(512)
        return ser

    def exchange(ser, payload: bytes, wait: float = 2.0, seq: int = 0):
        ser.reset_input_buffer()
        ser.write(encode_frame(TYPE_CMD, seq, payload))
        buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < wait:
            try:
                n = ser.in_waiting
                if n:
                    buf.extend(ser.read(n))
            except Exception:
                break  # CDC detached (REBOOT/DFU) - expected race
            time.sleep(0.02)
        return list(Decoder().feed(bytes(buf)))

    ser = open_and_hello()
    seq = [1]

    def send(payload, wait=2.0):
        seq[0] += 1
        return exchange(ser, payload, wait, seq[0])

    # 1. DEBUG_MODE 1 -> DBG frames from air RX
    fs = send(bytes([0x14, 1]))
    check("DEBUG_MODE 1 -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)
    # generate air traffic: DISCOVER (B replies on air)
    seq[0] += 1
    ser.reset_input_buffer()
    ser.write(encode_frame(TYPE_CMD, seq[0], bytes([0x05])))
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < 9.0:
        n = ser.in_waiting
        if n:
            buf.extend(ser.read(n))
        time.sleep(0.02)
    frames = list(Decoder().feed(bytes(buf)))
    dbg = [f for f in frames if f[0] == TYPE_DBG]
    log(f"    DBG lines seen: {len(dbg)}; first: "
        f"{dbg[0][2].decode('ascii','replace') if dbg else '-'}")
    check("DBG frames stream during DISCOVER", len(dbg) >= 1)
    check("DBG is RX log line", dbg and dbg[0][2].startswith(b"RX len="))
    fs = send(bytes([0x14, 0]))
    check("DEBUG_MODE 0 -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)

    # 2. SETTINGS_SET b 2 -> GET shows it
    fs = send(bytes([0x0F]) + b'b' + (2).to_bytes(4, "little"))
    check("SETTINGS_SET b 2 -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)
    fs = send(bytes([0x0E]))
    payload = fs[0][2] if fs else b""
    bw_row = next((payload[i + 1:i + 5] for i in range(1, len(payload), 5)
                   if payload[i] == ord('b')), b"")
    check("SETTINGS_GET shows b=2",
          int.from_bytes(bw_row, "little") == 2)

    # 3. persistence stubs
    for name, op in (("SETTINGS_SAVE", 0x10), ("SETTINGS_RELOAD", 0x11),
                     ("FACTORY", 0x13)):
        fs = send(bytes([op]))
        check(f"{name} -> NOT_SUPPORTED",
              fs and fs[0][0] == TYPE_RSP_ERR and fs[0][2][0] == 5)

    # 4. REBOOT -> defaults; first non-HELLO -> NOT_SUPPORTED
    fs = send(bytes([0x12]))
    check("REBOOT -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)
    time.sleep(4)
    ser.close()
    for _ in range(40):
        try:
            ser = open_port(port, 115200)
            time.sleep(0.5)
            seq[0] += 1
            ser.write(encode_frame(TYPE_CMD, seq[0], bytes([0x01])))  # INFO pre-HELLO
            time.sleep(0.5)
            if ser.read(64):
                break
            ser.close()
        except Exception:
            pass
        time.sleep(0.5)
    fs = list(Decoder().feed(bytes(buf))) if False else None
    # (the pre-HELLO INFO reply was consumed by the probe read; send again)
    seq[0] += 1
    ser.write(encode_frame(TYPE_CMD, seq[0], bytes([0x01])))
    time.sleep(0.5)
    fs = list(Decoder().feed(ser.read(256)))
    check("pre-HELLO INFO -> NOT_SUPPORTED after reboot",
          fs and fs[0][0] == TYPE_RSP_ERR and fs[0][2][0] == 5)
    seq[0] += 1
    ser.write(encode_frame(TYPE_CMD, seq[0], bytes([0x00])))  # HELLO
    time.sleep(0.5)
    fs = list(Decoder().feed(ser.read(256)))
    check("HELLO after reboot", fs and fs[0][0] == TYPE_RSP_OK)
    fs = send(bytes([0x0E]))
    payload = fs[0][2] if fs else b""
    bw_row = next((payload[i + 1:i + 5] for i in range(1, len(payload), 5)
                   if payload[i] == ord('b')), b"")
    check("settings back to compiled default (b=4) after reboot",
          int.from_bytes(bw_row, "little") == 4)

    log(f"phase2.5 bench: "
        f"{sum(1 for _, o in results if o)}/{len(results)} checks passed")
    out.close()
    ser.close()
    sys.exit(0 if all(o for _, o in results) else 1)


if __name__ == "__main__":
    main()
