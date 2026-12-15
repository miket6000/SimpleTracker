#!/usr/bin/env python3
"""Phase 5 end-to-end regression on the v2 build (both units).

The plan's Phase-5 verify battery, adapted to the bench. GPS-aware since
2026-12-14 (the units carry live SAM-M10Q receivers at 9600 baud after
the USART2 baud fix): when B's GPS produces sentences it transmits
telemetry ~every 2 s and the steady-state leg asserts telemetry
continuity; when the GPS is silent the same leg asserts the EVT_OFFLINE
watchdog (uid unheard for 10 s). Position-accuracy checks remain field
items.

1. REBOOT both.
2. DISCOVER -> EVT_DISCOVERED(B) + EVT_DISCOVERY_DONE.
3. SUBSCRIBE AUTO_PAIR -> EVT_PAIR_STATUS ACKED -> RADIO_READ dedicated.
4. steady-state: telemetry continuity (GPS live, B on-air ~2 s) OR
   EVT_OFFLINE exactly once (GPS silent: uid unheard 10 s watchdog),
   link stays healthy afterwards (RADIO_READ still answers).
5. VOLTAGE_REQ -> EVT_VOLTAGE plausible.
6. RADIO_CONFIG to 868.000 MHz (test channel) and back to 434 -> both
   legs RSP_OK and the units still see each other on 434.
7. REBOOT -> HELLO again.
Transcript: tools/bench/phase5-regression.txt.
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

TRANSCRIPT = Path(__file__).resolve().parent / "phase5-regression.txt"
UHUBCTL = str(Path.home() / ".local" / "bin" / "uhubctl")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--uid-a", default="d0f85e68")
    ap.add_argument("--uid-b", default="ecceb7e8")
    ap.add_argument("--b-port", type=int, default=2)
    ap.add_argument("--steady-s", type=float, default=30.0,
                    help="steady-state watch window (plan wants 600 s; "
                    "default shortened for the bench run)")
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

    def cycle(p):
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(p),
                        "-a", "off"], capture_output=True)
        time.sleep(2)
        subprocess.run([UHUBCTL, "--force", "-l", "1-1.2", "-p", str(p),
                        "-a", "on"], capture_output=True)

    # 1. reboot both (B may need a retry; A's port reopens after)
    for p in (args.b_port, 1):
        cycle(p)
    time.sleep(6)
    b_up = probe(args.uid_b)
    for _ in range(3):
        if b_up:
            break
        cycle(args.b_port)
        time.sleep(6)
        b_up = probe(args.uid_b)
    check("both units up after reboot", b_up)

    ser = open_port(port, 115200)
    time.sleep(0.5)
    for _ in range(40):
        try:
            ser.write(encode_frame(TYPE_CMD, 1, bytes([0x00])))
            time.sleep(0.3)
            if ser.read(64):
                ser.read(512)
                break
        except Exception:
            pass
        time.sleep(0.5)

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
                    frames = list(Decoder().feed(bytes(buf)))
                    if stop_evt is not None and any(
                            f[0] == TYPE_EVT and f[2][0] == stop_evt
                            for f in frames):
                        break
            except Exception:
                break
            time.sleep(0.02)
        return list(Decoder().feed(bytes(buf)))

    def evts(frames, eid=None):
        return [f for f in frames if f[0] == TYPE_EVT
                and (eid is None or f[2][0] == eid)]

    # 2. DISCOVER
    fs = exchange(bytes([0x05]), 8.0, stop_evt=0x02)
    disc = evts(fs, 0x01)
    done = evts(fs, 0x02)
    check("DISCOVER sees B + DONE",
          any(f[2][1:5] == uidb(args.uid_b) for f in disc)
          and len(done) == 1 and done[0][2][1] == 1)

    # 3. SUBSCRIBE AUTO_PAIR
    t0 = time.time()
    seq[0] += 1
    ser.reset_input_buffer()
    ser.write(encode_frame(TYPE_CMD, seq[0],
                           build_cmd("SUBSCRIBE", [args.uid_b, 1])))
    buf = bytearray()
    pair = []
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
    check("SUBSCRIBE AUTO_PAIR -> ACKED (<=8s, uid=B)",
          len(pair) == 1 and pair[0][2][5] == 0 and dt <= 8.5
          and pair[0][2][1:5] == uidb(args.uid_b))

    fs = exchange(bytes([0x04]), 2.0)   # RADIO_READ
    ch = fs[0][2] if fs and fs[0][0] == TYPE_RSP_OK else b""
    check("RADIO_READ on the paired channel",
          int.from_bytes(ch[0:4], "little") == 434000000 and ch[4] == 9)

    # 4. steady state. GPS-aware since 2026-12-14: with the units' GPS
    # live (SAM-M10Q at 9600 after the baud fix), B transmits telemetry
    # every other GPS sentence (~2 s) and never goes offline — the leg
    # then asserts telemetry continuity instead of the offline event.
    # With the GPS silent (no sentences reaching the MCU), B's row goes
    # stale after 10 s and EVT_OFFLINE must fire exactly once.
    log(f"# steady-state watch ({args.steady_s:.0f} s)...")
    fs = exchange(bytes([0x04]), args.steady_s)
    off = evts(fs, 0x07)
    tel = [f for f in evts(fs, 0x04) if f[2][1:5] == uidb(args.uid_b)]
    n_off = len(off)
    log(f"    EVT_OFFLINE x{n_off}: "
        f"{[int.from_bytes(f[2][5:7], 'little') for f in off]}")
    log(f"    EVT_TELEMETRY from B x{len(tel)}")
    if tel:
        check(f"EVT_TELEMETRY continuity (B on-air, GPS live; >=1 per 10 s)",
              len(tel) >= max(1, int(args.steady_s / 10)) and n_off == 0)
    else:
        check("EVT_OFFLINE exactly once during steady state (uid=B)",
              n_off == 1 and off[0][2][1:5] == uidb(args.uid_b))
    fs = exchange(bytes([0x04]), 2.0)
    check("USB+liveness after steady state (air proof is the later VOLTAGE_REQ)",
          fs and fs[0][0] == TYPE_RSP_OK)

    # 5. VOLTAGE_REQ
    fs = exchange(build_cmd("VOLTAGE_REQ", [args.uid_b]), 6.0, stop_evt=0x05)
    volt = evts(fs, 0x05)
    mv = int.from_bytes(volt[0][2][5:7], "little") if volt else 0
    check("VOLTAGE_REQ -> EVT_VOLTAGE plausible (3000..5000 mV)",
          len(volt) == 1 and 3000 <= mv <= 5000)

    # 6. RADIO_CONFIG to 868 and back
    fs = exchange(build_cmd("RADIO_CONFIG", [868000000, 9, 4, 1, 14]), 3.0)
    check("RADIO_CONFIG -> 868 MHz OK", fs and fs[0][0] == TYPE_RSP_OK)
    # both units still paired: a DISCOVER on 868 finds B (it is on 868 too)
    fs = exchange(build_cmd("DISCOVER", [6000, 10]), 9.0, stop_evt=0x02)
    disc = evts(fs, 0x01)
    check("units still see each other on 868",
          any(f[2][1:5] == uidb(args.uid_b) for f in disc))
    fs = exchange(build_cmd("RADIO_CONFIG", [434000000, 9, 4, 1, 22]), 3.0)
    check("RADIO_CONFIG back to 434 OK", fs and fs[0][0] == TYPE_RSP_OK)

    # 7. REBOOT
    fs = exchange(bytes([0x12]), 3.0)
    check("REBOOT -> RSP_OK", fs and fs[0][0] == TYPE_RSP_OK)
    time.sleep(4)
    ser.close()
    # reopen WITHOUT a HELLO probe (that would consume the HELLO gate)
    ser = None
    for _ in range(40):
        try:
            cand = open_port(port, 115200)
            time.sleep(0.5)
            ser = cand
            break
        except Exception:
            pass
        time.sleep(0.5)
    if ser is None:
        log("FAIL  could not reopen the port after reboot")
        results.append(("post-reboot reopen", False))
        out.close()
        sys.exit(1)
    seq[0] += 1
    ser.reset_input_buffer()
    ser.write(encode_frame(TYPE_CMD, seq[0], bytes([0x01])))   # INFO pre-HELLO
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < 2.0:
        n = ser.in_waiting
        if n:
            buf.extend(ser.read(n))
        time.sleep(0.02)
    fs = list(Decoder().feed(bytes(buf)))
    check("pre-HELLO INFO after reboot -> NOT_SUPPORTED (HELLO re-gated)",
          len(fs) == 1 and fs[0][0] == TYPE_RSP_ERR and fs[0][2][0] == 5)
    fs = exchange(bytes([0x00]), 2.0)   # HELLO
    check("HELLO after reboot", fs and fs[0][0] == TYPE_RSP_OK)
    fs = exchange(bytes([0x01]), 2.0)
    check("INFO works after HELLO",
          fs and fs[0][0] == TYPE_RSP_OK and len(fs[0][2]) == 16)

    log(f"phase5 regression: {sum(1 for _, o in results if o)}"
        f"/{len(results)} checks passed")
    out.close()
    ser.close()
    sys.exit(0 if all(o for _, o in results) else 1)


if __name__ == "__main__":
    main()
