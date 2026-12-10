/**
 * @file  dfu.c
 * @brief Software entry into the STM32F042 system memory (ROM) DFU bootloader.
 *
 * The F04x system bootloader (0x1FFFC400, AN2606: system memory
 * 0x1FFFC400-0x1FFFF7FF) runs its "empty check" at startup: if the first
 * flash word is erased it stays in the bootloader, otherwise it remaps the
 * boot alias back to main flash and jumps to the user app. Erasing flash
 * page 0 (the vector table page) before the jump is therefore what makes
 * DFU mode stick, and it is the same state a blank chip boots with, so the
 * entry path is the well-tested one.
 *
 * Side effects to be aware of:
 *  - The CDC device disappears and the device re-enumerates as 0483:df11.
 *  - Page 0 stays erased until new firmware is flashed, so every power
 *    cycle re-enters DFU until a valid image is written at 0x08000000.
 *  - The settings/info page at 0x08007C00 is NOT touched, and neither are
 *    the option bytes (BOOT0 pin recovery is preserved).
 *
 * Deliberately minimal: this MCU image is within bytes of its 31 KB budget,
 * so the code reuses already-linked HAL calls instead of open-coding flash
 * and clock register sequences.
 */
#include "dfu.h"
#include "stm32f0xx_hal.h"

void dfu_enter_bootloader(void) {
  // Give the caller's response a moment to leave the wire before the USB
  // cell is torn down and the CDC device disappears from the host.
  HAL_Delay(50);

  __disable_irq();

  // Detach from the host: force reset + power down drops the internal D+
  // pull-up, so the host sees the CDC device disconnect. The ROM DFU
  // re-initialises the cell itself and re-enumerates as 0483:df11.
  USB->CNTR = USB_CNTR_FRES | USB_CNTR_PDWN;

  // Silence every interrupt source before touching flash and the remap:
  // with page 0 erased a stray interrupt would fetch a 0xFFFFFFFF vector.
  SysTick->CTRL = 0;
  NVIC->ICER[0] = 0xFFFFFFFFUL; // Cortex-M0: one word covers all 32 IRQs
  NVIC->ICPR[0] = 0xFFFFFFFFUL; // and clear anything already latched

  // Erase flash page 0 (vector table page, 0x08000000..0x080003FF).
  HAL_FLASH_Unlock();
  static const FLASH_EraseInitTypeDef erase = {TYPEERASE_PAGES, 0x08000000UL, 1};
  uint32_t pageError;
  HAL_FLASHEx_Erase(&erase, &pageError);

  // Map system memory at 0x00000000; the Cortex-M0 has no VTOR, so the
  // bootloader's exception vectors must appear in the boot alias region.
  RCC->APB2ENR |= RCC_APB2ENR_SYSCFGEN;
  (void)RCC->APB2ENR; // settle delay after enabling the peripheral clock
  SYSCFG->CFGR1 = SYSCFG_CFGR1_MEM_MODE_0;

  // Bootloader needs its interrupts (USB), so unmask before the jump.
  __enable_irq();
  volatile uint32_t *sysmem = (volatile uint32_t *)0x1FFFC400UL;
  __set_MSP(sysmem[0]);
  ((void (*)(void))sysmem[1])();

  // Never reached: the bootloader jumps away, it does not return.
  __builtin_unreachable();
}
