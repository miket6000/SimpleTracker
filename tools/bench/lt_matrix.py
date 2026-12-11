"""Full SF x BW matrix on the linktest image: airtime, effective throughput,
frame loss and corruption rate per cell.

Every TXTEST frame is 64 B: bytes 0-1 = sequence (LE16), bytes 2-63 = known
pattern. The receiver's RXS stream gives per-frame hex, so corruption is
checked byte-for-byte against the pattern (not just loss).
"""
import sys, time, re, threading
sys.path.insert(0, "/home/mike/Projects/SimpleTracker")
from tests.hil.serial_device import TrackerSerial

LOG = open("/tmp/opencode/matrix_log.txt", "w")
def log(msg):
    print(msg, flush=True)
    LOG.write(msg + "\n"); LOG.flush()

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

class U:
    def __init__(self, path):
        self.s = TrackerSerial(path, timeout=1.0)
        self.buf = []          # (monotonic, text)
        self.pos = 0
        self.stop = threading.Event()
        self.t = threading.Thread(target=self._rd, daemon=True)
        self.t.start()
    def _rd(self):
        while not self.stop.is_set():
            text = self.s.read_all()
            if text:
                self.buf.append((time.monotonic(), text))
            time.sleep(0.02)
    def send(self, c):
        self.s.send(c)
    def wait_for(self, pattern, timeout=6.0):
        rx = re.compile(pattern, re.S)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            text = "".join(t for _, t in self.buf[self.pos:])
            m = rx.search(text)
            if m:
                # advance pos past the chunk containing the match end
                consumed = 0
                newpos = self.pos
                for i in range(self.pos, len(self.buf)):
                    consumed += len(self.buf[i][1])
                    newpos = i + 1
                    if consumed >= m.end():
                        break
                self.pos = newpos
                return m
            time.sleep(0.05)
        return None

def frames_in(unit, since):
    """Parse [RX ...] frames from buffer text."""
    out = []
    for _, text in unit.buf[since:]:
        for m in re.finditer(r"\[RX (\d+) rssi=(-?\d+) snr=(-?\d+) len=(\d+) hex=((?:[0-9A-F]{2} ?)+)", text):
            out.append((int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5)))
    return out

A = U("/dev/serial/by-id/usb-Blueskin_Design_Ltd_SimpleTracker_d0f85e68-if00")
B = U("/dev/serial/by-id/usb-Blueskin_Design_Ltd_SimpleTracker_ecceb7e8-if00")
time.sleep(0.3)

def send_cfg(u, **kw):
    for _ in range(2):
        for k, v in kw.items():
            u.send(f"CFG {k} {v}")
            r = u.wait_for(r"OK|ERR")
            if not r or r.group(0) != "OK":
                raise RuntimeError(f"CFG {k} {v} failed: {r}")
    u.send("GET")
    g = u.wait_for(r"f=\d+ s=\d+ b=0x[0-9A-F]+ c=\d+ d=\d+ p=\d+ w=[0-9A-F]+ i=\d l=\d\*? t=\d")
    if not g:
        raise RuntimeError("no GET reply")
    m = re.search(r"s=(\d+) b=0x([0-9A-F]+) .*l=(\d)(\*?)", g.group(0))
    return int(m.group(1)), int(m.group(2), 16), int(m.group(3)), m.group(4) == "*"

