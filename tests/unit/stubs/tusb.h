#ifndef UNIT_TEST_TUSB_H
#define UNIT_TEST_TUSB_H

/* Minimal TinyUSB CDC stand-in so the real usb.c print() logic can be
   compiled into the host test library; behaviour lives in fakes.c. */

#include <stdbool.h>
#include <stdint.h>

#define CFG_TUD_CDC_TX_BUFSIZE 64

bool tud_cdc_connected(void);
uint32_t tud_cdc_write(char const *buffer, uint32_t bufsize);
void tud_cdc_write_flush(void);
void tud_task(void);

#endif
