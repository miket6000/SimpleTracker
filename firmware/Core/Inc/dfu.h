#ifndef DFU_H
#define DFU_H

/**
 * Hand control to the STM32F042 ROM USB DFU bootloader (0483:df11) without
 * the BOOT0 jumper. The caller must send its USB response first; this
 * function starts with a short settle delay so it reaches the host, then:
 *
 *   1. detaches from USB (force reset + power down of the USB cell),
 *   2. erases flash page 0 — required because the F04x ROM bootloader
 *      performs an "empty check" on the first flash word at entry and jumps
 *      straight back to the user app unless it is erased,
 *   3. remaps system memory into the 0x00000000 boot alias (Cortex-M0 has
 *      no VTOR) and jumps to the bootloader vector table at 0x1FFFC400
 *      (AN2606, STM32F04xxx).
 *
 * Never returns. No option bytes are touched, so the manual BOOT0 recovery
 * path stays available. If the jump is missed, the device looks dead until
 * the next power cycle, where the empty check enters DFU anyway.
 */
void dfu_enter_bootloader(void);

#endif // DFU_H
