#ifndef UNIT_TEST_STM32F0XX_HAL_H
#define UNIT_TEST_STM32F0XX_HAL_H

#include <stdint.h>

typedef int HAL_StatusTypeDef;

typedef struct { int unit_test_dummy; } GPIO_TypeDef;
typedef struct { int unit_test_dummy; } SPI_HandleTypeDef;
typedef struct { int unit_test_dummy; } UART_HandleTypeDef;
typedef struct { int unit_test_dummy; } TIM_HandleTypeDef;

typedef struct {
  uint32_t TypeErase;
  uint32_t PageAddress;
  uint32_t NbPages;
} FLASH_EraseInitTypeDef;

#define HAL_OK               0
#define HAL_ERROR            1
#define FLASH_TYPEPROGRAM_HALFWORD 0
#define TYPEERASE_PAGES      0
#define UART_CLEAR_OREF      0

uint32_t HAL_GetTick(void);
void HAL_Delay(uint32_t ms);
uint32_t HAL_GetUIDw0(void);
uint32_t HAL_GetUIDw1(void);
uint32_t HAL_GetUIDw2(void);
void HAL_NVIC_SystemReset(void);
HAL_StatusTypeDef HAL_FLASH_Unlock(void);
HAL_StatusTypeDef HAL_FLASH_Lock(void);
HAL_StatusTypeDef HAL_FLASH_Program(uint32_t type, uint32_t address, uint64_t data);
HAL_StatusTypeDef HAL_FLASHEx_Erase(FLASH_EraseInitTypeDef *init, uint32_t *error);
HAL_StatusTypeDef HAL_UART_Receive_IT(UART_HandleTypeDef *huart, uint8_t *buf, uint16_t len);
HAL_StatusTypeDef HAL_UART_Transmit(UART_HandleTypeDef *huart, const uint8_t *data, uint16_t size, uint32_t timeout);
void __HAL_UART_CLEAR_FLAG(UART_HandleTypeDef *huart, uint32_t flag);

#endif
