// SPDX-License-Identifier: Apache-2.0
#pragma once

#include "Arduino.h"

struct FakeTwoWire {
  int sdaPin = 18;
  int sclPin = 19;
  uint8_t addr = 0;
  uint8_t txBuf[32] = {};
  size_t txLen = 0;
  uint8_t rxBuf[32] = {};
  size_t rxLen = 0;
  size_t rxIdx = 0;

  void setSDA(int p) { sdaPin = p; }
  void setSCL(int p) { sclPin = p; }
  void begin() {}
  void beginTransmission(uint8_t address);
  size_t write(uint8_t byte);
  uint8_t endTransmission(bool sendStop = true);
  int requestFrom(uint8_t address, size_t quantity);
  int read();
};

extern FakeTwoWire Wire;
