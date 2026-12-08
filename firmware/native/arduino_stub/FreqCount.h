// SPDX-License-Identifier: Apache-2.0
#pragma once

#include "Arduino.h"

struct FakeFreqCountClass {
  void begin(uint32_t gateMicros);
  int available();
  uint32_t read();
  void end();
};

extern FakeFreqCountClass FreqCount;
