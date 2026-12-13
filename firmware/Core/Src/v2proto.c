/*
 * v2proto.c — USB-plane V2 binary protocol (migration plan Phase 2.1).
 * Companion to v2proto.h; wire format per docs/COMMUNICATION_SPEC_V2.md §3.
 */

#include "v2proto.h"
#include "v2air.h"
#include "usb.h"
#include "tusb.h"
#include "dfu.h"
#include "stm32f0xx_hal.h"
#include "setting.h"
#include "config.h"
#include "event.h"
#include "event_processors.h"
#include "lora_discovery.h"
#include <string.h>

/* ---------------------------------------------------------------------------
 * CRC16-CCITT-FALSE (spec Appendix B nibble table)
 * ------------------------------------------------------------------------ */

static const uint16_t crc_tab[16] = {
  0x0000, 0x1021, 0x2042, 0x3063, 0x4084, 0x50A5, 0x60C6, 0x70E7,
  0x8108, 0x9129, 0xA14A, 0xB16B, 0xC18C, 0xD1AD, 0xE1CE, 0xF1EF
};

uint16_t crc16_usb(const uint8_t *p, uint16_t n) {
  uint16_t crc = 0xFFFF;
  while (n--) {
    crc ^= (uint16_t)(*p++) << 8;
    uint8_t shift = 0;
    do {
      crc = (uint16_t)((crc << 4) ^ crc_tab[(crc >> 12) & 0x0F]);
    } while (++shift < 2);
  }
  return crc;
}

/* ---------------------------------------------------------------------------
 * RX framer: byte-at-a-time state machine, run-to-completion in the main loop
 * ------------------------------------------------------------------------ */

#define V2_MAX_PAYLOAD 128

enum {
  RX_SYNC1,   // scanning for 0xA5
  RX_SYNC2,   // 0x5A
  RX_VER,     // 0x02
  RX_TYPE,
  RX_SEQ,     // 2 bytes
  RX_LEN,     // 2 bytes
  RX_PAYLOAD,
  RX_CRC      // 2 bytes (little-endian)
};

typedef struct {
  uint8_t  state;
  uint8_t  type;
  uint16_t seq;
  uint16_t len;      // claimed payload length
  uint16_t got;      // payload bytes accumulated
  uint8_t  payload[V2_MAX_PAYLOAD];
  uint16_t crc;      // running CRC over VER..payload end
  uint8_t  crc_lo;   // first (low) CRC byte on the wire
  uint8_t  sub;      // sub-counter for multi-byte fields
  uint32_t drops;    // malformed frames seen (spec §2.1)
} V2Rx;

static V2Rx rx;

static bool helloed;   // HELLO gate (spec §4 preamble)
static bool debug_mode;
static bool v2_helloed(void);
void v2_set_helloed(void);

/* Subscription table (spec §4.8) */
static V2SubRow subs[V2_SUBS_MAX];

/* Pairing state (single dedicated channel, v1 model) */
static uint32_t paired_uid;

/* LOCAL_FIX stream (spec §4.8 flags bit 1): any subscription row with
 * bit 1 set turns the GS's own GPS stream on (spec §6.1: EVT_LOCAL_FIX
 * [pkt 19 B], emitted at the fix cadence). */
static bool local_fix_stream;
static uint32_t last_paired_uid;   // EVT_LORA_RX source (Phase 4)
static bool paired_valid;
static bool pair_in_flight;
static uint32_t pair_target_uid;
static uint32_t pair_started_ms;

/* DISCOVER bookkeeping: RSP_OK was queued, DONE event still owed */
static bool disc_report_pending;

/* Hex helpers for the v1-string air plane (UIDs travel as 8 ASCII chars). */

static void crc_byte(uint8_t b) {
  rx.crc ^= (uint16_t)b << 8;
  uint8_t shift = 0;
  do {
    rx.crc = (uint16_t)((rx.crc << 4) ^ crc_tab[(rx.crc >> 12) & 0x0F]);
  } while (++shift < 2);
}

static void rx_drop(void) {
  rx.drops++;
  rx.state = RX_SYNC1;
}

/* One byte through the framer. */
static void rx_byte(AppContext_t *ctx, uint8_t b) {
  switch (rx.state) {

  case RX_SYNC1:
    if (b == 0xA5) rx.state = RX_SYNC2;
    break;

  case RX_SYNC2:
    if (b == 0x5A) rx.state = RX_VER;
    else rx.state = RX_SYNC1;
    break;

  case RX_VER:
    if (b == 0x02) {
      rx.crc = 0xFFFF;   // CRC covers VER..payload end
      crc_byte(b);
      rx.state = RX_TYPE;
    } else {
      // not a v2 frame; this byte may itself be a sync start
      rx.state = RX_SYNC1;
      rx_byte(ctx, b);
    }
    break;

  case RX_TYPE:
    rx.type = b;
    crc_byte(b);
    rx.state = RX_SEQ;
    rx.sub = 0;
    break;

  case RX_SEQ:
    if (rx.sub == 0) rx.seq = b;
    else rx.seq |= (uint16_t)b << 8;
    crc_byte(b);
    if (++rx.sub == 2) {
      rx.state = RX_LEN;
      rx.sub = 0;
    }
    break;

  case RX_LEN:
    if (rx.sub == 0) rx.len = b;
    else rx.len |= (uint16_t)b << 8;
    crc_byte(b);
    if (++rx.sub == 2) {
      // LEN > MAX → claimed frame cannot be sane; drop and resync
      if (rx.len > V2_MAX_PAYLOAD) {
        rx_drop();
        return;
      }
      rx.got = 0;
      rx.sub = 0;   // RX_CRC reuses the sub-counter for its two bytes
      rx.state = (rx.len == 0) ? RX_CRC : RX_PAYLOAD;
    }
    break;

  case RX_PAYLOAD:
    rx.payload[rx.got++] = b;
    crc_byte(b);
    if (rx.got == rx.len) rx.state = RX_CRC;
    break;

  case RX_CRC:
    if (rx.sub == 0) {
      rx.crc_lo = b;
      rx.sub = 1;
    } else {
      uint16_t want = (uint16_t)rx.crc_lo | ((uint16_t)b << 8);
      if (want == rx.crc) {
        v2_dispatch(ctx, rx.type, rx.seq, rx.payload, rx.len);
      } else {
        rx_drop();   // bad CRC → drop silently, count (spec §2.1)
      }
      rx.state = RX_SYNC1;
    }
    break;
  }
}

