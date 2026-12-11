#include "usb.h"
#include "gps.h"
#include "command.h"
#include "commands.h"
#include "dfu.h"
#include "app_context.h"
#include "setting.h"
#include "event.h"
#include "lora_discovery.h"
#include "lora.h"
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

void help(void *prameter) {
  Command *cmd_list = cmd_get_list();
  for (int i = 0; i < cmd_get_num_commands(); i++) {
    print(cmd_list[i].command);
    print(" - ");
    print(cmd_list[i].description != NULL ? cmd_list[i].description : "");
    print("\n");
  }
}

void print_uint32(void *parameter) {
  char buffer[8];
  itoa(*(uint32_t *)parameter, buffer, 10);
  print(buffer);
}

void print_int32(void *parameter) {
  char buffer[8];
  itoa(*(int32_t *)parameter, buffer, 10);
  print(buffer);
}

void print_uint16(void *parameter) {
  char buffer[8];
  itoa(*(uint16_t *)parameter, buffer, 10);
  print(buffer);
}

void print_int16(void *parameter) {
  char buffer[8];
  itoa(*(int16_t *)parameter, buffer, 10);
  print(buffer);
}

void print_uint8(void *parameter) {
  char buffer[8];
  itoa(*(uint8_t *)parameter, buffer, 10);
  print(buffer);
}

void print_int8(void *parameter) {
  char buffer[8];
  itoa(*(int8_t *)parameter, buffer, 10);
  print(buffer);
}

void print_str(void *parameter) {
  char *buffer = parameter;
  print(buffer);
}

void print_str_ptr(void *parameter) {
  char **buffer_ptr_ptr = parameter;
  print(*buffer_ptr_ptr);
}

void print_remote(void *parameter) {
  AppContext_t *context = parameter;
  print(context->lastLoraMessage);
  //context->lastLoraMessage = NULL;
}

void reboot(void *parameter) {
  HAL_NVIC_SystemReset();
}

void dfu(void *parameter) {
  (void)parameter;
  // Reply first, then hand over to the ROM DFU bootloader (never returns).
  print("OK");
  dfu_enter_bootloader();
}

void transmit(void *parameter) {
  AppContext_t  *context = parameter;
  char *cmd = cmd_get_param();
  if (cmd == NULL || strlen(cmd) < 10) {
    print("ERR");
    return;
  }

  // Route through EVENT_LORA_TX so processLoRaTx() prefixes our UID
  // Build the over-the-air payload into txPayload
  static char txPayload[48];
  strncpy(txPayload, cmd, sizeof(txPayload) - 1);
  txPayload[sizeof(txPayload) - 1] = '\0';

  Event_t txEvent;
  txEvent.type = EVENT_LORA_TX;
  txEvent.data = txPayload;
  eventQueue_push(txEvent);

  print("OK");
}

void scan(void *parameter) {
  // Send a broadcast UID request and start a discovery window
  // Over-the-air payload: "&ffffffffU"
  static char txPayload[] = "&ffffffffU";

  discovery_start();

  Event_t txEvent;
  txEvent.type = EVENT_LORA_TX;
  txEvent.data = txPayload;
  eventQueue_push(txEvent);

  print("OK");
}

void pair(void *parameter) {
  AppContext_t *context = parameter;

  // USB format: "PAIR <uid> <freq> <sf> <bw>"
  char *uidStr  = cmd_get_param();
  char *freqStr = cmd_get_param();
  char *sfStr   = cmd_get_param();
  char *bwStr   = cmd_get_param();

  if (uidStr == NULL || freqStr == NULL || sfStr == NULL || bwStr == NULL) {
    print("ERR");
    return;
  }

  uint32_t freq = (uint32_t)atol(freqStr);
  uint8_t sf    = (uint8_t)atoi(sfStr);
  uint8_t bw    = (uint8_t)atoi(bwStr);

  if (freq == 0) {
    print("ERR");
    return;
  }

  // Store config for Ground Station to apply when ACK is received.
  // Don't set pendingConfigSwitch — that flag is only for the
  // remote tracker's TX_DONE config switch path. Ground Station will change to new parameters on receiving
  // the ACK from the remote tracker.
  context->pendingFreq = freq;
  context->pendingSF   = sf;
  context->pendingBW   = bw;

  // Build over-the-air payload: "&<uid>T<freq>,<sf>,<bw>"
  static char txPayload[48];
  txPayload[0] = '&';
  txPayload[1] = '\0';
  strncat(txPayload, uidStr, sizeof(txPayload) - strlen(txPayload) - 1);
  strncat(txPayload, "T", sizeof(txPayload) - strlen(txPayload) - 1);
  char tmp[12];
  strncat(txPayload, itoa(freq, tmp, 10), sizeof(txPayload) - strlen(txPayload) - 1);
  strncat(txPayload, ",", sizeof(txPayload) - strlen(txPayload) - 1);
  strncat(txPayload, itoa(sf, tmp, 10), sizeof(txPayload) - strlen(txPayload) - 1);
  strncat(txPayload, ",", sizeof(txPayload) - strlen(txPayload) - 1);
  strncat(txPayload, itoa(bw, tmp, 10), sizeof(txPayload) - strlen(txPayload) - 1);

  Event_t txEvent;
  txEvent.type = EVENT_LORA_TX;
  txEvent.data = txPayload;
  eventQueue_push(txEvent);

  print("OK");
}

