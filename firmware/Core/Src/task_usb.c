#include "usb.h"
#include "tusb.h"
#include "app_context.h"
#ifdef APP_LINKTEST
#include "command.h"
#else
#include "v2proto.h"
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
    // Phase 2.x: the v2 binary protocol. Drain CDC bytes into the framer
    // (run-to-completion in the main loop, never from an IRQ), run the
    // periodic v2 work, then flush the TX ring.
    uint8_t buf[64];
    while (tud_cdc_connected() && tud_cdc_available())
    {
        uint32_t count = tud_cdc_read(buf, sizeof(buf));
        if (count == 0) break;
        v2_usb_rx(context, buf, count);
    }
    v2_poll(context);
    v2_flush();
#endif
}