void v2_usb_rx(AppContext_t *ctx, const uint8_t *data, uint32_t len) {
  for (uint32_t i = 0; i < len; i++) rx_byte(ctx, data[i]);
}

/* ---------------------------------------------------------------------------
 * TX: frame builders + byte ring with return-aware flush (spec §2.2)
 * ------------------------------------------------------------------------ */

#define V2_RING_SIZE 256

/* Phase 4 (gate review fix): frame-granular TX queue.
 *
 * The queue only ever contains COMPLETE frames - a frame the CDC FIFO
 * cannot fully accept has its un-accepted remainder moved to `tail` (and
 * its accepted bytes are gone from our responsibility: the FIFO is a byte
 * stream, so a frame split across FIFO writes reassembles correctly on
 * the host). This keeps the ring frame-aligned at offset 0 at all times,
 * which makes eviction sound: the oldest frame's TYPE/LEN are read at
 * their true offsets, only whole frames are ever dropped, and only frames
 * whose bytes have NOT been handed to the FIFO can be evicted. (The
 * previous design compacted a partially flushed remainder to the ring
 * front mid-frame - eviction then read garbage and could corrupt the USB
 * stream exactly in the host-backpressure scenario EVT_OVERFLOW exists
 * for.) */
typedef struct {
  uint8_t  buf[V2_RING_SIZE];
  uint16_t len;      // queued bytes (always frame-aligned)
  uint16_t evt_seq;  // device event counter (EVT/DBG), wraps
  uint16_t dropped_events;  // events evicted since last EVT_OVERFLOW

  uint8_t  tail[V2_MAX_PAYLOAD + 10];  // mid-flush frame remainder
  uint16_t tail_len;      // bytes in tail (0 = none)
  uint16_t tail_flushed;  // bytes of tail handed to the CDC FIFO
} V2Tx;

static V2Tx tx;

/* Oldest queued frame's total length (ring is frame-aligned at 0). */
static uint16_t ring_front_len(void) {
  return (uint16_t)(10 + (uint16_t)(tx.buf[6] | (tx.buf[7] << 8)));
}

/* Build one frame into out. Returns total frame length (8+payload+2). */
static uint16_t build_frame(uint8_t type, uint16_t seq,
                            const uint8_t *payload, uint16_t plen,
                            uint8_t *out) {
  uint8_t body[6] = {
    0x02, type,
    (uint8_t)(seq & 0xFF), (uint8_t)(seq >> 8),
    (uint8_t)(plen & 0xFF), (uint8_t)(plen >> 8)
  };
  memcpy(out, "\xA5\x5A", 2);
  memcpy(&out[2], body, 6);
  if (plen) memcpy(&out[8], payload, plen);
  uint16_t crc = crc16_usb(&out[2], (uint16_t)(6 + plen));
  out[8 + plen] = (uint8_t)(crc & 0xFF);
  out[9 + plen] = (uint8_t)(crc >> 8);
  return (uint16_t)(10 + plen);
}

/* Evict the oldest QUEUED frame. Frames already handed to the CDC FIFO
 * (the tail) are never evictable; the ring stays frame-aligned after
 * eviction. allow_response: an incoming EVENT may evict the oldest
 * RESPONSE when no queued event exists (documented deviation from spec
 * §2.2 - an RSP_OK carries no data and the host's 5 s timeout re-syncs,
 * while silently dropping an EVT would lose unrepeatable data). */
static bool evict_oldest(bool allow_response) {
  if (tx.len == 0) return false;
  uint16_t flen = ring_front_len();
  if (flen > tx.len) {
    // defensive: ring alignment broken - drop everything rather than
    // underflow (tx.len is unsigned)
    tx.len = 0;
    return true;
  }
  if (tx.buf[3] != V2_TYPE_EVT && !allow_response) return false;
  // shift the rest to the front (whole frames: frame alignment kept)
  for (uint16_t i = flen; i < tx.len; i++) tx.buf[i - flen] = tx.buf[i];
  tx.len -= flen;
  return true;
}

/* Enqueue a frame; evicts oldest queued events (reporting EVT_OVERFLOW)
 * if needed. Returns true if queued. Never evicts the mid-flush tail. */
