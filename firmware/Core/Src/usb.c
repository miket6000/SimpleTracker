#include "usb.h"
#include "tusb.h"
#include <stdlib.h>

void print(char *str)
{
    if (!tud_cdc_connected()) return;

    uint32_t len = strlen(str);

    tud_cdc_write(str, len);
    tud_cdc_write_flush();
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
  // TinyUSB's dcd_stm32_fsdev drives the USB peripheral itself (Phase 1.1:
  // the ST HAL_PCD stack was removed). All it needs from us is the
  // peripheral clock and the shared USB interrupt.
  __HAL_RCC_USB_CLK_ENABLE();

  HAL_NVIC_SetPriority(USB_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(USB_IRQn);
}
