#include "gps.h"
#include "usart.h"
#include <string.h>
#include "usb.h"

// GNSS receiver profile (see the config comments at gps_config_poll).
// 0 = uBlox SAM-M10Q (the field units, m10-branch hardware): a UBX
//     CFG-VALSET sets CFG_NAVSPG_DYNMODEL = 8 (airborne <4g).
// 1 = Quectel LC86G (the schematic revision on main): $PAIR080,3 Balloon.
#ifndef GPS_GNSS_PROFILE_QUECTEL
#define GPS_GNSS_PROFILE_QUECTEL 0
#endif

// GNSS config constants.
#if GPS_GNSS_PROFILE_QUECTEL
#define GPS_CFG_PAIR_BODY         "PAIR080,3"   // balloon navigation mode
#define GPS_CFG_FRAME_MAX         24U
#else
// UBX-CFG-VALSET, transaction-less, RAM layer: payload
//   [version 0][layer 0x01 RAM][reserved 0][size u16 = 5]
//   [key CFG_NAVSPG_DYNMODEL 0x20110021 LE][value 8 = airborne <4g]
// 14 bytes at 9600 ≈ 16 ms per attempt.
#define GPS_CFG_FRAME_MAX         18U
#endif
#define GPS_CFG_FIRST_ATTEMPT_MS  2500U         // module boots ~1-2 s
#define GPS_CFG_RETRY_SPACING_MS  2000U
#define GPS_CFG_MAX_ATTEMPTS      3U

static UART_HandleTypeDef *configUart = NULL;
static uint8_t  cfgAttempts = 0;
static uint32_t cfgNextMs = GPS_CFG_FIRST_ATTEMPT_MS;

static uint8_t rx_char;
static char bufferA[NMEA_SENTENCE_SIZE];
static char bufferB[NMEA_SENTENCE_SIZE];
uint8_t sentenceReady = 0;


char *rxBuffer = bufferA;
char *lastSentence = bufferB;


typedef enum {
  GPS_WAIT_START,
  GPS_MATCH_HEADER,
  GPS_COLLECT
} gps_state_t;

static volatile gps_state_t gpsState = GPS_WAIT_START;
// Accept any GGA talker: $GPGGA (GPS-only talker), $GNGGA (multi-
// constellation), etc. Positions 1-2 of the header are wildcarded at
// match time and restored into the collected sentence.
static const char header[] = "$xxGGA";
static volatile uint8_t headerIndex = 0;
static volatile uint8_t sentenceIndex = 0;
static char matchTalker1 = 'G';
static char matchTalker2 = 'N';

char *gps_get_field(char *nmeaSentence, uint8_t field) {
  const char delim[] = ",*";
  uint8_t field_start = 0;
  uint8_t field_size = 0;
  uint8_t count = 0;
  static char ret_field[10];

  for (uint8_t i = 0; i < NMEA_SENTENCE_SIZE; i++){
    if (nmeaSentence[i] == '\0') {
      // The last field has no trailing delimiter; return it when requested.
      if (count == field && i > field_start) {
        field_size = i - field_start;
        if (field_size >= sizeof(ret_field)) field_size = sizeof(ret_field) - 1;
        strncpy(ret_field, &nmeaSentence[field_start], field_size);
        ret_field[field_size] = '\0';
        return ret_field;
      }
      return NULL;
    }
    for (uint8_t d = 0; d < strlen(delim); d++) {
      if (nmeaSentence[i] == delim[d]) {
        count++;
        if (count > field) {
          field_size = i - field_start;
          if (field_size >= sizeof(ret_field)) field_size = sizeof(ret_field) - 1;
          strncpy(ret_field, &nmeaSentence[field_start], field_size);
          ret_field[field_size] = '\0';
          return ret_field;
        }
        field_start = i + 1;
      }
    }
  }
  return NULL;
}

void gps_init(UART_HandleTypeDef *huart) {
  //It's vital to clear the OREF flag if there has been any chance that more than a single character has been received before we get to this point.
  __HAL_UART_CLEAR_FLAG(huart, UART_CLEAR_OREF);
  HAL_UART_Receive_IT(huart, &rx_char, 1);
  configUart = huart;
}

