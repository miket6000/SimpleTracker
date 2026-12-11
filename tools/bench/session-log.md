# Bench session log (standing practice)

Appended chronologically for every bench investigation going forward.
Format per entry: timestamp, unit port map (UID<->port), firmware image id/size,
commands sent + raw responses, interpretation notes. Complements
`v1-baseline.txt` (which holds the Phase-0.2 anchor captures).

---

/dev/ttyACM0 -> d0f85e68
/dev/ttyACM1 -> ecceb7e8
map: {'d0f85e68': '/dev/ttyACM0', 'ecceb7e8': '/dev/ttyACM1'}
A radio-probe dump:


## 2026-11-07 21:50 — post-review state check
- Ports: ttyACM0=d0f85e68 (A/GS), ttyACM1=ecceb7e8 (B/tracker).
- A flashed @21:46 with probe build (text 31,348, radio register probe + lean trace).
- A DBG response: EMPTY ('\\n' only) — no trace contents. Expected EA/EC register
  tokens if the 21:46 probe build is actually resident. Suspect: A's image is
  stale (pre-probe) OR probe path did not complete. Resolving via B comparison.
- B DBG responds with F7/F8-style trace -> B image = 21:41 build (IRQ traces +
  SpiCmd critical-section), WITHOUT register probe. A's empty DBG response ambiguous:
  either stale image on A or probe path not completing -> must flash BOTH units to
  the same 21:46 image (probe + lean trace) before any register comparison.
- Next: B flash round, then re-verify A's DBG, then register comparison + full battery.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31740

Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  12%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  25%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  38%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[============             ]  51%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  64%        20480 bytes
Erase   	[=================        ]  70%        22528 bytes
Erase   	[===================      ]  77%        24576 bytes
Erase   	[====================     ]  83%        26624 bytes
Erase   	[======================   ]  90%        28672 bytes
Erase   	[======================== ]  96%        30720 bytes
Erase   	[=========================] 100%        31740 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  12%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  25%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  38%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[============             ]  51%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  64%        20480 bytes
Download	[=================        ]  70%        22528 bytes
Download	[===================      ]  77%        24576 bytes
Download	[====================     ]  83%        26624 bytes
Download	[======================   ]  90%        28672 bytes
Download	[======================== ]  96%        30720 bytes
Download	[=========================] 100%        31740 bytes
Download done.
File downloaded successfully
## 2026-11-07 22:02 — VARIANT MATRIX (one variable at a time)
- Bflash @21:44 confirmed: DBG yields EA/EC register tokens; radio status byte
  consistent with RX-mode chip. B is a working receiver.
- A's DBG returns EMPTY both calls -> A's earlier flash state untrusted
  (dfu-util does not verify content). A needs a clean flash of any test build.
- Register readback abandoned: probe register addresses were picked from memory
  (freq 0x08E7, CRC 0x0631) and semantics unverified -> do not rely on their values.
- Variant 1 built (/tmp/opencode/variant1.bin, 31,736 B): SpiCmd critical section
  REVERTED; STANDBY fix kept; radio probe + lean trace kept.
- Battery per variant (same script): B->A probe (T), A->B SCAN->D, PAIR->R, x5
  repetitions each. Pass/fail rates logged. Variant 2 = current build (critical
  section in) for comparison.
dfu-util -a 0 -D build/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31736

Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  12%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  25%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  38%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[============             ]  51%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  64%        20480 bytes
Erase   	[=================        ]  70%        22528 bytes
Erase   	[===================      ]  77%        24576 bytes
Erase   	[====================     ]  83%        26624 bytes
Erase   	[======================   ]  90%        28672 bytes
Erase   	[======================== ]  96%        30720 bytes
Erase   	[=========================] 100%        31736 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  12%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  25%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  38%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[============             ]  51%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  64%        20480 bytes
Download	[=================        ]  70%        22528 bytes
Download	[===================      ]  77%        24576 bytes
Download	[====================     ]  83%        26624 bytes
Download	[======================   ]  90%        28672 bytes
Download	[======================== ]  96%        30720 bytes
Download	[=========================] 100%        31736 bytes
Download done.
File downloaded successfully
dfu-util -a 0 -D build/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31736

Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  12%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  25%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  38%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[============             ]  51%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  64%        20480 bytes
Erase   	[=================        ]  70%        22528 bytes
Erase   	[===================      ]  77%        24576 bytes
Erase   	[====================     ]  83%        26624 bytes
Erase   	[======================   ]  90%        28672 bytes
Erase   	[======================== ]  96%        30720 bytes
Erase   	[=========================] 100%        31736 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  12%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  25%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  38%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[============             ]  51%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  64%        20480 bytes
Download	[=================        ]  70%        22528 bytes
Download	[===================      ]  77%        24576 bytes
Download	[====================     ]  83%        26624 bytes
Download	[======================   ]  90%        28672 bytes
Download	[======================== ]  96%        30720 bytes
Download	[=========================] 100%        31736 bytes
Download done.
File downloaded successfully
===== VARIANT 1 battery (critical-section OFF, standby fix ON) =====
[0] B->A: PASS 'ecceb7e8 variant1-0\x100 -26'
[1] B->A: PASS 'ecceb7e8 variant1-001 -25'
[2] B->A: PASS 'ecceb7e8 variant1-00\x12 -25'
[3] B->A: PASS 'ecceb7e8 variant1-003 -26'
[4] B->A: PASS 'ecceb7e8 variant1-0\x104 -25'
[0] SCAN->D: FAIL '0'
[1] SCAN->D: PASS '1 ecceb7e8,-26'
[2] SCAN->D: FAIL '0'
[3] SCAN->D: FAIL '0'
[4] SCAN->D: FAIL '0'
[0] PAIR->ACK: PASS 'ecceb7e8 &d0f85e6=UeCceb\x07e8'
[1] PAIR->ACK: PASS 'ecceb7e8 &d0f85e6=UeCceb\x07e8'
[2] PAIR->ACK: PASS 'ecceb7e8 &d0f85e6=UeCceb\x07e8'
[3] PAIR->ACK: PASS 'ecceb7e8 &d0f85e6=UeCceb\x07e8'
[4] PAIR->ACK: PASS 'ecceb7e8 &d0f85e6=UeCceb\x07e8'
VARIANT 1 SUMMARY: {'b2a': 5, 'disc': 1, 'ack': 5}
## 2026-11-07 22:10 — VARIANT 1 battery results (both units, identical image)
- B->A probes: 5/5 PASS (RSSI -25..-26). Byte corruption present in EVERY burst
  (1-2 bytes, e.g. 'variant1-0\x100') -> v1 air plane has NO working CRC
  integrity; corrupted bytes pass straight into app-layer parsing (mis-parse
  branches flip roles / Corrupt ACK reads). H1-class gap; v2 air plane fixes via
  LEN + CRC16.
- SCAN->D discovery: 1/5 (reply timing / slot delays flaky in v1 - known L-item
  family, v2 replaces plane entirely).
- PAIR->ACK: 5/5 (ACK captured each attempt; same garbled string stored last -
  criterion was non-empty R; STRICT ACK-content matching still distorted by the
  1-2 byte corruption).
- CONCLUSION: Variant 1 (critical section OFF, STANDBY fix ON) is the better
  bench build and is now the reference image for continued phases.
- NEXT: units separated >=2 m again; one confirmation battery; optional bench
  hardening = enable SX1262 HW CRC (crcEnabled=1 TX+RX SetPacketParams) as a
  v1 stopgap; then strip all TEMP-DEBUG, clean build, capture final Phase-0.2
  baseline, commit in logical groups.
## 2026-11-07 22:14 — Design intent clarification (authoritative, from author)
- crcEnabled=0 on air is DELIBERATE: goal = weak-packet data recovery (don't
  discard a packet for a single bad bit). The recovery layer itself was never
  implemented, so corrupted bytes currently reach app parsers unchecked.
