// SPDX-License-Identifier: Apache-2.0

#include "teensy_hw_sim.h"

#include <Arduino.h>
#include <FreqCount.h>
#include <SPI.h>
#include <Wire.h>
#include <new>
#include <string.h>

#include "board.h"
#include "protocol.h"
#include "stm32_io.h"

uint32_t F_BUS_ACTUAL = 150000000U;
uint32_t HW_OCOTP_MAC0 = 0x00BC614EU;  // 12345678
FakeUsbSerial Serial;
FakeSPIClass SPI;
FakeTwoWire Wire;
FakeFreqCountClass FreqCount;

constexpr int kMaxPackagePin = 65;

struct PinState {
  int mode = INPUT;  // Default STM32G431 reset Hi-Z (zero pull)
  int out = LOW;
  float freqHz = 0.0f;
  bool pwmActive = false;
};

struct ws_thw_sim {
  ws_thw_callbacks cb = {};
  PinState pins[kMaxPackagePin] = {};
  uint64_t freqGateEndUs = 0;
  uint32_t freqLastCount = 0;
  bool freqReady = false;
  uint8_t lastSpiMode = 0xFF;
  uint8_t lastSpiBitOrder = 0xFF;
  uint64_t simUs = 0;
  ws::Stm32IO io;
  ws::BoardController board;
  ws::LineReader reader;
  char error[ws::kMaxReply] = {};

  explicit ws_thw_sim(const ws_thw_callbacks &callbacks)
      : cb(callbacks), io(), board(io) {}
};

namespace {
ws_thw_sim *g_active = nullptr;

void notifyPin(int pin) {
  if (g_active == nullptr || pin < 0 || pin >= kMaxPackagePin) {
    return;
  }
  const PinState &ps = g_active->pins[pin];
  const uint32_t pwm = ps.pwmActive ? static_cast<uint32_t>(ps.freqHz + 0.5f) : 0U;
  if (g_active->cb.on_pin_change != nullptr) {
    g_active->cb.on_pin_change(g_active->cb.ctx, pin, ps.mode, ps.out, pwm);
  }
}
}  // namespace

void pinMode(int pin, int mode) {
  if (g_active == nullptr || pin < 0 || pin >= kMaxPackagePin) {
    return;
  }
  g_active->pins[pin].mode = mode;
  g_active->pins[pin].pwmActive = false;
  notifyPin(pin);
}

void digitalWrite(int pin, int val) {
  if (g_active == nullptr || pin < 0 || pin >= kMaxPackagePin) {
    return;
  }
  g_active->pins[pin].out = (val != LOW) ? HIGH : LOW;
  g_active->pins[pin].pwmActive = false;
  notifyPin(pin);
}

int digitalRead(int pin) {
  if (g_active == nullptr || pin < 0 || pin >= kMaxPackagePin) {
    return LOW;
  }
  if (g_active->cb.on_pin_read != nullptr) {
    return g_active->cb.on_pin_read(g_active->cb.ctx, pin) != 0 ? HIGH : LOW;
  }
  return g_active->pins[pin].out;
}

void analogWriteRes(uint32_t) {}
void analogReadResolution(uint32_t) {}

void analogWriteFrequency(int pin, float hz) {
  if (g_active == nullptr || pin < 0 || pin >= kMaxPackagePin) {
    return;
  }
  g_active->pins[pin].freqHz = hz;
}

void analogWrite(int pin, int duty) {
  if (g_active == nullptr || pin < 0 || pin >= kMaxPackagePin) {
    return;
  }
  g_active->pins[pin].mode = OUTPUT;
  g_active->pins[pin].pwmActive = (duty > 0);
  g_active->pins[pin].out = (duty > 0) ? HIGH : LOW;
  notifyPin(pin);
}

int analogRead(int pin) {
  if (g_active == nullptr || pin < 0 || pin >= kMaxPackagePin) {
    return 0;
  }
  if (g_active->cb.on_adc_read_raw != nullptr) {
    const int raw = g_active->cb.on_adc_read_raw(g_active->cb.ctx, pin);
    return raw < 0 ? 0 : (raw > 4095 ? 4095 : raw);
  }
  return 0;
}

void delay(uint32_t ms) {
  if (g_active != nullptr) {
    g_active->simUs += static_cast<uint64_t>(ms) * 1000ULL;
    if (g_active->cb.on_delay_us != nullptr) {
      g_active->cb.on_delay_us(g_active->cb.ctx, ms * 1000U);
    }
  }
}

void delayMicroseconds(uint32_t us) {
  if (g_active != nullptr) {
    g_active->simUs += us;
    if (g_active->cb.on_delay_us != nullptr) {
      g_active->cb.on_delay_us(g_active->cb.ctx, us);
    }
  }
}

