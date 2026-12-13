#ifndef V2PROTO_H
#define V2PROTO_H

/*
 * v2proto — USB-plane V2 binary protocol (migration plan Phase 2.1+).
 *
 * Frame format (spec §3): A5 5A | 02 | TYPE | SEQ u16le | LEN u16le |
 * payload | CRC16 u16le over VER..payload end (CCITT-FALSE).
 * See docs/COMMUNICATION_SPEC_V2.md; wire vectors in Appendix A.
 *
 * RX: byte-at-a-time state machine fed from the main loop (never from an
 * IRQ); bad LEN/CRC/TYPE frames are dropped silently and counted.
 * TX: a frame-granular queue (256 B + a tail buffer for a frame the CDC
 * FIFO could not fully accept) with return-aware flushing. A frame that
 * would not fit evicts the oldest queued frame (preferring EVENT frames;
 * an incoming EVT may evict the oldest RSP_OK as a documented deviation,
 * spec §2.2) and reports the eviction with EVT_OVERFLOW.
 */

#include <stdbool.h>
#include <stdint.h>
#include "app_context.h"
#include "gps.h"

/* Frame types (spec §3.1) */
#define V2_TYPE_CMD     0x01
#define V2_TYPE_RSP_OK  0x02
#define V2_TYPE_RSP_ERR 0x03
#define V2_TYPE_EVT     0x04
#define V2_TYPE_DBG     0x05

/* Error codes (spec §3.2) */
#define V2_ERR_BAD_LEN        1
#define V2_ERR_BAD_OPCODE     2
#define V2_ERR_BAD_ARG        3
#define V2_ERR_BUSY           4
#define V2_ERR_NOT_SUPPORTED  5
#define V2_ERR_RADIO_BUSY     6
#define V2_ERR_NO_SUB         7
#define V2_ERR_BLOCKED        8

/* Opcodes (spec §4). Implemented in Phase 2.x; unimplemented spec'd
 * opcodes answer RSP_ERR NOT_SUPPORTED until their phase lands. */
#define V2_OP_HELLO            0x00
#define V2_OP_INFO             0x01
#define V2_OP_RADIO_CONFIG     0x03
#define V2_OP_RADIO_READ       0x04
#define V2_OP_DISCOVER         0x05
#define V2_OP_DISCOVER_CANCEL  0x06
#define V2_OP_PAIR             0x07
#define V2_OP_SUBSCRIBE        0x09
#define V2_OP_UNSUBSCRIBE      0x0A
#define V2_OP_SUBS_READ        0x0B
#define V2_OP_SEND_AIR         0x0C
#define V2_OP_VOLTAGE_REQ      0x0D
#define V2_OP_SETTINGS_GET     0x0E
#define V2_OP_SETTINGS_SET     0x0F
#define V2_OP_SETTINGS_SAVE    0x10
#define V2_OP_SETTINGS_RELOAD  0x11
#define V2_OP_REBOOT           0x12
#define V2_OP_FACTORY          0x13
#define V2_OP_DEBUG_MODE       0x14

/* Bench extension (NOT in the V2 spec): the v1 'DFU' serial command died
 * with the ASCII parser (Phase 2.0), so the ROM-DFU flashing flow
 * (tools/dfu_flash.py) needs a binary escape hatch. Replies RSP_OK, then
 * hands the chip to the ST ROM DFU bootloader (never returns). */
#define V2_OP_DFU_BOOT         0xF0

/* Events (spec §6.1) */
#define V2_EVT_DISCOVERED      0x01
#define V2_EVT_DISCOVERY_DONE  0x02
#define V2_EVT_PAIR_STATUS     0x03
#define V2_EVT_TELEMETRY       0x04
#define V2_EVT_VOLTAGE         0x05
#define V2_EVT_LORA_RX         0x06
#define V2_EVT_OFFLINE         0x07
#define V2_EVT_OVERFLOW        0x08
#define V2_EVT_LOCAL_FIX       0x09

/* Subscription table (spec §4.8: max 4 rows) */
#define V2_SUBS_MAX 4

typedef struct {
  uint32_t uid;
  uint8_t  flags;
  bool     used;
  uint32_t last_heard;    // ms tick of the last air contact (pair ACK / telemetry)
  bool     offline_sent;  // EVT_OFFLINE already emitted for this silence
  bool     paired;        // ACK received for a pair to this uid
} V2SubRow;

/* Firmware version reported by HELLO */
#define V2_FW_MAJOR 2
#define V2_FW_MINOR 0

/* caps bits (spec §4.1): EVENTS + SUBSCRIBE + LOCAL_FIX_STREAM (Phase 6
 * entry-gate closure of gap L). SETTINGS_PERSIST stays off (Phase 1.3
 * decision). */
#define V2_CAPS 0x000B

/* CRC16-CCITT-FALSE over n bytes (spec Appendix B). */
uint16_t crc16_usb(const uint8_t *p, uint16_t n);

/* Feed received USB bytes into the RX framer; complete CMD frames are
 * dispatched (and answered) inline. Run in the main loop only. */
void v2_usb_rx(AppContext_t *ctx, const uint8_t *data, uint32_t len);

/* Push as much of the TX ring into the CDC as it accepts; call every
 * main-loop tick (task_usb). Non-blocking. */
void v2_flush(void);

/* TX helpers (frame builders + ring enqueue). */
void v2_send_rsp_ok(uint16_t seq, const uint8_t *payload, uint16_t len);
void v2_send_rsp_err(uint16_t seq, uint8_t code);
void v2_send_rsp_err_detail(uint16_t seq, uint8_t code, const char *detail);
void v2_send_evt(uint8_t ev, const uint8_t *data, uint16_t len);

/* Dispatcher: one valid CMD frame. */
void v2_dispatch(AppContext_t *ctx, uint8_t type, uint16_t seq,
                 const uint8_t *payload, uint16_t len);

/* Pairing (spec §4.7): EVT_PAIR_STATUS ACKED/TIMEOUT; PAIR again for a
 * paired uid is BLOCKED (§4.7). Single paired-tracker model (v1: the GS
 * owns one dedicated channel). */
#define V2_PAIR_TIMEOUT_MS 8000

/* Hooks called from the air layer (event_lora_rx.c, main-loop context). */
void v2_on_discovered(uint32_t uid, int8_t rssi);
void v2_on_voltage_reply(uint32_t uid, uint16_t mv, int8_t rssi);
void v2_on_pair_ack(AppContext_t *ctx, uint32_t uid, int8_t rssi);
void v2_on_telemetry(uint32_t uid, const GpsPacket_t *pkt, int8_t rssi);
void v2_on_local_fix(const GpsPacket_t *pkt);

/* Periodic work: closes finished DISCOVER windows (EVT_DISCOVERY_DONE).
 * Call from the main loop every tick (task_usb). */
void v2_poll(AppContext_t *ctx);

/* DEBUG_MODE (spec §4.17): when enabled, the air layer may push ASCII
 * log lines as TYPE_DBG frames (event-counter SEQ, ≤ 70 B payload). */
bool v2_debug_enabled(void);
void v2_send_dbg(const char *line);

/* Reset framer/ring/state (unit tests; also useful after a host reconnect
 * glitch). Does not change the HELLO-ed state. */
void v2_reset(void);

#ifdef UNIT_TEST
/* Test hooks */
uint32_t v2_test_drops(void);
uint16_t v2_test_evt_seq(void);
void v2_test_reset_all(void);
void v2_test_clear_hello(void);
#endif

#endif // V2PROTO_H
