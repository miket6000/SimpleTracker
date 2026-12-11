#include "lora.h"
#include "usb.h"


//#define DEBUG
//#define DEBUG_LORA

#define dbg_print(x) \
          do { if (DEBUG) print(x); } while (0)



/* ================= SX126x Commands ================= */

#define CMD_SET_SLEEP               0x84
#define CMD_SET_STANDBY             0x80
#define CMD_SET_FS                  0xC1
#define CMD_SET_TX                  0x83
#define CMD_SET_RX                  0x82
#define CMD_WRITE_REGISTER          0x0D
#define CMD_READ_REGISTER           0x1D
#define CMD_WRITE_BUFFER            0x0E
#define CMD_READ_BUFFER             0x1E
#define CMD_SET_RF_FREQUENCY        0x86
#define CMD_SET_PACKET_PARAMS       0x8C
#define CMD_SET_MODULATION_PARAMS   0x8B
#define CMD_SET_TX_PARAMS           0x8E
#define CMD_SET_DIO_IRQ_PARAMS      0x08
#define CMD_CLEAR_IRQ_STATUS        0x02
#define CMD_SET_PACKET_TYPE         0x8A
#define CMD_SET_BUFFER_BASE_ADDRESS 0x8F

#define CMD_SET_DIO_IRQ_PARAMS      0x08
#define CMD_GET_IRQ_STATUS          0x12
#define CMD_CLEAR_IRQ_STATUS        0x02

#define CMD_GET_RX_BUFFER_STATUS    0x13
#define CMD_GET_PACKET_STATUS       0x14

/* ================= Helpers ================= */

static void NSS_Low(LoRa_t *l) {
    HAL_GPIO_WritePin(l->nss_port, l->nss_pin, GPIO_PIN_RESET);
}

static void NSS_High(LoRa_t *l) {
    HAL_GPIO_WritePin(l->nss_port, l->nss_pin, GPIO_PIN_SET);
}

static void WaitBusy(LoRa_t *l) {
    while (HAL_GPIO_ReadPin(l->busy_port, l->busy_pin) == GPIO_PIN_SET);
}

static void SpiCmd(LoRa_t *l, uint8_t *tx, uint8_t *rx, uint16_t len) {
    // The DIO1 EXTI handler (LoRa_IrqHandler) drives the same SPI bus. An
    // interrupt landing inside a transaction garbles both command streams
    // and can misread IRQ status -> lost TX_DONE/RX_DONE -> radio stranded
    // in STDBY (bench-verified 2026-12-10). Make every transaction atomic
    // w.r.t. it. Radio commands are atomic per transaction, so the handler
    // running BETWEEN two SpiCmds is fine — callers no longer need wider
    // guards (and the old outer guards in ApplyConfig/Transmit are gone).
    __disable_irq();
    WaitBusy(l);
    NSS_Low(l);
    HAL_SPI_TransmitReceive(l->hspi, tx, rx, len, HAL_MAX_DELAY);
    NSS_High(l);
    WaitBusy(l);
    __enable_irq();
    
#ifdef DEBUG_LORA
    print("CMDW\t");
    print_bytes(tx, len);
    print("\nRX\t");
    print_bytes(rx, len);
    print("\n");
#endif
}

static void LoRa_ClearIrq(LoRa_t *l, uint16_t mask)
{
    uint8_t cmd[] = {
        CMD_CLEAR_IRQ_STATUS,
        (mask >> 8) & 0xFF,
        mask & 0xFF
    };
    uint8_t rx[sizeof(cmd)];
    SpiCmd(l, cmd, rx, sizeof(cmd));
}

static void LoRa_SetIrqConfig(LoRa_t *l)
{
    uint16_t irqMask = IRQ_TX_DONE | IRQ_RX_DONE | IRQ_TIMEOUT;

    uint8_t cmd[] = {
        CMD_SET_DIO_IRQ_PARAMS,
        (irqMask >> 8) & 0xFF,    // IRQ mask MSB
        irqMask & 0xFF,           // IRQ mask LSB

        (irqMask >> 8) & 0xFF,    // DIO1 mask MSB
        irqMask & 0xFF,           // DIO1 mask LSB

        0x00, 0x00,               // DIO2 mask
        0x00, 0x00                // DIO3 mask
    };

    uint8_t rx[sizeof(cmd)];
    SpiCmd(l, cmd, rx, sizeof(cmd));
}