void set_config(void *parameter) {
  // Phase 1.5 (v1 M3): guard missing label/value tokens instead of
  // dereferencing NULL (crash) - reply NAK like other malformed input.
  char *label = cmd_get_param();
  char *value_str = label ? cmd_get_param() : NULL;
  if (!label || !label[0] || !value_str) {
    print("NAK");
    return;
  }
  Setting *s = setting(label[0]);
  if (s != NULL) {
    // Phase 1.3: the flash filesystem is deleted - settings are volatile
    // (runtime-only). They fall back to the compiled defaults on boot.
    uint32_t value = atoi(value_str);
    // Phase 1.6 stopgap: reject out-of-envelope modulation before applying
    // (the corrupt-prone cells are SF11/BW62.5 and SF12/BW125/BW62.5).
    if (label[0] == 's' || label[0] == 'b') {
      uint8_t sf = (label[0] == 's') ? (uint8_t)value
                                     : (uint8_t)setting('s')->value;
      uint8_t bw = (label[0] == 'b') ? (uint8_t)value
                                     : (uint8_t)setting('b')->value;
      if (!lora_envelope_ok(sf, bw)) {
        print("ERR");
        return;
      }
    }
    s->value = value;
    print("OK");
  } else {
    print("ERR"); // invalid label
  }
}

void get_config(void *parameter) {
  char *label = cmd_get_param();
  if (!label || !label[0]) {
    print("NAK");
    return;
  }
  Setting *s = setting(label[0]);
  if (s != NULL) {
    char str_buf[10] = {0};
    print(itoa(s->value, str_buf, 10));
  } else {
    print("ERR");
  }
}

void factory_reset(void *parameter) {
  // Phase 1.3: no flash filesystem - reset settings to compiled defaults and
  // reboot (nothing persisted, so nothing to erase).
  setting_reset();
  reboot(NULL);
}

void discovery_read(void *parameter) {
  if (!discovery_is_active() && discovery_get_count() == 0) {
    print("NONE");
  } else if (discovery_is_complete()) {
    char buf[128];
    discovery_get_results(buf, sizeof(buf));
    print(buf);
  } else {
    // Still in progress — report partial count
    char tmp[8];
    itoa(discovery_get_count(), tmp, 10);
    print("WAIT ");
    print(tmp);
  }
}

void channel_switch(void *parameter) {
  AppContext_t *context = parameter;

  // USB format: "C <freq> <sf> <bw>"  e.g. "C 434000000 9 4"
  char *freqStr = cmd_get_param();
  char *sfStr   = cmd_get_param();
  char *bwStr   = cmd_get_param();

  if (freqStr == NULL || sfStr == NULL || bwStr == NULL) {
    print("ERR");
    return;
  }

  uint32_t freq = (uint32_t)atol(freqStr);
  uint8_t sf    = (uint8_t)atoi(sfStr);
  uint8_t bw    = (uint8_t)atoi(bwStr);

  if (freq == 0) {
    print("ERR");
    return;
  }

  LoRa_ApplyConfig(context->lora, freq, sf, bw);
  LoRa_Receive(context->lora, LORA_RX_TIMEOUT_MS);
  context->pendingConfigSwitch = false;
  print("OK");
}

void set_mode(void *parameter) {
  AppContext_t *context = parameter;
  char *modeStr = cmd_get_param();
  if (modeStr == NULL) {
    print("ERR");
    return;
  }

  int mode = atoi(modeStr);
  if (mode != MODE_TRACKER && mode != MODE_GROUND_STATION) {
    print("ERR");
    return;
  }

  context->mode = mode;
  print("OK");
}

#ifdef TEST_BUILD
void ping_test(void *parameter) {
  print("PONG");
}

void gps_inject_command(void *parameter) {
  char *sentence = cmd_get_param();
  if (sentence == NULL) {
    print("ERR");
    return;
  }

  gps_inject_sentence(sentence);
  print("OK");
}
#endif

