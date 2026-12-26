// SPDX-License-Identifier: Apache-2.0

#pragma once

#include "board.h"

namespace ws {

class Stm32IO final : public BoardIO {
public:
  void begin();

  void write(Sig sig, bool level) override;
  bool read(Sig sig) override;
  uint32_t clock(bool on, uint32_t hz) override;
  void shift(const uint8_t *mosi, uint8_t *miso, size_t n, uint32_t sclkHz, uint32_t csUs) override;
  int adcMillivolts(Sig sig) override;
  bool i2cRead(uint8_t address, uint8_t reg, uint8_t *data, size_t n) override;
  bool i2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, size_t n) override;
  WaitStatus countEdges(Sig sig, uint32_t gateMs, uint32_t &count) override;
  void delayMs(uint32_t ms) override;
  void delayUs(uint32_t us) override;
  uint32_t nowMs() override;
  WaitStatus quietSleepMs(uint32_t ms) override;
  const char *serialNumber() override;

  bool linkUp();
  void flushInput();

private:
  static int pin(Sig sig);
  static int selectIndex(Sig sig);
  static bool isDieNonSelectOut(Sig sig);
  bool diePowered() const { return dieEn_ && diePg_; }
  void syncSelectPin(int idx);
  void syncAllSelectPins();
  void clampColdDiePins();
  bool switchedPowerGood();
  WaitStatus waitStatus();
  void busIdle();

  bool dieEn_ = false;
  bool diePg_ = false;
  bool selectLevel_[kSelectCount] = {true, true, true, true, true};
  char serial_[16] = {};
};

}  // namespace ws
