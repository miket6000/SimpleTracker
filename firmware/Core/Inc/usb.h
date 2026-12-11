#ifndef USB_H
#define USB_H

#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "stm32f0xx_hal.h"

void print(char *tx_buffer);
void print_byte(uint8_t byte);
void print_bytes(uint8_t *bytes, uint8_t len);
void print_flush(void);

void USB_ClockInit(void);
#endif // USB_H
