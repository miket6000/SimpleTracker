/*
 * v2air.c — air-plane V2 binary frames (migration plan Phase 3.1).
 */

#include "v2air.h"
#include <string.h>

static void put_u32le(uint8_t *out, uint32_t v) {
  out[0] = (uint8_t)v; out[1] = (uint8_t)(v >> 8);
  out[2] = (uint8_t)(v >> 16); out[3] = (uint8_t)(v >> 24);
}

uint16_t v2air_build(uint8_t *out, uint32_t src, uint32_t dst, uint8_t type,
                     const uint8_t *payload, uint8_t len) {
  if (len > V2AIR_MAX_PAYLOAD) return 0;

  if (type >= 0x20) {
    // compact form: tracker->GS, src only (spec §7.4)
    put_u32le(out, src);
    out[4] = type;
    out[5] = len;
    if (len) memcpy(&out[6], payload, len);
    return (uint16_t)(6 + len);
  }

  put_u32le(out, src);
  put_u32le(&out[4], dst);
  out[8] = type;
  out[9] = len;
  if (len) memcpy(&out[10], payload, len);
  return (uint16_t)(10 + len);
}

bool v2air_parse(const uint8_t *data, uint8_t len, V2AirFrame *out) {
  if (data == NULL || out == NULL || len < 6) return false;

  out->src = (uint32_t)data[0] | ((uint32_t)data[1] << 8)
           | ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);

  if (data[4] >= 0x20) {
    // compact (6 + len) or full (10 + len) — disambiguate by length
    uint8_t ctype = data[4];
    uint8_t clen = data[5];
    if (len == (uint8_t)(6 + clen)) {
      out->dst = 0;   // compact: no dst on the wire
      out->type = ctype;
      out->len = clen;
    } else if (len >= 10 && len == (uint8_t)(10 + data[9])) {
      out->dst = (uint32_t)data[4] | ((uint32_t)data[5] << 8)
               | ((uint32_t)data[6] << 16) | ((uint32_t)data[7] << 24);
      out->type = data[8];
      out->len = data[9];
    } else {
      return false;
    }
  } else {
    // full form only
    if (len < 10 || len != (uint8_t)(10 + data[9])) return false;
    out->dst = (uint32_t)data[4] | ((uint32_t)data[5] << 8)
             | ((uint32_t)data[6] << 16) | ((uint32_t)data[7] << 24);
    out->type = data[8];
    out->len = data[9];
  }

  if (out->len > V2AIR_MAX_PAYLOAD) return false;
  if (out->len) memcpy(out->payload, &data[(out->dst == 0) ? 6 : 10], out->len);
  return true;
}

uint16_t v2air_build_nak(uint8_t *out, uint32_t src, uint32_t dst) {
  return v2air_build(out, src, dst, V2AIR_NAK, NULL, 0);
}
