"""Duration-vs-symbol-time disambiguation: vary packet LENGTH at fixed SF/BW.

If corruption onset tracks total frame duration -> clean short frames at
'bad' SF/BW and corrupt long frames at 'good' SF/BW.
If it tracks symbol time -> all frames at high-Tsym cells corrupt regardless
of length.

Per (SF,BW,len): 10 single bursts spaced by a safe gap; corruption checked
byte-for-byte from the RXS hex stream; radio loss from STAT rx deltas.
"""
import sys, time, re, threading
sys.path.insert(0, "/home/mike/Projects/SimpleTracker")
from tests.hil.serial_device import TrackerSerial

LOG = open("/tmp/opencode/duration_log.txt", "w")
def log(m):
    print(m, flush=True); LOG.write(m + "\n"); LOG.flush()

LT_PATTERN = bytes([
    0x00, 0x00, 0xA5, 0x5A, 0x3C, 0xC3, 0x00, 0xFF,
    0x0F, 0xF0, 0x18, 0xE7, 0x80, 0x7F, 0x01, 0xFE,
    0x40, 0xBF, 0x20, 0xDF, 0x10, 0xE7, 0x08, 0xF7,
    0x04, 0xFB, 0x02, 0xFD, 0x01, 0x36, 0xC9, 0xFF,
    0xFF, 0x99, 0x66, 0xCC, 0x33, 0xF0, 0x0F, 0x81,
    0x7E, 0xBD, 0x42, 0x7F, 0x80, 0xAA, 0x55, 0x0C,
    0xF3, 0xDA, 0x25, 0xE0, 0x1F, 0x87, 0x78, 0x3F,
    0xC0, 0x24, 0xDB, 0x60, 0x9F, 0xE0, 0x08, 0xF2,
])

A = TrackerSerial("/dev/serial/by-id/usb-Blueskin_Design_Ltd_SimpleTracker_d0f85e68-if00", timeout=1.0)
B = TrackerSerial("/dev/serial/by-id/usb-Blueskin_Design_Ltd_SimpleTracker_ecceb7e8-if00", timeout=1.0)

text_all = []   # accumulated RXS stream text from B
stop = threading.Event()
def reader():
    while not stop.is_set():
        t = B.read_all()
        if t:
            text_all.append(t)
        time.sleep(0.02)
def cmd(u, c, wait=0.4):
    u.read_all(); u.send(c); time.sleep(wait)
    return u.read_all().strip()
def set_cfg(u, sf, bw):
    for _ in range(2):
        cmd(u, f"CFG s {sf}"); cmd(u, f"CFG b {bw}")

def parse_frames(lo=0):
    out = []
    text = "".join(text_all[lo:])
    for m in re.finditer(r"\[RX (\d+) rssi=(-?\d+) snr=(-?\d+) len=(\d+) hex=((?:[0-9A-F]{2} ?)+)", text):
        out.append((int(m.group(4)), m.group(5)))
    return out

def stat_rx(u, mark):
    u.send("STAT"); time.sleep(0.4)
    text = "".join(text_all[mark:])
    m = re.findall(r"rx=(\d+)", text)
    return int(m[-1]) if m else -1

def airtime_est(sf, bw_hz, de, pl):
    tsym = (1 << sf) / bw_hz
    num = 8 * pl - 4 * sf + 28
    n = -(-num // (4 * (sf - 2 * de))) * 5 + 8
    return (n + 12.25) * tsym

# measured 64B anchors (from the airtime runs) to scale estimates
ANCHOR64 = {(9, 62500): 881, (10, 62500): 1627, (11, 62500): 2938,
            (7, 125000): 108, (8, 125000): 195, (9, 125000): 349,
            (10, 125000): 809, (11, 125000): 1465, (12, 250000): 1384, (12, 500000): 688}

def est_air(sf, bw_hz, de, pl):
    a64 = airtime_est(sf, bw_hz, de, 64) * 1000.0
    aN = airtime_est(sf, bw_hz, de, pl) * 1000.0
    return aN * (ANCHOR64.get((sf, bw_hz), a64) / a64)  # scale formula by anchor

LEG_R = [(12, 4, 125000),   # Tsym 16.4ms - corrupt at 64B
         (11, 3, 62500)]    # Tsym 32.8ms - corrupt at 64B
legs = [
    dict(sf=12, bw=4, bw_hz=125000, lens=[8, 16, 32, 48, 64, 80, 100]),
    dict(sf=11, bw=3, bw_hz=62500, lens=[8, 16, 32, 48, 64]),
    dict(sf=10, bw=3, bw_hz=62500, lens=[64, 80, 100]),   # probe onset zone at moderate Tsym
    dict(sf=12, bw=5, bw_hz=250000, lens=[64, 100]),      # short Tsym, long-ish frames
]

log("leg, sf, bw, len, sent, rx_stat, parsed, corrupt, corr_pct, mean_bad, est_air_ms")
cmd(B, "RXS on")
time.sleep(0.3)
t = threading.Thread(target=reader, daemon=True)
t.start()
for leg in legs:
    sf, bw_code, bw_hz = leg["sf"], leg["bw"], leg["bw_hz"]
    sym_us = (1 << sf) * 1e6 / bw_hz
    de = 1 if sym_us >= 8100 else 0
    set_cfg(A, sf, bw_code); set_cfg(B, sf, bw_code)
    gap = 8.0 if sf == 12 else 6.0
    log(f"--- leg SF{sf} BW{bw_hz} LDRO{de} (Tsym {sym_us/1000:.2f}ms) ---")
    for L in leg["lens"]:
        mark0 = len(text_all)
        r0 = stat_rx(B, mark0)
        corrupt = 0; bad_list = []; parsed = 0; short = 0
        for i in range(10):
            mark = len(text_all)
            cmd(A, "TXTEST 1 0", wait=0.3)   # single frame, seq continues
            est = est_air(sf, bw_hz, de, L) / 1000.0
            time.sleep(est + gap)
            frs = parse_frames(mark)
            for ln, hexs in frs:
                if ln != L:
                    continue
                data = bytes.fromhex(hexs.replace(" ", ""))
                if len(data) < L:
                    short += 1
                    continue
                parsed += 1
                bad = sum(1 for p in range(2, L) if data[p] != LT_PATTERN[p % 64])
                if bad:
                    corrupt += 1
                    bad_list.append(bad)
        r1 = stat_rx(B, mark0)
        sent = 10
        recv = r1 - r0
        corr_pct = 100.0 * corrupt / parsed if parsed else 0.0
        est_air_ms = est_air(sf, bw_hz, de, L)
        log(f"leg SF{sf} BW{bw_hz}, {sf}, {bw_hz}, {L}, {sent}, {recv}, {parsed}, "
            f"{corrupt}, {corr_pct:.0f}, {(sum(bad_list)/len(bad_list)) if bad_list else 0:.1f}, {est_air_ms:.0f}")

stop.set()
cmd(B, "RXS off")
A.close(); B.close()
LOG.close()
