#include "usb.h"
#include "tusb.h"
#include <stdlib.h>
#include <string.h>

// Pending TX bytes the CDC FIFO could not take yet (H2 fix, Phase 1.2).
// v1 responses are <= 128 B, so hold capacity 256 + FIFO 256 is ample.
static char     tx_hold[CFG_TUD_CDC_TX_BUFSIZE];
static uint16_t tx_hold_len = 0;

// Push as much of tx_hold into the CDC TX FIFO as it accepts.
// Non-blocking; returns the number of bytes accepted.
static uint32_t tx_drain(void)
{
    uint32_t pushed = 0;
    while (tx_hold_len > 0) {
        uint32_t n = tud_cdc_write(tx_hold + pushed, tx_hold_len);
        if (n == 0) break;
        pushed += n;
        tx_hold_len -= (uint16_t)n;
    }
    if (pushed > 0) {
        // compact the remainder to the front (overlapping: no memcpy)
        for (uint16_t i = 0; i < tx_hold_len; i++) {
            tx_hold[i] = tx_hold[pushed + i];
        }
    }
    if (tx_hold_len == 0) {
        tud_cdc_write_flush();
    }
    return pushed;
}

void print(char *str)
{
    if (!tud_cdc_connected()) {
        tx_hold_len = 0;  // dropped while disconnected; don't replay later
        return;
    }

    // H2 (Phase 1.2): tud_cdc_write() only accepts what fits in the CDC TX
    // FIFO; bytes beyond that were silently truncated. Stage the remainder
    // and let print_flush() (task_usb tick) drain it without busy-waiting.
    tx_drain();

    size_t len = strlen(str);
    if (tx_hold_len == 0) {
        // Fast path: write straight from the caller's buffer.
        uint32_t n = tud_cdc_write(str, len);
        str += n;
        len -= n;
        if (len == 0) {
            tud_cdc_write_flush();
            return;
        }
    }

    while (len > 0) {
        uint16_t space = (uint16_t)(sizeof(tx_hold) - tx_hold_len);
        uint16_t chunk = (len < space) ? (uint16_t)len : space;
        memcpy(tx_hold + tx_hold_len, str, chunk);
        tx_hold_len += chunk;
        str += chunk;
        len -= chunk;
        if (tx_hold_len == sizeof(tx_hold) && tx_drain() == 0) {
            break;  // FIFO full: hold waits for the next task_usb tick
        }
    }
}

void print_flush(void)
{
    if (tud_cdc_connected()) {
        tx_drain();
    }
}

void print_byte(uint8_t byte)
{
    char buf[3];
    //snprintf(buf, sizeof(buf), "%02X", byte);
    if (byte < 0x10) {
      buf[0] = '0';
      itoa(byte, buf+1, 2);
    } else {
      itoa(byte, buf, 3);
    }

    print(buf);
}

void print_bytes(uint8_t *bytes, uint8_t len)
{
    for (int i = 0; i < len; i++)
    {
        print_byte(bytes[i]);
        print(" ");
    }
}

void USB_ClockInit(void)
{
#ifdef UNIT_TEST
  // host test build: the HAL clock/NVIC calls are stubbed away
#else
  // TinyUSB's dcd_stm32_fsdev drives the USB peripheral itself (Phase 1.1:
  // the ST HAL_PCD stack was removed). All it needs from us is the
  // peripheral clock and the shared USB interrupt.
  __HAL_RCC_USB_CLK_ENABLE();

  HAL_NVIC_SetPriority(USB_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(USB_IRQn);
#endif
}
