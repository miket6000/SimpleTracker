#include "event_processors.h"
#include "config.h"
#include "led_sequences.h"
#include "lora.h"
#include "gps.h"
#include "v2air.h"
#include "v2proto.h"
#include <string.h>
#include <stdlib.h>

/* Phase 4 (gate review fix): per-slot staging. The event queue holds up
 * to QUEUE_SIZE entries, so QUEUE_SIZE slots guarantee every queued
 * EVENT_LORA_TX_AIR owns its buffer. A single shared staging buffer lost
 * the first of two back-to-back air TX commands (both events pointed at
 * the same memory). */
static V2AirTx_t airTxBuffers[QUEUE_SIZE];
static uint8_t airTxSlot;

V2AirTx_t *air_tx_immediate(void) {
  // the CURRENT slot: callers fill it and MUST call air_tx_commit() only
  // after their EVENT_LORA_TX_AIR was actually queued - on a full queue
  // the event is dropped and the same slot is reused on the next attempt
  // (prevents aliasing a queued event's buffer when >QUEUE_SIZE air TX
  // events would be staged inside one loop tick)
  return &airTxBuffers[airTxSlot];
}

void air_tx_commit(void) {
  airTxSlot = (uint8_t)((airTxSlot + 1) % QUEUE_SIZE);
}

void processLoRaTxAir(AppContext_t *context, V2AirTx_t *pkt) {
  if (v2_debug_enabled()) {
    char dbg[32];
    const char p[] = "TX start ";
    memcpy(dbg, p, sizeof(p) - 1);
    itoa(pkt->len, dbg + sizeof(p) - 1, 10);
    strcat(dbg + strlen(dbg), " mode=");
    itoa(context->lora->currentMode, dbg + strlen(dbg), 10);
    strcat(dbg + strlen(dbg), "\n");
    v2_send_dbg(dbg);
  }
  LoRa_Transmit(context->lora, pkt->frame, pkt->len);
}

void processLoRaGpsTx(AppContext_t *context, GpsPacket_t *packet) {
  // Phase 3.2: v2 air TELEMETRY, compact form (src only, spec §7.4/§7.5)
  V2AirTx_t *t = air_tx_immediate();
  t->len = (uint8_t)v2air_build(t->frame, context->uid, V2AIR_BROADCAST,
                                V2AIR_TELEMETRY, (const uint8_t *)packet,
                                GPS_PACKET_SIZE);
  LoRa_Transmit(context->lora, t->frame, t->len);
}