static bool enqueue_frame(const uint8_t *frame, uint16_t flen) {
  // Evict until the new frame fits. Bounded: the ring holds at most
  // V2_RING_SIZE/10 frames, so 32 evictions always settle it. (The
  // EVT_OVERFLOW report is queued AFTER the eviction phase - queueing it
  // inside the loop made tx.len GROW when the evicted frame was smaller
  // than the 14 B report: unbounded loop, buffer overflow, and the
  // randomised host-suite crashes/hang caught on 2026-12-13.)
  for (uint8_t guard = 0; guard < 32 && tx.len + flen > V2_RING_SIZE;
       guard++) {
    if (!evict_oldest(frame[3] == V2_TYPE_EVT)) {
      break;   // nothing queued is evictable; the tail is the last resort
    }
    tx.dropped_events++;   // one frame dropped per eviction (see spec note)
  }
  // last resort: with an incoming EVENT, a partially flushed tail frame is
  // discarded (the host decoder resyncs on the truncated frame); a dropped
  // RESPONSE never evicts anything and the new frame is dropped silently.
  if (tx.len + flen > V2_RING_SIZE) {
    if (frame[3] != V2_TYPE_EVT || tx.tail_len == 0) {
      return false;
    }
    tx.tail_len = 0;
    tx.tail_flushed = 0;
    tx.dropped_events++;
  }

  // report the evictions (spec §2.2): EVT_OVERFLOW [dropped u16][last seq u16]
  if (tx.dropped_events > 0) {
    uint8_t oframe[10 + 5];
    // EVT payload = [ev u8][data]: 0x08 = EVT_OVERFLOW, then
    // [dropped_events u16][last_evt_seq u16] (spec §6.1)
    uint8_t op[5] = {
      V2_EVT_OVERFLOW,
      (uint8_t)(tx.dropped_events & 0xFF), (uint8_t)(tx.dropped_events >> 8),
      (uint8_t)(tx.evt_seq & 0xFF), (uint8_t)(tx.evt_seq >> 8)
    };
    // keep the count if even the overflow report itself does not fit -
    // the next eviction reports the accumulated total
    uint16_t olen = build_frame(V2_TYPE_EVT, tx.evt_seq, op, 5, oframe);
    if (tx.len + olen <= V2_RING_SIZE) {
      memcpy(&tx.buf[tx.len], oframe, olen);
      tx.len += olen;
      tx.dropped_events = 0;
    }
  }

  if (tx.len + flen > V2_RING_SIZE) {
    return false;
  }
  memcpy(&tx.buf[tx.len], frame, flen);
  tx.len += flen;
  return true;
}

void v2_flush(void) {
  uint8_t wrote = 0;
  // 1. continue the mid-flush tail, if any
  while (tx.tail_len > 0) {
    uint32_t n = tud_cdc_write(tx.tail + tx.tail_flushed,
                               tx.tail_len - tx.tail_flushed);
    if (n == 0) break;
    wrote = 1;
    tx.tail_flushed += (uint16_t)n;
    if (tx.tail_flushed == tx.tail_len) {
      tx.tail_len = 0;
      tx.tail_flushed = 0;
    }
  }

  // 2. flush whole queued frames (frame-aligned: eviction stays sound)
  while (tx.tail_len == 0 && tx.len > 0) {
    uint16_t flen = ring_front_len();
    if (flen > tx.len) {
      tx.len = 0;   // defensive: ring alignment broken; recover
      break;
    }
    uint32_t n = tud_cdc_write(tx.buf, flen);
    if (n == 0) break;
    wrote = 1;
    if (n >= flen) {
      // whole frame accepted: consume it
      for (uint16_t i = flen; i < tx.len; i++) tx.buf[i - flen] = tx.buf[i];
      tx.len -= flen;
    } else {
      // partial accept: accepted bytes are in the FIFO (gone from our
      // responsibility); move the remainder to the tail
      memcpy(tx.tail, tx.buf + n, flen - n);
      tx.tail_len = (uint16_t)(flen - n);
      tx.tail_flushed = 0;
      for (uint16_t i = flen; i < tx.len; i++) tx.buf[i - flen] = tx.buf[i];
      tx.len -= flen;
      break;   // the tail owns the wire until it drains
    }
  }

  // kick the endpoint: without this the frame waits in the TinyUSB FIFO
  // for the next write_flush anywhere in the firmware (found via the
  // REBOOT path, which resets before any other flush can run).
  if (wrote) {
    tud_cdc_write_flush();
  }
}

/* ---------------------------------------------------------------------------
 * Public TX helpers
 * ------------------------------------------------------------------------ */

void v2_send_rsp_ok(uint16_t seq, const uint8_t *payload, uint16_t len) {
  uint8_t frame[10 + V2_MAX_PAYLOAD];
  uint16_t flen = build_frame(V2_TYPE_RSP_OK, seq, payload, len, frame);
  enqueue_frame(frame, flen);
  v2_flush();
}

void v2_send_rsp_err(uint16_t seq, uint8_t code) {
  uint8_t frame[10 + 1];
  uint16_t flen = build_frame(V2_TYPE_RSP_ERR, seq, &code, 1, frame);
  enqueue_frame(frame, flen);
  v2_flush();
}