// ---------------------------------------------------------------------------
// GNSS receiver configuration: higher-dynamic profile
//
// The field units are uBlox SAM-M10Q (m10-branch hardware; the LC86G
// schematic on main is a future revision). At the factory default
// dynamic model 0 ("portable") the position filter expects a walking
// pace: under boost it lags and then discards fixes (rocketry bench
// reports). The firmware applies CFG_NAVSPG_DYNMODEL = 8 (airborne <4g)
// via a transaction-less UBX-CFG-VALSET to the RAM layer:
//   payload [00][01][00][05 00][21 00 11 20][08]
// The RAM layer is volatile, so it is re-applied at every boot — nothing
// is written to the module's config layers beyond RAM. The module's
// UBX-ACK-ACK/NAK replies arrive on the same UART and are discarded by
// the NMEA parser. Also runs at the module's factory 9600 baud
// (usart.c) — 115200 was the LC86G value and read only garbage.
//
// Quectel LC86G profile (compile-time GPS_GNSS_PROFILE_QUECTEL): sends
// "$PAIR080,3*2D\r\n" — Balloon navigation mode, which weights vertical
// motion into the position solution and raises that module's 10 km
// ceiling to 80 km (500 m/s cap; the module mutes output beyond either).
// PAIR settings live in the module's RTC RAM, re-applied at every boot.
//
// The module may ignore config commands for a few seconds after
// power-up, hence the spaced retries. No ACK parsing: retries are
// idempotent sets.
// ---------------------------------------------------------------------------

#if GPS_GNSS_PROFILE_QUECTEL
uint16_t gps_build_pair_sentence(char *out, uint16_t outSize) {
  static const char body[] = GPS_CFG_PAIR_BODY;
  static const char HEX[] = "0123456789ABCDEF";
  const uint16_t bodyLen = (uint16_t)(sizeof(body) - 1);
  const uint16_t need = (uint16_t)(1 + bodyLen + 5);   // $body*hh\r\n
  if (outSize < need) {
    return 0;
  }
  uint8_t checksum = 0;
  for (const char *p = body; *p; p++) {
    checksum ^= (uint8_t)*p;
  }
  uint16_t pos = 0;
  out[pos++] = '$';
  for (const char *p = body; *p; p++) {
    out[pos++] = *p;
  }
  out[pos++] = '*';
  out[pos++] = HEX[(checksum >> 4) & 0x0F];
  out[pos++] = HEX[checksum & 0x0F];
  out[pos++] = '\r';
  out[pos++] = '\n';
  return pos;
}
#else
uint16_t gps_build_ubx_valset_dynmodel(char *out, uint16_t outSize) {
  static const uint8_t payload[] = {
    0x00,                 // version 0: transaction-less, layer bitfield
    0x01,                 // layer: RAM only
    0x00,                 // reserved
    0x05, 0x00,           // size: 4-byte key + 1-byte value
    0x21, 0x00, 0x11, 0x20,  // key CFG_NAVSPG_DYNMODEL (0x20110021) LE
    0x08,                 // dynamic model 8 = airborne <4g
  };
  const uint16_t need = (uint16_t)(6 + sizeof(payload) + 2);  // sync2+class+id+len2, payload, ck2
  if (outSize < need) {
    return 0;
  }
  uint16_t pos = 0;
  out[pos++] = (char)0xB5;             // UBX sync 1
  out[pos++] = (char)0x62;             // UBX sync 2
  out[pos++] = 0x06;                   // class CFG
  out[pos++] = 0x8A;                   // id CFG-VALSET
  out[pos++] = (char)(sizeof(payload) & 0xFF);      // len lo
  out[pos++] = (char)(sizeof(payload) >> 8);        // len hi
  for (uint16_t i = 0; i < sizeof(payload); i++) {
    out[pos++] = (char)payload[i];
  }
  // Fletcher-8 checksum over class..end of payload (not the sync bytes)
  uint8_t ckA = 0, ckB = 0;
  for (uint16_t i = 2; i < pos; i++) {
    ckA = (uint8_t)(ckA + (uint8_t)out[i]);
    ckB = (uint8_t)(ckB + ckA);
  }
  out[pos++] = (char)ckA;
  out[pos++] = (char)ckB;
  return pos;
}
#endif

// 14 bytes at 115200 ≈ 1.2 ms, polled: safe inside the main loop. On the
// host the fake HAL captures the bytes; on target the TX is done with a
// polled register write so the HAL UART TX module (≈400 B) is not pulled in.
static void gps_uart_write(const uint8_t *data, uint16_t len) {
#ifdef UNIT_TEST
  HAL_UART_Transmit(configUart, data, len, 100);
#else
  for (uint16_t i = 0; i < len; i++) {
    while (!(configUart->Instance->ISR & USART_ISR_TXE)) {
    }
    configUart->Instance->TDR = data[i];
  }
  while (!(configUart->Instance->ISR & USART_ISR_TC)) {
  }
#endif
}