static void LoRa_SetBufferOffsets(LoRa_t *l, uint8_t tx_offset, uint8_t rx_offset) {
  uint8_t cmd[] = {
    CMD_SET_BUFFER_BASE_ADDRESS,
    tx_offset,
    rx_offset,
  };

  uint8_t rx[sizeof(cmd)];

  SpiCmd(l, cmd, rx, sizeof(cmd));

}

static uint8_t LoRa_ReadRegister(LoRa_t *l, uint16_t address) {
  uint8_t cmd[] = {
    CMD_READ_REGISTER,
    (address >> 8) & 0xFF,
    address & 0xFF,
    0x00, 0x00
  };

  uint8_t rx[sizeof(cmd)];

  SpiCmd(l, cmd, rx, sizeof(cmd));

  return rx[sizeof(cmd)-1];
}

static void LoRa_WriteRegister(LoRa_t *l, uint16_t address, uint8_t data) {
  uint8_t cmd[] = {
    CMD_WRITE_REGISTER,
    (address >> 8) & 0xFF,
    address & 0xFF,
    data
  };

  uint8_t rx[sizeof(cmd)];

  SpiCmd(l, cmd, rx, sizeof(cmd));
}

/* ================= Core ================= */

void LoRa_Reset(LoRa_t *l)
{
    HAL_GPIO_WritePin(l->reset_port, l->reset_pin, GPIO_PIN_RESET);
    HAL_Delay(2);
    HAL_GPIO_WritePin(l->reset_port, l->reset_pin, GPIO_PIN_SET);
    HAL_Delay(10);
}

void LoRa_Init(LoRa_t *l)
{
    LoRa_Reset(l);

    // ApplyConfig handles standby, frequency, modulation, packet params, IRQ clear
    LoRa_ApplyConfig(l, l->frequency, l->spreadingFactor, l->bandwidth);

    LoRa_SetIrqConfig(l);

    l->currentMode = LORA_MODE_STDBY;
}

void LoRa_SetFrequency(LoRa_t *l, uint32_t freq_hz)
{
    uint64_t frf = ((uint64_t)freq_hz << 25) / 32000000UL;
    uint8_t cmd[5] = {
        CMD_SET_RF_FREQUENCY,
        (frf >> 24) & 0xFF,
        (frf >> 16) & 0xFF,
        (frf >> 8)  & 0xFF,
        frf & 0xFF
    };
    uint8_t rx[5];
    SpiCmd(l, cmd, rx, sizeof(cmd));
}