void v2_send_evt(uint8_t ev, const uint8_t *data, uint16_t len) {
  uint8_t payload[1 + 24];
  uint8_t frame[10 + 1 + 24];
  payload[0] = ev;
  if (len) memcpy(&payload[1], data, len);
  tx.evt_seq++;
  uint16_t flen = build_frame(V2_TYPE_EVT, tx.evt_seq,
                              payload, (uint16_t)(1 + len), frame);
  enqueue_frame(frame, flen);
  v2_flush();
}

/* ---------------------------------------------------------------------------
 * Dispatcher (spec §4): every CMD gets exactly one terminal response
 * ------------------------------------------------------------------------ */

static void put_u32le(uint8_t *out, uint32_t v) {
  out[0] = (uint8_t)v; out[1] = (uint8_t)(v >> 8);
  out[2] = (uint8_t)(v >> 16); out[3] = (uint8_t)(v >> 24);
}

static uint32_t le32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8)
       | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

/* Phase 3.1: queue a v2 binary air frame through EVENT_LORA_TX_AIR. */
static void v2_air_send(AppContext_t *ctx, uint32_t dst, uint8_t type,
                        const uint8_t *payload, uint8_t len) {
  V2AirTx_t *t = air_tx_immediate();
  t->len = (uint8_t)v2air_build(t->frame, ctx->uid, dst, type, payload, len);
  Event_t e;
  e.type = EVENT_LORA_TX_AIR;
  e.data = t;
  // advance the staging slot only when the event is actually queued;
  // on a full queue the frame is dropped and the slot reused on retry
  if (eventQueue_push(e)) {
    air_tx_commit();
  }
}

void v2_send_rsp_err_detail(uint16_t seq, uint8_t code, const char *detail) {
  uint8_t frame[10 + 1 + 12];
  uint8_t p[13];
  uint8_t n = (uint8_t)strlen(detail);
  if (n > 12) n = 12;
  p[0] = code;
  memcpy(&p[1], detail, n);
  uint16_t flen = build_frame(V2_TYPE_RSP_ERR, seq, p, (uint16_t)(1 + n), frame);
  enqueue_frame(frame, flen);
  v2_flush();
}

/* Start the v1 air pair handshake: store the pending config (v1 logic)
 * and queue "&<uid8>T<freq>,<sf>,<bw>". Returns false on invalid args. */
static bool start_pair(AppContext_t *ctx, uint32_t uid, uint32_t freq,
                       uint8_t sf, uint8_t bw) {
  if (uid == 0 || freq == 0 || sf < 5 || sf > 12 || bw > 6) return false;
  if (!lora_envelope_ok(sf, bw)) return false;

  // v1 pending-config logic: the GS applies these when the ACK arrives
  ctx->pendingFreq = freq;
  ctx->pendingSF = sf;
  ctx->pendingBW = bw;

  // v2 air PAIR_CMD: [freq u32][sf u8][bw u8] (spec §7.5)
  uint8_t air[6];
  put_u32le(air, freq);
  air[4] = sf;
  air[5] = bw;
  v2_air_send(ctx, uid, V2AIR_PAIR_CMD, air, 6);

  pair_in_flight = true;
  pair_target_uid = uid;
  pair_started_ms = HAL_GetTick();
  return true;
}

static V2SubRow *subs_find(uint32_t uid) {
  for (uint8_t i = 0; i < V2_SUBS_MAX; i++) {
    if (subs[i].used && subs[i].uid == uid) return &subs[i];
  }
  return NULL;
}

static void subs_mark_heard(uint32_t uid, uint32_t now) {
  V2SubRow *row = subs_find(uid);
  if (row) {
    row->last_heard = now;
    row->offline_sent = false;
  }
}

static void emit_pair_status(uint32_t uid, uint8_t status, int8_t rssi);

/* INFO / RADIO_READ payload from the settings table. 8 bytes for radio
 * prefix only, 16 for full INFO (spec §4.2/§4.4). */
static uint16_t build_info(AppContext_t *ctx, uint8_t *out, bool full) {
  put_u32le(&out[0], setting('f')->value);
  out[4] = (uint8_t)setting('s')->value;
  out[5] = (uint8_t)setting('b')->value;
  out[6] = (uint8_t)setting('c')->value;
  out[7] = (uint8_t)setting('d')->value;
  if (!full) return 8;
  out[8] = (ctx->mode == MODE_GROUND_STATION) ? 0 : 1;  // spec §4.2 mode
  out[9] = (uint8_t)(ctx->voltage & 0xFF);
  out[10] = (uint8_t)(ctx->voltage >> 8);
  put_u32le(&out[11], HAL_GetTick() / 1000U);
  out[15] = 0;  // fw_sel reserved
  return 16;
}