uint32_t millis() {
  return g_active != nullptr ? static_cast<uint32_t>(g_active->simUs / 1000ULL) : 0U;
}

void yield() { delay(1); }

void FakeSPIClass::begin() {
  active = true;
  pinMode(sckPin, OUTPUT);
  digitalWrite(sckPin, LOW);
  pinMode(mosiPin, OUTPUT);
  digitalWrite(mosiPin, LOW);
  digitalWrite(misoPin, LOW);
  pinMode(misoPin, INPUT);
}

void FakeSPIClass::end() { active = false; }

void FakeSPIClass::beginTransaction(SPISettings s) {
  current = s;
  if (g_active != nullptr) {
    g_active->lastSpiMode = s.dataMode;
    g_active->lastSpiBitOrder = s.bitOrder;
  }
  const int idleClk = (s.dataMode == SPI_MODE2 || s.dataMode == SPI_MODE3) ? HIGH : LOW;
  digitalWrite(sckPin, idleClk);
}

void FakeSPIClass::transfer(const void *txBuf, void *rxBuf, uint32_t count) {
  const auto *tx = static_cast<const uint8_t *>(txBuf);
  auto *rx = static_cast<uint8_t *>(rxBuf);
  const bool msb = (current.bitOrder == MSBFIRST);
  const int idleClk = (current.dataMode == SPI_MODE2 || current.dataMode == SPI_MODE3) ? HIGH : LOW;
  const int activeClk = (idleClk == LOW) ? HIGH : LOW;
  const bool cpha1 = (current.dataMode == SPI_MODE1 || current.dataMode == SPI_MODE3);
  const uint32_t halfPeriodUs =
      (current.clockHz > 0 && current.clockHz <= 500000U) ? (500000U / current.clockHz) : 0U;

  for (uint32_t i = 0; i < count; ++i) {
    const uint8_t outByte = (tx != nullptr) ? tx[i] : 0U;
    uint8_t inByte = 0U;
    for (int b = 0; b < 8; ++b) {
      const int shift = msb ? (7 - b) : b;
      const int mosiBit = ((outByte >> shift) & 1U) ? HIGH : LOW;
      if (!cpha1) {
        // CPHA=0 (Mode 0/2): setup MOSI prior to leading edge, sample MISO on leading edge.
        digitalWrite(mosiPin, mosiBit);
        if (halfPeriodUs > 0) {
          delayMicroseconds(halfPeriodUs);
        }
        digitalWrite(sckPin, activeClk);
        const int misoBit = (digitalRead(misoPin) == HIGH) ? 1 : 0;
        inByte = static_cast<uint8_t>(inByte | (misoBit << shift));
        if (halfPeriodUs > 0) {
          delayMicroseconds(halfPeriodUs);
        }
        digitalWrite(sckPin, idleClk);
      } else {
        // CPHA=1 (Mode 1/3): shift MOSI on leading edge, sample MISO on trailing edge.
        digitalWrite(sckPin, activeClk);
        digitalWrite(mosiPin, mosiBit);
        if (halfPeriodUs > 0) {
          delayMicroseconds(halfPeriodUs);
        }
        digitalWrite(sckPin, idleClk);
        const int misoBit = (digitalRead(misoPin) == HIGH) ? 1 : 0;
        inByte = static_cast<uint8_t>(inByte | (misoBit << shift));
        if (halfPeriodUs > 0) {
          delayMicroseconds(halfPeriodUs);
        }
      }
    }
    if (rx != nullptr) {
      rx[i] = inByte;
    }
  }
}

void FakeSPIClass::endTransaction() {}

void FakeTwoWire::beginTransmission(uint8_t address) {
  addr = address;
  txLen = 0;
}

size_t FakeTwoWire::write(uint8_t byte) {
  if (txLen < sizeof(txBuf)) {
    txBuf[txLen++] = byte;
    return 1;
  }
  return 0;
}

uint8_t FakeTwoWire::endTransmission(bool sendStop) {
  if (g_active != nullptr && g_active->cb.on_i2c_write != nullptr) {
    return g_active->cb.on_i2c_write(g_active->cb.ctx, addr, txBuf, txLen, sendStop ? 1 : 0) != 0
               ? 0
               : 2;
  }
  return 2;
}

int FakeTwoWire::requestFrom(uint8_t address, size_t quantity) {
  rxLen = 0;
  rxIdx = 0;
  if (quantity > sizeof(rxBuf)) {
    quantity = sizeof(rxBuf);
  }
  if (g_active != nullptr && g_active->cb.on_i2c_read != nullptr) {
    if (g_active->cb.on_i2c_read(g_active->cb.ctx, address, rxBuf, quantity) != 0) {
      rxLen = quantity;
      return static_cast<int>(quantity);
    }
  }
  return 0;
}

