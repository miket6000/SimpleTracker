#include "event_processors.h"
#include "config.h"
#include "led_sequences.h"
#include "lora.h"
#include "gps.h"
#include "v2air.h"
#include "v2proto.h"
#include <string.h>
#include <stdlib.h>

/* Phase 3.1: v2 binary air TX. Callers fill the buffer returned by
 * air_tx_immediate() (GS-initiated frames: INQ_REQ/PAIR_CMD/VOLT_REQ/
 * SEND_AIR) and queue EVENT_LORA_TX_AIR with it. One writer per command
 * (the v2 dispatcher is one-in-flight). */
static V2AirTx_t airTxImmediate;

V2AirTx_t *air_tx_immediate(void) { return &airTxImmediate; }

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