void v2_dispatch(AppContext_t *ctx, uint8_t type, uint16_t seq,
                 const uint8_t *payload, uint16_t len) {
  if (type != V2_TYPE_CMD) {
    rx.drops++;   // device only receives CMD frames
    return;
  }
  if (len == 0) {
    v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
    return;
  }
  uint8_t op = payload[0];

  // A HELLO is mandatory before anything else (spec §4 preamble)
  if (op != V2_OP_HELLO && !v2_helloed()) {
    v2_send_rsp_err(seq, V2_ERR_NOT_SUPPORTED);
    return;
  }

  switch (op) {
  case V2_OP_HELLO: {
    uint8_t out[8] = {
      V2_FW_MAJOR, V2_FW_MINOR,
      (uint8_t)(V2_CAPS & 0xFF), (uint8_t)(V2_CAPS >> 8),
      (uint8_t)(ctx->uid & 0xFF), (uint8_t)((ctx->uid >> 8) & 0xFF),
      (uint8_t)((ctx->uid >> 16) & 0xFF), (uint8_t)((ctx->uid >> 24) & 0xFF)
    };
    v2_set_helloed();
    v2_send_rsp_ok(seq, out, 8);
    break;
  }

  case V2_OP_REBOOT:
    v2_send_rsp_ok(seq, NULL, 0);
    // Pump the USB stack so the RSP_OK actually leaves the FIFO before
    // the reset kills the peripheral (the main loop never reaches the
    // next tud_task() from inside this handler).
    for (uint8_t i = 0; i < 10; i++) {
      tud_task();
      HAL_Delay(10);
    }
    HAL_NVIC_SystemReset();
    break;                   // (not reached)

  case V2_OP_FACTORY:
    // persistence is not compiled in (Phase 1.3 decision, caps bit 2 = 0)
    v2_send_rsp_err(seq, V2_ERR_NOT_SUPPORTED);
    break;

  case V2_OP_SETTINGS_SAVE:
  case V2_OP_SETTINGS_RELOAD:
    v2_send_rsp_err(seq, V2_ERR_NOT_SUPPORTED);
    break;

  case V2_OP_SETTINGS_GET: {
    // [n u8] then n x [label u8][value u32] (spec §4.13)
    uint8_t out[1 + 10 * 5];
    Setting **list = get_settings();
    uint8_t n = 0;
    for (uint8_t i = 0; list[i] != NULL; i++) {
      out[1 + n * 5] = (uint8_t)list[i]->label;
      put_u32le(&out[2 + n * 5], list[i]->value);
      n++;
    }
    out[0] = n;
    v2_send_rsp_ok(seq, out, (uint16_t)(1 + n * 5));
    break;
  }

  case V2_OP_SETTINGS_SET: {
    // [label u8][value u32]; radio-able labels re-apply the radio (§4.14)
    if (len != 6) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    char label = (char)payload[1];
    uint32_t value = le32(payload + 2);
    Setting *s = setting(label);
    if (s == NULL) {
      v2_send_rsp_err(seq, V2_ERR_BAD_ARG);
      break;
    }
    // envelope stopgap: validate the resulting sf/bw combination
    if (label == 's' || label == 'b') {
      uint8_t sf = (label == 's') ? (uint8_t)value
                                  : (uint8_t)setting('s')->value;
      uint8_t bw = (label == 'b') ? (uint8_t)value
                                  : (uint8_t)setting('b')->value;
      if (!lora_envelope_ok(sf, bw)) {
        v2_send_rsp_err(seq, V2_ERR_BAD_ARG);
        break;
      }
    }
    s->value = value;
    if (label == 'f' || label == 's' || label == 'b' || label == 'c'
        || label == 'd' || label == 'p') {
      // immediate radio re-apply with the updated table
      ctx->lora->codingRate = (LoRaCodingRate_t)setting('c')->value;
      ctx->lora->txPower = (LoRaTxPower_t)(int8_t)setting('d')->value;
      ctx->lora->preambleLength = (uint8_t)setting('p')->value;
      LoRa_ApplyConfig(ctx->lora, setting('f')->value,
                       (uint8_t)setting('s')->value,
                       (uint8_t)setting('b')->value);
      LoRa_Receive(ctx->lora, LORA_RX_TIMEOUT_MS);
    }
    v2_send_rsp_ok(seq, NULL, 0);
    break;
  }

  case V2_OP_DEBUG_MODE: {
    if (len != 2) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    debug_mode = (payload[1] != 0);
    v2_send_rsp_ok(seq, NULL, 0);
    break;
  }

  case V2_OP_SEND_AIR: {
    // args [dst u32][air_type u8][air_payload <= 24] (spec §4.11);
    // Phase 3.1 bench mechanism: send raw v2 air frames (vectors, NAK tests)
    if (len < 6 || len > 6 + 24) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    uint32_t dst = le32(payload + 1);
    uint8_t atype = payload[5];
    v2_air_send(ctx, dst, atype, payload + 6, (uint8_t)(len - 6));
    v2_send_rsp_ok(seq, NULL, 0);
    break;
  }

  case V2_OP_DFU_BOOT:  // bench extension, see v2proto.h
    v2_send_rsp_ok(seq, NULL, 0);
    for (uint8_t i = 0; i < 5; i++) {
      tud_task();
      HAL_Delay(10);
    }
    dfu_enter_bootloader();
    break;                   // (not reached)

  case V2_OP_INFO: {
    uint8_t out[16];
    uint16_t n = build_info(ctx, out, true);
    v2_send_rsp_ok(seq, out, n);
    break;
  }

  case V2_OP_RADIO_READ: {
    uint8_t out[8];
    build_info(ctx, out, false);
    v2_send_rsp_ok(seq, out, 8);
    break;
  }

  case V2_OP_RADIO_CONFIG: {
    // args [freq u32][sf u8][bw u8][cr u8][tx_pwr u8] after the opcode
    if (len != 9) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    uint32_t freq = (uint32_t)payload[1] | ((uint32_t)payload[2] << 8)
                  | ((uint32_t)payload[3] << 16) | ((uint32_t)payload[4] << 24);
    uint8_t sf = payload[5];
    uint8_t bw = payload[6];
    uint8_t cr = payload[7];
    int8_t pwr = (int8_t)payload[8];
    if (freq == 0 || sf < 5 || sf > 12 || bw > 6 || cr < 1 || cr > 4
        || pwr < -9 || pwr > 22) {
      v2_send_rsp_err(seq, V2_ERR_BAD_ARG);
      break;
    }
    // Modulation envelope (Phase 1.6 stopgap carried forward; Phase 3.4
    // formalises it): corrupt-prone cells are rejected before the radio
    // is reconfigured.
    if (!lora_envelope_ok(sf, bw)) {
      v2_send_rsp_err(seq, V2_ERR_BAD_ARG);
      break;
    }
    // v1 'C' logic verbatim: settings updated, radio re-init, re-enter RX.
    setting('f')->value = freq;
    setting('s')->value = sf;
    setting('b')->value = bw;
    setting('c')->value = cr;
    setting('d')->value = (uint32_t)(uint8_t)pwr;
    ctx->lora->codingRate = (LoRaCodingRate_t)cr;
    ctx->lora->txPower = (LoRaTxPower_t)pwr;
    LoRa_ApplyConfig(ctx->lora, freq, sf, bw);
    LoRa_Receive(ctx->lora, LORA_RX_TIMEOUT_MS);
    ctx->pendingConfigSwitch = false;
    v2_send_rsp_ok(seq, NULL, 0);
    break;
  }

  case V2_OP_DISCOVER: {
    // args [window_ms u16 = 6000][max u8 = 10], optional-carry by LEN
    // (6000 works with the 0-4000 ms slot cap - see spec §7.7)
    uint16_t window = 6000;
    uint8_t max = 10;
    if (len == 4) {
      window = (uint16_t)(payload[1] | ((uint16_t)payload[2] << 8));
      max = payload[3];
    } else if (len == 3) {
      window = (uint16_t)(payload[1] | ((uint16_t)payload[2] << 8));
    } else if (len != 1) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    if (discovery_is_active()) {
      v2_send_rsp_err(seq, V2_ERR_RADIO_BUSY);
      break;
    }
    discovery_start_ex(window, max);
    // v2 air INQ_REQ broadcast (spec §7.5) - replaces the v1 SCAN payload
    v2_air_send(ctx, V2AIR_BROADCAST, V2AIR_INQ_REQ, NULL, 0);
    disc_report_pending = true;
    v2_send_rsp_ok(seq, NULL, 0);
    break;
  }

  case V2_OP_DISCOVER_CANCEL:
    discovery_cancel();   // window end is reported by v2_poll (DONE, partial)
    v2_send_rsp_ok(seq, NULL, 0);
    break;

  case V2_OP_SUBSCRIBE: {
    // args [uid u32][flags u8]
    if (len != 6) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    uint32_t uid = le32(payload + 1);
    uint8_t flags = payload[5];
    V2SubRow *row = NULL;
    for (uint8_t i = 0; i < V2_SUBS_MAX; i++) {
      if (subs[i].used && subs[i].uid == uid) { row = &subs[i]; break; }
    }
    if (row == NULL) {
      for (uint8_t i = 0; i < V2_SUBS_MAX; i++) {
        if (!subs[i].used) { row = &subs[i]; break; }
      }
    }
    if (row == NULL) {
      // spec has no dedicated code for a full table; BAD_ARG + detail
      v2_send_rsp_err_detail(seq, V2_ERR_BAD_ARG, "SUBS_FULL");
      break;
    }
    // AUTO_PAIR (spec §4.8 flag bit 0): skip re-issuing for an already
    // paired uid; otherwise run the PAIR flow against the CURRENT GS
    // settings as the target channel.
    row->uid = uid;
    row->flags = flags;
    row->used = true;
    row->last_heard = HAL_GetTick();   // offline clock starts at subscribe
    row->offline_sent = false;
    if (uid == 0) {
      // LOCAL_FIX_STREAM pseudo-row: flags bit 1 turns the GS's own fix
      // stream on (uid 0 = "this device"); it never goes offline and is
      // invisible to EVT_OFFLINE (uid 0 rows are skipped below).
      local_fix_stream = (flags & 0x02) != 0;
    }
    if ((flags & 0x01) && !(paired_valid && uid == paired_uid)) {
      if (!start_pair(ctx, uid, setting('f')->value,
                      (uint8_t)setting('s')->value,
                      (uint8_t)setting('b')->value)) {
        row->used = false;   // no half-created row on a rejected pair
        v2_send_rsp_err(seq, V2_ERR_BAD_ARG);
        return;
      }
    }
    v2_send_rsp_ok(seq, NULL, 0);
    break;
  }
  case V2_OP_UNSUBSCRIBE: {
    if (len != 5) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    uint32_t uid = le32(payload + 1);
    for (uint8_t i = 0; i < V2_SUBS_MAX; i++) {
      if (subs[i].used && subs[i].uid == uid) {
        subs[i].used = false;
        v2_send_rsp_ok(seq, NULL, 0);
        return;   // (terminal)
      }
    }
    v2_send_rsp_err(seq, V2_ERR_NO_SUB);
    break;
  }

  case V2_OP_SUBS_READ: {
    uint8_t out[1 + V2_SUBS_MAX * 5];
    uint8_t n = 0;
    for (uint8_t i = 0; i < V2_SUBS_MAX; i++) {
      if (!subs[i].used) continue;
      put_u32le(&out[1 + n * 5], subs[i].uid);
      out[5 + n * 5] = subs[i].flags;
      n++;
    }
    out[0] = n;
    v2_send_rsp_ok(seq, out, (uint16_t)(1 + n * 5));
    break;
  }

  case V2_OP_PAIR: {
    // args [uid u32][freq u32][sf u8][bw u8] (payload = 1 + 10)
    if (len != 11) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    uint32_t uid = le32(payload + 1);
    uint32_t freq = le32(payload + 5);
    uint8_t sf = payload[9];
    uint8_t bw = payload[10];
    if (paired_valid && uid == paired_uid) {
      v2_send_rsp_err(seq, V2_ERR_BLOCKED);   // already paired (spec §4.7)
      break;
    }
    if (!start_pair(ctx, uid, freq, sf, bw)) {
      v2_send_rsp_err(seq, V2_ERR_BAD_ARG);
      break;
    }
    v2_send_rsp_ok(seq, NULL, 0);
    break;
  }

  case V2_OP_VOLTAGE_REQ: {
    // args [uid u32]; the v1 air "&<uid>V" request goes out, the reply
    // arrives as an air message and is reported via EVT_VOLTAGE.
    if (len != 5) {
      v2_send_rsp_err(seq, V2_ERR_BAD_LEN);
      break;
    }
    uint32_t uid = le32(payload + 1);
    ctx->voltageReqUid = uid;
    v2_air_send(ctx, uid, V2AIR_VOLT_REQ, NULL, 0);
    v2_send_rsp_ok(seq, NULL, 0);
    break;
  }

  default:
    // every spec'd opcode is implemented (Phases 2.2-2.5, 3.3): an
    // unknown opcode is now genuinely unknown (spec §3.2 code 2)
    v2_send_rsp_err(seq, V2_ERR_BAD_OPCODE);
    break;
  }
}

