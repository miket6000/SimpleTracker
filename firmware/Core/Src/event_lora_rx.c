#include "event_processors.h"
#include "led_sequences.h"
#include "lora_arbitration.h"
#include "lora_discovery.h"
#include "v2proto.h"
#include "v2air.h"
#include "gps.h"
#include <string.h>
#include <stdlib.h>
#include "lora.h"
#include "config.h"

/*
 * Phase 3.2: the air plane speaks the v2 binary protocol (spec §7).
 * Every RX event delivers one complete radio packet; v2air_parse() handles
 * full and compact frames. GS-side messages (INQ_REP/PAIR_ACK/VOLT_REP/
 * TELEMETRY) drive the USB event stream; tracker-side messages (INQ_REQ/
 * PAIR_CMD/VOLT_REQ) are answered, with replies to broadcast requests
 * going through the collision-avoidance slots (lora_arbitration).
 */

static void queue_air_immediate(AppContext_t *context, uint32_t dst,
                                uint8_t type, const uint8_t *payload,
                                uint8_t len) {
  V2AirTx_t *t = air_tx_immediate();
  t->len = (uint8_t)v2air_build(t->frame, context->uid, dst, type, payload, len);
  Event_t e;
  e.type = EVENT_LORA_TX_AIR;
  e.data = t;
  if (eventQueue_push(e)) {
    air_tx_commit();
  }
}

static void queue_air_nak(AppContext_t *context, uint32_t dst) {
  V2AirTx_t *t = air_tx_immediate();
  t->len = (uint8_t)v2air_build_nak(t->frame, context->uid, dst);
  Event_t e;
  e.type = EVENT_LORA_TX_AIR;
  e.data = t;
  if (eventQueue_push(e)) {
    air_tx_commit();
  }
}