int FakeTwoWire::read() {
  if (rxIdx < rxLen) {
    return rxBuf[rxIdx++];
  }
  return 0;
}

void FakeFreqCountClass::begin(uint32_t gateMicros) {
  if (g_active == nullptr) {
    return;
  }
  g_active->freqGateEndUs = g_active->simUs + gateMicros;
  g_active->freqLastCount = 0;
  if (g_active->cb.on_freq_count != nullptr) {
    const int roPin = ws::WS_PINS[static_cast<int>(ws::Sig::RO_OUT)];
    g_active->freqLastCount = g_active->cb.on_freq_count(g_active->cb.ctx, roPin, gateMicros);
  }
  g_active->freqReady = true;
}

int FakeFreqCountClass::available() {
  return (g_active != nullptr && g_active->freqReady && g_active->simUs >= g_active->freqGateEndUs) ? 1 : 0;
}

uint32_t FakeFreqCountClass::read() {
  return (g_active != nullptr) ? g_active->freqLastCount : 0U;
}

void FakeFreqCountClass::end() {
  if (g_active != nullptr) {
    g_active->freqReady = false;
  }
}

extern "C" {

ws_thw_sim *ws_thw_new(const ws_thw_callbacks *callbacks, int link_up) {
  if (callbacks == nullptr) {
    return nullptr;
  }
  ws_thw_sim *sim = new (std::nothrow) ws_thw_sim(*callbacks);
  if (sim == nullptr) {
    return nullptr;
  }
  g_active = sim;
  Serial.connected = (link_up != 0);
  sim->io.begin();
  sim->board.begin();
  ws_thw_link(sim, link_up);
  return sim;
}

void ws_thw_free(ws_thw_sim *sim) {
  if (g_active == sim) {
    g_active = nullptr;
  }
  delete sim;
}

void ws_thw_link(ws_thw_sim *sim, int up) {
  if (sim == nullptr) {
    return;
  }
  g_active = sim;
  if (up != 0) {
    Serial.connected = true;
    sim->board.setLink(true);
    sim->reader.reset();
    return;
  }
  if (Serial.connected) {
    Serial.connected = false;
    sim->board.setLink(false);
  }
}

const char *ws_thw_feed(ws_thw_sim *sim, const char *line) {
  if (sim == nullptr || !Serial.connected || line == nullptr) {
    return nullptr;
  }
  g_active = sim;
  if (strlen(line) > ws::kMaxLine) {
    ws::formatError(sim->error, ws::kMaxReply, ws::Err::TooLong);
    return sim->error;
  }
  return sim->board.handleLine(line);
}

const char *ws_thw_putc(ws_thw_sim *sim, int ch) {
  if (sim == nullptr || !Serial.connected) {
    return nullptr;
  }
  g_active = sim;
  const ws::LineReader::Result result = sim->reader.feed(static_cast<char>(ch));
  if (result == ws::LineReader::Result::Incomplete) {
    return nullptr;
  }
  if (result == ws::LineReader::Result::TooLong) {
    ws::formatError(sim->error, ws::kMaxReply, ws::Err::TooLong);
    return sim->error;
  }
  return sim->board.handleLine(sim->reader.line());
}

int ws_thw_pin_mode(const ws_thw_sim *sim, int teensy_pin) {
  if (sim == nullptr || teensy_pin < 0 || teensy_pin >= kMaxPackagePin) {
    return INPUT;
  }
  return sim->pins[teensy_pin].mode;
}

int ws_thw_pin_out(const ws_thw_sim *sim, int teensy_pin) {
  if (sim == nullptr || teensy_pin < 0 || teensy_pin >= kMaxPackagePin) {
    return LOW;
  }
  return sim->pins[teensy_pin].out;
}

uint32_t ws_thw_pin_pwm_hz(const ws_thw_sim *sim, int teensy_pin) {
  if (sim == nullptr || teensy_pin < 0 || teensy_pin >= kMaxPackagePin || !sim->pins[teensy_pin].pwmActive) {
    return 0U;
  }
  return static_cast<uint32_t>(sim->pins[teensy_pin].freqHz + 0.5f);
}

uint8_t ws_thw_last_spi_mode(const ws_thw_sim *sim) {
  return sim != nullptr ? sim->lastSpiMode : 0xFFU;
}

uint8_t ws_thw_last_spi_bit_order(const ws_thw_sim *sim) {
  return sim != nullptr ? sim->lastSpiBitOrder : 0xFFU;
}

}  // extern "C"
