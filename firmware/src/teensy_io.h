// SPDX-License-Identifier: Apache-2.0

#pragma once

#include "board.h"

namespace ws {

class TeensyIO final : public BoardIO {
public:
  void begin();

  void write(Sig sig, bool level) override;
  bool read(Sig sig) override;
  uint32_t clock(bool on, uint32_t hz) override;
  void shift(const uint8_t *mosi, uint8_t *miso, size_t n, uint32_t sclkHz, uint32_t csUs) override;
  int adcMillivolts(Sig sig) override;
  bool i2cRead(uint8_t address, uint8_t reg, uint8_t *data, size_t n) override;
  bool i2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, size_t n) override;
  uint32_t countEdges(Sig sig, uint32_t gateMs) override;
  void delayMs(uint32_t ms) override;
  void delayUs(uint32_t us) override;
  const char *serialNumber() override;

  bool linkUp();
  void flushInput();

private:
  static int pin(Sig sig) { return WS_PINS[static_cast<int>(sig)]; }
  void busIdle();

  char serial_[16] = {};
};

}