bool LoRa_ApplyConfig(LoRa_t *l, uint32_t freq, uint8_t sf, uint8_t bw)
{
    // Phase 3.4: first-class modulation envelope rule (replaces the v1
    // stopgap of 1.6, which lived in the USB command paths). Bench-proven
    // boundary on this silicon+XTAL: symbol time <= 16.4 ms delivers
    // byte-clean frames with LDRO=1, >= 32.8 ms corrupts frames and adds
    // acquisition loss (2026-12-11 duration sweep). Out-of-envelope
    // configs are rejected before any radio command is issued.
    if (!lora_envelope_ok(sf, bw)) {
        return false;   // (callers that report to the host pre-validate + map
                        //  this to RSP_ERR BAD_ARG)
    }

    // Each SPI transaction is guarded against the DIO1 handler inside
    // SpiCmd; radio commands are atomic per transaction, so the handler
    // may run safely between them.

    // SX1262 requires STDBY mode before changing modulation/frequency params
    uint8_t cmd[] = { CMD_SET_STANDBY, 0x00 };
    uint8_t rx[2];
    SpiCmd(l, cmd, rx, sizeof(cmd));
    l->currentMode = LORA_MODE_STDBY;

    l->frequency = freq;
    l->spreadingFactor = sf;
    l->bandwidth = bw;
    LoRa_SetFrequency(l, freq);

    uint8_t type[2] = {
      CMD_SET_PACKET_TYPE,
      1
    };

    uint8_t rx0[2];
    SpiCmd(l, type, rx0, sizeof(type));

    // LDRO (low data rate optimize): auto-compute from symbol time BEFORE
    // SetModulationParams is built, so the computed value reaches the radio
    // in this call. (It used to be computed after the command was sent, so
    // the radio ran one ApplyConfig behind — on the v1 boot path that meant
    // LDRO=0 at SF9/BW62.5 and ~1 corrupted byte in every frame until the
    // next config switch; bench-verified 2026-12-10.)
    // Bench-verified 2026-11-08 with corruption map firmware: at SF9/BW62.5
    // (symbol 8.19 ms) every received frame carried 1-5 corrupted bytes with
    // LDRO disabled; identical units at SF7/SF8/SF9-BW125 (symbol <= 4.1 ms)
    // were bit-perfect. The datasheet mandates LDRO only above 16 ms, but
    // this silicon revision needs it from ~8 ms up. SF12 uniformly requires
    // it regardless of silicon revision.
    uint32_t sym_us = ((1UL << l->spreadingFactor) * 1000000UL) / LORA_bw_hz(l->bandwidth);
    l->ldroEnabled = (sym_us >= 8100UL) ? 1 : 0;  // 2^9/62.5k = 8192 us

    uint8_t mod[5] = {
        CMD_SET_MODULATION_PARAMS,
        l->spreadingFactor,
        l->bandwidth,
        l->codingRate,
        l->ldroEnabled ? 0x01 : 0x00  // low-data-rate optimize (long symbol time)
    };

    uint8_t rx1[5];
    SpiCmd(l, mod, rx1, sizeof(mod));

    uint8_t pkt[7] = {
        CMD_SET_PACKET_PARAMS,
        (l->preambleLength >> 8) & 0xFF,
        l->preambleLength & 0xFF,
        0x00,
        l->payloadLength,
        l->crcEnabled ? 0x01 : 0x00,
        0x00
    };

    uint8_t rx2[7];
    SpiCmd(l, pkt, rx2, sizeof(pkt));

    // Explicitly configure TX power + ramp. SetTxParams was never issued by
    // this driver, so the radio transmitted at its per-unit power-on default
    // (one bench unit only closed links under ~1 m). txPower already carries
    // the authored setting 'd' (LORA_TX_POWER_22_DBM); ramp = 200 us (0x04).
    uint8_t txp[3] = { CMD_SET_TX_PARAMS, (uint8_t)l->txPower, 0x04 };
    uint8_t rxX[3];
    SpiCmd(l, txp, rxX, sizeof(txp));

    LoRa_SetBufferOffsets(l, 0x00, 0x00);

    // Reduce sensitivity of OVP per datasheet known limitations.
    uint8_t tmp = LoRa_ReadRegister(l, 0x08D8);
    LoRa_WriteRegister(l, 0x08D8, tmp | 0x1E);

    // Clear any IRQ the SX1262 raised during the transition (e.g. RX timeout
    // from the aborted receive) so DIO1 is de-asserted, and atomically
    // discard the stale event bits they fed into the software queue.
    LoRa_ClearIrq(l, 0xFFFF);
    LoRa_TakeEvent(l, 0xFFFFFFFFu);

    // Clear the EXTI pending bit in case DIO1 pulsed during reconfig.
    __HAL_GPIO_EXTI_CLEAR_IT(l->dio1_pin);

    return true;
}

// Set the LoRa sync word (two bytes at registers 0x0740..0x0741).
// Standard LoRaWAN public = 0x3444, private = 0x1424.
void LoRa_SetSyncWord(LoRa_t *l, uint8_t msb, uint8_t lsb)
{
    LoRa_WriteRegister(l, 0x0740, msb);
    LoRa_WriteRegister(l, 0x0741, lsb);
}