/* ---------------------------------------------------------------------------
 * Air-layer hooks + periodic poll (Phase 2.3)
 * ------------------------------------------------------------------------ */

void v2_on_discovered(uint32_t uid, int8_t rssi) {
  uint8_t p[5];
  put_u32le(p, uid);
  p[4] = (uint8_t)rssi;
  v2_send_evt(V2_EVT_DISCOVERED, p, 5);
}

void v2_on_voltage_reply(uint32_t uid, uint16_t mv, int8_t rssi) {
  uint8_t p[7];
  put_u32le(p, uid);
  p[4] = (uint8_t)(mv & 0xFF);
  p[5] = (uint8_t)(mv >> 8);
  p[6] = (uint8_t)rssi;
  v2_send_evt(V2_EVT_VOLTAGE, p, 7);
}

/* Tracker's TACK arrived on the discovery channel (Phase 2.4): report
 * EVT_PAIR_STATUS and mark the uid paired. The v1 pending-config apply
 * (channel switch) happens in the air layer before this hook. */
void v2_on_pair_ack(AppContext_t *ctx, uint32_t uid, int8_t rssi) {
  (void)ctx;
  if (!pair_in_flight || uid != pair_target_uid) return;  // stale ACK
  pair_in_flight = false;
  paired_uid = uid;
  last_paired_uid = uid;
  paired_valid = true;
  emit_pair_status(uid, 0, rssi);   // ACKED
  subs_mark_heard(uid, HAL_GetTick());
  V2SubRow *row = subs_find(uid);
  if (row) row->paired = true;
}

