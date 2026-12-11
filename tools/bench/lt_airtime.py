"""Empirical time-on-air measurement for each corruption-free cell.
TXTEST 4 gap2000 on A, RXS stream timestamps on B; airtime = min gap - 2000."""
import sys, time, re, threading
sys.path.insert(0, "/home/mike/Projects/SimpleTracker")
from tests.hil.serial_device import TrackerSerial

A = TrackerSerial("/dev/serial/by-id/usb-Blueskin_Design_Ltd_SimpleTracker_d0f85e68-if00", timeout=1.0)
B = TrackerSerial("/dev/serial/by-id/usb-Blueskin_Design_Ltd_SimpleTracker_ecceb7e8-if00", timeout=1.0)

def cmd(u, c, wait=0.4):
    u.read_all(); u.send(c); time.sleep(wait)
    return u.read_all().strip()

def set_cfg(unit, **kw):
    for _ in range(2):
        for k, v in kw.items():
            cmd(unit, f"CFG {k} {v}")
    return cmd(unit, "GET")

frames = []
stop = threading.Event()
def reader():
    while not stop.is_set():
        for m in re.finditer(r"\[RX (\d+) rssi=(-?\d+) snr=(-?\d+) len=(\d+)", B.read_all()):
            frames.append(int(m.group(1)))
        time.sleep(0.02)

cmd(B, "RXS on")
t = threading.Thread(target=reader, daemon=True); t.start()

# airtime estimates per cell for the sleep duration
cells = [
    ("SF9/BW62.5 (auto LDRO=1)", dict(s=9, b=3), 10.0),
    ("SF9/BW125   (auto LDRO=0)", dict(s=9, b=4), 5.0),
    ("SF8/BW62.5  (auto LDRO=0)", dict(s=8, b=3), 4.5),
    ("SF7/BW62.5  (auto LDRO=0)", dict(s=7, b=3), 3.0),
    ("SF12/BW62.5 (auto LDRO=1)", dict(s=12, b=3), 34.0),
]
for name, cfg, extra in cells:
    print(name, "| TX:", set_cfg(A, **cfg).strip(), "| RX:", set_cfg(B, **cfg).strip())
    frames.clear()
    cmd(A, "TXTEST 4 2000")
    time.sleep(4 * (extra + 2.0) + 8)
    cmd(A, "STAT")  # confirm txreq/txdone
    print("   TX:", cmd(A, "STAT"))
    print("   RX:", cmd(B, "STAT"))
    if len(frames) >= 3:
        gaps = [frames[i+1] - frames[i] for i in range(len(frames)-1)]
        air = min(gaps) - 2000
        print(f"   stamps n={len(frames)} gaps={gaps}")
        print(f"   AIRTIME ~ {air} ms; eff rate = 64 B/{air/1000:.3f} s = {64*8*1000/air:.0f} bit/s ({64*1000/air:.1f} B/s)")
    else:
        print(f"   stamps n={len(frames)} (too few)")
    print()

stop.set()
cmd(B, "RXS off")
A.close(); B.close()