#ifdef APP_LINKTEST
uint8_t LoRa_ReadRegisterDbg(LoRa_t *l, uint16_t address)
{
    return LoRa_ReadRegister(l, address);
}

void LoRa_WriteRegisterDbg(LoRa_t *l, uint16_t address, uint8_t data)
{
    LoRa_WriteRegister(l, address, data);
}
#endif

void LoRa_Transmit(LoRa_t *l, uint8_t *data, uint8_t len)
{
    // STANDBY FIRST: SetPacketParams/WriteBuffer are only accepted in
    // STBY (SX1262 datasheet). Issuing them while the radio is in RX -
    // its normal idle state! - silently drops or corrupts the transmit
    // (the code below used to STANDBY only *after* SetPacketParams,
    // matching this bug; bench 2026-12-12: intermittent lost TXs from
    // post-RX contexts, e.g. the phase-3.3 NAK path).
    uint8_t sb_cmd[] = { CMD_SET_STANDBY, 0x00 };
    uint8_t sb_rx[2];
    SpiCmd(l, sb_cmd, sb_rx, sizeof(sb_cmd));
    l->currentMode = LORA_MODE_STDBY;

    uint8_t pkt[7] = {
        CMD_SET_PACKET_PARAMS,
        (l->preambleLength >> 8) & 0xFF,
        l->preambleLength & 0xFF,
        0x00,          // explicit header
        len,           // <-- actual TX length
        l->crcEnabled ? 0x01 : 0x00,
        0x00
    };

    uint8_t rx_pkt[7];
    SpiCmd(l, pkt, rx_pkt, sizeof(pkt));

    uint8_t buf[1 + 1 + 255];
    buf[0] = CMD_WRITE_BUFFER;
    buf[1] = 0x00;
    memcpy(&buf[2], data, len);


    uint8_t rx[sizeof(buf)];
    SpiCmd(l, buf, rx, len + 2);


    uint8_t tx_cmd[] = { CMD_SET_TX, 0x00, 0x00, 0x00 };
    uint8_t rx2[4];

    LoRa_ClearIrq(l, 0xFFFF);

    SpiCmd(l, tx_cmd, rx2, sizeof(tx_cmd));

    l->currentMode = LORA_MODE_TX;
    l->txStartedMs = HAL_GetTick();
}

void LoRa_Receive(LoRa_t *l, uint32_t timeout_ms)
{
    uint32_t timeout = timeout_ms * 64;
    if (timeout > 0x00FFFFFF)
        timeout = 0x00FFFFFF;

    uint8_t rx_cmd[] = {
        CMD_SET_RX,
        (timeout >> 16) & 0xFF,
        (timeout >> 8)  & 0xFF,
        timeout & 0xFF
    };

    uint8_t rx[4];
    
    LoRa_ClearIrq(l, 0xFFFF);
    
    SpiCmd(l, rx_cmd, rx, sizeof(rx_cmd));

    l->currentMode = LORA_MODE_RX;
}

uint8_t LoRa_ReadPacket(LoRa_t *l, uint8_t *buffer, uint8_t maxLen, LoRaRxInfo_t *info)
{
    uint8_t cmd[4];
    uint8_t rx[4];

    /* --- Get RX buffer status --- */
    cmd[0] = CMD_GET_RX_BUFFER_STATUS;
    cmd[1] = 0x00;
    cmd[2] = 0x00;
    cmd[3] = 0x00;

    SpiCmd(l, cmd, rx, sizeof(cmd));

    uint8_t payloadLen = rx[2];
    uint8_t startPtr   = rx[3];

    if (payloadLen > maxLen)
        payloadLen = maxLen;

    /* --- Read RX buffer --- */
    uint8_t readCmd[3] = {
        CMD_READ_BUFFER,
        startPtr,
        0
    };

    WaitBusy(l);
    NSS_Low(l);
    HAL_SPI_Transmit(l->hspi, readCmd, sizeof(readCmd), HAL_MAX_DELAY);
    HAL_SPI_Receive(l->hspi, buffer, payloadLen, HAL_MAX_DELAY);
    NSS_High(l);
    WaitBusy(l);

#ifdef DEBUG_LORA
    print("CMDR\t");
    print_bytes(readCmd, sizeof(readCmd));
    print("\nRX\t");
    print_bytes(buffer, payloadLen);
    print("\n");
#endif

    /* --- Optional: get RSSI / SNR --- */
    if (info) {
      uint8_t psCmd[4] = { CMD_GET_PACKET_STATUS, 0x00, 0x00, 0x00 };
        uint8_t psRx[4];

        SpiCmd(l, psCmd, psRx, sizeof(psCmd));

        info->rssi = -(int8_t)(psRx[2] >> 1);
        info->snr  =  (int8_t)(psRx[3] >> 2);
        info->length = payloadLen;
#ifdef DEBUG_LORA      
        print("RSSI\t");
        print_byte(info->rssi);
        print("\nSNR\t");
        print_byte(info->snr);
        print("\nLEN\t");
        print_byte(info->length);
        print("\n");
#endif
    }

    return payloadLen;
}


