#ifndef EVENT_PROCESSORS_H 
#define EVENT_PROCESSORS_H

#include "app_context.h"
#include "event.h"
#include "gps.h"
#include "v2air.h"

void processGPSData(AppContext_t *context, char *nmeaSentence);
void processLoRaRx(AppContext_t *context, char *message, uint8_t len);
void processLoRaTxAir(AppContext_t *context, V2AirTx_t *pkt);
V2AirTx_t *air_tx_immediate(void);
void air_tx_commit(void);
void processLoRaGpsTx(AppContext_t *context, GpsPacket_t *packet);
void processLoRaTxDone(AppContext_t *context);

#endif // EVENT_PROCESSORS_H
