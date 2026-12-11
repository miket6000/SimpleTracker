#ifndef LORA_ARBITRATION_H
#define LORA_ARBITRATION_H

#include "app_context.h"
#include <stdint.h>
#include <stdbool.h>

// Configuration for random slot delay
// Note: LoRa packets can take up to 500ms to transmit, so slot width should be >= 500ms
#define LORA_MIN_SLOT_DELAY_MS   0     // Minimum delay in milliseconds
// Max slot must stay CLEAR of the tracker's own RX window expiry
// (LORA_RX_TIMEOUT_MS = 5000): a reply scheduled at +5000 ms fires on the
// same millisecond the SX1262's RX timeout transitions, and the SET_TX is
// dropped - bench-verified: the 5000 ms slot never transmitted (TX start
// without TX done, no RF out), every slot <= 4500 works (2026-12-12).
#define LORA_MAX_SLOT_DELAY_MS   4000  // 9 x 500 ms slots
#define LORA_SLOT_INTERVAL_MS    500   // Duration of each time slot in ms

/**
 * Schedule a delayed LoRa response using random slot allocation.
 * The response payload will be routed through EVENT_LORA_TX so that
 * the sender UID is automatically prefixed by processLoRaTx().
 *
 * @param responseData   Pointer to the response payload string (will be copied)
 * @param responseLength Length of the response data
 */
void lora_schedule_delayed_response(uint8_t *responseData, uint16_t responseLength);

/**
 * Poll for a pending delayed response and fire it when the delay expires.
 * Call this from the task scheduler (task_build), i.e. with a plain
 * void* callback signature like the other task callbacks.
 *
 * @param parameter Unused; present for the task_build callback signature
 */
void lora_process_delayed_response(void *parameter);

/**
 * Calculate a random delay within the configured slot range.
 *
 * @return Random delay in milliseconds
 */
uint32_t lora_calculate_random_delay(void);

/**
 * Seed the pseudo-random number generator for slot delay calculation.
 *
 * @param seed The seed value (typically use the device UID for uniqueness)
 * Call this early in main() before any LoRa commands are received.
 */
void lora_seed_prng(uint32_t seed);

#ifdef UNIT_TEST
void unit_test_reset_arbitration(void);
#endif

#endif // LORA_ARBITRATION_H
