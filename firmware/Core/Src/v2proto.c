/*
 * v2proto.c — USB-plane V2 binary protocol (migration plan Phase 2.1).
 * Companion to v2proto.h; wire format per docs/COMMUNICATION_SPEC_V2.md §3.
 */

#include "v2proto.h"
#include "usb.h"
#include "tusb.h"
#include "dfu.h"
#include "stm32f0xx_hal.h"
#include "setting.h"
#include "config.h"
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
static bool v2_helloed(void);
void v2_set_helloed(void);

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

typedef struct {
  uint8_t  buf[V2_RING_SIZE];
  uint16_t len;      // queued bytes
  uint16_t flushed;  // bytes handed to the CDC FIFO
  uint16_t evt_seq;  // device event counter (EVT/DBG), wraps
  uint16_t dropped_events;  // events evicted since last EVT_OVERFLOW
} V2Tx;

static V2Tx tx;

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

/* Drop the oldest queued frame if it is an event. Returns true if evicted. */
static bool evict_oldest_event(void) {
  if (tx.len == 0) return false;
  // ring entries are frames; the oldest frame starts at offset 0, and its
  // length prefix is... we store frames back-to-back, so walk: entry length
  // is stored in the first frame's LEN field (bytes 6..7) + 10.
  uint16_t flen = (uint16_t)(10 + (uint16_t)(tx.buf[6] | (tx.buf[7] << 8)));
  if (tx.buf[3] != V2_TYPE_EVT) return false;  // never evict commands/responses
  // shift the rest to the front
  for (uint16_t i = flen; i < tx.len; i++) tx.buf[i - flen] = tx.buf[i];
  tx.len -= flen;
  tx.flushed = 0;
  tx.dropped_events++;
  return true;
}

/* Enqueue a frame; evicts oldest events (reporting EVT_OVERFLOW) if needed.
 * Returns true if queued. */
static bool enqueue_frame(const uint8_t *frame, uint16_t flen) {
  while (tx.len + flen > V2_RING_SIZE) {
    if (!evict_oldest_event()) {
      return false;  // ring full of non-evictable frames; drop the new frame
    }
    // report the eviction (spec §2.2): EVT_OVERFLOW [dropped u16][last seq u16]
    uint8_t oframe[10 + 4];
    uint8_t op[4] = {
      (uint8_t)(tx.dropped_events & 0xFF), (uint8_t)(tx.dropped_events >> 8),
      (uint8_t)(tx.evt_seq & 0xFF), (uint8_t)(tx.evt_seq >> 8)
    };
    tx.dropped_events = 0;
    uint16_t olen = build_frame(V2_TYPE_EVT, tx.evt_seq,
                                op, 4, oframe);
    if (tx.len + olen <= V2_RING_SIZE) {
      memcpy(&tx.buf[tx.len], oframe, olen);
      tx.len += olen;
    }
    // if even the overflow report does not fit, it is dropped silently
  }
  memcpy(&tx.buf[tx.len], frame, flen);
  tx.len += flen;
  return true;
}

void v2_flush(void) {
  while (tx.flushed < tx.len) {
    uint32_t n = tud_cdc_write(tx.buf + tx.flushed, tx.len - tx.flushed);
    if (n == 0) break;
    tx.flushed += (uint16_t)n;
  }
  if (tx.flushed == tx.len) {
    tx.len = 0;
    tx.flushed = 0;
  } else if (tx.flushed > 0) {
    // compact the remainder to the front (overlapping: no memcpy)
    for (uint16_t i = 0; i < tx.len - tx.flushed; i++) {
      tx.buf[i] = tx.buf[tx.flushed + i];
    }
    tx.len -= tx.flushed;
    tx.flushed = 0;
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
    HAL_Delay(100);          // let the ring drain over USB
    HAL_NVIC_SystemReset();
    break;                   // (not reached)

  case V2_OP_DFU_BOOT:  // bench extension, see v2proto.h
    v2_send_rsp_ok(seq, NULL, 0);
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

  default:
    // known-but-unimplemented until this opcode's phase lands (2.2..2.5)
    v2_send_rsp_err(seq, V2_ERR_NOT_SUPPORTED);
    break;
  }
}

/* ---------------------------------------------------------------------------
 * State / test hooks
 * ------------------------------------------------------------------------ */

static bool helloed;

static bool v2_helloed(void) { return helloed; }
void v2_set_helloed(void) { helloed = true; }

void v2_reset(void) {
  memset(&rx, 0, sizeof(rx));
  tx.len = 0;
  tx.flushed = 0;
  // helloed / evt_seq intentionally preserved
}

#ifdef UNIT_TEST
uint32_t v2_test_drops(void) { return rx.drops; }
uint16_t v2_test_evt_seq(void) { return tx.evt_seq; }
void v2_test_reset_all(void) { v2_reset(); helloed = false; }
void v2_test_clear_hello(void) { helloed = false; }
#endif