void v2_on_local_fix(const GpsPacket_t *pkt) {
  if (!local_fix_stream) return;
  uint8_t payload[1 + GPS_PACKET_SIZE];
  payload[0] = V2_EVT_LOCAL_FIX;
  memcpy(&payload[1], pkt, GPS_PACKET_SIZE);
  uint8_t frame[10 + sizeof(payload)];
  tx.evt_seq++;
  uint16_t flen = build_frame(V2_TYPE_EVT, tx.evt_seq, payload,
                              (uint16_t)sizeof(payload), frame);
  enqueue_frame(frame, flen);
  v2_flush();
}

void v2_on_telemetry(uint32_t uid, const GpsPacket_t *pkt, int8_t rssi) {
  // (v2air guarantees payload <= 24; the TELEMETRY payload is exactly
  // GPS_PACKET_SIZE - a short frame is corrupt-by-construction and is
  // dropped by the caller below.)
  V2SubRow *row = subs_find(uid);
  if (row == NULL) {
    // Phase 4: EVT_LORA_RX for a paired-but-not-subscribed UID (spec
    // §6.1, "little used" 30 B case). Unrecognised units stay silent.
    if (last_paired_uid != 0 && uid == last_paired_uid) {
      // spec §6.1 layout: [uid u32][rssi i8][len u8][payload]; the
      // narrowed trigger (TELEMETRY from a paired-but-unsubscribed uid)
      // is plan-sanctioned and the payload carries the packet verbatim
      // so the Phase-6 host codec can decode it.
      uint8_t p[1 + 4 + 1 + 1 + GPS_PACKET_SIZE];
      p[0] = V2_EVT_LORA_RX;
      put_u32le(&p[1], uid);
      p[5] = (uint8_t)rssi;
      p[6] = GPS_PACKET_SIZE;
      memcpy(&p[7], pkt, GPS_PACKET_SIZE);
      uint8_t frame[10 + sizeof(p)];
      tx.evt_seq++;
      uint16_t flen = build_frame(V2_TYPE_EVT, tx.evt_seq, p,
                                  (uint16_t)sizeof(p), frame);
      enqueue_frame(frame, flen);
      v2_flush();
    }
    return;
  }
  uint32_t now = HAL_GetTick();
  row->last_heard = now;
  row->offline_sent = false;
  uint8_t payload[1 + 4 + 1 + GPS_PACKET_SIZE];
  payload[0] = V2_EVT_TELEMETRY;
  put_u32le(&payload[1], uid);
  payload[5] = (uint8_t)rssi;
  memcpy(&payload[6], pkt, GPS_PACKET_SIZE);
  uint8_t frame[10 + sizeof(payload)];
  tx.evt_seq++;
  uint16_t flen = build_frame(V2_TYPE_EVT, tx.evt_seq, payload,
                              (uint16_t)sizeof(payload), frame);
  enqueue_frame(frame, flen);
  v2_flush();
}