void processLoRaRx(AppContext_t *context, char *loraMessage, uint8_t len) {

  // Phase 2.5: optional DBG stream (DEBUG_MODE): one line per air frame.
  if (v2_debug_enabled()) {
    char dbg[40];
    char *p = dbg;
    const char prefix[] = "RX len=";
    memcpy(p, prefix, sizeof(prefix) - 1);
    p += sizeof(prefix) - 1;
    char num[8];
    itoa(len, num, 10);
    uint8_t n = (uint8_t)strlen(num);
    memcpy(p, num, n);
    p += n;
    memcpy(p, " rssi=", 6);
    p += 6;
    itoa(context->rssi, num, 10);
    n = (uint8_t)strlen(num);
    memcpy(p, num, n);
    p += n;
    *p++ = '\n';
    *p = '\0';
    v2_send_dbg(dbg);
  }

  V2AirFrame f;
  if (!v2air_parse((const uint8_t *)loraMessage, len, &f)) {
    // Noise or a pre-v2 air unit: silently dropped (spec §2.1 philosophy).
    return;
  }

  bool for_me = (f.dst == context->uid);
  bool for_all = (f.dst == V2AIR_BROADCAST);
  bool is_gs = (context->mode == MODE_GROUND_STATION);

  switch (f.type) {

  case V2AIR_INQ_REQ:  // GS -> broadcast: "who is out there?"
    if (!for_all && !for_me) break;
    if (discovery_is_active()) {
      // We initiated this discovery - collect the responder (GS side)
      if (discovery_add_response(f.src, context->rssi)) {
        v2_on_discovered(f.src, context->rssi);
      }
    } else {
      // Answer with INQ_REP, collision-avoidance slot delay
      V2AirTx_t *t = air_tx_immediate();
      t->len = (uint8_t)v2air_build(t->frame, context->uid, f.src,
                                    V2AIR_INQ_REP, NULL, 0);
      lora_schedule_delayed_response(t->frame, t->len);
    }
    break;

  case V2AIR_INQ_REP:  // tracker -> GS
    if (!for_me) break;
    if (discovery_is_active()) {
      if (discovery_add_response(f.src, context->rssi)) {
        v2_on_discovered(f.src, context->rssi);
      }
    }
    break;

  case V2AIR_PAIR_CMD:  // GS -> tracker: switch to [freq u32][sf u8][bw u8]
    if (!for_me) break;
    if (f.len == 6) {
      context->pendingFreq = (uint32_t)f.payload[0]
          | ((uint32_t)f.payload[1] << 8) | ((uint32_t)f.payload[2] << 16)
          | ((uint32_t)f.payload[3] << 24);
      context->pendingSF = f.payload[4];
      context->pendingBW = f.payload[5];
      context->pendingConfigSwitch = true;
      // ACK immediately on the current (discovery) channel; the config
      // switch happens in processLoRaTxDone after the ACK TX completes
      // (v1 timing, unchanged).
      queue_air_immediate(context, f.src, V2AIR_PAIR_ACK, NULL, 0);
      if (context->gpsFix) {
        led_add_sequence(context->led, gps_lock_sequence);
      } else {
        led_add_sequence(context->led, gps_search_sequence);
      }
    } else {
      queue_air_nak(context, f.src);   // payload-length check (plan 3.3)
    }
    break;

  case V2AIR_PAIR_ACK:  // tracker -> GS
    if (!for_me) break;
    // v1 logic: the GS applies its stored pending config on the ACK
    if (context->pendingFreq != 0) {
      LoRa_ApplyConfig(context->lora, context->pendingFreq,
                       context->pendingSF, context->pendingBW);
      context->pendingFreq = 0;
      LoRa_Receive(context->lora, LORA_RX_TIMEOUT_MS);
    }
    v2_on_pair_ack(context, f.src, context->rssi);
    break;

  case V2AIR_VOLT_REQ:  // GS -> tracker
    if (!for_me) break;
    if (f.len == 0) {
      // reply with our battery voltage via the arbitration slots
      uint8_t mv[2];
      mv[0] = (uint8_t)(context->voltage & 0xFF);
      mv[1] = (uint8_t)(context->voltage >> 8);
      V2AirTx_t *t = air_tx_immediate();
      t->len = (uint8_t)v2air_build(t->frame, context->uid, f.src,
                                    V2AIR_VOLT_REP, mv, 2);
      lora_schedule_delayed_response(t->frame, t->len);
    } else {
      queue_air_nak(context, f.src);
    }
    break;

  case V2AIR_VOLT_REP:  // tracker -> GS
    if (!for_me || f.len != 2) break;
    if (f.src == context->voltageReqUid) {
      context->voltageReqUid = 0;   // stale replies are ignored
      uint16_t mv = (uint16_t)f.payload[0] | ((uint16_t)f.payload[1] << 8);
      v2_on_voltage_reply(f.src, mv, context->rssi);
    }
    break;

  case V2AIR_TELEMETRY:  // tracker -> GS (compact)
    if (f.len == GPS_PACKET_SIZE) {
      v2_on_telemetry(f.src, (const GpsPacket_t *)f.payload, context->rssi);
    }   // short/long TELEMETRY payloads are corrupt by construction
    break;

  case V2AIR_NAK:  // a tracker rejected something we sent
    if (is_gs) {
      // DBG-only log (not an event; plan 3.3)
      // (payload format: "NAK from <uid8>")
      char dbg[24];
      char *p = dbg;
      memcpy(p, "NAK from ", 9);
      p += 9;
      const char hex[] = "0123456789abcdef";
      uint32_t v = f.src;
      for (int i = 7; i >= 0; i--) { p[i] = hex[v & 0xF]; v >>= 4; }
      p += 8;
      *p++ = '\n';
      *p = '\0';
      v2_send_dbg(dbg);
    }
    break;

  default:  // unknown air type (spec §7.5)
    if (!is_gs) {
      // Trackers NAK the initiator on the arrival channel, no delay.
      // GS-mode units only log (a GS NAKing noise would loop).
      queue_air_nak(context, f.src);
    }
    break;
  }
}

void processLoRaTxDone(AppContext_t *context) {
  // Phase 2.5/3.2: DBG visibility for the air TX path (DEBUG_MODE)
  if (v2_debug_enabled()) {
    v2_send_dbg("TX done\n");
  }
  // Apply pending config switch (only set by the tracker after its ACK TX)
  if (context->pendingConfigSwitch) {
    LoRa_ApplyConfig(context->lora,
                     context->pendingFreq,
                     context->pendingSF,
                     context->pendingBW);
    context->pendingConfigSwitch = false;
    context->mode = MODE_TRACKER;
  }
  LoRa_Receive(context->lora, LORA_RX_TIMEOUT_MS);
}
