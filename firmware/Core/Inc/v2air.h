#ifndef V2AIR_H
#define V2AIR_H

/*
 * v2air — air-plane V2 binary frames (migration plan Phase 3.1).
 * Wire format per docs/COMMUNICATION_SPEC_V2.md §7.4:
 *
 *   full frame    [src u32][dst u32][type u8][len u8][payload len B]
 *   compact frame [src u32][type u8][len u8][payload len B]
 *
 * Compact form is only legal tracker->GS for type >= 0x20 (TELEMETRY).
 * dst = 0xFFFFFFFF means broadcast. The SX1262 packet CRC carries error
 * detection (Phase 3.2 enables it); there is no application-level air CRC.
 * Every RX event delivers exactly one complete packet, so parsing is
 * per-packet with no cross-packet state.
 */

#include <stdbool.h>
#include <stdint.h>

#define V2AIR_MAX_PAYLOAD 24
#define V2AIR_MAX_FRAME   (10 + V2AIR_MAX_PAYLOAD)   // full frame worst case
#define V2AIR_BROADCAST   0xFFFFFFFFUL

/* Air message types (spec §7.5) */
#define V2AIR_INQ_REQ    0x01
#define V2AIR_INQ_REP    0x02
#define V2AIR_PAIR_CMD   0x03
#define V2AIR_PAIR_ACK   0x04
#define V2AIR_VOLT_REQ   0x05
#define V2AIR_VOLT_REP   0x06
#define V2AIR_NAK        0x07
#define V2AIR_TELEMETRY  0x20

typedef struct {
  uint32_t src;
  uint32_t dst;    // V2AIR_BROADCAST or the addressee; 0 for compact frames
  uint8_t  type;
  uint8_t  len;
  uint8_t  payload[V2AIR_MAX_PAYLOAD];
} V2AirFrame;

/* TX packet handed through EVENT_LORA_TX_AIR (event.data points at one). */
typedef struct {
  uint8_t len;
  uint8_t frame[V2AIR_MAX_FRAME];
} V2AirTx_t;

/* Build a frame into out. Compact form is used automatically for
 * type >= 0x20 (TELEMETRY), otherwise a full frame. Returns the frame
 * length in bytes (0 on error: len > 24). */
uint16_t v2air_build(uint8_t *out, uint32_t src, uint32_t dst, uint8_t type,
                     const uint8_t *payload, uint8_t len);

/* Parse one received radio packet (full or compact; compact is accepted
 * for type >= 0x20, full for any type). Returns false on malformed
 * input (length/type mismatch, payload > 24). */
bool v2air_parse(const uint8_t *data, uint8_t len, V2AirFrame *out);

/* Convenience: NAK frame (type 7, full form) to an initiator. */
uint16_t v2air_build_nak(uint8_t *out, uint32_t src, uint32_t dst);

#endif // V2AIR_H
