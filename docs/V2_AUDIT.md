# V2 migration audit — findings ledger (final, Phase 7)

Status as of 2026-12-13, end of Phase 7 (app follow-up commit `6289c39`
included: closes gate N7 residual + N11 contract doc). The H/M/L severity classes come from
the pre-migration v1 audit that seeded `firmware/V2_MIGRATION_PLAN.md`;
each row maps the finding to the phase and commit that resolved it, or
records the deliberate deferral. The Phase-6 exit-gate findings (B1, N1–N12,
the app-side review of the Java cutover) are appended with their own
dispositions.

## High (H)

| ID | Finding | Status | Resolved in |
|---|---|---|---|
| H1 | Spec/README drift: v1 spec copies disagreed on the compiled defaults (BW), and the main README described a default the firmware does not ship | **CLOSED** | Phase 7 (`700ee51`; note: the earlier Phase-0 fix `2eef381` actually *introduced* the wrong 62.5 kHz default into the README and spec copies). README default corrected to SF9/**BW 125 kHz** (the compiled default is `DEFAULT_BW = LORA_BW_125` since `22588f1`; the plan's earlier "62.5 kHz" remark was wrong — bench-proven via `GET b == 4` in the Phase-0.2 re-capture); v1 spec copies superseded (see *Spec consolidation* below) |
| H2 | `print()` USB truncation: v1 ignored `tud_cdc_write()` return values, silently dropping output beyond the 64 B buffer | **CLOSED** | Phase 1.2 (`b023386`): return-value-aware buffering + 256 B TinyUSB fifo; 4 host tests compile the real `usb.c` against a fake 64 B CDC |
| H3 | Device emitted NMEA over the air/USB in v1 — wasteful and the v2 design removes it | **CLOSED** | Phase 3.2/4 (v1 ASCII/NMEA unpack deleted in Phase 2.0 `2b81445`; `gps_unpack_to_nmea`/`lastGpsSentence` removal completed in `1826bca`): `gps_unpack_to_nmea`/`lastGpsSentence` deleted, greps clean; the device emits only the 19 B `GpsPacket_t` on air (`§7.4`) and as `EVT_TELEMETRY`/`EVT_LOCAL_FIX` (`§6.1`) |

## Medium (M)

| ID | Finding | Status | Resolved in |
|---|---|---|---|
| M1 | Firmware always boots ground-station mode; the stored `m` setting is ignored (`appContext.mode = setting('m')` commented out). **HAZARD NOTE:** the settings table advertises `DEFAULT_MODE = MODE_TRACKER` (setting.h), so blindly re-enabling that line in the v2.1 persistence build would boot units as *trackers* — the exact anti-charging hazard M1 exists to avoid; flipping M1 requires flipping the default or gating on persistence | **OPEN (documented deferral → v2.1)** | Deliberate: v2.0 ships without settings persistence (M2), so `m` cannot be restored. Remote LoRa commands still switch a unit to tracker mode (pair flow). Revisit together with the SETTINGS_PERSIST build — and note the Phase-6 gate N5: when persistence ships, the app's caps-bit-2 handling MUST become caps-driven |
| M2 | v1 flash filesystem (drift-prone, unverified writes) kept settings that could park a unit in a bad radio config | **CLOSED (delete-path)** | Phase 1.3 (`cfb23c6`): filesystem deleted, settings volatile from compiled defaults. `SETTINGS_SAVE`/`SETTINGS_RELOAD` return `NOT_SUPPORTED`, caps bit 2 = 0. Reintroduce under a future SETTINGS_PERSIST build with a minimal HAL_FLASH writer (skip the v1 format) |
| M3 | v1 `SET`/`GET` NULL/short-token guards: array-indexing NULL on malformed input | **CLOSED** | Phase 1.5 (`5feb7be`) for the v1 ASCII parser (+ Phase 2.5's v2 `BAD_ARG` paths); the v1 parser itself was deleted in Phase 2 |
| M4 | v1 NAKed unknown air types as ASCII noise (a GS NAKing noise would loop) | **CLOSED** | Phase 3.3 (`71425c4` + `e415150`): framed air `V2AIR_NAK` per §7.5, GS-mode units log only (no NAK loop) |
| M5 | Event delivery under a single shared buffer: lost/duplicated events under TX pressure | **CLOSED** | Phase 2 (ring/dispatcher `a9a3954`, 2.3 TX-path `e7a5c3e`) + Phase 4 gate fixes (`c7829db` frame-granular ring, EVT_OVERFLOW event-id byte, per-slot air TX staging): with bounded eviction, `EVT_OVERFLOW` carrying the event-id byte, staged per-slot air TX buffers |

## Low (L)

| ID | Finding | Status | Resolved in |
|---|---|---|---|
| L1 (gap L) | The GS's own GPS fix never reached the host, so the app's local map marker and distance/bearing/elevation degraded in v2 | **CLOSED (verified live)** | Firmware `5435582` (caps 0x000B; `SUBSCRIBE uid=0 flags bit1` = LOCAL_FIX_STREAM pseudo-row; `EVT_LOCAL_FIX` at the every-other-fix cadence) + app `d2b0cf7` (caps-gated subscribe, bare-`GpsFix` render, lone-local-fix telemetry model). Bench: device accepts the row (app transcript `phase64-app-cutover.txt`); originally closed on the byte-exact air-injection evidence because "the bench units emit no NMEA" — that diagnosis was WRONG: the SAM-M10Q units emit at their 9600 factory default while the firmware listened at 115200 (USART2 baud bug, fixed in `b02d415`). Since then verified with live 3D locks on both units (12 satellites; A streaming real local fixes every 2 s; B confirmed via A decoding B's over-air telemetry with real fixes at RSSI −30) — see `tools/bench/gps-dynamic-config.txt` |
| L2–L8 | Remaining app-side low-severity v1 observations (from the pre-migration app audit) | **SUPERSEDED** | The v1 application code was deleted wholesale in the Phase-6 cutover (v1 `GroundStationService`/`SerialHandler`/`SerialCommandQueue`/`TrackerData`/`GpsParser`/`LineFramer` and their tests); the findings applied to code that no longer exists. Any v2-era equivalents are captured below as the Phase-6 gate findings |

## Carried RF risk from Phase 3

| ID | Finding | Status | Disposition |
|---|---|---|---|
| RF1 | B's immediate replies (NAK/ACK class) showed an intermittent radio loss of ~20–40% in some Phase-3 runs, quantified at plan §Phase-3 and handed to Phase 5 for a "<1%" gate that was never explicitly measured | **OPEN (bounded; accepted for v2.0, re-measure in v2.1)** | The identified mechanisms were fixed after Phase 3: non-atomic IRQ events, SPI reentrancy, LDRO ordering (d44b077 campaign) and the single air-TX staging buffer aliasing (`c7829db`); the Phase-5 regression battery (14/14) and the Phase-6 bench legs (PAIR ACKED on demand, telemetry round-trips) exercise this path with zero observed losses since. Since the GPS baud fix (`b02d415`) the air path runs CONTINUOUSLY with live fixes (B transmits every other GPS sentence, ~2 s cadence, 12-satellite locks, adjacent units at RSSI −30): the 25–30 s bench windows and the steady-state regression window observed zero telemetry losses, which is the strongest post-fix evidence to date — though adjacent-unit bench geometry is RF-easy. No dedicated multi-minute loss-rate statistic has been captured with per-slot loss accounting — a soak (ideally with the units separated) remains the v2.1 ledger item |

## Phase-6 exit-gate findings (app cutover review)

Blocking B1 and non-blocking N1–N9 were found by the Phase-6 gates
(2026-12-13). Dispositions:

| Finding | Status | Resolved in |
|---|---|---|
| B1 — `EVT_LOCAL_FIX` never subscribed/rendered in the app (gap L not closed app-side) | **CLOSED** | App `d2b0cf7`; re-gate ACCEPT WITH NOTES |
| N1 — cumulative `drops()` caused permanent per-batch error-log spam | **CLOSED** | App `d2b0cf7` (delta-only) |
| N2 — `selectRemoteUID(null)` NPE wedged the state task; unguarded event render | **CLOSED** | App `d2b0cf7` |
| N3 — telemetry conflation across device-side rows | **CLOSED** | App `d2b0cf7` (render only for the selected/awaited uid) |
| N4 — no re-HELLO after a 5 s command timeout (spec §5.4) | **OPEN (defer)** | Recovery relies on transport disconnect detection; a wedged-but-alive port degrades to a silent session. Phase 7+/v2.1 item |
| N5 — caps bits captured but not branched (bit 2) | **OPEN (defer, with a hard note)** | Bit 3 IS branched (B1 fix). When settings persistence ships, SettingsView's FACTORY/persistence handling MUST become caps-driven — recorded as a v2.1 requirement |
| N6 — `debugMode()`/`pairDirect()`/`radioConfig()` unreachable from the UI; SerialView advertises DBG but nothing enables DEBUG_MODE | **OPEN (defer)** | Dead code, no behavioral harm. Phase 7+/v2.1 cleanup: wire DEBUG_MODE to SerialView or delete the dead ops |
| N7 — connect() exception path can leak an open port | **CLOSED** | App `d2b0cf7` (deterministic paths) + `6289c39` (the catch-all also marks disconnected + closes the port) |
| N8 — settings upload order can reject valid final s/b combinations (immediate-apply + per-set envelope validation) | **OPEN (defer)** | Visibly rejected (error log), not silently corrupted. v2.1: order s/b before f or apply-after-all |
| N9 — short EVT_TELEMETRY/EVT_LOCAL_FIX silently decoded as "no fix" | **CLOSED** | App `d2b0cf7` (24 B/19 B length guards) |
| N10 — `uidBytes` throws on sub-8-char input | **OPEN (defer)** | Unreachable today (all uids come from `%08x` formatters); guard when a user-typed uid path appears |
| N11 — session-executor contract hazard (`send()` blocks; sync calls from event listeners would deadlock) | **CLOSED** | App `6289c39`: the "never call from the session executor" contract is documented on `V2Session.send()`; wiring stays safe (events re-marshal to the provider executor) |
| N12 — Windows unplug path unproven (PORT_DISCONNECTED reliability) | **OPEN (defer)** | The once-latch fix is platform-agnostic; validate on a Windows host post-tags |
| P1 — unpair / persistent-pair semantics (spec §7.1 defers it to v2.1: what a pair means after a reboot of either side) | **OPEN (v2.1)** | Spec §7.1; the plan's Phase-2 edge-case note drives it (B reboots into tracker boot on the discovery channel → stale pair) |

## Spec consolidation (Phase 7.1)

- `docs/COMMUNICATION_SPEC_V2.md` is the single live spec.
- `docs/COMMUNICATION_SPEC_v1.md` (renamed from `docs/COMMUNICATION_SPEC.md`)
  carries a SUPERSEDED banner: device speaks v2 only from the Phase-3
  cutover; a v1 tracker and a v2 GS are incompatible on air; kept verbatim
  for the Phase-0/1 baseline transcripts.
- `firmware/COMMUNICATION_SPEC.md` (the drift-prone duplicate — it still
  claimed persistent settings and a stale BW default) is deleted.
- `firmware/GPS_BINARY_PACKET.md` banner added: implemented in v2; the v1
  raw-NMEA on-air format is superseded.
- `README.md` boot-default line corrected (SF9/BW125) and given the
  on-air incompatibility warning.

## Ship note (Phase 7.4)

- **Units in the field must be reflashed to matching protocol versions:**
  a v2 ground station will not hear a v1 tracker and vice versa (the v1
  ASCII air protocol was deleted in Phase 3; the SX1262 packet CRC is on
  for v2, so v1 frames fail the CRC check even before parsing).
- Multi-unit flash procedure (bench-proven, Phases 0–4): flash the GS unit
  first, verify `HELLO` caps `0x000B` over USB, then flash each tracker and
  pair from the GS one unit at a time. Use `tools/dfu_flash.py` (serial
  `DFU` → ROM DFU → hub power cycle); `--uid <serial>` targets one unit.
- The ground-station app ships v2-only as of the Phase-6 cutover
  (SimpleSuite `SimpleTrackerJava`); the Flutter app remains iOS-only and
  would need a v2 port before use against v2 firmware.
- Settings are volatile in v2.0 (no persistence; caps bit 2 = 0). A unit
  that reboots returns to 434 MHz/SF9/BW125 and GS mode.
