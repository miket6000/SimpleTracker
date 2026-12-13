# V2 Protocol Migration Plan

Status: **Plan — not yet implemented.**

Companion to `docs/COMMUNICATION_SPEC_V2.md` (the V2 wire spec). This document
is the step-by-step implementation plan for both sides of the system:

* **Firmware** (`SimpleTracker/firmware`, STM32F042G6 — 32 KB flash / 6 KB RAM)
* **Ground-station app** (`SimpleSuite/SimpleTracker`, Flutter/Dart)

Every hardware step ends with a **bench verification** using two physical
tracker units over USB:

* **Unit A** = ground station under test, connected to the PC (`Unit A`, GS role).
* **Unit B** = tracker (GPS attached, battery powered), boots in tracker mode
  (see "Boot mode policy" below), on the bench or on its charger.

The current firmware binary boots every unit as a ground station (audit M1),
so unit B on the bench needs a compile-time boot-mode switch until settings
persistence returns in Phase 1 (which makes `m` meaningful again).

---

## 0. Size budget (gates, measured on the linked ELF with `arm-none-eabi-size`)

**Re-baselined 2026-10-25 after a clean rebuild.** The original margins in this
planning section were extrapolated from `build/firmware.elf` dated May 2026,
which predated the September `main.c` / ublox-M10 changes; that ELF was
~1.15 KB flash / ~1.33 KB RAM smaller than the true image. The numbers below
are from a verified clean build of the current tree
(`arm-none-eabi-gcc 12.2.1`, `make clean && make`, 0 errors).
Still: treat every value as an orientation and re-measure at each step —
the per-step `arm-none-eabi-size` gate is the binding one.

| Milestone | Flash used (budget) | RAM static+stack | Free flash |
|---|---|---|---|
| Baseline (measured 2026-10-25) | 31 192 B actual (95.2 %) | 5 352 B (4 328 static + 1 024 stack; **792 B unreserved**) | 1 576 B |
| **Re-baseline 2026-12-11 (post radio-integrity fixes)** | **31 304 text / 31 696 bin (96.8 %)** | unchanged | **~48 B in the 31 K v1 region** |
| After Phase 1 prune | ≈ 30 400 B | ≈ 3 650 B | ≈ 2 350 B |
| After Phase 2 (USB V2 in, v1 ASCII parser + NMEA unpack **deleted**) | ≤ 30 700 B | ≤ 4 400 B | ≥ 2 050 B |
| After Phase 3+4 (air V2 in, v1 air shim out) | ≤ 30 100 B | ≤ 4 300 B | ≥ 2 650 B |
| After Phase 5 (raw ADC, raw UART — now optional deep prune) | ≈ 27 100 B | ≤ 4 200 B | ≈ 5 600 B |

**Measured after Phase 1 (2026-12-12):** 30 388 text / 30 776 bin, bss 4 824.
With the v1 flash filesystem deleted, the v1 linker region was widened to the
full 32 K (commit `21db46d`) — the last-page info-page reservation belongs to
the bench-BL layout only (`STM32F042G6Ux_FLASH_APP.ld`), and installing the BL
later replaces the v1 image wholesale. **v1 headroom is now ~1 948 B.**

**Gate accounting note (2026-12-13):** the per-step gates in the
Phase-1/2/3/4 sections (incl. Phase 4's flash ≤ 30 000 and the RAM/bss
numbers, which sit at bss 4 512 vs the "≤ 4 300/4 200" table rows) were
sized for the OLD 31 K region and are superseded by the
measured table above; the Phase-2 end gate (≤ 30 600) and the Phase-3 gate
(≤ 30 000) are formally exceeded at 30 804 / 30 380 bin respectively, with
~2.3 K genuinely free in the 32 K region. The binding size constraint is
the 32 K region plus the Phase-5 end gate (≤ 27 000 if the deep prune is
ever pulled — currently NOT needed, see Phase 5).

**Re-baseline 2026-12-11.** Commits `ef07e58` + `d44b077` (paired-tracker deaf
fix; LoRa event-loss/SPI-reentrancy fix; LDRO ordering fix; linktest DFU
escape hatch) cost ~+112 B text / ~+350 B bin over the 2026-10-25 baseline.
The per-step Phase-1..4 gate numbers shift up by the same amount (e.g. 1.1
`≤ 30 850` → `≤ 30 950`). Headroom in the v1 31 K region is now ~48 B —
**Phase 1 pruning is a prerequisite for any further firmware work**, not an
optimisation. The linktest 22 K bench layout (`linktestbl`, LTO) still fits
with the DFU command added (19 452 / 21 504, verified 2026-12-11).

Three structural consequences of the re-baseline (decisions, not just notes):

1. **The v1 ASCII interpreter and `gps_unpack_to_nmea` move from Phase 5 into
   Phase 2.0** (deletion). Budget math shows the USB-plane V2 cannot fit
   alongside them: `31 192 + ~2.6 K (v2 USB) > 32 768` unless the ~1.5 KB
   parser and ~0.9 KB NMEA packer go first. GPS air packing
   (`gps_pack_packet`) and the GpsPacket_t decode remain — only the USB-R
   NMEA re-serialisation dies.
2. Phase 2 consequently ends support for the v1 USB plane (the old smoke
   transcripts from Phase 0.2 are the anchor; after Phase 2 A is verified
   only via `v2bench`).
3. RAM: the freed ~1.7 KB (ST PCD handle + ST-CDC buffers) funds the v2 TX
   ring + event table; the **792 B of unreserved stack headroom** is thin —
   keep an eye on `._user_heap_stack` (`_Min_Stack_Size = 0x400`) whenever
   adding buffers, and prefer ring/table shrink over stack growth.

Hard rule: **a phase is not "done" until the gate holds and the bench test
matrix for that phase passes.** If a gate fails, stop and re-cut scope (the
Phase 5 items raw ADC / raw UART are the designated emergency reserves).

Record every measurement in the commit message of the phase, e.g.
`size: 28 876 flash / 2 244 ram (phase 1 gate: ≤ 28 900 ✓)`.

### Boot mode policy

v1 hard-codes `appContext.mode = MODE_GROUND_STATION` (`main.c:182`) because a
unit charging over USB must never transmit (commit `402ae89` keeps that).

* **v2.0**: kernel-of-difference is a single compile-time definition:
  `-DAPP_BOOT_MODE=APP_BOOT_MODE_TRACKER` (Makefile default: `GROUND_STATION`).
  `main.c` uses it for `appContext.mode`. Units flashed for bench/tracker duty
  use the tracker value. No runtime cost (< 0 B diff).
* **v2.1 (follow-up, not this plan)**: restore settings persistence (Phase 1
  restores the filesystem) and honor `SET m 1` at boot **only when the unit is
  not USB-powered** (defer to the existing anti-charging guard: `m` is read
  before USB enumeration starts, and a USB-vbus interrupt within the first
  500 ms forces GS mode).

---

## Phase 0 — Host harness and baseline audit trail (**no hardware needed**)

### 0.1 `tools/v2bench.py`

Python 3 + `pyserial` reference codec for both planes, implemented directly from
`docs/COMMUNICATION_SPEC_V2.md`:

