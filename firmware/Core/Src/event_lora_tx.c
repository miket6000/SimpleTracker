#include "event_processors.h"
#include "config.h"
#include "led_sequences.h"
#include "lora.h"
#include "gps.h"
#include "v2air.h"
#include <string.h>

char loraTxBuffer[LORA_MAX_MSG_LEN];

void processLoRaTx(AppContext_t *context, char *loraTxPayload) {
//  led_add_sequence(context->led, lora_tx_sequence);
  // UID_STR_LENGTH includes the trailing NUL, so copy only the eight UID
  // characters and terminate the buffer explicitly before appending.
  memcpy(loraTxBuffer, context->uidStr, UID_STR_LENGTH - 1);
  loraTxBuffer[UID_STR_LENGTH - 1] = ' ';
  strcpy(&loraTxBuffer[UID_STR_LENGTH], loraTxPayload);
  //if (LoRa_checkTransmit(context->lora) != LORA_STATUS_BUSY) {
  LoRa_Transmit(context->lora, (uint8_t *)loraTxBuffer, strlen(loraTxBuffer));
  //}
}

/* Phase 3.1: v2 binary air TX. Callers fill the buffer returned by
 * air_tx_immediate() (GS-initiated frames: INQ_REQ/PAIR_CMD/VOLT_REQ/
 * SEND_AIR) and queue EVENT_LORA_TX_AIR with it. One writer per command
 * (the v2 dispatcher is one-in-flight). */
static V2AirTx_t airTxImmediate;

V2AirTx_t *air_tx_immediate(void) { return &airTxImmediate; }

void processLoRaTxAir(AppContext_t *context, V2AirTx_t *pkt) {
  LoRa_Transmit(context->lora, pkt->frame, pkt->len);
}

void processLoRaGpsTx(AppContext_t *context, GpsPacket_t *packet) {
  // Build binary frame: "<uid> " (9 bytes) + GPS_PACKET_SIZE (19 bytes)
  uint8_t len = 0;
  memcpy(&loraTxBuffer[0], context->uidStr, 8);
  len += 8;
  loraTxBuffer[len++] = ' ';
  memcpy(&loraTxBuffer[len], packet, GPS_PACKET_SIZE);
  len += GPS_PACKET_SIZE;
  LoRa_Transmit(context->lora, (uint8_t *)loraTxBuffer, len);
}