def airtime_est(sf, bw_hz, de):
    tsym = (1 << sf) / bw_hz
    num = 8 * 64 - 4 * sf + 28
    den = 4 * (sf - 2 * de)
    n = -(-num // den) * 5 + 8
    return (n + 12.25) * tsym

def run_cell(sf, bw_code, bw_hz, tx, rx, n, gap):
    est0 = airtime_est(sf, bw_hz, 1)   # upper bound (LDRO=1) for deadline
    deadline = n * (est0 + gap / 1000.0) * 1.3 + 15
    rx.send("CLEAR"); time.sleep(0.2)
    rx.send("RXS on"); rx.wait_for(r"ON")
    tx.send("CLEAR"); tx.wait_for(r"OK")
    mark = len(rx.buf)
    tx.send(f"TXTEST {n} {gap}")
    tx.wait_for(r"OK")
    t0 = time.monotonic()
    while time.monotonic() - t0 < deadline:
        tx.send("STAT")
        m = tx.wait_for(r"txtest: (off|left)", timeout=3.0)
        if m and m.group(1) == "off":
            break
        time.sleep(1.0)
    time.sleep(1.5)
    rx.send("RXS off"); rx.wait_for(r"OFF")
    rx.send("STAT")
    rst = rx.wait_for(r"rx=(\d+) printed=(\d+) txreq=(\d+) txdone=(\d+) to=(\d+) cap=(\d+)")
    tx.send("STAT")
    tst = tx.wait_for(r"rx=(\d+) printed=(\d+) txreq=(\d+) txdone=(\d+) to=(\d+) cap=(\d+)")
    fr = frames_in(rx, mark)
    rst = tuple(int(g) for g in rst.groups()) if rst else (0,0,0,0,0,0)
    tst = tuple(int(g) for g in tst.groups()) if tst else (0,0,0,0,0,0)
    sent, txdone, rx_stat = tst[2], tst[3], rst[0]
    seqs = [f[0] for f in fr if f[3] == 64]
    corrupt = 0; badbytes = []; rssi = []; snr = []; short = 0
    for seq, r, s, ln, hexs in fr:
        if ln != 64:
            continue
        data = bytes.fromhex(hexs.replace(" ", ""))
        if len(data) < 64:
            short += 1        # stream truncation, not a radio event
            continue
        rssi.append(r); snr.append(s)
        bad = sum(1 for p in range(2, 64) if data[p] != LT_PATTERN[p])
        if bad:
            corrupt += 1
            badbytes.append(bad)
    ok_frames = len(seqs)
    # radio-level loss uses the radio's own RX counter (immune to USB print
    # truncation); the stream is only for corruption analysis.
    loss = sent - rx_stat
    corr_pct = 100.0 * corrupt / max(1, len(rssi))
    return dict(sent=sent, txdone=txdone, rx_stat=rx_stat, frames=ok_frames,
                parsed=len(rssi), short=short,
                loss=loss, corrupt=corrupt, corr_pct=corr_pct,
                mean_bad=(sum(badbytes)/len(badbytes) if badbytes else 0.0),
                rssi=(min(rssi), max(rssi)) if rssi else None,
                snr=(min(snr), max(snr)) if snr else None, seqs=seqs)

results = []
BWS = [(3, 62500), (4, 125000), (5, 250000), (6, 500000)]
for bw_code, bw_hz in BWS:
    for sf in range(7, 13):
        sym_us = (1 << sf) * 1e6 / bw_hz
        de = 1 if sym_us >= 8100 else 0
        both = bw_code in (3, 4)
        est = airtime_est(sf, bw_hz, de)
        n = 20 if est < 0.4 else (10 if est < 1.5 else 5)
        dirs = [("A->B", A, B), ("B->A", B, A)] if both else [("A->B", A, B)]
        cell = dict(sf=sf, bw=bw_hz, de=de, dirs=[])
        for dname, txu, rxu in dirs:
            s_sf, s_bw, l_eff, l_ovr = send_cfg(txu, f=434000000, s=sf, b=bw_code)
            send_cfg(rxu, f=434000000, s=sf, b=bw_code)
            r = run_cell(sf, bw_code, bw_hz, txu, rxu, n, 400)
            r["dir"] = dname
            cell["dirs"].append(r)
            log(f"SF{sf} BW{bw_hz} LDRO{de} {dname}: sent={r['sent']} txdone={r['txdone']} "
                f"rx_stat={r['rx_stat']} RADIO-LOSS={r['loss']} "
                f"({100.0*r['loss']/max(1,r['sent']):.0f}%) corrupt={r['corrupt']}/{r['parsed']} "
                f"({r['corr_pct']:.0f}%) mean_bad={r['mean_bad']:.1f} short={r['short']} "
                f"rssi={r['rssi']} snr={r['snr']}")
        # aggregate
        sent = sum(d['sent'] for d in cell['dirs'])
        frames = sum(d['frames'] for d in cell['dirs'])
        corrupt = sum(d['corrupt'] for d in cell['dirs'])
        cell['sent'], cell['frames'], cell['corrupt'] = sent, frames, corrupt
        results.append(cell)

log("\n=== AGGREGATE TABLE (radio-level loss; corruption of parsed frames; both dirs where measured) ===")
log(f"{'SF':>3} {'BW':>7} {'LDRO':>4} {'sent':>5} {'recv':>5} {'loss%':>6} {'corrupt%':>8} {'meanbad':>7}")
for c in results:
    loss_pct = 100.0 * (c['sent'] - sum(d['rx_stat'] for d in c['dirs'])) / max(1, c['sent'])
    recv = sum(d['rx_stat'] for d in c['dirs'])
    corr_pct = 100.0 * c['corrupt'] / max(1, sum(d['parsed'] for d in c['dirs']))
    log(f"{c['sf']:>3} {c['bw']:>7} {c['de']:>4} {c['sent']:>5} {recv:>5} "
        f"{loss_pct:>6.1f} {corr_pct:>8.1f} "
        f"{(sum(d['mean_bad']*d['corrupt'] for d in c['dirs'])/max(1,c['corrupt'])):.1f}")
LOG.close()