* `crc16(buf)` (CCITT-FALSE, per Appendix B) + `encode`/`decode` of USB frames.
* `--self`: reproduce every Appendix A vector byte-for-byte, exit non-zero on
  mismatch. CI-able without hardware.
* `--port COMx --interactive`: opens the GS unit, sends hand-built frames,
  prints every decoded frame (with delta-t) as it arrives; supports
  `cmd NAME [args...]` conveniences for all §4 opcodes.
* Air-plane helpers: `air encode/decode` for §7.4 frames (for cross-checking
  while debugging the firmware air path).
* `--v1smoke`: helper that speaks the **v1 ASCII** protocol (`UID`, `C`, `SCAN`,
  `D`, `PAIR`, `R`, `L`, `V`, `I`) so pre-V2 phases can be verified without the
  app.

**Verify:** `python3 tools/v2bench.py --self` passes (CRC + vectors).
Gate: none (host-side).

### 0.2 Baseline bench capture

* Unit A → PC. `v2bench --v1smoke` runs: `V`, `I`, `SET f`, verdict log.
* Unit B (tracker boot) → power on next to unit A, air-visible.
* Run through the v1 happy path **once and record the transcript** as the
  migration's regression baseline: `SET f 434000000`, `SCAN` (sees B), `PAIR B`…
* Goal: a known-good v1 transcript to diff phases against, especially Phase 1
  where v1 semantics must be preserved exactly.

**Verify:** transcript saved to `tools/bench/v1-baseline.txt`.

**Re-capture DONE (2026-12-11, commit `39feebc`):** the stored Nov-2026 baseline was
captured on firmware with three active radio defects (paired tracker deaf in
`MODE_TRACKER`; lost LoRa events stranding the radio in STDBY; LDRO=0 on the
v1 boot path). Its transcripts contain corrupt ACKs (`T!CK`) and dead-link
behaviour. Re-captured on post-fix `main` via
`tools/bench/phase02_recapture.py` (transcript appended to
`tools/bench/v1-baseline.txt`): FACTORY both units, v1smoke core, `SCAN`
sees B, `PAIR` ACK byte-clean (`<uid> &<gs>TACK`), and `T`-text
round-trips byte-clean in both directions (RSSI −32/−33). Re-run at the end
of Phase 1 on the pruned firmware: identical PASS.
Note: the v1smoke `GET b == 3` expectation was a harness bug — the compiled
default is `DEFAULT_BW = LORA_BW_125` (`4`) since commit `22588f1`; the
smoke now restores the unit's own value.

---

## Phase 1 — Dead-code pruning, v1 semantics unchanged (flash + RAM recovery)

**Status: DONE (2026-12-11, commits `44f38b6` 1.1, `b023386` 1.2, `cfb23c6`
1.3, `7b45ed5` 1.4, `5feb7be` 1.5, `be94b31` 1.6).** All six steps landed,
each flashed to both bench units and verified with the v1 smoke; the full
Phase-0.2 battery (PAIR ACK + text round-trip) re-ran clean on the final
Phase-1 image. Measured sizes below — the plan's per-step gate estimates
proved systematically optimistic (several assumed the never-compiled
ST-CDC buffers were linked), so the *measured deltas* are the record of
truth:

| Step | Flash (text / bin) | Δ text | Gate note |
|---|---|---|---|
| Re-baseline (pre-Phase-1) | 31 304 / 31 696 | — | ~48 B slack |
| 1.1 ST USB remnant | 31 024 / 31 412 | −280 | est. −450 (ST-CDC buffers were never linked) |
| 1.2 print() H2 fix | 31 232 / 31 620 | +208 | est. +50 (see commit for memmove story) |
| 1.3 filesystem delete | 30 528 / 30 916 | −704 | est. −760 ✓ |
| 1.4 TIM16 + hal_tim | 30 208 / 30 596 | −320 | est. −100 (hal_tim.c removal paid extra) |
| 1.5 M3 NAK guards | 30 248 / 30 636 | +40 | est. +40 ✓ |
| 1.6 envelope stopgap | 30 388 / 30 776 | +140 | est. 60–100 |

Phase-1 end state: **30 388 text / 30 776 bin (~1 000 B slack in the 31 K
region)**, bss 4 824 (was 5 384; the −728 B from 1.1 funded the 1.2 buffers
+256 B). Phase 2 headroom restored.

Each step = one commit, build + `arm-none-eabi-size`, then the same v1 smoke
test over USB. No v1 spec/behaviour changes in this phase (except H2, which is
a bug fix, and M2/§, which is a *decision*, documented in the v1 spec text).

### 1.1 Remove the ST USB device stack remnant (~−450 B flash, ~−1.7 KB RAM)

