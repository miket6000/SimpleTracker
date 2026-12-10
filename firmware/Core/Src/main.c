/* USER CODE BEGIN Header */
/**
 ******************************************************************************
 * @file           : main.c
 * @brief          : Main program body
 ******************************************************************************
 * @attention
 *
 * Copyright (c) 2024 STMicroelectronics.
 * All rights reserved.
 *
 * This software is licensed under terms that can be found in the LICENSE file
 * in the root directory of this software component.
 * If no LICENSE file comes with this software, it is provided AS-IS.
 *
 ******************************************************************************
 */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "spi.h"
#include "tim.h"
#include "usart.h"
#include "gpio.h"
#include "adc.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include "clock.h"
#include "board.h"
#include "usb.h"
#include "usbd_conf.h"
#include "usbd_core.h"
#include "led.h"
#include "led_sequences.h"
#include "app_context.h"
#include "task.h"
#include "tasks.h"
#include "linktest.h"
#include "setting.h"
#include "filesystem.h"
#include "command.h"
#include "commands.h"
#include "gps.h"
#include "lora.h"
#include "lora_arbitration.h"
#include "lora_discovery.h"
#include "event.h"
#include "config.h"
#include <stdbool.h>
#include <stdlib.h>
#include "tusb.h"
#include "uid.h"
#include "boot_common.h"

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */
LedHandle status_led;
LoRa_t hlora;

AppContext_t appContext = {
  .gpsFix = false, 
  .led = &status_led, 
  .lora = &hlora,
  .mode = MODE_GROUND_STATION,
};

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
/* USER CODE BEGIN PFP */
/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

void load_settings() {
  uint8_t i = 0;
  Setting **settingList = get_settings();
  while (settingList[i] != NULL) {
    fs_read_config(settingList[i]->label, &settingList[i]->value);
    i++;
  }
}

void lora_init(LoRa_t *hlora) {
#ifdef APP_LINKTEST
  // no settings/filesystem in the linktest build: fixed bench defaults.
  // Runtime overrides happen through the CFG command in linktest.c.
  hlora->frequency        = 434000000UL;
  hlora->spreadingFactor  = LORA_SF9;
  hlora->bandwidth        = LORA_BW_62;
  hlora->codingRate       = LORA_CR_4_5;
  hlora->txPower          = LORA_TX_POWER_22_DBM;
  hlora->preambleLength   = 8;
  hlora->crcEnabled       = 0;
#else
  hlora->frequency = setting('f')->value;
  hlora->spreadingFactor = setting('s')->value;
  hlora->bandwidth = setting('b')->value;
  hlora->codingRate = setting('c')->value;
  hlora->txPower = setting('d')->value;
  hlora->preambleLength = setting('p')->value;
  hlora->crcEnabled = 0;
#endif

  hlora->nss_port = LORA_CS_GPIO_Port;
  hlora->nss_pin = LORA_CS_Pin;
  hlora->busy_port = LORA_BUSY_GPIO_Port;
  hlora->busy_pin = LORA_BUSY_Pin;
  hlora->reset_port = LORA_RST_GPIO_Port;
  hlora->reset_pin = LORA_RST_Pin;
  hlora->dio1_port = LORA_DIO1_GPIO_Port;
  hlora->dio1_pin = LORA_DIO1_Pin;
  hlora->hspi = &hspi1;

  LoRa_Init(hlora);
}

void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin)
{
    if (GPIO_Pin == LORA_DIO1_Pin)
    {
        LoRa_IrqHandler(appContext.lora);
    }
}

/* USER CODE END 0 */

/**
 * @brief  The application entry point.
 * @retval int
 */
