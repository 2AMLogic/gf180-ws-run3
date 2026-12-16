// SPDX-License-Identifier: Apache-2.0
#pragma once

#include "Arduino.h"

struct SPISettings {
  uint32_t clockHz;
  uint8_t bitOrder;
  uint8_t dataMode;
  constexpr SPISettings(uint32_t clk = 1000000, uint8_t order = MSBFIRST, uint8_t mode = SPI_MODE0)
      : clockHz(clk), bitOrder(order), dataMode(mode) {}
};

struct FakeSPIClass {
  int mosiPin = 11;
  int misoPin = 12;
  int sckPin = 13;
  bool active = false;
  SPISettings current;

  void setMOSI(int p) { mosiPin = p; }
  void setMISO(int p) { misoPin = p; }
  void setSCK(int p) { sckPin = p; }
  void setSCLK(int p) { sckPin = p; }
  void begin();
  void end();
  void beginTransaction(SPISettings s);
  void transfer(const void *txBuf, void *rxBuf, uint32_t count);
  uint8_t transfer(uint8_t tx) {
    uint8_t rx = 0;
    transfer(&tx, &rx, 1);
    return rx;
  }
  void endTransaction();
};

extern FakeSPIClass SPI;