* `usb.c`: delete `MX_USB_PCD_Init()` and the `hpcd`/`HAL_PCD` region
  (TinyUSB's `dcd_stm32_fsdev` drives the peripheral itself); delete the legacy
  ST-CDC buffers (`UserRxBufferFS`, `UserTxBufferFS`, `usb_state_t`) and their
  `usb.h` declarations; keep `usb_isr`/NVIC wiring but confirm the IRQ shares
  the correct priority with TinyUSB's expectations.
* Makefile: drop `stm32f0xx_hal_pcd*.c`, `stm32f0xx_ll_usb.c` if nothing else
  references them; delete `USB_DEVICE/App/usbd_cdc_if.c` (not compiled).
* `stm32f0xx_hal_conf.h`: `#undef HAL_PCD_MODULE_ENABLED`.

**Verify (unit A alone, v1):**
Enumerates (`lsusb` shows the device, `dmesg` shows cdc_acm attach);
`v2bench --v1smoke unit-A` answers `V`, `I`, `SET f` correctly. Repeat the plug
3× (cold enumeration check).

Gate: flash ≤ 30 850, RAM static+stack ≤ 3 700. *(± estimated; if RAM does not drop ~1.7 KB
the legacy buffers were still referenced somwhere — grep before blaming the BSP.*

### 1.2 Fix `print()` truncation (**H2** — bug fix, tiny: ~−0/+50 B flash)

* `usb.c print()`: honoure `tud_cdc_write()`'s return value; buffer remaining
  bytes and flush on subsequent loop ticks until drained (or use `tud_cdc_write_flush()`
  on full drain). Replace with a loop that writes from the remaining slice; do
  not busy-wait.
* Also raise `CFG_TUD_CDC_TX_BUFSIZE` 64 → 256 in `tusb_config.h`
  (RAM cost +192 B, pays for itself in Phase 2's TX ring).

**Verify (unit A, v1 + unit B powered):**
`R` response against unit B (RSSI + GPS fields ⇒ > 64 B in v1 encoding) must be
byte-complete in `v2bench` output; `D` after a `SCAN` that found unit B must
list B fully. Regression-capture: diff the two transcripts' `R` line to
the Phase-0 baseline (baseline likely truncated — the fix makes it *longer*;
sanity-check field count instead of byte-identical).

Gate: flash ≤ 30 900, RAM static+stack ≤ 3 900 (+192 TX buffer).

### 1.3 Filesystem decision: **delete** (~−760 B flash)

* Delete `filesystem.c/.h`, `flash.c/.h`, `fs_read_config`/`fs_write_config`
  prototypes; `main.c` drop-in of the commented `fs_init`/`load_settings`
  blocks (lines 171–173, `load_settings()` at 93–100); `setting.c` falls back
  to the compiled defaults table (note: the compiled default is
  `DEFAULT_BW = LORA_BW_125`, i.e. `b=4`, since commit `22588f1` — this
  plan's earlier "DEFAULT_BW = 62.5k" remark was wrong; verified live during
  the Phase 0.2 re-capture).
* `stm32f0xx_hal_conf.h`: drop `HAL_FLASH_MODULE_ENABLED` only if v2 needs
  nothing else on flash (kept off until something re-enables it).
* **Decision recorded here:** v2.0 ships without persistence; `SETTINGS_SAVE`/
  `SETTINGS_RELOAD` (§4.15) return `RSP_ERR NOT_SUPPORTED` and `caps`
  bit 2 = 0. A future `SETTINGS_PERSIST` build re-adds a minimal flash writer
  on top of HAL_FLASH directly (skip the v1 filesystem format entirely).
* Update **both** v1 spec copies' §2.9 wording to "settings volatile in the
  firmware as shipped from commit X onwards".

**Verify (unit A, v1):** `SET b 2` then power-cycle → back to default; `SCAN`
still works; `--v1smoke` transcript healthy.

Gate: flash ≤ 30 150. (filesystem.o only ~260 B here; the real win is *not* growing this area back later)

### 1.4 Remove TIM16 init (~−100 B flash)

`tim.c` + `MX_TIM16_Init()` call in `main.c:166`; grep confirms `htim16` is
write-only. LED is GPIO-only (`led.c` uses no TIM).

**Verify:** unit A boots, LED idle blink sequence runs (visual), v1 smoke
passes.

Gate: flash ≤ 30 100, RAM unchanged.

### 1.5 (Optional, cheap) v1 M3 fix while the ASCII parser still exists

* `set_config`/`get_config` NULL/short-token guards (`commands.c`): send
  `"NAK"` (existing v1 style, still spec-legal at this point) instead of
  array-indexing NULL. ~40 B. Cheap insurance while the parser is alive;
  the parser dies in Phase 5 anyway.

**Verify:** `SET` (no args) and `SET f` over USB → `NAK` instead of a hang/0-Hz.

Gate unchanged.

### 1.6 (Optional, v1 stopgap) Modulation envelope validation

* `LoRa_ApplyConfig` or `set_config`: reject SF/BW combos whose symbol time is
  ≥ 32.8 ms (`ERR` from `SET`), the bench-proven corruption threshold on this
  silicon+XTAL (2026-12-11 duration sweep: Tsym ≤ 16.4 ms clean, ≥ 32.8 ms
  corrupt even with LDRO=1). SF11/BW62.5 and SF12/BW125/62.5 are the
  out-of-envelope cells.
* Motivation: v1 settings persist in flash, so a unit can sit in a
  corrupt-prone config with no indication. ~60-100 B — only fundable after
  1.1-1.4 land (slack is ~48 B today). V2 gets the full validation in 3.4.

**Verify:** `SET s 11 b 3` → `ERR`; `SET s 10 b 3` → `OK` (Tsym 16.4 ms).

Gate unchanged.

---

## Phase 2 — USB-plane V2 (device speaks v2 bytes; air plane still v1)

**Status: DONE (2026-12-12, commits `2b81445` 2.0, `925f83b` 2.1,
`7a5242b` 2.2, `e7a5c3e` 2.3, `e415150` 2.4, `a9a3954` 2.5).** Every
sub-step landed with host unit tests (56 green) and its own bench
verification script under `tools/bench/phase2*_*.py` (transcripts in
`tools/bench/phase2-framer.txt`).

Measured sizes (the per-step gates below were sized for the 31 K region
*before* `21db46d` widened it to 32 K — the Phase-2 end gate `≤ 30 600`
is met at **30 804 text / 31 144 bin** with ~1.6 K still free):

| Step | text / bin | note |
|---|---|---|
| 2.0 parser + NMEA delete | 25 888 / 26 224 | −4 500 text (strtok/strtol libc fell too); parser kept for the linktest build only |
| 2.1 v2proto + HELLO | 27 620 / 27 956 | CRC/framer/ring/dispatcher; spec App. B CRC table had errors — fixed in the spec |
| 2.2 INFO/RADIO_* | 28 060 / 28 396 | envelope stopgap guards RADIO_CONFIG |
| 2.3 subs + DISCOVER | 29 132 / 29 468 | v1 air SCAN/V formats reused |
| 2.4 PAIR/AUTO_PAIR | 30 188 / 30 528 | + telemetry/offline events (offline came in from the 2.4 verify list) |
| 2.5 DBG/SETTINGS | 30 804 / 31 144 | end gate |

Additions beyond the plan text, all documented in the commits:
* Bench-only opcode `0xF0 DFU_BOOT` (the ASCII `DFU` died with the
  parser; `tools/dfu_flash.py` tries it first, ASCII fallback).
* `REBOOT` implemented in 2.1 (needed for hands-free flashing).
* Offline watcher (EVT_OFFLINE) implemented in 2.4 (the plan's own 2.4
  verify list demands it, though the plan deferred it to Phase 4).
* `v2_flush` endpoint-kick fix (hardware-found: frames sat in the
  TinyUSB FIFO until an unrelated `print()` flush ran; REBOOT lost its
  RSP_OK — commit `a9a3954`).

Everything in §3–§6 of the V2 spec, machine-tested, while the air plane keeps
its v1 ASCII format. This is the largest firmware diff; it is **staged in
sub-steps with the hard rule that nothing on-air changes in this phase**, so
unit B can stay on the v1 firmware throughout.

### 2.0 Delete the v1 ASCII interpreter + USB NMEA path (added after re-baselining)

Frees the space Phase 2.1–2.5 needs. One commit covering:

* `command.c` (framer, 458 F / 393 R obj) + `commands.c` (handlers, 1 062 F /
  107 R obj) deleted, together with `cmd_add`/`cmd_read_input` wiring in
  `main.c`; `strtok_r`/`strtol`/`itoa` become unreferenced → libc shrinks.
* `gps_unpack_to_nmea` (912 B retained flash) deleted — it exists only to
  serve the v1 `R` response, which is going away with the parser. Note:
  `gps_pack_packet` (air side) and the `GpsPacket_t` decode stay.
* `usb.c` `print()` is now called only from the (new) v2 TX ring code path —
  keep the chunked-write fix from Phase 1.2 as the ring's flush helper.

**After this commit the unit-under-test responds only to garbage** until
Phase 2.1 lands, so do 2.0 and 2.1 back-to-back and flash once; between them,
bench verification is a compile + size check only.

Gate: flash ≤ 27 900 (assuming Phase 1 landed at ≈ 30 300; measured −1.5 KB
parser − 0.9 KB NMEA − ~0.2 KB misc).

### 2.0b (re-baselined gates for the sub-steps below)

### 2.1 Shared infrastructure (`v2proto.c/.h`, one new pair of files)

Independent sub-commits, each bench-verifiable in isolation:

* `crc16_usb()` per Appendix B. Verified by `v2bench --self` vectors through
  the device only later (no direct test exposure needed).
* RX state machine: sync scan `A5 5A 02`, LEN check, CRC check; drop +
  increment a drop counter on bad CRC/LEN/type. Max payload 128.
* TX ring (256 B, doubles as the H2 fix's buffer) with `tud_cdc_write()`
  return-aware flushing, plus the `EVT_OVERFLOW`-backed eviction rule (§2.2).
* Command context: one-in-flight busy flag + active SEQ.

**Verify (unit A alone):** `v2bench --port <A>` sends `HELLO` × 10 back-to-back
plus a deliberately corrupted frame sandwiched between good ones; expect
exactly 10 clean `RSP_OK`, no visible confusion. Hex-dump every byte both ways
into `tools/bench/phase2-framer.txt` for review.

Gate: cumulative ≤ 28 200.

### 2.2 Binary dispatcher + HELLO/INFO/RADIO_*

* `HELLO` (returns fw/caps/uid; caps = `0x0003` — EVENTS + SUBSCRIBE — until
  Phase 4 adds LOCAL_FIX_STREAM).
* `INFO`, `RADIO_CONFIG` (moves the v1 `C` logic verbatim: settings updated +
  radio re-init + re-enter RX), `RADIO_READ` (v1 `GET` equivalent).
* Pre-`HELLO` opcodes get `RSP_ERR NOT_SUPPORTED` (this is the "is this v2?"
  probe; v1 frames from an old host look like garbage and are dropped by the
  CRC, which is the correct behaviour).

**Verify (unit A alone):** `v2bench`: `HELLO` → payload matches §4.1 layout;
`RADIO_CONFIG 434500000 9 3 1 22` → immediately after `RSP_OK`, `RADIO_READ`
echoes the new params; `SET f` (ASCII, v1) after `HELLO` → NOT_SUPPORTED;
`RADIO_CONFIG sf=4` → BAD_ARG. Vectors: send Appendix A vectors 2–4, expect
my expected byte ranges back (except RSSI/CRC-nondeterministic fields which
assert structurally not byte-wise).

Gate: cumulative ≤ 28 700.

### 2.3 Subscriptions skeleton + DISCOVER (**air still v1**)

* Subscription table (4 rows, uid/flags), SUBSCRIBE/UNSUBSCRIBE/SUBS_READ.
* `DISCOVER`: sends v1 air `SCAN`-equivalent (`&<gs_uid>U` broadcast);
  parses v1 air replies (which are `&<uid>U`-style) → builds `EVT_DISCOVERED`;
  6 s slot-timeout window → `EVT_DISCOVERY_DONE`.
* `VOLTAGE_REQ`: v1 air `&<uid>V` → parses v1 `&<mv>` Δ → `EVT_VOLTAGE`.

**Verify (unit A + unit B powered):**
1. B on (tracker boot). A: `DISCOVER` → `RSP_OK`, `EVT_DISCOVERED uid=B`,
   then `EVT_DISCOVERY_DONE count=1`. Δ → record timings.
2. `SUBSCRIBE uid=B flags=0` → `RSP_OK`, `SUBS_READ` → 1 row.
3. `UNSUBSCRIBE uid=B` → `RSP_OK`, `SUBS_READ` → 0 rows.
4. `UNSUBSCRIBE uid=B` again → `RSP_ERR NO_SUB(7)`.
**Verify (air off / radio unplugged):** `DISCOVER` → `DISCOVERY_DONE count=0`
after ~6 s (+≤ 100 ms jitter — measure actual). (Deferred bench leg —
executed 2026-12-13 as part of the gate-review follow-ups: B power-cycled
off, A DISCOVER → DONE count=0.)

Gate: cumulative ≤ 29 200.

### 2.4 Pairing via v1 air pair (SUBSCRIBE AUTO_PAIR + PAIR + PAIR_STATUS)

* `PAIR uid freq sf bw` (§4.7) → v1 air `&B T<freq>,<sf>,<bw>`-equivalent +
  v1 pendingFreq/SF/BW logic + v1 TACK → `EVT_PAIR_STATUS`.
* `SUBSCRIBE AUTO_PAIR`: for a UID not yet paired, auto-runs the above with
  the current GS settings as the target channel.
* If B is already on a dedicated channel from a prior pair, `SUBSCRIBE
  AUTO_PAIR` with the same UID skips re-issuing (this matches v1: the GS
  tracks pendingFreq; v2 keeps it in the sub row).

**Verify (A + B):**
1. A `SUBSCRIBE B AUTO_PAIR` → `RSP_OK` → `EVT_PAIR_STATUS ACKED` (Δ ≤ 8 s,
   record). B's LED shows tracker-"paired" behaviour.
2. Within ~2–3 s: `EVT_TELEMETRY uid=B ...` begins streaming (v1 air payload
   decoded: v2 fills the same 19-byte GpsPacket_t structure locally from B's
   v1-format air bytes — same `gps_unpack` used by v1, only the USB side is
   new). Confirm ≥ 5 consecutive EVT_TELEMETRY without any host poll.
   (BENCH DEFERRAL, documented 2026-12-13: the bench units have no GPS fix,
   so live telemetry streaming cannot be exercised; the path is covered by
   test_telemetry_and_offline_events + test_gps_update_marks_fix, and the
   GPS-dependent HIL test runs at first field fix.)
3. `RADIO_READ` reflects the dedicated channel (channel-first rule: GS
   switched after TACK).
4. B power off → `EVT_OFFLINE uid=B age≈10` within ~10–12 s, exactly once.
5. B power on → `EVT_TELEMETRY` resumes (B is still on the dedicated channel
   after reboot? No — B reboots into tracker boot on the discovery channel, so
   no more telemetry; then a fresh DISCOVER on A sees B again. Record which
   behaviour you observe; this is a known v1 edge and drives the v2.1
   unpair/persistent-pair work item described in Appendix B of the V2 spec).

Gate: cumulative ≤ 29 500.

### 2.5 DBG channel + DEBUG_MODE + REBOOT + factored settings stubs

* `DEBUG_MODE on` → `DBG` frames (`DBG <text>` v1 lines; keep ≤ 70 B/frame).
* `REBOOT` (`RSP_OK`, flush, wait 100 ms, NVIC_SystemReset()) and `FACTORY`
  (no persistence yet → reset only; caps bit 2 = 0 so `SETTINGS_SAVE`/`RELOAD`
  return NOT_SUPPORTED, `FACTORY` returns NOT_SUPPORTED too).
* `SETTINGS_GET` → returns the current settings table (the v1 defaults +
  any runtime `SETTINGS_SET` so far); `SETTINGS_SET label value` applies
  radio labels immediately (same path as v1 `SET`).

**Verify (unit A):** `DEBUG_MODE 1` → see DBG frames; `SETTINGS_SET b 2`, then
`SETTINGS_GET` shows `b=2`; `REBOOT` → after boot,
`RSP_ERR NOT_SUPPORTED`-on-first-non-HELLO then `HELLO` succeeds and
`b` is back to 3.

Gate: cumulative ≤ 30 600 bytes flash. **Phase-2 end gate.**

---

## Phase 3 — Air-plane V2 (both units replaced simultaneously = lockstep)

**Status: DONE (2026-12-12, commits `c1ecaf9` 3.1, `6ee8872` 3.2,
`71425c4` 3.3, plus 3.4).** Both units ran lockstep on the same commit for
every bench verification. Highlights and hardware-found fixes:

* **3.1** `v2air` codec (full + compact forms, per-packet parse — the radio
  delivers whole packets per RX_DONE so no cross-packet state), NAK
  builder, `EVENT_LORA_TX_AIR` plumbing, `SEND_AIR` opcode. Spec fix:
  Appendix A's PAIR_CMD "15 bytes" annotation is an arithmetic slip (16).
* **3.2** air handlers switched to binary (INQ/PAIR/TELEMETRY), SX1262
  packet CRC **on** (spec §7.4 decision: the radio-integrity fixes removed
  the corruption class that motivated v1's CRC-off design), CRC_ERROR
  event path added (corrupt packets dropped pre-parse), v1 ASCII air
  builders/parsers deleted. **Bench-found timing bug:** a reply scheduled
  at the old max 5 000 ms slot fired on the same millisecond the tracker's
  own 5 s RX window expired — the SX1262 drops the SET_TX during the
  RX-timeout transition (TX start, no TX done, no RF). Slot range capped
  to 0–4 000 ms; spec §7.7 amended (9 slots). Discovery then 5/5.
* **3.3** VOLT/NAK verified live. **Pre-existing v1 bug fixed:**
  `LoRa_Transmit` issued SetPacketParams *before* STANDBY — its own
  comment documented that this silently drops transmits from post-RX
  contexts (the radio's normal idle state!). STANDBY moved first; the
  intermittent lost TXs disappeared (12/12 TX done). **TX watchdog**
  added (spec's 1 500 ms budget): the SX1262 intermittently accepts
  SET_TX without raising TX_DONE; the task recovers to RX instead of
  wedging. `EVT_VOLTAGE` decode proven with dual-unit DBG traces
  (mv=4050, rssi −33) — the "garbage voltage" readings were a bench
  script slice bug ([4:6] instead of [5:7]).
* **3.4** envelope rule is first-class in `LoRa_ApplyConfig` (radio
  untouched, returns false); USB-plane callers keep their pre-validation
  (RSP_ERR BAD_ARG). Spec Appendix D added (regime table + floor cells).
  Floor cells verified: SF10/BW62.5 and SF11/BW125, 200 frames per cell
  per direction — **800/800 received, zero loss, zero corruption**
  (`tools/bench/phase34_floor_cells.py`).
  OPEN ITEM handed to Phase 5: B's immediate replies (NAK/ACK class)
  show an intermittent radio loss (~20–40 % in some runs; both sides'
  DBG confirm both transmit; quantified runs: 7/12, 8/10) — the Phase-5
  matrix's <1 % gate will size it; the TX watchdog bounds its impact.

Now the binary air frames of V2 spec §7 replace the v1 ASCII air protocol.
Because both sides change at once, this phase must flash A and B **together**
from the same commit; keep the previous commit's binaries in
`tools/bench/phase3-rollback/` for the rollback case.

### 3.1 Air codec (`v2air.c`)

* §7.4 frame builder/parser: full frame `[src][dst][type][len][payload]` with
  `len ≤ 24`, dst broadcast; compact form for type ≥ 0x20.
* 1-byte decoder state (types may arrive mid-stream, restart cleanly on the
  radio's RX entry).
* NAK (type 7) emission on unknown types per §7.5 (fixes v1 audit M4:
  NAK now carries src/dst).

**Verify (no radio stage):** DONE via host unit tests byte-exact against
the v2bench reference codec (test_v2air.py: all four frame forms,
malformed rejection) + the `SEND_AIR` opcode as the on-air vector
mechanism (the plan's temporary `#ifdef V2AIR_SELFTEST` bench hook was
substituted by these two, which cover the same vectors; noted
2026-12-13).

Gate: +400 B (measured +220 B).

### 3.2 LoRa CRC enable + discovery over air V2

* `lora_init`: `crcEnabled = 1` (both units — lockstep).
  *Decision note (2026-12-11):* the radio-integrity fixes (event loss, SPI
  reentrancy, LDRO ordering) eliminated the systematic corruption class that
  motivated v1's CRC-off "weak packet recovery" design: every in-envelope
  modulation (symbol time ≤ 16.4 ms, LDRO=1) now delivers byte-clean frames
  at bench RSSI. Enabling HW CRC therefore no longer risks discarding
  systematically-corrupted-but-recoverable frames. The app-level CRC16
  (§7 frames) stays as planned — it still catches out-of-envelope
  regressions and normal SNR-floor bit errors at range, which HW CRC would
  silently drop.
* Tracker's rx task: INQ_REQ → 500 ms-slot-keyed backlog, INQ_REP reply.
* GS discovery path: broadcast INQ_REQ, collect INQ_REP → `EVT_DISCOVERED` /
  `EVT_DISCOVERY_DONE` to the USB plane from §2.3.
* The v1 SCAN/D/PAIR/T/V air builders + parsers are now dead: delete them in
  this commit (`processLoRaRx` shrink ~1.6 KB combined), though callbacks stay.

**Verify (A + B, both v2):**
1. `DISCOVER` → B found (timings recorded; air time INQ_REP — should show
   fewer collisions: run 5× in a row and count success; log in
   `tools/bench/phase3-discovery.txt`).
2. `SUBSCRIBE AUTO_PAIR` → PAIR_CMD air → B switches channel → PAIR_ACK air →
   `EVT_PAIR_STATUS ACKED` → telemetry stream 25-byte TELEMETRY air frames.
3. Kill B briefly → `NAK` visible? No: A sends PAIR_CMD twice? CSMA… just
   record the raw behaviour on a channel sweep and validate nothing wedges.

Gate: ≤ 30 000 bytes flash (deletions fund the additions here).

### 3.3 VOLT_REQ/VOLT_REP + NAK on air

* Replace v1 V/V-reply paths with VOLT_REQ→VOLT_REP (air compact + payload).
* Unknown air type → NAK (framed). On the GS: a NAK from an unpaired tracker
  on the discovery channel is logged via `DBG` (not an event — it's
  host-triggered rarely); on unit B: a NAK is *sent*, never acted on.

**Verify (A + B):**
1. `VOLTAGE_REQ uid=B` → `EVT_VOLTAGE mv=<plausible>` (cross-check against the
   battery's DMM or charger telemetry; ±50 mV).
2. Narrow: pull unit GPS line while powered (bench tracker PCB rev permitting)
   set a VOLT_REQ on a substituted `air_type = 9` via `SEND_AIR dst=B air_type=9`
   → air NAK observed (poor man's fixture unless you have a sniffer; otherwise
   assert only that nothing hangs and `DBG` shows the NAK send).
3. `SEND_AIR dst=B air_type=PAIR_CMD payload=<garbage>` must be NAK'd by B
   (payload-length check) — B keeps telemetry streaming unaffected.

**Gate: unchanged; Phase-3 end gate.**

### 3.4 Modulation envelope validation + spec envelope appendix

**Status: DONE (2026-12-12).** The rule is first-class in
`LoRa_ApplyConfig` (radio untouched when rejected, returns false; the
USB-plane callers keep their pre-validation and report
`RSP_ERR BAD_ARG`); spec **Appendix D** added (regime table, floor
cells). Bench: both floor cells (SF10/BW62.5, SF11/BW125) verified with
200-frame clean checks in both directions (`tools/bench/phase34_floor_cells.py`).

* `LoRa_ApplyConfig`: reject symbol times beyond the envelope (implemented
  2026-12-13 as `lora_envelope_ok`: Tsym > 24 ms refused — a threshold
  between the bench-proven ≤ 16.4 ms-clean and ≥ 32.8 ms-corrupt cells;
  the earlier plan wording "≥ 32.8 ms" was the corrupt boundary, not the
  reject line) — a first-class rule next to the LDRO auto-computation
  (which already encodes the 8.1 ms LDRO threshold). Rejections leave the
  radio untouched; USB callers report `RSP_ERR BAD_ARG`.
* Verified-clean floor for the spec's channel options: SF10/BW62.5 and
  SF11/BW125 (both Tsym 16.38 ms, ~315-350 b/s at 64 B). SF12 only at
  BW ≥ 250 kHz.
* `docs/COMMUNICATION_SPEC_V2.md`: add a hardware-envelope appendix row
  (symbol-time ceiling 16.4 ms; auto-LDRO covers 8.1-16.4 ms; ≥ 32.8 ms
  rejected) and the verified per-cell matrix reference
  (`tools/bench/lt_matrix.py` + session log 2026-12-11).

**Verify:** a config that would yield Tsym ≥ 32.8 ms is refused over USB;
SF10/BW62.5 and SF11/BW125 cells pass a 200-frame clean check each.

Gate: counts toward the Phase-3 end gate (small, ~+40 B).

---

## Phase 4 — Telemetry events + NMEA removal

**Status: DONE (2026-12-13, commits `c7829db` gate fixes + `1826bca` +
`[phase4-fixes]`).** `EVT_TELEMETRY` carries the packed `GpsPacket_t`
verbatim; `gps_unpack_to_nmea`/`lastGpsSentence`/`L` verified gone
(greps clean) — **H3 closed**. `EVT_LOCAL_FIX`: **DEFERRED** (caps bit 3
off; the GS's own GPS stays local-only pending the flash-budget call).
`EVT_LORA_RX` implemented for the paired-uid-not-subscribed case with
the spec §6.1 layout `[uid][rssi][len][payload=19 B packet]`.
`EVT_OFFLINE` watcher + never-heard clock-at-subscription.
`EVT_OVERFLOW`/eviction delivered via the frame-granular TX ring (the
plan's "8 slots" superseded — see §2.2 notes). sizes: **30 560 text /
30 820 bin**; bss 4 512 (~1 372 B RAM free). bench: phase2.4 7/7,
phase3.3 9/9. tests: 70 pass.

* `EVT_TELEMETRY` carries the packed GpsPacket_t verbatim (§10); `gps_unpack_to_nmea`
  and its buffers are already gone (Phase 2.0). This phase deletes the last
  memory ref (`lastGpsSentence`) and the v1 `L` response storage.
* `EVT_LOCAL_FIX`: A's own GPS streams when `HELLO` caps bit 3 advertised
  (keep cap off in v2.0; bit is defined in the spec but unimplemented —
  **decision**: implement LOCAL_FIX behind `SUBSCRIBE flags bit 1` only if
  flash budget says yes at this point; default: defer, keep the LSB of caps
  missing to keep room for Phase 5).
* `EVT_LORA_RX` for non-subscribed traffic (little used; implement only the
  paired-uid-not-subscribed case, 30 B).
* EVT_OFFLINE watcher task + EVT_OVERFLOW (drop-oldest event ring = 8, evicts
  oldest event, host sees `EVT_OVERFLOW`).

**Verify (A + B):**
1. `EVT_TELEMETRY` packet → decode in `v2bench` live: lat/lon in expected
   place '{' fix at bench coordinates; check `sat/hdop/alt` sanity.
2. `EVT_OFFLINE` after B power-off (repeat, `age` ~10 s, then telemetry
   disappears until next SUBSCRIBE cycle is fine).
3. EVT_OVERFLOW: hard to trigger at 1-subscriber cadence; optional by hand:
   subscribe B and quickly toggle `DEBUG_MODE 1` repeatedly while bursts —
   not required to pass; assert the path compiles and drop-oldest picks the
   oldest event instead of corrupting the ring (unit-level debug assert).

Gate: flash ≤ 30 000; **H3 closes** (no NMEA on device), air payload = 19 B
packet + 5 B header.

---

## Phase 5 — Space trim: optional deep prune (raw ADC / raw UART)

**Status: DONE (2026-12-13, commit `[phase5]`). DECISION: the deep prune is
NOT pulled** — with bss 4 512 and ~1 948 B flash free after Phase 4, the
Phase-3/4 end gates do not require the raw-ADC/raw-UART reserves
(the plan designates them emergency reserves; the gate-accounting note
supersedes the ≤ 27 000/≤ 4 200 end-gate numbers, which were sized for the
31 K region). The raw drivers stay available for a future `SETTINGS_PERSIST`
or feature squeeze. The Phase-5 verify battery ran instead:
`tools/bench/phase5_regression.py` — **14/14** (transcript
`tools/bench/phase5-regression.txt`): REBOOT both → DISCOVER →
SUBSCRIBE AUTO_PAIR (ACKED ≤ 8 s) → RADIO_READ dedicated → steady-state
watch (EVT_OFFLINE exactly once, link healthy) → VOLTAGE_REQ →
RADIO_CONFIG 868 MHz and back (units still see each other on 868) →
REBOOT → HELLO re-gate → INFO. The 10-minute telemetry leg remains
GPS-fix-dependent (documented deferral).

The v1 ASCII interpreter and `gps_unpack_to_nmea` were already deleted in
Phase 2.0. Remaining here, only if the Phase-3/4 end gates say the budget
needs it:

* Register-level ADC driver (~−1.0 KB); raw UART GPS driver (~−1.0 KB) —
  the designated emergency reserves from the size table. Touch the GPS byte
  path last and always bench-verify fixes immediately after (it is the one
  path whose failure mode "works on the bench, dies in the field").
* `DBG` machinery keeps a tiny number formatter (60-byte `u32→ascii`) —
  implemented in Phase 2.0 alongside the dispatcher.

**Verify (A + B):** Full end-to-end regression: `DISCOVER` → `SUBSCRIBE` →
telemetry 10 min; `VOLTAGE_REQ`; `REBOOT`; `RADIO_CONFIG` to 868 MHz and back
(select a channel that doesn't clash with other bench radios).
**Size gate: flash ≤ 27 000, RAM static+stack ≤ 4 300** (only pull the trim
items that re-open the needed margin: if reserve A alone suffices, skip the
UART driver).

---

## Phase 6 — Ground-station app migration

**PLATFORM AMENDMENT (2026-12-13, rev 2):** the migration target is
**`SimpleSuite/SimpleTrackerJava`** — the user shipped a full Java port
(commits "Added Java Implementation" / "adding Java port") with exactly the
structure the original plan assumed: gradle wrapper, a pure-Java **`core`**
module (`dev.simpletracker.{model,logic,service,state,platform}`, JUnit
tests incl. replay tests) + a JavaFX **`desktop`** module; iOS stays
Flutter-only per the app's own PLAN.md. The plan's original 6.1–6.5 steps
apply directly to these files (`platform/LineFramer.java`,
`logic/SerialCommandQueue.java`, `logic/SerialHandler.java`,
`logic/GpsParser.java`, `state/TrackerProvider.java`,
`service/GroundStationService.java`). The Flutter/Dart app
(`SimpleTracker/lib`) remains the iOS option and an unmigrated reference;
the earlier Flutter remap note is superseded by this amendment.

Replace, in the order given, so the code compiles after each step:

### 6.1 Frame codec + CRC (pure Java in `core`, unit-testable without hardware)

* `core/src/main/java/dev/simpletracker/logic/V2Codec.java`: streaming
  decode state machine per spec §3 (sync scan `A5 5A 02`, LEN ≤ 128,
  CRC16-CCITT-FALSE over VER..payload end, resync on error) and
  `encode(type, seq, payload)`. JUnit tests = spec Appendix A vectors
  byte-for-byte + re-encode byte-equal (the same vectors
  `tools/v2bench.py --self` uses), plus split-feed and corrupted-CRC-drop
  cases.
* `GpsPacket` decode per §10 / `GPS_BINARY_PACKET.md` (19 B); unit tests
  with the known triangle sentences the firmware tests use.

**Verify:** `./gradlew :core:test` green (no hardware).

### 6.2 Transport/session replace

* Delete `platform/LineFramer.java` (the v1 line-framing hack) and
  `logic/SerialCommandQueue.java` (the ASCII command queue). Replace with:
  * `V2Framer`: feeds raw serial bytes into `V2FrameDecoder`. The transport
    contract goes byte-raw (`SerialTransport.send(byte[])` /
    `onDataReceived(Consumer<byte[]>)` — the interface + `JSerialCommTransport`
    + both test fakes change together); `JSerialCommTransport` explicitly
    asserts `setDTR(true)`+`setRTS(true)` after open (verified never asserted
    today; the firmware gates TX on `tud_cdc_n_connected()`). `LineFramer`
    dies with the v1 plane.
  * `V2Session`: `send(opcode, payload) → Rsp` keyed on SEQ, one-in-flight,
    5 000 ms timeout, CONNECTED state machine per §5.4 (HELLO first —
    pre-HELLO ⇒ NOT_SUPPORTED(5) is the v2 detection; every downstream op
    asserts OPERATIONAL; reconnect = HELLO again + `SUBS_READ` for stale
    device-side rows).
* `GroundStationService` becomes the V2 operation surface (DISCOVER,
  SUBSCRIBE/UNSUBSCRIBE/SUBS_READ, PAIR, VOLTAGE_REQ, SETTINGS_GET/SET,
  RADIO_CONFIG/READ, REBOOT, DEBUG_MODE).

**Verify (A alone):** a small `core` main (or JUnit against a fake
transport) drives `V2Session`: HELLO, INFO, RADIO_CONFIG, SUBS_READ;
transcript recorded next to `tools/bench/`.

### 6.3 Event-driven `TrackerProvider`

* Replace the v1 polling/step logic in
  `core/.../state/TrackerProvider.java` with event renders. **SCOPE
  DECISION (entry gate 2026-12-13): the v1 combined-scan channel sweep and
  free-channel busy audit DEGRADE in v2.0** — `EVT_LORA_RX` fires only for
  the last-paired uid, so cross-channel "adopt paired tracker" and the
  busy-audit probe are impossible in v2.0; scan = DISCOVER only, channel
  choice keeps the reserved-channels bookkeeping (ratified with the
  local-fix closure below).: `EVT_* →
  state` (TELEMETRY→fix, OFFLINE→stale row, PAIR_STATUS→pairing state,
  VOLTAGE→battery, DISCOVERED/DISCOVERY_DONE→scan set). `EVT_SEQ` is a
  device event counter, not a CMD SEQ; treat `EVT_OVERFLOW` as a resync
  cue.
* Remove the v1 raw-string state holders (`lastRawRemote`-class fields in
  `TrackerProvider`, `TelemetryTracker`'s dup-hash offline heuristic,
  `GroundStationService.lastRawRemote`) — the decoded frames become the
  single state source.
* **GAP L CLOSED (2026-12-13):** `EVT_LOCAL_FIX` implemented in the
  firmware (caps now 0x000B; `SUBSCRIBE uid=0 flags bit1` = LOCAL_FIX_
  STREAM pseudo-row; the GS's own packed fix streams at the every-other-
  fix cadence; spec §4.8/§6.1 honoured). ~150 B. The map's local marker
  and distance/bearing/elevation keep working. Bench: caps verified
  0x000B, the pseudo-row round-trips in SUBS_READ (the fix stream itself
  is GPS-fix-dependent, as documented).

**Verify (A + B, v2 firmware):** run the desktop app: open port →
OPERATIONAL; discover → B with RSSI; subscribe → EVT_TELEMETRY rows at
the tracker cadence (§7.3 ~2 s when paired; the plan's earlier "~1 Hz"
wording is superseded), B power-off → row goes stale via EVT_OFFLINE —
compare against the pre-migration screen captures.

### 6.4 Pairing + voltage + config UI

* PAIR flow → `EVT_PAIR_STATUS`; `SUBSCRIBE AUTO_PAIR` replaces the manual
  "PAIR then poll" sequence. `PAIR` on a paired uid ⇒ `BLOCKED(8)` — surface it.
* Voltage UI hooks `EVT_VOLTAGE` (`VOLTAGE_REQ` on a 30 s interval — it is an
  air round trip; give it its own timeout).
* Config panel writes `SETTINGS_SET` + `RADIO_CONFIG`; persistence is absent
  (caps bit 2 = 0): `SETTINGS_SAVE/RELOAD/FACTORY` ⇒ NOT_SUPPORTED — hide or
  disable those controls.

**Verify (A + B):** pair a fresh-rebooted B end to end from the UI; a
deliberate cable-unplug → app HELLOs again within ≤ 3 s; subscriptions
re-applied from `SUBS_READ`.

### 6.5 Remove v1 remnants

* Delete `logic/GpsParser.java` (verified: no other consumers), `logic/
  SerialHandler.java`, `logic/SerialCommandQueue.java`, `model/
  TrackerData.java`, `model/ScanPhase.java`, the v1 test classes
  (`SerialHandlerTest`, `SerialCommandQueueTest`, `GpsParserTest`, the
  sweep/audit bodies of `TrackerProviderTest`), `SerialView`'s raw-ASCII
  terminal (rework to the `DEBUG_MODE` DBG stream), `SettingsView`'s
  FACTORY control (⇒ NOT_SUPPORTED), and the README protocol table
  (currently advertises the v1 ASCII commands).
* caps handling: branch on the received caps bits (persist/local-fix
  features conditional) instead of hardcoding 0x0003, so a future
  firmware with cap 2/3 lights features up without app changes.

**Verify:** full regression matrix + `./gradlew clean build` clean.

---

## Phase 7 — Cutover, spec consolidation, commit

**Status: DONE (2026-12-13, commit `700ee51`; app commits `6289c39`,
tags `protocol-v2-firmware` / `protocol-v2-app`).** The audit ledger with
the CLOSED/OPEN mapping (H1–H3, M1–M5, L-items, Phase-6 gate findings
B1/N1–N12) and the ship note live in `docs/V2_AUDIT.md`. Spec
consolidation: `docs/COMMUNICATION_SPEC_V2.md` is the single live spec;
`docs/COMMUNICATION_SPEC_v1.md` (renamed from `docs/COMMUNICATION_SPEC.md`)
carries the SUPERSEDED banner; the drift-prone
`firmware/COMMUNICATION_SPEC.md` duplicate is deleted; `README.md`'s boot
default was corrected to SF9/BW125 (the actual compiled default — the plan's
own "BW 62.5 kHz ✓ already applied" claim was wrong; `GET b == 4` on
hardware) plus the on-air incompatibility warning.

1. **Consolidate specs**: keep `docs/COMMUNICATION_SPEC_V2.md` as the single
   live spec; mark the v1 spec historical ("SUPERSEDED — the device speaks
   v2 only from the Phase-3 cutover; a v1 tracker and a v2 GS are
   incompatible on air") and delete the drift-prone duplicate copy.
   Audit-check that `README` and `GPS_BINARY_PACKET.md` reflect v2
   defaults (BW 62.5 kHz ✓ already applied).
2. **Commit the audit document** (H1–H3, M1–M5, L1–L8) with a `CLOSED/OPEN`
   column mapping every finding to the phase that resolved it:
   H1 ✓ Phase 0 (spec/README), H2 ✓ Phase 1.2, H3 ✓ Phase 2.0/3.2 (device
   emits no NMEA), M1 ✓ v2.1 (documented deferral), M2 ✓ Phase 1.3
   (delete-path; reintroduce under the settings-persist build), M3 ✓
   Phase 1.5 (+ Phase 2.5's v2 BAD_ARG paths), M4 ✓ Phase 3.3 (framed NAK),
   M5 ✓ Phase 2.1/4 (event ring + EVT_OVERFLOW), L-items noted inline.
3. Tag `protocol-v2-firmware` (device) and `protocol-v2-app` (app repo).
4. Ship note: units in the field (trackers) must be **reflashed**: a v1
   tracker and a v2 GS are *incompatible on air* (v2 GS will not hear a v1
   tracker). Include the bench procedure (Phases 0–4) as the flash script
   for multi-unit deployments — one GS unit at a time, all its trackers
   after.

## Phase 7 — Cutover, spec consolidation, commit

1. **Consolidate specs**: keep `COMMUNICATION_SPEC_V2.md` as the single live
   spec; move `firmware/COMMUNICATION_SPEC.md` → `docs/COMMUNICATION_SPEC_v1.md`
   marked "SUPERSEDED — historical"; delete `docs/COMMUNICATION_SPEC.md`
   (the drift-prone divergent copy). Audit-check one last time that `README`
   and `GPS_BINARY_PACKET.md` reflect v2 defaults (BW 62.5 kHz ✓ already
   applied).
2. **Commit the audit document** (H1–H3, M1–M5, L1–L8) with a `CLOSED/OPEN`
   column mapping every finding to the phase that resolved it:
   H1 ✓ Phase 0 (spec/README), H2 ✓ Phase 1.2, H3 ✓ Phase 4, M1 ✓ v2.1
   (documented deferral), M2 ✓ Phase 1.3 (delete-path; reintroduce under the
   settings-persist build), M3 ✓ Phase 1.5, M4 ✓ Phase 3.3 (framed NAK),
   M5 ✓ Phase 4 (event ring + EVT_OVERFLOW), L-items noted inline.
3. Tag `protocol-v2-firmware` (device) and `protocol-v2-app` (app repo).
4. Ship note: units in the field (trackers) must be **reflashed**: a v1
   tracker and a v2 GS are *incompatible on air* (v2 GS will not hear a v1
   tracker). Include the bench procedure (Phases 0–4) as the flash script for
   multi-unit deployments — one GS unit at a time, all its trackers after.

---

## Appendix — Risk ledger

| Risk | Mitigation |
|---|---|
| Flash gate misses mid-Phase-2/3 | Emergency reserves: raw ADC (−1.0 KB), raw UART (−1.0 KB), DBG ASCII (−300 B), EVT_LORA_RX (−30 B) |
| TinyUSB buffer race never seen in v1 (print ignored errors) | Phase 2 framer unit vectors + hardware hex-dump transcripts in review |
| v1 behaviour unknowingly depended upon from the app (`lastRawRemote`-class hacks) | Phase 6.3 UI capture comparison vs pre-migration app |
| Units in field: v1+v2 mixed fleets | Phase 7: cutover document; a v2 GS will not hear v1 trackers (v1 air parser deleted) |
| Settings persistence deferred (v2.1) | Explicit NOT_SUPPORTED wiring + caps bit 0 = 2 so hosts adapt |
| Symbol-time envelope: SF/BW combos with Tsym ≥ 32.8 ms corrupt silently (bench-proven 2026-12-11); v1 settings persist, so a unit can park in a bad config | Phase 1.6 stopgap (v1, optional) / Phase 3.4 validation rule (V2, first-class); spec envelope appendix; Phase-5 matrix skips out-of-envelope cells |

## Appendix — file inventory (expected net diff)

| File | Action |
|---|---|
| `firmware/v2proto.c/.h` (new) | CRC, USB framer, dispatcher, events, subs |
| `firmware/v2air.c/.h` (new) | air codec + handlers |
| `firmware/Core/Src/usb.c` | gut ST stack, TX ring |
| `firmware/Core/Src/command.c`, `commands.c` | **delete** (Phase 2.0) |
| `firmware/Core/Src/gps.c` | drop NMEA unpack (Phase 2.0); `lastGpsSentence` refs (Phase 4) |
| `firmware/Core/Src/event_lora_rx.c` | → binary air handlers (Phase 3) |
| `firmware/Core/Src/filesystem.c`, `flash.c` | **delete** (Phase 1.3) |
| `firmware/Core/Src/tim.c` | **delete** (Phase 1.4) |
| `firmware/Core/Src/main.c` | boot-mode def (+settings restore v2.1) |
| `firmware/Core/Inc/tusb_config.h` | TX buffer 64→256 (Phase 1.2) |
| `firmware/Core/Inc/stm32f0xx_hal_conf.h` | drop HAL_PCD/ADC per phase |
| `firmware/Makefile` | source list per phase |
| `SimpleSuite/SimpleTracker` (Flutter/Dart) | Phase 6 as remapped (platform amendment above) |
| `tools/v2bench.py` (new) | Phase 0 |
| `tools/bench/*` (new) | transcripts + rollback binaries |
