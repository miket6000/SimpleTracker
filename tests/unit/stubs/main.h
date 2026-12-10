#ifndef __MAIN_H
#define __MAIN_H

#include "stm32f0xx_hal.h"

#define SECONDS_TO_TICKS(x) ((x) * 1000)

void Error_Handler(void);

#endif
