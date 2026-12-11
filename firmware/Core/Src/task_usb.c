#include "usb.h"
#include "tusb.h"
#include "app_context.h"
#ifdef APP_LINKTEST
#include "command.h"
#endif

void task_usb(AppContext_t *context)
{
    tud_task();
    print_flush();  // drain any print() bytes the CDC FIFO could not take

#ifdef APP_LINKTEST
    // bench linktest console: v1 ASCII command parser (kept for the bench
    // build only; the product build speaks the v2 binary protocol).
    if (tud_cdc_connected())
    {
        while (tud_cdc_available())
        {
            uint8_t buf[64];
            uint32_t count = tud_cdc_read(buf, sizeof(buf));

            cmd_read_input((char *)buf, count);
        }
    }
#else
    // Phase 2.1 installs the v2 binary RX dispatcher here (v2proto).
    // Until then received bytes are ignored: the device "responds only to
    // garbage" between Phase 2.0 and 2.1 by design (migration plan).
#endif
}
