// SPDX-License-Identifier: Apache-2.0

#pragma once

#include "generated/board_pins.h"
#include "protocol.h"

namespace ws {

constexpr uint8_t kSelectCount = 5;

enum class Select : uint8_t { AF = 0, EF = 1, AUX = 2, SEL = 3, RF = 4 };

enum class WaitStatus : uint8_t { Ok, PowerLost, LinkLost };

class BoardIO {
public:
  virtual ~BoardIO() = default;
  virtual void write(Sig sig, bool level) = 0;
  virtual bool read(Sig sig) = 0;
  virtual uint32_t clock(bool on, uint32_t hz) = 0;
  virtual void shift(const uint8_t *mosi, uint8_t *miso, size_t n, uint32_t sclkHz, uint32_t csUs) = 0;
  virtual int adcMillivolts(Sig sig) = 0;
  virtual bool i2cRead(uint8_t address, uint8_t reg, uint8_t *data, size_t n) = 0;
  virtual bool i2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, size_t n) = 0;
  virtual WaitStatus countEdges(Sig sig, uint32_t gateMs, uint32_t &count) = 0;
  virtual void delayMs(uint32_t ms) = 0;
  virtual void delayUs(uint32_t us) = 0;
  virtual uint32_t nowMs() = 0;
  virtual WaitStatus quietSleepMs(uint32_t ms) { delayMs(ms); return WaitStatus::Ok; }
  virtual const char *serialNumber() = 0;
};

class BoardController {
public:
  explicit BoardController(BoardIO &io) : io_(io) {}

  void begin();
  void setLink(bool up);
  const char *handleLine(const char *line);
  // Call on every main-loop pass, including when the link is down.
  void poll();

private:
  enum class PowerResult : uint8_t { Ok, NoPowerGood, NoAnswer };

  const char *execute(const Command &cmd);
  void applyClock();
  void selectsHigh();
  void disarmHv();
  void applyHvOutputs();
  void forceAllLedsDark();
  void applyLedOutputs();
  void latchFault();
  bool lidClosed();
  void checkDiePower();
  void tripPowerInterlock();
  const char *abortWait(WaitStatus status);
  void safeState();
  void disableDie();
  void powerOff();
  PowerResult powerUp();
  bool resetDie();
  void transfer(Select select, const uint8_t *mosi, const uint8_t *miso_unused, size_t n) = delete;
  void transfer(Select select, const uint8_t *mosi, uint8_t *miso, size_t n);
  bool clearSelectRegister();
  bool dieReady() const { return powerOn_ && clockOn_; }
  uint32_t requestedHz() const;
  uint32_t reportedKhz() const;
  uint32_t sclkHz() const;
  uint32_t settleUs() const;
  int monitorMillivolts(Sig sig, int32_t num, int32_t den);
  bool configureCurrentMonitor();
  bool currentNanoamps(int32_t &nanoamps);
  bool temperatureMillidegrees(int32_t &millidegrees);
  const char *formatStatus();

  BoardIO &io_;
  char reply_[kMaxReply] = {};
  bool powerOn_ = false;
  bool clockOn_ = false;
  bool hvVppArmed_ = false;
  bool hvVprogArmed_ = false;
  bool pumpMeasuring_ = false;
  bool ledsEnabled_ = true;
  bool spiLedActive_ = false;
  bool faultLatched_ = false;
  bool lastLidClosed_ = false;
  uint32_t spiLedOffAtMs_ = 0;
  bool selZero_ = false;
  bool selectHigh_[kSelectCount] = {true, true, true, true, true};
  uint32_t clockKhz_ = kDefaultClockKhz;
  uint32_t clockHz_ = kDefaultClockKhz * 1000U;
};

}