static void emit_pair_status(uint32_t uid, uint8_t status, int8_t rssi) {
  uint8_t payload[7] = { V2_EVT_PAIR_STATUS };
  put_u32le(&payload[1], uid);
  payload[5] = status;        // 0 = ACKED, 1 = TIMEOUT (spec §4.7)
  payload[6] = (uint8_t)rssi; // meaningless for TIMEOUT; 0 = unknown
  uint8_t frame[10 + 7];
  tx.evt_seq++;
  uint16_t flen = build_frame(V2_TYPE_EVT, tx.evt_seq, payload, 7, frame);
  enqueue_frame(frame, flen);
  v2_flush();
}

void v2_poll(AppContext_t *ctx) {
  (void)ctx;
  // Pair timeout (spec: host watches ≤ 8 s)
  if (pair_in_flight
      && (HAL_GetTick() - pair_started_ms) >= V2_PAIR_TIMEOUT_MS) {
    pair_in_flight = false;
    emit_pair_status(pair_target_uid, 1, 0);   // TIMEOUT
  }
  // EVT_OFFLINE watcher (spec §6.1: subscribed uid unheard for 10 s)
  for (uint8_t i = 0; i < V2_SUBS_MAX; i++) {
    if (!subs[i].used || subs[i].uid == 0 || subs[i].offline_sent) {
      continue;
    }
    uint32_t silence = HAL_GetTick() - subs[i].last_heard;
    if (silence >= 10000U) {
      subs[i].offline_sent = true;
      uint8_t p[7] = { V2_EVT_OFFLINE };
      put_u32le(&p[1], subs[i].uid);
      uint16_t age = (uint16_t)(silence / 1000U);
      p[5] = (uint8_t)(age & 0xFF);
      p[6] = (uint8_t)(age >> 8);
      uint8_t frame[10 + 7];
      tx.evt_seq++;
      uint16_t flen = build_frame(V2_TYPE_EVT, tx.evt_seq, p, 7, frame);
      enqueue_frame(frame, flen);
      v2_flush();
    }
  }
  // DISCOVER window end
  if (disc_report_pending) {
    if (discovery_is_active()
        && (discovery_is_complete()
            || discovery_get_count() >= DISCOVERY_MAX_RESPONSES)) {
      discovery_cancel();
    }
    if (!discovery_is_active()) {
      uint8_t count = discovery_get_count();
      v2_send_evt(V2_EVT_DISCOVERY_DONE, &count, 1);
      disc_report_pending = false;
    }
  }
}

/* ---------------------------------------------------------------------------
 * DBG channel (Phase 2.5)
 * ------------------------------------------------------------------------ */

bool v2_debug_enabled(void) { return debug_mode; }

void v2_send_dbg(const char *line) {
  if (!debug_mode || line == NULL) return;
  uint16_t n = (uint16_t)strlen(line);
  if (n > 70) n = 70;   // plan: keep DBG frames small
  uint8_t frame[10 + 70];
  tx.evt_seq++;
  uint16_t flen = build_frame(V2_TYPE_DBG, tx.evt_seq,
                              (const uint8_t *)line, n, frame);
  enqueue_frame(frame, flen);
  v2_flush();
}

/* ---------------------------------------------------------------------------
 * State / test hooks
 * ------------------------------------------------------------------------ */

static bool helloed;

static bool v2_helloed(void) { return helloed; }
void v2_set_helloed(void) { helloed = true; }

void v2_reset(void) {
  memset(&rx, 0, sizeof(rx));
  memset(&tx, 0, sizeof(tx));
  memset(subs, 0, sizeof(subs));
  disc_report_pending = false;
  paired_valid = false;
  pair_in_flight = false;
  // intentionally preserved: helloed / evt_seq / last_paired_uid
  // (a reconnect must not lose the EVT_LORA_RX source identity)
}

#ifdef UNIT_TEST
uint32_t v2_test_drops(void) { return rx.drops; }
uint16_t v2_test_evt_seq(void) { return tx.evt_seq; }
void v2_test_reset_all(void) { v2_reset(); helloed = false; }
void v2_test_clear_hello(void) { helloed = false; }
#endif
