#!/usr/bin/env python3
"""Phase 3.3 bench verification: VOLT_REQ/VOLT_REP + NAK on air (both v2).

1. REBOOT both; PAIR unit B onto a dedicated channel (434.5 MHz).
2. VOLTAGE_REQ uid=B -> EVT_VOLTAGE with a plausible mv.
3. DEBUG_MODE 1 on A; SEND_AIR dst=B air_type=9 (unknown) -> B (tracker
   mode) NAKs; A logs it as a DBG line. Host-realistic retry (spec §5).
4. SEND_AIR dst=B air_type=PAIR_CMD with a too-short payload -> NAK'd by
   the payload-length check; B stays paired and answers afterwards.
5. RADIO_CONFIG back to 434.0 MHz (discovery defaults).

NOTE (bench 2026-12-12): B's immediate replies show an intermittent radio
loss (~20-40% do not arrive at bench RSSI; both sides' DBG confirm both
transmit). Retries model host behaviour; the loss rate is quantified in
the Phase-5 matrix.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2bench import (Decoder, build_cmd, encode_frame, open_port,  # noqa: E402
                     TYPE_CMD, TYPE_RSP_OK, TYPE_RSP_ERR, TYPE_EVT, TYPE_DBG)

TRANSCRIPT = Path(__file__).resolve().parent / "phase3-discovery.txt"
UHUBCTL = str(Path.home() / ".local" / "bin" / "uhubctl")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uid-a", default="d0f85e68")
    ap.add_argument("--uid-b", default="ecceb7e8")
    ap.add_argument("--b-port", type=int, default=2)
    args = ap.parse_args()
    port = (f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_"
            f"SimpleTracker_{args.uid_a}-if00")
    bport = (f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_"
             f"SimpleTracker_{args.uid_b}-if00")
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

    def probe(uid: str) -> bool:
        try:
            s = open_port(f"/dev/serial/by-id/usb-Blueskin_Design_Ltd_"
                          f"SimpleTracker_{uid}-if00", 115200)
            time.sleep(0.4)
            s.write(encode_frame(TYPE_CMD, 1, bytes([0x00])))
            time.sleep(0.4)
            ok = bool(s.read(64))
            s.close()
            return ok
        except Exception:
            return False

    # reboot both
    for p in (args.b_port, 1):
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(p),
                        "-a", "off"], capture_output=True)
        time.sleep(2)
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(p),
                        "-a", "on"], capture_output=True)
    time.sleep(6)
    b_up = probe(args.uid_b)
    for _ in range(3):
        if b_up:
            break
        log("    unit B not answering - retrying its hub power cycle")
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(args.b_port),
                        "-a", "off"], capture_output=True)
        time.sleep(2)
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(args.b_port),
                        "-a", "on"], capture_output=True)
        time.sleep(6)
        b_up = probe(args.uid_b)
    check("unit B is up and answers HELLO", b_up)

    for _ in range(40):
        try:
            ser = open_port(port, 115200)
            time.sleep(0.5)
            ser.write(encode_frame(TYPE_CMD, 1, bytes([0x00])))
            time.sleep(0.3)
            if ser.read(64):
                ser.read(512)
                break
            ser.close()
        except Exception:
            pass
        time.sleep(0.5)

    seq = [1]

    def exchange(payload: bytes, wait: float, stop_evt: int | None = None,
                 stop_dbg: bytes | None = None):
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
                    frames = list(Decoder().feed(bytes(buf)))
                    if stop_evt is not None and any(
                            f[0] == TYPE_EVT and f[2][0] == stop_evt
                            for f in frames):
                        break
                    if stop_dbg is not None and any(
                            f[0] == TYPE_DBG and stop_dbg in f[2]
                            for f in frames):
                        break
            except Exception:
                break
            time.sleep(0.02)
        return list(Decoder().feed(bytes(buf)))

    # dual-unit tracing: DEBUG on B too (its own CDC port)
    try:
        bser = open_port(bport, 115200)
        time.sleep(0.4)
        exchange_b = None
        bseq = [0]
        def b_exchange(payload: bytes, wait: float = 1.5):
            bseq[0] += 1
            bser.reset_input_buffer()
            bser.write(encode_frame(TYPE_CMD, bseq[0], payload))
            time.sleep(wait)
            return list(Decoder().feed(bser.read(4096)))
        b_exchange(bytes([0x14, 1]))
    except Exception as exc:
        bser = None
        log(f"    [diag] B port open failed: {exc}")

    def b_dump(label: str):
        if bser is None: return
        try:
            fr = list(Decoder().feed(bser.read(8192)))
            bd = [f[2].decode('ascii', 'replace').strip()
                  for f in fr if f[0] == TYPE_DBG]
            ev = [f[2].hex(' ') for f in fr if f[0] == TYPE_EVT]
            if bd or ev:
                log(f"    [diag] B {label}: dbg={bd} evt={ev}")
        except Exception:
            pass

    # USB presence is not enough: B's radio can boot stranded (RX window
    # never re-armed - the d44b077 failure class, intermittent per boot).
    # Verify the radio link with a short DISCOVER before pairing; recover
    # by power-cycling B.
    radio_ok = False
    for attempt in range(4):
        b_dump(f"pre-discover-{attempt + 1}")
        seq[0] += 1
        ser.reset_input_buffer()
        ser.write(encode_frame(TYPE_CMD, seq[0],
                               build_cmd("DISCOVER", [6000, 10])))
        buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < 8.0:
            n = ser.in_waiting
            if n:
                buf.extend(ser.read(n))
            time.sleep(0.02)
        disc = [f for f in Decoder().feed(bytes(buf))
                if f[0] == TYPE_EVT and f[2][0] == 0x01]
        if any(f[2][1:5] == uidb(args.uid_b) for f in disc):
            log(f"    B's radio answers DISCOVER (attempt {attempt + 1})")
            radio_ok = True
            break
        log(f"    B's radio did not answer DISCOVER (attempt {attempt + 1}) "
            f"- power-cycling B")
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(args.b_port),
                        "-a", "off"], capture_output=True)
        time.sleep(2)
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(args.b_port),
                        "-a", "on"], capture_output=True)
        time.sleep(6)
        probe(args.uid_b)
    else:
        log("    B's radio never answered DISCOVER - giving up")

    check("B's radio answers DISCOVER", radio_ok)
    b_dump("post-discover")

    # 1. pair B onto a real dedicated channel (434.5 MHz)
    fs = exchange(build_cmd("PAIR", [args.uid_b, 434500000, 9, 4]),
                  10.0, stop_evt=0x03)
    pair = [f for f in fs if f[0] == TYPE_EVT and f[2][0] == 0x03]
    check("PAIR B -> EVT_PAIR_STATUS ACKED (dedicated 434.5)",
          len(pair) == 1 and pair[0][2][5] == 0)
    b_dump("post-pair")

    # 2. VOLTAGE_REQ -> EVT_VOLTAGE (USB-powered bench unit: VBUS ~4.6 V;
    #    on battery expect 3.3-4.2 V)
    fs = exchange(build_cmd("VOLTAGE_REQ", [args.uid_b]), 6.0, stop_evt=0x05)
    volt = [f for f in fs if f[0] == TYPE_EVT and f[2][0] == 0x05]
    log(f"    [diag] VOLTAGE_REQ raw frames: {[(f[0], f[2].hex(' ')) for f in fs]}")
    mv = int.from_bytes(volt[0][2][5:7], "little") if volt else 0
    log(f"    EVT_VOLTAGE mv={mv}")
    check("VOLTAGE_REQ -> EVT_VOLTAGE plausible (3000..5000 mV)",
          len(volt) == 1 and 3000 <= mv <= 5000)

    b_dump("post-voltage")
    # 3. unknown air type -> NAK observed via DBG (with retry)
    fs = exchange(bytes([0x14, 1]), 1.5)   # DEBUG_MODE 1
    check("DEBUG_MODE 1", fs and fs[0][0] == TYPE_RSP_OK)
    nak = []
    for attempt in range(4):
        fs = exchange(build_cmd("SEND_AIR", [args.uid_b, 9]), 3.0,
                      stop_dbg=b"NAK from")
        nak = [f for f in fs if f[0] == TYPE_DBG and b"NAK from" in f[2]]
        if nak:
            log(f"    NAK observed on attempt {attempt + 1}: "
                f"{nak[0][2].decode('ascii', 'replace').strip()}")
            break
    check("unknown air type 9 -> NAK from B observed (DBG)",
          len(nak) >= 1 and nak[0][2].decode('ascii', 'replace')
          .strip().endswith(args.uid_b))

    b_dump("post-nak1")
    # 4. PAIR_CMD with garbage payload -> payload-length NAK; B unharmed
    nak = []
    for attempt in range(4):
        fs = exchange(build_cmd("SEND_AIR", [args.uid_b, 3, "DEADBEEF"]), 3.0,
                      stop_dbg=b"NAK from")
        nak = [f for f in fs if f[0] == TYPE_DBG and b"NAK from" in f[2]]
        if nak:
            break
    check("malformed PAIR_CMD -> NAK observed", len(nak) >= 1)

    # B-side trace of the attempts (why did replies not arrive?)
    try:
        bser = open_port(bport, 115200)
        time.sleep(0.4)
        fr = list(Decoder().feed(bser.read(8192)))
        bd = [f[2].decode('ascii', 'replace').strip()
              for f in fr if f[0] == TYPE_DBG]
        log(f"    [diag] B-side DBG: {bd}")
        bser.close()
    except Exception as exc:
        log(f"    [diag] B dump failed: {exc}")

    fs = exchange(build_cmd("VOLTAGE_REQ", [args.uid_b]), 6.0, stop_evt=0x05)
    volt = [f for f in fs if f[0] == TYPE_EVT and f[2][0] == 0x05]
    check("B still answers after the NAK tests (VOLTAGE_REQ works)",
          len(volt) == 1)
    fs = exchange(bytes([0x14, 0]), 1.5)   # DEBUG_MODE 0

    # 5. back to discovery defaults
    fs = exchange(build_cmd("RADIO_CONFIG", [434000000, 9, 4, 1, 22]), 2.0)
    check("RADIO_CONFIG back to 434.0 -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)

    log(f"phase3.3 bench: {sum(1 for _, o in results if o)}"
        f"/{len(results)} checks passed")
    out.close()
    ser.close()
    sys.exit(0 if all(o for _, o in results) else 1)


if __name__ == "__main__":
    main()