void gps_config_poll(void) {
  if (configUart == NULL || cfgAttempts >= GPS_CFG_MAX_ATTEMPTS) {
    return;
  }
  uint32_t now = HAL_GetTick();
  if (now < cfgNextMs) {
    return;
  }
  char frame[GPS_CFG_FRAME_MAX];
  uint16_t len;
#if GPS_GNSS_PROFILE_QUECTEL
  len = gps_build_pair_sentence(frame, sizeof(frame));
#else
  len = gps_build_ubx_valset_dynmodel(frame, sizeof(frame));
#endif
  if (len > 0) {
    gps_uart_write((const uint8_t *)frame, len);
  }
  cfgAttempts++;
  cfgNextMs = now + GPS_CFG_RETRY_SPACING_MS;
}


// Process one received character through the NMEA header/collection state machine.
// If charcter is '\n' then a new NMEA sentence is starting so check the current on to see
// if it's the GPGGA sentence we wanted. If so, then we can trigger a new event to deal 
// with it.
static void gps_process_char(char c) {
  switch (gpsState) {

    case GPS_WAIT_START:
      if (c == header[0]) {
        headerIndex = 1;
        gpsState = GPS_MATCH_HEADER;
      }
      break;

    case GPS_MATCH_HEADER:
      // wildcarded talker positions are stored so the collected sentence
      // keeps its real header
      if (headerIndex == 1) {
        matchTalker1 = c;
        headerIndex++;
      } else if (headerIndex == 2) {
        matchTalker2 = c;
        headerIndex++;
      } else if (c == header[headerIndex]) {
        headerIndex++;
        if (headerIndex == sizeof(header) - 1) {
          sentenceIndex = headerIndex;
          memcpy(rxBuffer, header, headerIndex);
          rxBuffer[1] = matchTalker1;
          rxBuffer[2] = matchTalker2;
          gpsState = GPS_COLLECT;
        }
      } else {
        gpsState = GPS_WAIT_START;
      }
      break;

    case GPS_COLLECT:
      if (c == '\n') {
        rxBuffer[sentenceIndex] = '\0';
        sentenceReady = 1;
        gpsState = GPS_WAIT_START;
      } else if (sentenceIndex < NMEA_SENTENCE_SIZE - 1 && c != '\r') {
        rxBuffer[sentenceIndex++] = c;
      }
      break;
  }
}

void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart) {
  gps_process_char(rx_char);
    // clear overflow flag just in case we missed a byte, and get next byte
  __HAL_UART_CLEAR_FLAG(huart, UART_CLEAR_OREF);
  HAL_UART_Receive_IT(&huart2, &rx_char, 1);
}

#ifdef TEST_BUILD
void gps_inject_sentence(const char *sentence) {
  if (sentence == NULL) return;
  for (const char *p = sentence; *p != '\0'; p++) {
    gps_process_char(*p);
  }
  size_t len = strlen(sentence);
  if (len == 0 || sentence[len - 1] != '\n') {
    gps_process_char('\n');
  }
}
#endif

#ifdef UNIT_TEST
void unit_test_reset_gps(void) {
  gpsState = GPS_WAIT_START;
  headerIndex = 0;
  sentenceIndex = 0;
  sentenceReady = 0;
  memset(bufferA, 0, sizeof(bufferA));
  memset(bufferB, 0, sizeof(bufferB));
  rxBuffer = bufferA;
  lastSentence = bufferB;
  cfgAttempts = 0;
  cfgNextMs = GPS_CFG_FIRST_ATTEMPT_MS;
}
#endif

// ---------------------------------------------------------------------------
// Integer-only NMEA field parsers (no floating point, no external libraries)
// ---------------------------------------------------------------------------

