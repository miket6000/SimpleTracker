#ifndef LORA_DISCOVERY_H
#define LORA_DISCOVERY_H

#include <stdint.h>
#include <stdbool.h>

#define DISCOVERY_MAX_RESPONSES  10
#define DISCOVERY_UID_LEN        8
#define DISCOVERY_WINDOW_MS      6000  // Must be > LORA_MAX_SLOT_DELAY_MS + worst-case TX time

/**
 * Start a discovery window. Clears any previous results.
 */
void discovery_start(void);

/**
 * Start a discovery window with a custom window/early-exit max (v2
 * DISCOVER args, spec §4.5). Clears any previous results.
 */
void discovery_start_ex(uint32_t window_ms, uint8_t max);

/**
 * End the window early (v2 DISCOVER_CANCEL). Results collected so far
 * stay readable until the next start.
 */
void discovery_cancel(void);

/**
 * Add a discovered device response (INQ_REP src, Phase 3.2 binary air).
 * Deduplicates by UID.
 *
 * @return true if added (new device), false if duplicate or full
 */
bool discovery_add_response(uint32_t uid, int16_t rssi);

/**
 * Check if the discovery window has elapsed (or the max unique count was
 * reached).
 *
 * @return true if the window has closed
 */
bool discovery_is_complete(void);

/**
 * Check if a discovery is currently in progress.
 *
 * @return true if active
 */
bool discovery_is_active(void);

/**
 * Access one collected row (for the v2 event stream).
 * @return true if row i exists
 */
bool discovery_get_row(uint8_t i, uint32_t *uid, int16_t *rssi);

/**
 * Get the number of responses collected so far.
 *
 * @return number of unique devices discovered
 */
uint8_t discovery_get_count(void);

#ifdef UNIT_TEST
void unit_test_reset_discovery(void);
#endif

#endif // LORA_DISCOVERY_H
