/* Host-side fakes for SimpleTracker unit tests. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "stm32f0xx_hal.h"
#include "main.h"
#include "led.h"
#include "lora.h"
#include "spi.h"
#include "tim.h"
#include "usart.h"
#include "usb.h"
#include "flash.h"

UART_HandleTypeDef huart2;
SPI_HandleTypeDef hspi1;
TIM_HandleTypeDef htim16;

static uint32_t fake_tick = 0;
static uint32_t fake_uid[3] = {1, 2, 3};
static int fake_reboot_count = 0;
static int fake_dfu_calls = 0;

static char fake_print_buffer[4096];
static size_t fake_print_len = 0;

static uint8_t fake_tx_buffer[256];
static uint8_t fake_tx_len = 0;
static int fake_tx_calls = 0;
static uint32_t fake_tx_freq = 0;
static uint8_t fake_tx_sf = 0;
static uint8_t fake_tx_bw = 0;
static int fake_config_calls = 0;
static int fake_rx_calls = 0;
static int fake_led_sequence_calls = 0;

static uint16_t fake_flash[1024];
static uint32_t fake_flash_last_write_address = 0;
static int fake_flash_writes = 0;

uint32_t HAL_GetTick(void) { return fake_tick; }
uint32_t HAL_GetUIDw0(void) { return fake_uid[0]; }
uint32_t HAL_GetUIDw1(void) { return fake_uid[1]; }
uint32_t HAL_GetUIDw2(void) { return fake_uid[2]; }

void HAL_NVIC_SystemReset(void) { fake_reboot_count++; }
void Error_Handler(void) { }

/* dfu.c is not compiled into the host build; the command handler calls this
 * fake so tests can assert the DFU handover was requested. */
void dfu_enter_bootloader(void) { fake_dfu_calls++; }

HAL_StatusTypeDef HAL_FLASH_Unlock(void) { return HAL_OK; }
HAL_StatusTypeDef HAL_FLASH_Lock(void) { return HAL_OK; }
HAL_StatusTypeDef HAL_FLASH_Program(uint32_t type, uint32_t address, uint64_t data) {
  (void)type;
  (void)address;
  (void)data;
  return HAL_OK;
}
HAL_StatusTypeDef HAL_FLASHEx_Erase(FLASH_EraseInitTypeDef *init, uint32_t *error) {
  (void)init;
  if (error) *error = 0;
  return HAL_OK;
}
HAL_StatusTypeDef HAL_UART_Receive_IT(UART_HandleTypeDef *huart, uint8_t *buf, uint16_t len) {
  (void)huart; (void)buf; (void)len;
  return HAL_OK;
}
void __HAL_UART_CLEAR_FLAG(UART_HandleTypeDef *huart, uint32_t flag) {
  (void)huart; (void)flag;
}

/* newlib-style itoa used throughout the firmware; glibc does not provide it. */
char *itoa(int value, char *result, int base) {
  char tmp[32];
  int i = 0;
  int negative = 0;
  unsigned int v;

  if (base < 2 || base > 36) { *result = '\0'; return result; }
  if (value < 0 && base == 10) { negative = 1; v = (unsigned int)(-(value + 1)) + 1U; }
  else { v = (unsigned int)value; }

  if (v == 0) tmp[i++] = '0';
  while (v != 0) {
    unsigned int digit = v % (unsigned int)base;
    tmp[i++] = (digit < 10) ? (char)('0' + digit) : (char)('a' + digit - 10);
    v /= (unsigned int)base;
  }
  if (negative) tmp[i++] = '-';

  int out = 0;
  while (i > 0) result[out++] = tmp[--i];
  result[out] = '\0';
  return result;
}

void led(LedHandle *hled, LedState state) { (void)hled; (void)state; }
void led_init(LedHandle *hled, GPIO_TypeDef *port, uint16_t pin) { (void)hled; (void)port; (void)pin; }
void led_reset_sequence(LedHandle *hled) { (void)hled; }
void led_add_number_sequence(LedHandle *hled, const uint16_t number) { (void)hled; (void)number; }
void led_add_sequence(LedHandle *hled, const int8_t *const seq) {
  (void)hled; (void)seq; fake_led_sequence_calls++;
}
void led_blink(LedHandle *hled) { (void)hled; }