// Parse a decimal string (with optional decimal point) into an integer,
// treating it as a fixed-point number with 'decimals' fractional digits.
// e.g. "4807.03800" with decimals=5 -> 480703800
// Returns the parsed value via *result. Returns 1 on success, 0 on failure.
static uint8_t parse_fixed(const char *s, uint8_t decimals, int32_t *result) {
  if (s == NULL || *s == '\0') return 0;
  int32_t intPart = 0;
  int32_t fracPart = 0;
  uint8_t fracDigits = 0;
  uint8_t pastDot = 0;
  uint8_t negative = 0;
  const char *p = s;

  if (*p == '-') { negative = 1; p++; }

  for (; *p != '\0'; p++) {
    if (*p == '.') { pastDot = 1; continue; }
    if (*p < '0' || *p > '9') break;
    if (pastDot) {
      if (fracDigits < decimals) {
        fracPart = fracPart * 10 + (*p - '0');
        fracDigits++;
      }
      // ignore extra fractional digits
    } else {
      intPart = intPart * 10 + (*p - '0');
    }
  }
  // Pad fractional part if fewer digits than expected
  while (fracDigits < decimals) { fracPart *= 10; fracDigits++; }

  // Compute multiplier for integer part
  int32_t mult = 1;
  for (uint8_t i = 0; i < decimals; i++) mult *= 10;

  *result = intPart * mult + fracPart;
  if (negative) *result = -(*result);
  return 1;
}

// Parse a simple unsigned decimal integer from a string (e.g. "08" -> 8)
static uint32_t parse_uint(const char *s) {
  if (s == NULL) return 0;
  uint32_t v = 0;
  for (const char *p = s; *p >= '0' && *p <= '9'; p++)
    v = v * 10 + (*p - '0');
  return v;
}

uint8_t gps_pack_sentence(const char *nmeaSentence, GpsPacket_t *packet) {
  memset(packet, 0, sizeof(GpsPacket_t));

  // Use gps_get_field — note it returns a pointer to a static buffer,
  // so we must copy or consume each field before calling it again.

  // Time: "hhmmss.ss" -> seconds since midnight
  char *field = gps_get_field((char *)nmeaSentence, TIME);
  if (field != NULL && field[0] != '\0') {
    uint32_t hh = (field[0] - '0') * 10 + (field[1] - '0');
    uint32_t mm = (field[2] - '0') * 10 + (field[3] - '0');
    uint32_t ss = (field[4] - '0') * 10 + (field[5] - '0');
    packet->time_s = hh * 3600 + mm * 60 + ss;
  }

  // Latitude: "ddmm.mmmmm" -> integer x100000
  field = gps_get_field((char *)nmeaSentence, LATITUDE);
  int32_t latVal = 0;
  if (field != NULL && field[0] != '\0')
    parse_fixed(field, 5, &latVal);
  // N/S
  field = gps_get_field((char *)nmeaSentence, NS);
  if (field != NULL && field[0] == 'S') latVal = -latVal;
  packet->latitude = latVal;

  // Longitude: "dddmm.mmmmm" -> integer x100000
  field = gps_get_field((char *)nmeaSentence, LONGITUDE);
  int32_t lonVal = 0;
  if (field != NULL && field[0] != '\0') parse_fixed(field, 5, &lonVal);
  // E/W
  field = gps_get_field((char *)nmeaSentence, EW);
  if (field != NULL && field[0] == 'W') lonVal = -lonVal;
  packet->longitude = lonVal;

  // Fix quality
  field = gps_get_field((char *)nmeaSentence, FIX);
  if (field != NULL && field[0] != '\0')
    packet->flags = (uint8_t)(field[0] - '0') & GPS_FLAG_FIX_MASK;

  // Satellites
  field = gps_get_field((char *)nmeaSentence, NUM_SATS);
  if (field != NULL && field[0] != '\0')
    packet->satellites = (uint8_t)parse_uint(field);

  // HDOP: "x.x" -> x10
  field = gps_get_field((char *)nmeaSentence, HDOP);
  if (field != NULL && field[0] != '\0') {
    int32_t hdopVal = 0;
    parse_fixed(field, 1, &hdopVal);
    packet->hdop = (hdopVal > 255) ? 255 : (uint8_t)hdopVal;
  }

  // MSL Altitude: "x.x" -> whole metres (truncate fractional)
  field = gps_get_field((char *)nmeaSentence, MSL_ALT);
  if (field != NULL && field[0] != '\0') {
    int32_t altVal = 0;
    parse_fixed(field, 0, &altVal);
    packet->altitude = (int16_t)altVal;
  }

  // Geoidal separation: "x.x" -> decimetres (x10)
  field = gps_get_field((char *)nmeaSentence, GEOIDAL_SEP);
  if (field != NULL && field[0] != '\0') {
    int32_t sepVal = 0;
    parse_fixed(field, 1, &sepVal);
    packet->geoid_sep = (int16_t)sepVal;
  }

  return 1;
}