void LoRa_IrqHandler(LoRa_t *l)
{
    uint8_t cmd[4] = { CMD_GET_IRQ_STATUS, 0x00, 0x00, 0x00 };
    uint8_t rx[4];

    char* buf;
    SpiCmd(l, cmd, rx, sizeof(cmd));

    uint16_t irq = (rx[2] << 8) | rx[3];

    if (irq & IRQ_TX_DONE)
    {
        l->currentMode = LORA_MODE_STDBY;
        l->txStartedMs = 0;   // TX watchdog: TX completed
        l->events |= LORA_EVENT_TX_DONE;
        buf = "TX";
    }

    if (irq & IRQ_RX_DONE)
    {
        l->currentMode = LORA_MODE_STDBY;
        l->events |= LORA_EVENT_RX_DONE;
        buf = "RX";
    }
    
    if (irq & IRQ_CRC_ERROR) {
      // Phase 3.2: with the packet CRC enabled, a CRC-failed packet raises
      // this alongside RX_DONE; task_lora drops the packet on this event.
      l->events |= LORA_EVENT_CRC_ERROR;
    }

    if (irq & IRQ_TIMEOUT)
    {
        l->currentMode = LORA_MODE_STDBY;
        l->events |= LORA_EVENT_TIMEOUT;
        buf = "TO";
    }

#ifdef DEBUG_LORA
    print("IRQ(");
    print(buf);
    print(")\n");
#endif

    LoRa_ClearIrq(l, irq);
    l->irqPending = 1;
}

/* ================= IRQ-safe event take / LDRO override ================= */

/* Drain-all flavour is only used by the linktest bench loop; task_lora
 * takes events per-mask. Guarded to keep the 31K v1 image in budget. */
#ifdef APP_LINKTEST
uint32_t LoRa_TakeEvents(LoRa_t *l)
{
    uint32_t ev;
    __disable_irq();
    ev = (uint32_t)l->events;
    l->events = (LoRaEvent_t)0;
    __enable_irq();
    return ev;
}
#endif /* APP_LINKTEST */

bool LoRa_TakeEvent(LoRa_t *l, uint32_t mask)
{
    bool taken;
    __disable_irq();
    taken = (l->events & (LoRaEvent_t)mask) != 0;
    if (taken) {
        l->events = (LoRaEvent_t)((uint32_t)l->events & ~mask);
    }
    __enable_irq();
    return taken;
}

/* Only the linktest bench image exposes an explicit LDRO override. */
#ifdef APP_LINKTEST
void LoRa_SetLdro(LoRa_t *l, uint8_t ldro)
{
    uint8_t mod[5] = {
        CMD_SET_MODULATION_PARAMS,
        l->spreadingFactor,
        l->bandwidth,
        l->codingRate,
        ldro ? 0x01 : 0x00
    };
    uint8_t rx[sizeof(mod)];
    SpiCmd(l, mod, rx, sizeof(mod));
    l->ldroEnabled = ldro ? 1 : 0;
}
#endif /* APP_LINKTEST */