void LoRa_Init(LoRa_t *l) { (void)l; }
void LoRa_Reset(LoRa_t *l) { (void)l; }
void LoRa_SetFrequency(LoRa_t *l, uint32_t f) { (void)l; (void)f; }
void LoRa_ApplyConfig(LoRa_t *l, uint32_t f, uint8_t sf, uint8_t bw) {
  (void)l;
  fake_tx_freq = f;
  fake_tx_sf = sf;
  fake_tx_bw = bw;
  fake_config_calls++;
}
void LoRa_Transmit(LoRa_t *l, uint8_t *data, uint8_t length) {
  (void)l;
  fake_tx_len = length;
  memcpy(fake_tx_buffer, data, fake_tx_len);
  fake_tx_buffer[fake_tx_len] = '\0';
  fake_tx_calls++;
}
void LoRa_Receive(LoRa_t *l, uint32_t timeout) { (void)l; (void)timeout; fake_rx_calls++; }

/* Canned packet returned by the LoRa_ReadPacket fake (empty by default). */
static uint8_t fake_rx_packet[128];
static uint8_t fake_rx_packet_len = 0;
static int8_t fake_rx_rssi = -60;

uint8_t LoRa_ReadPacket(LoRa_t *l, uint8_t *buf, uint8_t maxLen, LoRaRxInfo_t *info) {
  (void)l;
  uint8_t n = fake_rx_packet_len;
  if (n > maxLen) n = maxLen;
  if (n) memcpy(buf, fake_rx_packet, n);
  if (info) {
    info->length = n;
    info->rssi = fake_rx_rssi;
    info->snr = 0;
  }
  return n;
}
void LoRa_IrqHandler(LoRa_t *l) { (void)l; }

/* IRQ-safe event take: on the host there is no interrupt concurrency, but
 * keep the same read+clear semantics so tests exercise the logic. */
uint32_t LoRa_TakeEvents(LoRa_t *l) {
  uint32_t ev = (uint32_t)l->events;
  l->events = (LoRaEvent_t)0;
  return ev;
}
bool LoRa_TakeEvent(LoRa_t *l, uint32_t mask) {
  bool taken = (l->events & (LoRaEvent_t)mask) != 0;
  if (taken) l->events = (LoRaEvent_t)((uint32_t)l->events & ~mask);
  return taken;
}
void LoRa_SetLdro(LoRa_t *l, uint8_t ldro) { (void)l; l->ldroEnabled = ldro ? 1 : 0; }

/* Single static LoRa object for task-level tests (task_lora reads
 * context->lora->events; Python must not mirror the struct). */
static LoRa_t fake_lora;

LoRa_t *test_new_lora(void) {
  memset(&fake_lora, 0, sizeof(fake_lora));
  return &fake_lora;
}
void test_set_lora_events(LoRa_t *lora, uint32_t mask) {
  if (lora) lora->events = (LoRaEvent_t)mask;
}
uint32_t test_get_lora_events(LoRa_t *lora) {
  return lora ? (uint32_t)lora->events : 0;
}

/* In-memory half-word flash, addressed as byte offsets like the real driver. */Flash_Result flash_read(uint32_t address, uint16_t *data, uint8_t len) {
  uint32_t index = address / 2;
  for (uint8_t i = 0; i < len; i++) {
    if (index + i >= sizeof(fake_flash) / sizeof(fake_flash[0])) return Flash_Err;
    data[i] = fake_flash[index + i];
  }
  return Flash_Ok;
}
Flash_Result flash_write(uint32_t address, uint16_t *data, uint8_t len) {
  uint32_t index = address / 2;
  fake_flash_last_write_address = address;
  for (uint8_t i = 0; i < len; i++) {
    if (index + i >= sizeof(fake_flash) / sizeof(fake_flash[0])) return Flash_Err;
    fake_flash[index + i] = data[i];
    fake_flash_writes++;
  }
  return Flash_Ok;
}
Flash_Result flash_erase(void) {
  for (size_t i = 0; i < sizeof(fake_flash) / sizeof(fake_flash[0]); i++) fake_flash[i] = 0xFFFF;
  return Flash_Ok;
}

