#ifndef UNIT_TEST_USB_H
#define UNIT_TEST_USB_H

/* Host-side replacement for the firmware's CubeMX usb.h (Phase 1.1 removed
   the ST-CDC types). Force-included via -DUSB_H when building usb.c for the
   host test library; the tud_cdc_* calls resolve to fakes.c. */

#include <stdbool.h>
#include <stdint.h>

void print(char *tx_buffer);
void print_byte(uint8_t byte);
void print_bytes(uint8_t *bytes, uint8_t len);
void print_flush(void);
void USB_ClockInit(void);

#endif