int main(void) {
  boot_breadcrumb(1);   // main entered (bench build breadcrumbs, boot_common.h)

  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */
  boot_breadcrumb(2);   /* HAL_Init done */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();
  boot_breadcrumb(3);   /* clock done */

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_SPI1_Init();
  MX_USB_PCD_Init();   // sets up USB clock/pin mux; TinyUSB assumes it
  boot_breadcrumb(4);  /* GPIO+SPI+USB PCD init done */
#ifndef APP_LINKTEST
  MX_USART2_UART_Init();
  MX_TIM16_Init();
  MX_ADC_Init();
#endif
  /* USER CODE BEGIN 2 */

#ifndef APP_LINKTEST
  //led(&status_led, LED_ON);
  /* Initialize flash filesystem and load settings */
  fs_init();
  load_settings();
  led_init(&status_led, LED_GPIO_Port, LED_Pin);
  led_add_sequence(&status_led, idle_sequence);
#endif
  tusb_init();
  boot_breadcrumb(5);  /* tusb_init done */

#ifdef APP_LINKTEST
  /* linktest build: no GPS/LED/ADC/tasks/settings/arbitration.
     Same LoRa driver core + dedicated debug console (linktest.c). */
  lora_init(&hlora);
  linktest_boot(&appContext);

  while (1)
  {
    boot_breadcrumb(8);
    linktest_tick();
  }
#else
  /* populate appContext with values that are now available */
  //appContext.mode = setting('m')->value;

  //appContext.mode = MODE_TRACKER;
  appContext.mode = MODE_GROUND_STATION;
#ifndef APP_LINKTEST
  appContext.uid = UID_Get();
  strncpy(appContext.uidStr, UID_GetString(), 8);
  appContext.uidStr[8] = '\0';

  /* Seed the PRNG for LoRa collision avoidance with device UID */
  lora_seed_prng(appContext.uid);
  
  /* init command line interpreter */
  cmd_add("REBOOT", reboot, NULL);
  cmd_add("I", cmd_set_interactive, NULL);
  cmd_add("i", cmd_unset_interactive, NULL);
  cmd_add("R", print_remote, &appContext);
  cmd_add("L", print_str_ptr, &appContext.lastGpsSentence);
  cmd_add("T", transmit, &appContext);
  cmd_add("SCAN", scan, &appContext);
  cmd_add("PAIR", pair, &appContext);
  cmd_add("SET", set_config, NULL);
  cmd_add("GET", get_config, NULL);
  cmd_add("UID", print_str, &appContext.uidStr);
  cmd_add("D", discovery_read, &appContext);
  cmd_add("C", channel_switch, &appContext);
  //cmd_add("ERASE", erase_flash, NULL); 
  cmd_add("FACTORY", factory_reset, NULL);
  cmd_add("DFU", dfu, NULL);
#ifdef TEST_BUILD
  cmd_add("PING", ping_test, NULL);
  cmd_add("HELP", help, NULL);
  cmd_add("GPSINJ", gps_inject_command, &appContext);
  cmd_add("MODE", set_mode, &appContext);
#endif
  cmd_set_print_function(print); 

  /* Architecture description.
   * 
   * Low level drivers are primarily handled by a task scheduler. This includes polling 
   * the LoRa module, flashing LEDs and managing the USB Tx and Rx buffers. These task 
   * must happen in a timely manner for the operation of the tracker.
   *
   * Some task are interrupt driven, most notably the GPS receiver / parser and LoRa 
   * event completion.
   *
   * Higher level logic is taken care of using an event driven framework. For example,
   * the GPS rx interrupt will generate an event if it detects a valid GNGGA packet,
   * which then potentially creates a lora_tx event. 
   *
   */

  /* init lora & gps modules */
  //HAL_Delay(3000); // short delay to allow user to view init over serial.
  lora_init(&hlora);
  gps_init(&huart2);
#endif // !APP_LINKTEST

  /* create task, arguments are init_delay, period, callback, parameter */
  if (task_build(0, 100, task_led, &appContext) == NULL) {
    Error_Handler();
  }
  if (task_build(0, 100, task_lora, &appContext) == NULL) {
    Error_Handler();
  }
  if (task_build(0, 0, task_usb, &appContext) == NULL) {
    Error_Handler();
  }
  if (task_build(0, 2500, task_measure_voltage, &appContext) == NULL) {
    Error_Handler();
  }
  if (task_build(0, 10, task_gps, &appContext) == NULL) {
    Error_Handler();
  }
  if (task_build(0, 0, lora_process_delayed_response, &appContext) == NULL) {
    Error_Handler();
  }
  
  // Rx needs to be started once, will restart itself
  LoRa_Receive(&hlora, LORA_RX_TIMEOUT_MS);

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */

    // Time dependant task
    task_run();
    eventDispatcher(&appContext);
    //power_management();
  }
#endif // APP_LINKTEST

  /* USER CODE END 3 */
}

/* USER CODE BEGIN 4 */
/* USER CODE END 4 */

/**
 * @brief  This function is executed in case of error occurrence.
 * @retval None
 */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  boot_breadcrumb(BL_BOOTBCR_Fault);   // bench: flag fault for BL INFO post-mortem
  __disable_irq();
  
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}

#ifdef  USE_FULL_ASSERT
/**
 * @brief  Reports the name of the source file and the source line number
 *         where the assert_param error has occurred.
 * @param  file: pointer to the source file name
 * @param  line: assert_param error line source number
 * @retval None
 */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
