#include <stdlib.h>
#include "lora.h"
#include "v2proto.h"
#include "config.h"
#include "app_context.h"
#include "event.h"

char bufferA[LORA_MAX_MSG_LEN];
char bufferB[LORA_MAX_MSG_LEN];

char *lastLoraMessage = bufferA;
char *workingBuffer = bufferB;

void task_lora(AppContext_t *context, void *param) {
  LoRaRxInfo_t info;

  // Driver-level event handling runs in every mode. Ground stations receive
  // commands/ACKs, and paired trackers must keep listening too: gating this
  // on MODE_GROUND_STATION left a paired tracker's 5s RX window expired and
  // never re-armed, so it went deaf after entering tracker mode (and even a
  // frame inside the window was never read).

  // Phase 3.2: with the packet CRC enabled, a corrupt packet raises
  // CRC_ERROR (usually alongside RX_DONE). Drop the packet and swallow the
  // paired RX_DONE bit so the garbage payload is never processed.
  if (LoRa_TakeEvent(context->lora, LORA_EVENT_CRC_ERROR)) {
    LoRa_TakeEvent(context->lora, LORA_EVENT_RX_DONE);
    LoRa_Receive(context->lora, LORA_RX_TIMEOUT_MS);
  }

  // TX watchdog (Phase 3.3): the SX1262 intermittently accepts SET_TX
  // without ever raising TX_DONE. Past the spec's TX complete budget the
  // state machine is recovered to RX instead of wedging the link.
  else if (context->lora->txStartedMs != 0
      && (HAL_GetTick() - context->lora->txStartedMs) >= LORA_TX_BUDGET_MS) {
    context->lora->txStartedMs = 0;
    if (v2_debug_enabled()) {
      v2_send_dbg("TX stuck - recovered\n");
    }
    LoRa_Receive(context->lora, LORA_RX_TIMEOUT_MS);
  }

  // LoRa Rx Complete, collect packet, swap buffers, publish event.
  // LoRa_TakeEvent clears the bit atomically BEFORE processing, so an event
  // raised mid-processing survives for the next tick (a test-then-clear
  // here used to lose it and strand the radio in STDBY with no re-arm).
  else if (LoRa_TakeEvent(context->lora, LORA_EVENT_RX_DONE)) {

    uint8_t len = LoRa_ReadPacket(context->lora, (uint8_t *)workingBuffer, LORA_MAX_MSG_LEN, &info);
    workingBuffer[len] = '\0';

    if (len > 0) {
      char *tmpBuffer = lastLoraMessage;
      lastLoraMessage = workingBuffer;
      workingBuffer = tmpBuffer;

      context->rssi = info.rssi;
      context->loraRxLen = len;

      // Push new event for higher level code
      Event_t newEvent;
      newEvent.type = EVENT_LORA_RX;
      newEvent.data = lastLoraMessage;
      eventQueue_push(newEvent);
    }

    LoRa_Receive(context->lora, LORA_RX_TIMEOUT_MS);
  }

  // LoRa Rx Timeout, start again
  else if (LoRa_TakeEvent(context->lora, LORA_EVENT_TIMEOUT)) {
    LoRa_Receive(context->lora, LORA_RX_TIMEOUT_MS);
  }

  // LoRa transmission complete, push event for higher level handling
  else if (LoRa_TakeEvent(context->lora, LORA_EVENT_TX_DONE)) {
    Event_t txDoneEvent;
    txDoneEvent.type = EVENT_LORA_TX_DONE;
    txDoneEvent.data = NULL;
    eventQueue_push(txDoneEvent);
  }
}