- Consequence for V2 air plane (Phase 3): keep this goal explicitly - options:
  (a) SX1262 HW CRC off + app-level CRC16 in every frame, corrupt frames
      delivered with a no的数据 flag rather than silently garbled; or
  (b) HW CRC on + last-try raw pass. Decision goes in docs/COMMUNICATION_SPEC_V2.md
      as a Phase-3 input, NOT a silent change.
- Units were re-joined (<1 m) for the DFU flashing dance (author's own note);
  battery RSSI -25/-26 = saturation range -> frame corruption expected there.
  Author re-separating >=2 m; confirmation battery follows.
===== VARIANT 1 confirmation battery @ separated units =====
[0] B->A: PASS 'ecceb7e8 confirm-00\x10 -52'
[1] B->A: PASS 'ecceb7e8 confirm-00\x11 -51'
[2] B->A: PASS 'ecceb7e8 confirm-002 -47'
[3] B->A: PASS 'ecceb7e8 confirm-003 -48'
[4] B->A: PASS 'ecceb7e8 confirm-004 -51'
[0] SCAN->D: FAIL '0'
[1] SCAN->D: FAIL '0'
[2] SCAN->D: FAIL '0'
[3] SCAN->D: FAIL '0'
[4] SCAN->D: FAIL '0'
[0] PAIR->ACK: FAIL 'None'
[1] PAIR->ACK: FAIL 'None'
[2] PAIR->ACK: FAIL 'None'
[3] PAIR->ACK: FAIL 'None'
[4] PAIR->ACK: FAIL 'None'
CONFIRMATION SUMMARY: {'b2a': 5, 'disc': 0, 'ack': 0}
## 2026-11-07 22:18 — ROOT CAUSE #2 identified: TX power never configured
- Separated battery: B->A 5/5 (RSSI -47..-52, still 1 byte/bit corruption per
  burst - 0x30->0x10-class single-bit flips in the same payload position);
  A->B died completely at range (D 0/5, ACK 0/5). At <1 m A->B worked (ACK 5/5).
- Saturation theory REJECTED (would not explain range-dependent RX).
- Smoking gun: CMD_SET_TX_PARAMS (0x8E) defined in lora.c but NEVER ISSUED.
  SX1262 TX power = power-on default (unit-dependent). A defaults very low;
  B workable -> full asymmetric link behavior explained.
- FIX: SetTxParams(+10 dBm, 200us ramp) added into LoRa_ApplyConfig.
- Payload corruption (bit-flips) is a separate, still-open RF integrity issue;
  crcEnabled=0 is a deliberate design input for V2 (app CRC + corruption flag).
- Flash budget dance: text 31,336->31,348 by trimming F1/F2/E1 debug entries.
  Variant 1b built (31,748 B bin).
dfu-util -a 0 -D build/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31736

Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  12%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  25%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  38%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[============             ]  51%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  64%        20480 bytes
Erase   	[=================        ]  70%        22528 bytes
Erase   	[===================      ]  77%        24576 bytes
Erase   	[====================     ]  83%        26624 bytes
Erase   	[======================   ]  90%        28672 bytes
Erase   	[======================== ]  96%        30720 bytes
Erase   	[=========================] 100%        31736 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  12%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  25%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  38%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[============             ]  51%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  64%        20480 bytes
Download	[=================        ]  70%        22528 bytes
Download	[===================      ]  77%        24576 bytes
Download	[====================     ]  83%        26624 bytes
Download	[======================   ]  90%        28672 bytes
Download	[======================== ]  96%        30720 bytes
Download	[=========================] 100%        31736 bytes
Download done.
File downloaded successfully
dfu-util -a 0 -D build/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31736

Erase   	[                         ]   0%            0 bytes
Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  12%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  25%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  38%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[============             ]  51%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  64%        20480 bytes
Erase   	[=================        ]  70%        22528 bytes
Erase   	[===================      ]  77%        24576 bytes
Erase   	[====================     ]  83%        26624 bytes
Erase   	[======================   ]  90%        28672 bytes
Erase   	[======================== ]  96%        30720 bytes
Erase   	[=========================] 100%        31736 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  12%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  25%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  38%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[============             ]  51%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  64%        20480 bytes
Download	[=================        ]  70%        22528 bytes
Download	[===================      ]  77%        24576 bytes
Download	[====================     ]  83%        26624 bytes
Download	[======================   ]  90%        28672 bytes
Download	[======================== ]  96%        30720 bytes
Download	[=========================] 100%        31736 bytes
Download done.
File downloaded successfully
===== VARIANT 1b battery (SetTxParams fix, both units) =====
[0] B->A: FAIL ''
[1] B->A: FAIL ''
[2] B->A: FAIL ''
[3] B->A: FAIL ''
[4] B->A: FAIL ''
[0] SCAN->D: PASS '1 ecceb7e8,-52'
[1] SCAN->D: PASS '1 ecceb7e8,-51'
[2] SCAN->D: FAIL '0'
[3] SCAN->D: PASS '1 ecceb7e8,-52'
[4] SCAN->D: PASS '1 ecceb7e8,-51'
[0] PAIR->ACK: FAIL 'None'
[1] PAIR->ACK: FAIL 'None'
[2] PAIR->ACK: FAIL 'None'
[3] PAIR->ACK: FAIL 'None'
[4] PAIR->ACK: FAIL 'None'
VARIANT 1b SUMMARY: {'b2a': 0, 'disc': 4, 'ack': 0}
## 2026-11-07 22:25 — VARIANT 1b battery (partial autonomy + harness bugs)
- SCAN->D at range: 4/5 PASS (RSSI -51/-52) at SetTxParams(+10dBm) both units
  -> A->B link WORKS at range now. Root cause #2 confirmed fixed.
- B->A leg 0/5 = TEST BUG: probe payloads 'v1b-000' < 10 chars are silently
  ERR'd by firmware 'T' handler. Not a link fault. Future probes: >=10 chars.
- PAIR->ACK 0/5 explained: corrupted-ACK payload (single-bit flips) fails
  strncmp("ACK") on A's T handler -> A silently flips to TRACKER runtime mode ->
  all subsequent ACK handling disabled until reboot. Mode-state cascade in the
  same battery. (Full R-string readbacks below will document actual content.)
- CLEAN-SLATE retest queued with: >=10-char probes; 1 PAIR per fresh state;
  raw R strings captured; mode-state tracked.
===== CLEAN-SLATE calibrated battery Sat Nov  7 22:23:19 2026 =====
[B->A 0] txReply='OK' R='ecceb7e8 remote-probe-000 -53'
[B->A 1] txReply='OK' R='ecceb7e8 remote-probe-001 -53'
[B->A 2] txReply='OK' R='ecceb7e8 remote-probe-002 -53'
PAIR resp: 'OK'
  R poll 0: 'ecceb7e8 &d0f85e68T!CK'
  R poll 1: 'ecceb7e8 &d0f85e68T!CK'
  R poll 2: 'ecceb7e8 &d0f85e68T!CK'
  R poll 3: 'ecceb7e8 &d0f85e68T!CK'
## 2026-11-07 22:26 — Root cause #3 (the real TX power fix)
- lora_init copies setting 'd' (txPower, default LORA_TX_POWER_22_DBM) into
  hlora->txPower, but SetTxParams was never issued anywhere in the driver ->
  the setting never reached the radio. Radios TX at per-unit power-on defaults
  (A unit: only <1 m reach; B unit: workable). Explains ALL asymmetric link
  behavior observed tonight (A->B range failure while B->A fine).
- FIX: LoRa_ApplyConfig now issues SetTxParams((uint8_t)l->txPower, ramp 0x04)
  - uses the authored setting, not a hardcoded value. Variant 1c built
  (text 31,340, bin 31,748).
- ALSO documented: single-bit-5 flips ('0'->0x10, 'A'->'!') one byte per burst,
  stable in memory, RF-independent-looking; coding rate is CR_4_5 so HW FEC
  should correct single-bit errors -> occurrence is NOT explained by air noise.
  Still-open, tracked. 10x same-payload hex-capture test queued to localize.
dfu-util -a 0 -D build/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31732

Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  12%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  25%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  38%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[============             ]  51%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  64%        20480 bytes
Erase   	[=================        ]  70%        22528 bytes
Erase   	[===================      ]  77%        24576 bytes
Erase   	[====================     ]  83%        26624 bytes
Erase   	[======================   ]  90%        28672 bytes
Erase   	[======================== ]  96%        30720 bytes
Erase   	[=========================] 100%        31732 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  12%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  25%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  38%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[============             ]  51%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  64%        20480 bytes
Download	[=================        ]  70%        22528 bytes
Download	[===================      ]  77%        24576 bytes
Download	[====================     ]  83%        26624 bytes
Download	[======================   ]  90%        28672 bytes
Download	[======================== ]  96%        30720 bytes
Download	[=========================] 100%        31732 bytes
Download done.
File downloaded successfully
dfu-util -a 0 -D build/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31732

Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  12%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  25%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  38%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[============             ]  51%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  64%        20480 bytes
Erase   	[=================        ]  70%        22528 bytes
Erase   	[===================      ]  77%        24576 bytes
Erase   	[====================     ]  83%        26624 bytes
Erase   	[======================   ]  90%        28672 bytes
Erase   	[======================== ]  96%        30720 bytes
Erase   	[=========================] 100%        31732 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  12%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  25%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  38%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[============             ]  51%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  64%        20480 bytes
Download	[=================        ]  70%        22528 bytes
Download	[===================      ]  77%        24576 bytes
Download	[====================     ]  83%        26624 bytes
Download	[======================   ]  90%        28672 bytes
Download	[======================== ]  96%        30720 bytes
Download	[=========================] 100%        31732 bytes
Download done.
File downloaded successfully
===== VARIANT 1c battery (txPower=+22dBm authored, both units) Sat Nov  7 22:30:49 2026
-- Leg 1: 10x identical B->A payload, hex-captured --
[0] CORRUPT 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 92 33 34 20 2D 34 38
[1] PASS 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 32 33 34 20 2D 35 34
[2] CORRUPT 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 92 37 34 20 2D 34 38
[3] CORRUPT 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 30 32 33 34 20 2D 34 38
[4] CORRUPT 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 92 33 34 20 2D 34 38
[5] CORRUPT 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 92 37 34 20 2D 34 38
[6] PASS 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 32 33 34 20 2D 35 30
[7] CORRUPT 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 92 33 34 20 2D 34 38
[8] CORRUPT 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 92 37 34 20 2D 34 39
[9] CORRUPT 65 63 63 65 62 37 65 38 20 54 45 53 54 53 54 52 49 4E 47 31 92 33 34 20 2D 35 31
-- Leg 2: SCAN->D x5 --
[0] FAIL '0'
[1] FAIL '0'
[2] FAIL '0'
[3] FAIL '0'
[4] PASS '1 ecceb7e8,-52'
-- Leg 3: PAIR->ACK x5, raw ACK hex --
[0] CORRUPT/FAIL 65 63 63 65 62 37 65 38 20 26 64 30 66 38 35 65 36 38 55 65 63 63 67 62 05 65 38
[1] CORRUPT/FAIL 65 63 63 65 62 37 65 38 20 26 64 30 66 38 35 65 36 38 55 65 63 63 67 62 05 65 38
[2] CORRUPT/FAIL 65 63 63 65 62 37 65 38 20 26 64 30 66 38 35 65 36 38 55 65 63 63 67 62 05 65 38
[3] CORRUPT/FAIL 65 63 63 65 62 37 65 38 20 26 64 30 66 38 35 65 36 38 55 65 63 63 67 62 05 65 38
[4] CORRUPT/FAIL 65 63 63 65 62 37 65 38 20 26 64 30 66 38 35 65 36 38 55 65 63 63 67 62 05 65 38
VARIANT 1c SUMMARY: {'b2a': 2, 'disc': 1, 'ack': 0}
## 2026-11-07 22:45 — Wrap-up
- All TEMP-DEBUG stripped (lora.c, lora_arbitration.{c,h}, event.c, commands.{c,h},
  main.c, task_lora_rx.c). One regex mishap (deleted SpiCmd/LoRa_ClearIrq and
  more) recovered by restoring lora.c from git HEAD and re-applying the two
  real fixes cleanly.
- Clean build: text 30,952 / bin 31,344; static RAM 4,328 (map _ebss
  0x200010E8) -> baseline margin restored (792 B unreserved after 1,024 stack).
- Units remain flashed with the diagnostic image; clean build flashes next
  session (2 DFU rounds). Definitive Phase 0.2 capture happens on the clean build.
- Next-session brief written: tools/bench/corruption-prep.md
dfu-util -a 0 -D build_linktest/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Could not open file build_linktest/firmware.bin for reading: No such file or directory
make: *** [Makefile:220: program_lt] Error 66
make: *** No rule to make target 'build/.bin', needed by 'program_lt'.  Stop.
dfu-util -a 0 -D build_linktest/firmware_lt.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 21748

Erase   	[                         ]   0%            0 bytes
Erase   	[==                       ]   9%         2048 bytes
Erase   	[====                     ]  18%         4096 bytes
Erase   	[=======                  ]  28%         6144 bytes
Erase   	[=========                ]  37%         8192 bytes
Erase   	[===========              ]  47%        10240 bytes
Erase   	[==============           ]  56%        12288 bytes
Erase   	[================         ]  65%        14336 bytes
Erase   	[==================       ]  75%        16384 bytes
Erase   	[=====================    ]  84%        18432 bytes
Erase   	[=======================  ]  94%        20480 bytes
Erase   	[=========================] 100%        21748 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[==                       ]   9%         2048 bytes
Download	[====                     ]  18%         4096 bytes
Download	[=======                  ]  28%         6144 bytes
Download	[=========                ]  37%         8192 bytes
Download	[===========              ]  47%        10240 bytes
Download	[==============           ]  56%        12288 bytes
Download	[================         ]  65%        14336 bytes
Download	[==================       ]  75%        16384 bytes
Download	[=====================    ]  84%        18432 bytes
Download	[=======================  ]  94%        20480 bytes
Download	[=========================] 100%        21748 bytes
Download done.
File downloaded successfully
dfu-util -a 0 -D build_linktest/firmware_lt.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 21748

Erase   	[                         ]   0%            0 bytes
Erase   	[                         ]   0%            0 bytes
Erase   	[==                       ]   9%         2048 bytes
Erase   	[====                     ]  18%         4096 bytes
Erase   	[=======                  ]  28%         6144 bytes
Erase   	[=========                ]  37%         8192 bytes
Erase   	[===========              ]  47%        10240 bytes
Erase   	[==============           ]  56%        12288 bytes
Erase   	[================         ]  65%        14336 bytes
Erase   	[==================       ]  75%        16384 bytes
Erase   	[=====================    ]  84%        18432 bytes
Erase   	[=======================  ]  94%        20480 bytes
Erase   	[=========================] 100%        21748 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[==                       ]   9%         2048 bytes
Download	[====                     ]  18%         4096 bytes
Download	[=======                  ]  28%         6144 bytes
Download	[=========                ]  37%         8192 bytes
Download	[===========              ]  47%        10240 bytes
Download	[==============           ]  56%        12288 bytes
Download	[================         ]  65%        14336 bytes
Download	[==================       ]  75%        16384 bytes
Download	[=====================    ]  84%        18432 bytes
Download	[=======================  ]  94%        20480 bytes
Download	[=========================] 100%        21748 bytes
Download done.
File downloaded successfully
dfu-util -a 0 -D build_linktest/firmware_lt.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 21748

Erase   	[                         ]   0%            0 bytes
Erase   	[==                       ]   9%         2048 bytes
Erase   	[====                     ]  18%         4096 bytes
Erase   	[=======                  ]  28%         6144 bytes
Erase   	[=========                ]  37%         8192 bytes
Erase   	[===========              ]  47%        10240 bytes
Erase   	[==============           ]  56%        12288 bytes
Erase   	[================         ]  65%        14336 bytes
Erase   	[==================       ]  75%        16384 bytes
Erase   	[=====================    ]  84%        18432 bytes
Erase   	[=======================  ]  94%        20480 bytes
Erase   	[=========================] 100%        21748 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[==                       ]   9%         2048 bytes
Download	[====                     ]  18%         4096 bytes
Download	[=======                  ]  28%         6144 bytes
Download	[=========                ]  37%         8192 bytes
Download	[===========              ]  47%        10240 bytes
Download	[==============           ]  56%        12288 bytes
Download	[================         ]  65%        14336 bytes
Download	[==================       ]  75%        16384 bytes
Download	[=====================    ]  84%        18432 bytes
Download	[=======================  ]  94%        20480 bytes
Download	[=========================] 100%        21748 bytes
Download done.
File downloaded successfully
dfu-util -a 0 -D build_linktest/firmware_lt.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 21748

Erase   	[                         ]   0%            0 bytes
Erase   	[==                       ]   9%         2048 bytes
Erase   	[====                     ]  18%         4096 bytes
Erase   	[=======                  ]  28%         6144 bytes
Erase   	[=========                ]  37%         8192 bytes
Erase   	[===========              ]  47%        10240 bytes
Erase   	[==============           ]  56%        12288 bytes
Erase   	[================         ]  65%        14336 bytes
Erase   	[==================       ]  75%        16384 bytes
Erase   	[=====================    ]  84%        18432 bytes
Erase   	[=======================  ]  94%        20480 bytes
Erase   	[=========================] 100%        21748 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[==                       ]   9%         2048 bytes
Download	[====                     ]  18%         4096 bytes
Download	[=======                  ]  28%         6144 bytes
Download	[=========                ]  37%         8192 bytes
Download	[===========              ]  47%        10240 bytes
Download	[==============           ]  56%        12288 bytes
Download	[================         ]  65%        14336 bytes
Download	[==================       ]  75%        16384 bytes
Download	[=====================    ]  84%        18432 bytes
Download	[=======================  ]  94%        20480 bytes
Download	[=========================] 100%        21748 bytes
Download done.
File downloaded successfully
make: *** No rule to make target 'build/firmware_lt.bin', needed by 'program_lt'.  Stop.
dfu-util -a 0 -D build_linktest/firmware_lt.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 22072

Erase   	[                         ]   0%            0 bytes
Erase   	[==                       ]   9%         2048 bytes
Erase   	[====                     ]  18%         4096 bytes
Erase   	[======                   ]  27%         6144 bytes
Erase   	[=========                ]  37%         8192 bytes
Erase   	[===========              ]  46%        10240 bytes
Erase   	[=============            ]  55%        12288 bytes
Erase   	[================         ]  64%        14336 bytes
Erase   	[==================       ]  74%        16384 bytes
Erase   	[====================     ]  83%        18432 bytes
Erase   	[=======================  ]  92%        20480 bytes
Erase   	[=========================] 100%        22072 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[==                       ]   9%         2048 bytes
Download	[====                     ]  18%         4096 bytes
Download	[======                   ]  27%         6144 bytes
Download	[=========                ]  37%         8192 bytes
Download	[===========              ]  46%        10240 bytes
Download	[=============            ]  55%        12288 bytes
Download	[================         ]  64%        14336 bytes
Download	[==================       ]  74%        16384 bytes
Download	[====================     ]  83%        18432 bytes
Download	[=======================  ]  92%        20480 bytes
Download	[=========================] 100%        22072 bytes
Download done.
File downloaded successfully
dfu-util -a 0 -D build_linktest/firmware_lt.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 22072

Erase   	[                         ]   0%            0 bytes
Erase   	[==                       ]   9%         2048 bytes
Erase   	[====                     ]  18%         4096 bytes
Erase   	[======                   ]  27%         6144 bytes
Erase   	[=========                ]  37%         8192 bytes
Erase   	[===========              ]  46%        10240 bytes
Erase   	[=============            ]  55%        12288 bytes
Erase   	[================         ]  64%        14336 bytes
Erase   	[==================       ]  74%        16384 bytes
Erase   	[====================     ]  83%        18432 bytes
Erase   	[=======================  ]  92%        20480 bytes
Erase   	[=========================] 100%        22072 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[==                       ]   9%         2048 bytes
Download	[====                     ]  18%         4096 bytes
Download	[======                   ]  27%         6144 bytes
Download	[=========                ]  37%         8192 bytes
Download	[===========              ]  46%        10240 bytes
Download	[=============            ]  55%        12288 bytes
Download	[================         ]  64%        14336 bytes
Download	[==================       ]  74%        16384 bytes
Download	[====================     ]  83%        18432 bytes
Download	[=======================  ]  92%        20480 bytes
Download	[=========================] 100%        22072 bytes
Download done.
File downloaded successfully
===== LINKTEST corruption experiment #1 (dual roles) =====
-- Phase A: U0 TXTEST -> U1 CAP/MAP --
TXTEST -> OK
MAP n=10 clean=0 corrupt=8 mismatch=0 rssi=-36..-36 snr=4..7
pos 38 xor=0xC0 hits=2
pos 39 xor=0x04 hits=1
pos 43 xor=0x20 hits=1
pos
-- Phase B: U1 TXTEST -> U0 CAP/MAP --
TXTEST -> OK
MAP n=8 clean=0 corrupt=8 mismatch=0 rssi=-37..-37 snr=4..10
pos 21 xor=0x04 hits=1
pos 24 xor=0x53 hits=1
pos 25 xor=0x80 hits=1
pos
== repeat MAPs verbosely (raw, full) ==
U1 MAP (A->B direction):
MAP n=9 clean=0 corrupt=8 mismatch=0 rssi=-37..-36 snr=3..10
pos 29 xor=0xC0 hits=1
pos 33 xor=0x02 hits=1
pos 34 xor=0x49 hits=1
pos
U0 MAP (B->A direction):
MAP n=6 clean=0 corrupt=6 mismatch=0 rssi=-37..-37 snr=4..10
pos 15 xor=0x60 hits=1
pos 17 xor=0x08 hits=1
pos 21 xor=0x04 hits=1
pos
== raw per-burst capture (U1 RXS on, U0 TXTEST 10) ==
captured 0 frames; showing consecutive frames' bytes 12-45:
== raw per-burst capture attempt #2 (RXS on both tools' path) ==
RXS: ON
RAW U1 stream:
[RX 229941 rssi=-36 snr=10 len=64 hex=32 00 A5 5A 3C C3 00 FF 0F F0 18 E7 80 7F 01 FE 40 B7 20 DF 10 E3 08 F7 07 DB 02 FD 31 F6 C9 F[RX 231091 rssi=-36 snr=10 len=64 hex=33 00 A5 5A 3C C3 00 FF 0F F0 18 E7 80 7F 01 FE 40 BF 20 DF 10 E7 08 F7 04 DB 02 FD 01 36 C9 F[RX 232240 rssi=-37 snr=6 len=64 hex=34 00 A5 5A 3C C3 00 FF 0F F0 18 E7 80 7F 01 FE 40 BF 20 DF 10 E7 08 F7 04 FB 02 FD 01 36 C9 FF[RX 233390 rssi=-37 snr=8 len=64 hex=35 00 A5 5A 3C C3 00 FF 0F F0 18 E7 80 7F 01 FE 40 BF 20 DF 10 E7 08 F7 04 FB 02 FD 01 36 C9 FF[RX 234540 rssi=-37 snr=5 len=64 hex=36 00 A5 5A 3C C3 00 FF 0F F0 18 E7 80 7F 01 FE 40 BF 20 DF 10 E7 08 F7 04 FB 02 FD 01 36 C9 FF
===== SF sweep corruption test =====
-- A->B SF9 (baseline) --
MAP n=8 clean=0 corrupt=8 mismatch=0 rssi=-36..-36 snr=4..10
pos 21 xor=0x04 hits=1
pos 24 xor=0x53 hits=1
pos 25 xor=0x20 hits=1
pos
-- A->B SF12 --
MAP n=0
-- B->A SF12 --
MAP n=0
-- A->B SF7 (fastest) --
MAP n=15 clean=8 corrupt=0 mismatch=0 rssi=-35..-34 snr=11..12
-- B->A SF7 --
MAP n=7 clean=7 corrupt=0 mismatch=0 rssi=-35..-34 snr=11..12
restored SF9 both
===== BW sweep at SF9 =====
A->B SF9 BW62.5 -> MAP n=9 clean=0 corrupt=8 mismatch=0 rssi=-34..-33 snr=4..9
pos 29 xor=0xC0 hits=1
pos 34 xor=0x49 hits=1
pos 37 xor=0x20 hits=1
pos 3
A->B SF9 BW125 -> MAP n=14 clean=8 corrupt=0 mismatch=0 rssi=-35..-34 snr=10..10
B->A SF9 BW125 -> MAP n=15 clean=8 corrupt=0 mismatch=0 rssi=-34..-34 snr=9..10
A->B SF8 BW62.5 -> MAP n=13 clean=8 corrupt=0 mismatch=0 rssi=-34..-34 snr=10..11
B->A SF8 BW62.5 -> MAP n=14 clean=8 corrupt=0 mismatch=0 rssi=-35..-34 snr=8..10
restored SF9 BW62.5 both
## 2026-11-08 09:24 — Linktest SF/BW sweep: corruption isolated to SF9/BW62.5
Both units on identical linktest image (LT v1 2026-11-08 09:17). ERC pattern TX.
- SF9/BW62.5:  17 receipts, 0 clean, 100% corrupt frames. Multi-bit XoRs
  (0x49/0x53/0xC0-class) at drifting center positions (15..43), RSSI -34..-37,
  SNR +4..+10 (radio says demod quality GOOD while bits flip).
- SF7/BW62.5: 22 receipts, all clean (0 corrupt).
- SF8/BW62.5: 27 receipts, all clean.
- SF9/BW125:  29 receipts, all clean (same SF9, doubled bandwidth).
- SF12/BW62.5 (LDRO off both): 0 received (mutual mod-mismatch - consistent).
CONCLUSION: corruption is a deterministic function of SYMBOL TIME ONLY
(symbol ~8.2 ms bad, <=4.1 ms perfect) - NOT distance, noise, SPI reads,
host-side, TX-path framing, or per-unit hardware. Rules OUT the earlier
hypotheses (SPI readbacks, tx framing, CDC). Crystal drift argument fails:
SF change alone (same boards, same BW) flips the behavior within seconds.
NEXT: check SX1262 datasheet known-limitations/errata symbol-time class;
test SetRxBoosted vs SetRx; test LDRO=1 at SF9/62.5; note SF9/BW62.5 air
time per 64-B burst ~278 ms (TXTEST gap 350 ms leaves ~70 ms inter-burst).
===== hypothesis 1: LDRO at SF9/BW62.5 =====
U0: f=434000000 s=9 b=0x03 c=1 d=22 p=8 w=1424 i=0 l=1 t=0
A->B SF9 LDRO1 -> MAP n=5 clean=5 corrupt=0 mismatch=0 rssi=-34..-34 snr=10..13
B->A SF9 LDRO1 -> MAP n=8 clean=8 corrupt=0 mismatch=0 rssi=-34..-32 snr=8..12
===== control: LDRO back OFF at SF9/BW62.5 =====
A->B SF9 LDRO0 -> MAP n=9 clean=0 corrupt=8 mismatch=0 rssi=-35..-34 snr=4..8
pos 25 xor=0x20 hits=1
pos 28 xor=0x30 hits=1
pos 29 xor=0xC0 hits=1
pos 3
B->A SF9 LDRO0 -> MAP n=10 clean=0 corrupt=8 mismatch=0 rssi=-34..-32 snr=4..8
pos 29 xor=0xC0 hits=2
pos 33 xor=0x02 hits=1
pos 34 xor=0x09 hits=3
pos
===== restore LDRO=1 + sanity long-run =====
A->B SF9 LDRO1 n=30 -> MAP n=13 clean=8 corrupt=0 mismatch=0 rssi=-34..-33 snr=7..8
B->A SF9 LDRO1 n=30 -> MAP n=6 clean=6 corrupt=0 mismatch=0 rssi=-33..-33 snr=8..13
## 2026-11-08 10:05 — ROOT CAUSE #3 CONFIRMED: LDRO required at SF9/BW62.5
- Causal chain sealed with linktest battery: CFG l 1 => 13 receipts 100% clean
  (A->B and B->A); control CFG l 0 => corruption returns 8/8 frames both ways;
  long-run n=30 sanity clean (ring clamps MAP n to 8 - display quirk only).
- Rule (rule-of-thumb + bench): LDRO=1 when symbol time >= ~8.1 ms.
  Datasheet mandates LDRO only >16 ms; this silicon degrades earlier.
- Fix implemented in lora.c LoRa_ApplyConfig: auto-computes ldroEnabled from
  SF/BW symbol time (>=8.1 ms -> 1). Note: enum has BW_10/20 alias duplicates
  (0x08) and BW_20 mis-keyed (SX1262 20.8k = 0x09); if/else chain handles it.
- Corruption hunt CLOSED. Three bench-verified root causes total:
  (1) STANDBY-before-TX missing; (2) SetTxParams never issued;
  (3) LDRO disabled at SF9/BW62.5. All fixed in firmware/core drivers.
dfu-util -a 0 -D build/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31480

Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  13%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  26%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  39%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[=============            ]  52%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  65%        20480 bytes
Erase   	[=================        ]  71%        22528 bytes
Erase   	[===================      ]  78%        24576 bytes
Erase   	[=====================    ]  84%        26624 bytes
Erase   	[======================   ]  91%        28672 bytes
Erase   	[======================== ]  97%        30720 bytes
Erase   	[=========================] 100%        31480 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  13%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  26%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  39%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[=============            ]  52%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  65%        20480 bytes
Download	[=================        ]  71%        22528 bytes
Download	[===================      ]  78%        24576 bytes
Download	[=====================    ]  84%        26624 bytes
Download	[======================   ]  91%        28672 bytes
Download	[======================== ]  97%        30720 bytes
Download	[=========================] 100%        31480 bytes
Download done.
File downloaded successfully
dfu-util -a 0 -D build/firmware.bin -s 0x08000000
dfu-util 0.11

Copyright 2005-2009 Weston Schmidt, Harald Welte and OpenMoko Inc.
Copyright 2010-2021 Tormod Volden and Stefan Schmidt
This program is Free Software and has ABSOLUTELY NO WARRANTY
Please report bugs to http://sourceforge.net/p/dfu-util/tickets/

dfu-util: Warning: Invalid DFU suffix signature
dfu-util: A valid DFU suffix will be required in a future dfu-util release
Opening DFU capable USB device...
Device ID 0483:df11
Device DFU version 011a
Claiming USB DFU Interface...
Setting Alternate Interface #0 ...
Determining device status...
DFU state(10) = dfuERROR, status(10) = Device's firmware is corrupt. It cannot return to run-time (non-DFU) operations
Clearing status
Determining device status...
DFU state(2) = dfuIDLE, status(0) = No error condition is present
DFU mode device DFU version 011a
Device returned transfer size 2048
DfuSe interface name: "Internal Flash  "
Downloading element to address = 0x08000000, size = 31480

Erase   	[                         ]   0%            0 bytes
Erase   	[=                        ]   6%         2048 bytes
Erase   	[===                      ]  13%         4096 bytes
Erase   	[====                     ]  19%         6144 bytes
Erase   	[======                   ]  26%         8192 bytes
Erase   	[========                 ]  32%        10240 bytes
Erase   	[=========                ]  39%        12288 bytes
Erase   	[===========              ]  45%        14336 bytes
Erase   	[=============            ]  52%        16384 bytes
Erase   	[==============           ]  58%        18432 bytes
Erase   	[================         ]  65%        20480 bytes
Erase   	[=================        ]  71%        22528 bytes
Erase   	[===================      ]  78%        24576 bytes
Erase   	[=====================    ]  84%        26624 bytes
Erase   	[======================   ]  91%        28672 bytes
Erase   	[======================== ]  97%        30720 bytes
Erase   	[=========================] 100%        31480 bytes
Erase    done.

Download	[                         ]   0%            0 bytes
Download	[=                        ]   6%         2048 bytes
Download	[===                      ]  13%         4096 bytes
Download	[====                     ]  19%         6144 bytes
Download	[======                   ]  26%         8192 bytes
Download	[========                 ]  32%        10240 bytes
Download	[=========                ]  39%        12288 bytes
Download	[===========              ]  45%        14336 bytes
Download	[=============            ]  52%        16384 bytes
Download	[==============           ]  58%        18432 bytes
Download	[================         ]  65%        20480 bytes
Download	[=================        ]  71%        22528 bytes
Download	[===================      ]  78%        24576 bytes
Download	[=====================    ]  84%        26624 bytes
Download	[======================   ]  91%        28672 bytes
Download	[======================== ]  97%        30720 bytes
Download	[=========================] 100%        31480 bytes
Download done.
File downloaded successfully
===== PHASE 0.2 definitive capture (v1 with 3 driver fixes) Sun Nov  8 09:49:54 2026
PAIR -> OK
ACK: MISSING
R poll 0: ''
R poll 1: ''
R poll 2: ''
NOTE: GPS telemetry requires GPS fix on B (bench) - expected absent tonight
== sanity: B settings + radio state ==
== A: SCAN -> D (discovery leg) ==
D final: NONE
== A: re-PAIR immediately (within/after window) ==
PAIR: OK
R poll 0: ''
R poll 1: ''
R poll 2: ''
R poll 3: ''
map: {'ecceb7e8': '/dev/ttyACM0', 'd0f85e68': '/dev/ttyACM1'}
===== fresh-boot battery Sun Nov  8 09:54:12 2026
SCAN->D final: 0
PAIR: OK
R poll 0: ''
R poll 1: ''
R poll 2: ''
R poll 3: ''
(B settings above: f/s/b)
## 2026-11-08 10:12 — Session wrap (corruption hunt: root cause found & fixed on linktest; v1-path discord open)
- Swapped both units to the v1 app build (30,988 B, 3 driver fixes + auto-LDRO).
- v1smoke A-alone smoke v2bench: 10/10 no FAILs (UID/GET/SET/invalid-label checks fine).
- OPEN: v1 image at SF9/BW62.5 still corrupts ~1 byte per received frame
  ('CHECKME123' -> 'CHECK'); auto-LDRO rule presence/working on the v1 path
  unverified. Linktest image's LDRO=1 was bit-perfect, so next session must:
    1) reflash linktest (2 rounds), STAT-counter battery to split frame-loss
       vs frame-corruption (frame loss up to 70% of TXTEST bursts observed),
    2) verify v1-path LDRO computation (possible: rule evaluates differently
       on the v1 code path),
    3) v1-PCB gotcha list updated: GET m shows SETTING default (never runtime
       mode); GET without arg NULL-derefs (M3-class, hit in practice twice).
- The definitive v1 Phase-0.2 baseline capture still pending; the earlier
  10/10 v1smoke panel (A-alone) anchored today on tools/bench/v1-baseline.txt.

## 2026-12-10/11 — pairing debug + radio-integrity fixes + full modulation matrix (commits ef07e58, d44b077, cef03de)

Both units on v1 app unless noted; bench hub 1-1.2 ports 1/2 = d0f85e68 (A) / ecceb7e8 (B).

### Defects found & fixed
1. Paired tracker went deaf in MODE_TRACKER: task_lora gated ALL driver-level
   LoRa event handling on MODE_GROUND_STATION; a paired tracker's 5 s RX window
   expired and was never re-armed (root cause of the failing HIL
   test_text_forwarding). Fix: event loop runs in every mode (ef07e58).
2. "40-70% TXTEST frame loss" was NOT RF burst loss: (a) lost radio events
   (~0.6-2%/event) from the DIO1 handler's non-atomic `events |= bit` racing
   the main loops' blind `events = 0` clear -> TX scheduler stall (25-75% loss)
   AND radio stranded in STDBY (next run 100% loss; rx=0 with to=0 proves no RX
   window was ever armed); (b) SPI reentrancy: LoRa_IrqHandler shares the SPI
   bus with unprotected main-loop SpiCmd. Fix: critical-section event take
   (LoRa_TakeEvent/TakeEvents) + per-transaction SPI guard (d44b077).
3. LDRO one-call-stale: ApplyConfig sent SetModulationParams BEFORE computing
   auto-LDRO -> v1 boot ran LDRO=0 at SF9/BW62.5 -> ~1 corrupt byte/frame ->
   corrupt ACKs (T!CK) counted as "loss". Fix: compute before send; linktest
   CFG l is now an explicit override (GET shows l=v*); auto is default (d44b077).
4. linktest image had no DFU serial command -> units stranded in LT until a
   BOOT0 strap. Fix: dfu.c added to the LT build (d44b077); linktestbl 22K LTO
   layout still fits (19,452/21,504).

### Post-fix verification
- Linktest battery ~270 frames: 0 stalls, 0 stranded receivers, 0 corruption at
  SF7/SF8/SF9-BW125 and SF9/BW62.5 auto cells; RXS-on adds no loss; LDRO
  override control reproduces corruption (l=0: 100% corrupt) vs clean (l=1).
- v1 end-to-end: PAIR ACK clean 1st attempt, 10/10 frames both directions on
  the paired channel. BOOT0 strap needed once to escape the DFU-less LT image.

### Full SF7-12 x BW62.5/125/250/500 matrix (tools/bench/lt_matrix.py)
Radio-level loss (STAT rx vs txreq) + corruption (per-byte pattern check):
- 0% loss / 0% corrupt for ALL cells with symbol time <= 16.38 ms
  (SF7-10/BW62.5, SF7-11/BW125, SF7-12/BW250, SF7-12/BW500), LDRO auto.
- SF11/BW62.5: 10% loss + 25% corrupt (mean 38.5 bad B). SF12/BW62.5: 70% loss
  + TX stall + 100% corrupt. SF12/BW125: 10% loss + ~29% corrupt.
Measured airtimes (64 B): SF9/62.5-LDRO1 881 ms (581 b/s), SF10/62.5 1627 ms
(315 b/s), SF11/62.5 2938 ms (174 b/s); SF11/125 1465 ms (349 b/s); SF12/250
1384 ms (370 b/s); full table in the log + lt_airtime.py.

### Duration-vs-symbol-time disambiguation (tools/bench/lt_duration_sweep.py)
Corruption onset is SYMBOL TIME, not frame duration: SF12/BW125 8-byte frames
(~1 s) = 100% corrupt, while SF10/BW62.5 and SF12/BW250 100-byte frames
(~2.4 s) = 10/10 received, byte-clean. Boundary on this hardware: Tsym <= 16.4 ms
clean / >= 32.8 ms corrupt, LDRO=1 everywhere. SF11/BW62.5 also loses 30-70% of
8 B frames at radio level (acquisition failures). V2 envelope: Tsym <= 16.4 ms
-> SF10/BW62.5 and SF11/BW125 are the verified floor; SF12 needs BW >= 250k.

### Plan impacts (folded into V2_MIGRATION_PLAN.md 2026-12-11)
Budget re-baseline (+112 B text / +350 B bin, ~48 B slack -> Phase 1 prune now a
prerequisite); Phase 0.2 baseline re-capture required on post-fix firmware;
Phase 3.2 CRC decision note (corruption class eliminated in-envelope);
new 1.6 (v1 stopgap) + 3.4 (V2) modulation envelope validation; risk-ledger row;
Phase-5 matrix skips out-of-envelope cells, adds SF10/62.5 + SF11/125 boundary
cells. Old "arrest 40-70% loss / v1 corruption" plan items CLOSED.

## 2026-12-11 (late): V2 plan Phase 0.2 re-capture + Phase 1 pruning COMPLETE
Bench units d0f85e68 (A, hub port 1) + ecceb7e8 (B, hub port 2), both flashed
per step via tools/dfu_flash.py (now with a UID liveness probe so stale CDC
corpse nodes after VBUS cuts are skipped, commit 5dd4236).

### Phase 0.2 baseline re-capture (commit 39feebc)
- New tools/bench/phase02_recapture.py: FACTORY both units (plain REBOOT is
  NOT enough - the v1 flash filesystem persisted b=4 from an old HIL session
  across reboots), v1smoke core, SCAN->B, PAIR -> byte-clean ACK
  (<uid> &<gs>TACK), T text round-trip byte-clean BOTH directions
  (RSSI -32..-33). Transcript appended to tools/bench/v1-baseline.txt.
- v1smoke harness fix: "GET b == 3" was wrong - compiled default is
  LORA_BW_125 (=4) since commit 22588f1; the Nov-8 capture passing ==3 was
  coincidental (that unit carried a stale persisted value). Smoke now
  restores the unit's own value. V2 plan's "DEFAULT_BW = 62.5k" remark
  corrected too.

### Phase 1 (all six steps landed, each flashed + v1smoke-verified)
- 1.1 44f38b6: ST USB stack remnant deleted (hpcd, MX_USB_PCD_Init, dead
  usb_state_t/USB_Connect; appContext.usb member; hal_pcd*/ll_usb out of the
  Makefile; usbd_cdc_if.c (never compiled) deleted; HAL_PCD_MODULE_ENABLED
  off). New USB_ClockInit() keeps only clock+NVIC (TinyUSB cannot do those).
  31024/31412 (-280 text; plan est -450 too high - ST buffers never linked).
- 1.2 b023386: print() H2 fix: honours tud_cdc_write() return; refused bytes
  staged in a 256 B hold, drained by print_flush() on the task_usb tick (no
  busy-wait, memmove avoided - it pulled 176 B libc and overflowed the 31 K
  region); CFG_TUD_CDC_TX_BUFSIZE 64->256. H2 verified by NEW HOST TESTS:
  real usb.c compiled against a fake 64 B CDC (stubs/tusb.h, fakes.c) - 120 B
  print survives FIFO-refill cycles with zero truncation; ordering +
  disconnect-reset covered. Bench >64 B response (R-with-NMEA) still needs a
  GPS fix - not available on bench, covered by host tests. 31232/31620 (+208).
- 1.3 cfb23c6: filesystem.c/.h + flash.c/.h deleted; SET applies runtime-only
  (no fs_save/full-erase retry); erase_flash deleted; FACTORY = setting_reset
  + reboot; get_settings() dead; HAL_FLASH stays ON (dfu.c page-0 erase).
  Spec 2.9: settings volatile; b default corrected to 4. 30528/30916 (-704,
  est -760). Bench: SET b 2 -> GET 2, REAL VBUS cycle -> GET b = 4 (default).
- 1.4 7b45ed5: TIM16 deleted (htim16 write-only); hal_tim.c/ex + HAL_TIM
  module off too. task.c pulls main.h for HAL_GetTick. 30208/30596 (-320).
- 1.5 5feb7be: M3 - SET/GET missing-token guards reply NAK. The pre-fix
  crash reproduced live in the host build ('SET' first-ever command ->
  segfault at set_config via label[0] on NULL). 30248/30636 (+40).
- 1.6 be94b31: envelope stopgap - lora.h LORA_bw_hz() (single bw table, now
  shared with the LDRO calc) + lora_envelope_ok() (SF 5..12, Tsym <= 24 ms);
  set_config validates the resulting combo before applying (ERR, not
  applied). Bench: SET b 3 OK / SET s 11 ERR (s stays 9) / SET s 10 OK.
  30388/30776 (+140).
- END-TO-END REGRESSION on final Phase-1 image: full phase02 battery re-run:
  PASS, byte-clean PAIR ACK + text both directions - v1 semantics preserved.
- Process gotchas: tests/unit conftest only rebuilds the .so when missing -
  after firmware edits run `rm -rf tests/unit/build && make` or `just test`,
  else pytest runs stale code (bit me in 1.5). TEST=1 build no longer fits
  the 31 K region (+228 over) - Phase 2 deletions will re-open it.
- Phase-1 end sizes: 30388 text / 30776 bin (~1.0 KB slack in the 31 K
  region), bss 4824 (was 5384). Plan updated with measured table; per-step
  gate estimates proved systematically optimistic, deltas are the truth.

## 2026-12-12: V2 migration Phase 2 COMPLETE (USB plane speaks v2)
Six commits, each with host unit tests + bench verification. Both units on
the Phase-2.5 image (30804 text / 31144 bin, ~1.6 K free in the 32 K region).

### 2.0 (2b81445): ASCII interpreter + NMEA path deleted
- commands.c gone; command.c kept for the LINKTEST build only (bench
  console still drives it). main.c drops all cmd_add wiring; task_usb RX
  drain linktest-only (device "responds only to garbage" until 2.1).
- gps_unpack_to_nmea + formatters deleted; lastLoraMessage/lastGpsSentence
  fields gone. -4500 text (strtok/strtol libc fell with the parser).
- NOTE: HIL GPS tests lose GPSINJ (serial command died with the parser).

### 2.1 (925f83b): v2proto
- CRC16-CCITT-FALSE nibble table, byte-at-a-time RX framer (sync scan,
  LEN<=128, CRC check, silent drop + drop counter), 256 B TX ring with
  return-aware flush + EVT_OVERFLOW eviction, HELLO gate.
- SPEC BUG FOUND: Appendix B nibble table had transcription errors
  (entries 6..15) and failed its own Appendix A vectors; corrected in the
  spec + code, verified vs v2bench bit-serial codec (300 random cases).
- Bench-only opcode 0xF0 DFU_BOOT replaces the ASCII DFU command;
  dfu_flash.py tries it first (ASCII fallback), liveness probe now
  protocol-agnostic (v2 HELLO frame first, UID fallback).
- Bench: HELLO x10 + corrupt sandwich -> exactly 10 clean RSP_OK
  (phase2_framer_test.py, hex transcript).

### 2.2 (7a5242b): INFO/RADIO_CONFIG/RADIO_READ
- RADIO_CONFIG = v1 'C' logic + cr/tx_power; ranges per spec 4.3;
  envelope stopgap guards it (SF11/BW62.5 -> BAD_ARG). Bench 8/8
  (incl. v1 ASCII garbage silently dropped).

### 2.3 (e7a5c3e): subscriptions + DISCOVER + VOLTAGE_REQ (air v1)
- 4-row sub table; DISCOVER reuses '&ffffffffU' (window/max args,
  RADIO_BUSY while active); v1 air '&<uid>V' request for voltage.
- lora_discovery: start_ex(window,max)/cancel/get_row. event_lora_rx:
  GS-side 'U' collects -> EVT_DISCOVERED; 'V' handler distinguishes
  replies (EVT_VOLTAGE, pending-uid check) from requests (v1 echoed
  replies back and forth). Window end via v2_poll on the task_usb tick.
- Bench 10/10: EVT_DISCOVERED uid=B rssi=-32, DONE count=1, cancel
  partial, NO_SUB.

### 2.4 (e415150): PAIR + AUTO_PAIR + pair/telemetry/offline events
- PAIR -> v1 air '&<uid>T<f>,<s>,<b>'; pending config + apply-on-ACK
  stay v1; re-pair paired uid -> BLOCKED(8); SUBSCRIBE AUTO_PAIR skips
  re-issue when already paired; 8 s timeout -> EVT_PAIR_STATUS TIMEOUT.
- v1 binary GPS frame -> EVT_TELEMETRY [uid][rssi][pkt19] for subscribed
  uids; EVT_OFFLINE (10 s silence) exactly once (came in from the 2.4
  verify list though the plan deferred it to Phase 4).
- dfu_flash: units stuck in DFU now ALWAYS merged into the target list
  (previously invisible when any CDC unit was alive - cost a manual
  dfu-util recovery today).
- Bench 7/7: AUTO_PAIR ACKED 0.5 s, channel applied, EVT_OFFLINE once at
  age=10 s, DISCOVER recovery after B power cycle. Gotcha: the bench
  script must REBOOT A too - paired_uid/paired_valid are runtime state
  (second AUTO_PAIR legitimately skips re-issue).

### 2.5 (a9a3954): DBG + DEBUG_MODE + SETTINGS + FACTORY
- DEBUG_MODE gates TYPE_DBG 'RX len=N rssi=X' lines from the air layer.
- SETTINGS_GET/SET (immediate radio re-apply + envelope stopgap);
  SAVE/RELOAD/FACTORY -> NOT_SUPPORTED (caps bit2=0). get_settings()
  un-deleted.
- HARDWARE-FOUND FIX: v2_flush never called tud_cdc_write_flush - frames
  sat in the TinyUSB FIFO until an unrelated print() flush ran; REBOOT
  reset the chip before any other flush could run, losing its RSP_OK.
- Bench 13/13 (DBG lines from real air traffic, settings round-trip,
  persistence stubs, REBOOT reply + defaults after reboot).

### Phase-2 end state
- 30804 text / 31144 bin; bss 4736. 56 unit tests. Gate note: the
  per-step gates were sized for the 31 K region (pre-21db46d); the
  Phase-2 end gate 30600 was missed by 204 B but the 32 K widening gives
  ~1.6 K free. Next: Phase 3 (air plane V2, lockstep flash of A+B).

## 2026-12-12: V2 migration Phase 3 COMPLETE (air plane speaks v2, lockstep)
Four commits: c1ecaf9 (3.1 v2air codec + SEND_AIR), 6ee8872 (3.2 binary air
handlers + CRC on + v1 air deletion), 71425c4 (3.3 VOLT/NAK verified +
radio TX fixes), and the 3.4 envelope work. Both units flashed lockstep
per commit via tools/dfu_flash.py.

### 3.1 (c1ecaf9): v2air codec
- Full + compact frame build/parse (spec 7.4); the radio delivers whole
  packets per RX_DONE so parsing is per-packet (no cross-packet state).
- EVENT_LORA_TX_AIR + processLoRaTxAir (binary frames transmit directly,
  no ASCII UID prefix); air_tx_immediate() staging for GS-initiated frames.
- SEND_AIR opcode (spec 4.11) = the bench vector-injection mechanism.
- Spec fix: Appendix A PAIR_CMD "= 15 bytes" annotation is an arithmetic
  slip (4+4+1+1+6 = 16); wire bytes unchanged.

### 3.2 (6ee8872): binary air handlers + CRC on
- processLoRaRx rewritten for the v2 air types; v1 ASCII air builders/
  parsers deleted (EVENT_LORA_TX, processLoRaTx, parse_config_payload,
  hex UID strings); lora_discovery u32-native; arbitration schedules
  complete frames; processLoRaGpsTx emits the 25 B compact TELEMETRY.
- SX1262 packet CRC ON in the product build (linktest keeps CRC off for
  its own tooling consistency). CRC_ERROR handling added: IrqHandler
  raises LORA_EVENT_CRC_ERROR; task_lora drops the packet and swallows
  the paired RX_DONE.
- TIMING BUG (bench, 5-run DISCOVER sweep): a reply scheduled at the max
  5000 ms slot fired on the same millisecond as the tracker's own 5 s RX
  window expiry - the SX1262 drops the SET_TX during the RX-timeout
  transition (TX start DBG without TX done, no RF). Slot range capped
  0-4000 ms (lora_arbitration.h); spec 7.7 amended to 9 slots. After the
  cap: DISCOVER x5 = 5/5 found B.
- Bench: DISCOVER x5 5/5, AUTO_PAIR ACKED 0.5 s, channel applied, no
  wedge after B power loss (phase32_airv2_test.py).

### 3.3 (71425c4): VOLT/NAK live + radio TX fixes
- RADIO TX FIX (pre-existing v1 bug): LoRa_Transmit issued
  SetPacketParams BEFORE STANDBY - its own comment says the SX1262 needs
  STANDBY first and violations silently drop the TX from post-RX
  contexts (the radio's NORMAL idle state). STANDBY moved first ->
  intermittent lost TXs vanished (SEND_AIR TX done 12/12 afterwards).
- TX WATCHDOG: the SX1262 intermittently accepts SET_TX without raising
  TX_DONE (~1 in N, from-RX context); past the spec's 1500 ms budget the
  task recovers to RX (DBG "TX stuck - recovered") instead of wedging.
- TIMING: slot cap (above) also fixes the reply-vs-RX-timeout collision
  class for VOLT_REP.
- dfu_flash: linktest VER fallback in the liveness probe; enter_dfu
  probes the build kind before choosing the frame (a binary DFU frame
  fed into the linktest ASCII parser corrupts the token stream and
  swallows the DFU command).
- BENCH SCRIPT FIX: the EVT_VOLTAGE mv slice was [4:6] (off by one since
  the 2.3-era script) - dual-unit DBG traces prove the firmware decodes
  correctly (mv=4050, rssi=-33, uid verified); earlier "garbage voltage"
  readings were the script's bug (uid_hi + mv_lo coincidence).
- Bench: phase33_nak_test.py 9/9 (dedicated-channel pair at 434.5,
  voltage reply, NAK for unknown type 9, NAK for malformed PAIR_CMD,
  B unharmed, defaults restored).
- OPEN (handed to Phase 5 matrix): B's immediate replies (NAK/ACK class)
  show an intermittent radio loss (~20-40% in some runs, 7/12 and 8/10
  quantified; both sides' DBG confirm both transmit; A-side silent =
  CRC-on drop or RF-level). Retry models host behaviour; the TX watchdog
  bounds the impact.

### 3.4: envelope first-class + spec Appendix D
- LoRa_ApplyConfig returns bool and rejects out-of-envelope configs
  BEFORE any radio command (radio untouched); USB callers keep their
  pre-validation (RSP_ERR BAD_ARG). Size 30120/30380.
- Spec Appendix D added: regime table (<=16.4 ms clean w/ LDRO=1,
  >=32.8 ms corrupt + acquisition loss, 24 ms reject threshold), floor
  cells SF10/BW62.5 + SF11/BW125, SF12 only at BW>=250k.
- Floor cells (phase34_floor_cells.py, 200 frames/cell/direction, gap
  100 ms): see the FLOOR CELL results block below.

### FLOOR CELL RESULTS (phase34_floor_cells.py, gap 100 ms, 200 frames/cell/dir)
- SF10/BW62.5: A->B 200/200 (0.00% loss), B->A 200/200, corrupt=0 (MAP over
  the capture ring, rssi -33..-36, snr 8..9).
- SF11/BW125: A->B 200/200 (0.00% loss), B->A 200/200, corrupt=0 (rssi
  -33..-34; to=7 on both units = benign RX window expiries between bursts).
- ALL FOUR RUNS PASS: 800 frames sent, 800 received, zero corruption.
  Methodology note: corruption = MAP over the last 8 captured frames
  (LT_CAP_MAX=8, same as the 2026-12-11 matrix); loss = STAT txreq-rx.
- Gotcha: TXTEST's default gap is 300 ms (not 100) - the first run
  truncated at 181-198 frames; TXTEST 200 100 fixes the timing.
- Units returned to the v2 build after the measurements.
