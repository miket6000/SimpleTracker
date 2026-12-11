#include "lora_discovery.h"
#include "stm32f0xx_hal.h"
#include <string.h>

typedef struct {
  uint32_t uids[DISCOVERY_MAX_RESPONSES];
  int16_t  rssi[DISCOVERY_MAX_RESPONSES];
  uint8_t  count;
  uint8_t  max;      // v2 early-exit unique count (default DISCOVERY_MAX_RESPONSES)
  bool     active;
  uint32_t startTime;
  uint32_t windowMs;
} DiscoveryState_t;

static DiscoveryState_t discovery = { .count = 0, .active = false };

void discovery_start(void) {
  discovery_start_ex(DISCOVERY_WINDOW_MS, DISCOVERY_MAX_RESPONSES);
}

void discovery_start_ex(uint32_t window_ms, uint8_t max) {
  discovery.count = 0;
  discovery.active = true;
  discovery.startTime = HAL_GetTick();
  discovery.windowMs = window_ms;
  discovery.max = max ? max : DISCOVERY_MAX_RESPONSES;
}

void discovery_cancel(void) {
  discovery.active = false;
}

bool discovery_get_row(uint8_t i, uint32_t *uid, int16_t *rssi) {
  if (i >= discovery.count) return false;
  *uid = discovery.uids[i];
  *rssi = discovery.rssi[i];
  return true;
}

bool discovery_add_response(uint32_t uid, int16_t rssi) {
  if (!discovery.active || uid == 0) return false;

  // Check for duplicate
  for (uint8_t i = 0; i < discovery.count; i++) {
    if (discovery.uids[i] == uid) {
      return false;  // Already have this device
    }
  }

  // Add if space available
  if (discovery.count >= DISCOVERY_MAX_RESPONSES) {
    return false;
  }

  discovery.uids[discovery.count] = uid;
  discovery.rssi[discovery.count] = rssi;
  discovery.count++;
  return true;
}

bool discovery_is_complete(void) {
  if (!discovery.active) return false;
  return (HAL_GetTick() - discovery.startTime) >= discovery.windowMs
         || discovery.count >= discovery.max;
}

bool discovery_is_active(void) {
  return discovery.active;
}

uint8_t discovery_get_count(void) {
  return discovery.count;
}

#ifdef UNIT_TEST
void unit_test_reset_discovery(void) {
  discovery.count = 0;
  discovery.active = false;
  discovery.startTime = 0;
  discovery.windowMs = DISCOVERY_WINDOW_MS;
  discovery.max = DISCOVERY_MAX_RESPONSES;
}
#endif