/* Test control helpers exported to Python via ctypes. */
void test_set_tick(uint32_t tick) { fake_tick = tick; }void test_set_uid(uint32_t w0, uint32_t w1, uint32_t w2) {
  fake_uid[0] = w0; fake_uid[1] = w1; fake_uid[2] = w2;
}
void test_reset_hal(void) {
  fake_tick = 0;
  fake_reboot_count = 0;
  fake_dfu_calls = 0;
  fake_print_len = 0;
  fake_print_buffer[0] = '\0';
  fake_tx_calls = 0;
  fake_tx_len = 0;
  fake_tx_buffer[0] = '\0';
  fake_tx_freq = 0;
  fake_tx_sf = 0;
  fake_tx_bw = 0;
  fake_config_calls = 0;
  fake_rx_calls = 0;
  fake_rx_packet_len = 0;
  fake_rx_rssi = -60;
  fake_lora.events = (LoRaEvent_t)0;
  fake_led_sequence_calls = 0;
  fake_flash_last_write_address = 0;
  fake_flash_writes = 0;
}
void test_flash_reset(void) { flash_erase(); fake_flash_writes = 0; }
void test_set_rx_packet(const uint8_t *data, uint8_t len, int8_t rssi) {
  if (len > sizeof(fake_rx_packet)) len = sizeof(fake_rx_packet);
  memcpy(fake_rx_packet, data, len);
  fake_rx_packet_len = len;
  fake_rx_rssi = rssi;
}
const char *test_print_output(void) { return fake_print_buffer; }
void test_print_clear(void) { fake_print_len = 0; fake_print_buffer[0] = '\0'; }
const uint8_t *test_tx_data(void) { return fake_tx_buffer; }
uint8_t test_tx_length(void) { return fake_tx_len; }
int test_tx_calls(void) { return fake_tx_calls; }
uint32_t test_tx_freq(void) { return fake_tx_freq; }
uint8_t test_tx_sf(void) { return fake_tx_sf; }
uint8_t test_tx_bw(void) { return fake_tx_bw; }
int test_config_calls(void) { return fake_config_calls; }
int test_rx_calls(void) { return fake_rx_calls; }
int test_led_sequence_calls(void) { return fake_led_sequence_calls; }
int test_reboot_count(void) { return fake_reboot_count; }
int test_dfu_calls(void) { return fake_dfu_calls; }
uint32_t test_flash_last_write_address(void) { return fake_flash_last_write_address; }
int test_flash_writes(void) { return fake_flash_writes; }

/* ---- Fake CDC TX fifo (drives the real print() logic in usb.c) ---- */

#define FAKE_CDC_TX_CAPACITY 64
static char fake_cdc_tx[FAKE_CDC_TX_CAPACITY];
static uint16_t fake_cdc_tx_len;
static bool fake_cdc_connected = true;  // tests expect print() capture by default

bool tud_cdc_connected(void) { return fake_cdc_connected; }

uint32_t tud_cdc_write(char const *buffer, uint32_t bufsize) {
  /* Acceptance is capped by the fake fifo (models the real 64 B CDC FIFO,
     which is what made the pre-1.2 print() truncate); everything offered is
     also captured in order for test_print_output()/firmware.printed. */
  uint32_t space = FAKE_CDC_TX_CAPACITY - fake_cdc_tx_len;
  uint32_t n = (bufsize < space) ? bufsize : space;
  memcpy(fake_cdc_tx + fake_cdc_tx_len, buffer, n);
  fake_cdc_tx_len += (uint16_t)n;
  if (fake_print_len + bufsize >= sizeof(fake_print_buffer)) {
    bufsize = sizeof(fake_print_buffer) - fake_print_len - 1;
  }
  memcpy(fake_print_buffer + fake_print_len, buffer, bufsize);
  fake_print_len += bufsize;
  fake_print_buffer[fake_print_len] = '\0';
  return n;
}

void tud_cdc_write_flush(void) {}

void test_cdc_reset(bool connected) {
  fake_cdc_connected = connected;
  fake_cdc_tx_len = 0;
}

uint16_t test_cdc_fifo_len(void) { return fake_cdc_tx_len; }

/* Host "reads" bytes off the fake fifo (USB IN poll), freeing space. */
uint16_t test_cdc_read(char *out, uint16_t len) {
  uint16_t n = (len < fake_cdc_tx_len) ? len : fake_cdc_tx_len;
  memcpy(out, fake_cdc_tx, n);
  memmove(fake_cdc_tx, fake_cdc_tx + n, fake_cdc_tx_len - n);
  fake_cdc_tx_len -= n;
  return n;
}
