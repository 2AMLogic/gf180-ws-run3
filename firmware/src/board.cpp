// SPDX-License-Identifier: Apache-2.0

#include "board.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

namespace ws {

namespace {

constexpr char kVendor[] = "2AMLogic";
constexpr char kModel[] = "gf180-run3-testboard";
constexpr char kFirmwareVersion[] = "0.1.0";

constexpr uint32_t kClockSourceHz = 150000000U;
constexpr uint32_t kPowerGoodTimeoutMs = 1000;
constexpr uint32_t kPowerGoodPollMs = 10;
constexpr uint32_t kResetLowMs = 1;
constexpr uint32_t kSettleClocks = 4;
constexpr uint32_t kMinSpiSelectUs = 16;
constexpr uint32_t kClocksPerSclk = 8;
constexpr uint32_t kSpiLedStretchMs = 50;

constexpr uint8_t kRegWrite = 0x80;
constexpr uint8_t kSelRegisterSel0 = 0x00;
constexpr uint8_t kSelRegisterSel1 = 0x01;

constexpr uint8_t kCurrentMonitorAddress = 0x40;
constexpr uint8_t kCurrentMonitorConfigRegister = 0x00;
constexpr uint8_t kCurrentMonitorAdcRange1 = 0x10;
constexpr uint8_t kShuntVoltageRegister = 0x04;
constexpr uint8_t kTemperatureAddress = 0x48;
constexpr uint8_t kTemperatureRegister = 0x00;
constexpr int32_t kShuntLsbNumerator = 625;
constexpr int32_t kShuntLsbDenominator = 8;

constexpr Sig kSelectSigs[kSelectCount] = {
    Sig::CS_N_AF, Sig::CS_N_EF, Sig::CS_N_AUX, Sig::CS_N_SEL, Sig::CS_N_RF};
constexpr char kHex[] = "0123456789ABCDEF";

uint32_t quantiseClockHz(uint32_t hz) {
  const uint32_t divisor = (kClockSourceHz + hz / 2) / hz;
  return kClockSourceHz / divisor;
}

void append(char *reply, size_t cap, const char *fmt, ...) {
  const size_t len = strlen(reply);
  va_list args;
  va_start(args, fmt);
  vsnprintf(reply + len, cap - len, fmt, args);
  va_end(args);
}

void appendHex(char *reply, size_t cap, const uint8_t *data, size_t n) {
  const size_t len = strlen(reply);
  size_t pos = len;
  for (size_t i = 0; i < n && pos + 2 < cap; ++i) {
    reply[pos++] = kHex[data[i] >> 4];
    reply[pos++] = kHex[data[i] & 0x0F];
  }
  reply[pos] = '\0';
}

int32_t signExtend(uint32_t value, uint8_t bits) {
  const uint32_t sign = 1UL << (bits - 1);
  const int32_t magnitude = static_cast<int32_t>(value & (sign - 1));
  return value & sign ? magnitude - static_cast<int32_t>(sign) : magnitude;
}

}  // namespace

void BoardController::begin() {
  powerOn_ = false;
  clockOn_ = false;
  ledsEnabled_ = true;
  spiLedActive_ = false;
  faultLatched_ = false;
  selZero_ = false;
  applyClock();
  disarmHv();
  selectsHigh();
  io_.write(Sig::RST_N, false);
  io_.write(Sig::SPI_SCLK, false);
  io_.write(Sig::SPI_MOSI, false);
  io_.write(Sig::DIE_EN, false);
  if (!configureCurrentMonitor()) {
    faultLatched_ = true;
  }
  applyLedOutputs();
}

void BoardController::setLink(bool up) {
  if (!up) {
    safeState();
  }
}

bool BoardController::lidClosed() {
  return !io_.read(Sig::LID_CLOSED_N);
}

void BoardController::poll() {
  checkDiePower();
  const bool closed = lidClosed();
  if ((hvVppArmed_ || hvVprogArmed_) && !closed) {
    disarmHv();
    latchFault();
  }
  bool ledDirty = false;
  if (ledsEnabled_ && closed != lastLidClosed_) {
    ledDirty = true;
  }
  if (spiLedActive_ && static_cast<int32_t>(io_.nowMs() - spiLedOffAtMs_) >= 0) {
    spiLedActive_ = false;
    ledDirty = ledsEnabled_;
  }
  if (ledDirty) {
    applyLedOutputs();
  }
}

const char *BoardController::handleLine(const char *line) {
  poll();
  Command cmd;
  const Err err = parseLine(line, cmd);
  if (err != Err::None) {
    formatError(reply_, kMaxReply, err);
    return reply_;
  }
  return execute(cmd);
}

void BoardController::applyClock() {
  clockHz_ = io_.clock(clockOn_, quantiseClockHz(requestedHz()));
  if (ledsEnabled_) {
    io_.write(Sig::CLK_LED, clockOn_);
  }
}

uint32_t BoardController::requestedHz() const {
  return clockKhz_ * 1000U;
}

uint32_t BoardController::reportedKhz() const {
  return (clockHz_ + 500U) / 1000U;
}

uint32_t BoardController::sclkHz() const {
  const uint32_t limit = clockHz_ / kClocksPerSclk;
  return limit < kMaxSclkHz ? limit : kMaxSclkHz;
}

uint32_t BoardController::settleUs() const {
  const uint32_t cycles = (kSettleClocks * 1000000U + clockHz_ - 1) / clockHz_;
  return cycles < 1 ? 1 : cycles;
}

void BoardController::selectsHigh() {
  for (uint8_t i = 0; i < kSelectCount; ++i) {
    selectHigh_[i] = true;
    io_.write(kSelectSigs[i], true);
  }
}

void BoardController::disarmHv() {
  hvVppArmed_ = false;
  hvVprogArmed_ = false;
  pumpMeasuring_ = false;
  applyHvOutputs();
}

void BoardController::applyHvOutputs() {
  io_.write(Sig::VPP_EN, hvVppArmed_);
  io_.write(Sig::VPROG_EN, hvVprogArmed_);
  io_.write(Sig::PUMP_SW, pumpMeasuring_);
}

void BoardController::forceAllLedsDark() {
  spiLedActive_ = false;
  io_.write(Sig::LED_EN, false);
  io_.write(Sig::STATUS_LED, false);
  io_.write(Sig::LID_LED, false);
  io_.write(Sig::CLK_LED, false);
  io_.write(Sig::SPI_LED, false);
  io_.write(Sig::FAULT_LED, false);
}

void BoardController::applyLedOutputs() {
  if (!ledsEnabled_) {
    forceAllLedsDark();
    return;
  }
  const bool closed = lidClosed();
  lastLidClosed_ = closed;
  io_.write(Sig::LED_EN, true);
  io_.write(Sig::STATUS_LED, powerOn_);
  io_.write(Sig::LID_LED, closed);
  io_.write(Sig::CLK_LED, clockOn_);
  io_.write(Sig::SPI_LED, spiLedActive_);
  io_.write(Sig::FAULT_LED, faultLatched_);
}

void BoardController::latchFault() {
  faultLatched_ = true;
  if (ledsEnabled_) {
    io_.write(Sig::FAULT_LED, true);
  }
}

void BoardController::checkDiePower() {
  if (powerOn_ && !io_.read(Sig::DIE_PG)) {
    tripPowerInterlock();
  }
}

void BoardController::tripPowerInterlock() {
  disarmHv();
  disableDie();
  latchFault();
}

const char *BoardController::abortWait(WaitStatus status) {
  if (status == WaitStatus::PowerLost) {
    tripPowerInterlock();
  } else {
    safeState();  // USB disconnect with a healthy rail preserves the die power state.
  }
  formatError(reply_, kMaxReply, Err::NotReady);
  return reply_;
}

void BoardController::safeState() {
  // Link loss can enter here between polls. Recheck before clearing the mux.
  checkDiePower();
  disarmHv();
  faultLatched_ = false;
  ledsEnabled_ = false;
  applyLedOutputs();
  selectsHigh();
  io_.write(Sig::SPI_SCLK, false);
  io_.write(Sig::SPI_MOSI, false);
  if (powerOn_) {
    const bool wasOn = clockOn_;
    clockOn_ = true;
    applyClock();
    selZero_ = clearSelectRegister();
    clockOn_ = wasOn;
    applyClock();
  }
}

void BoardController::disableDie() {
  io_.write(Sig::RST_N, false);
  clockOn_ = false;
  applyClock();
  io_.write(Sig::DIE_EN, false);
  powerOn_ = false;
  selZero_ = false;
  selectsHigh();
  applyLedOutputs();
}

void BoardController::powerOff() {
  safeState();
  disableDie();
}

BoardController::PowerResult BoardController::powerUp() {
  disarmHv();
  selectsHigh();
  clockOn_ = false;
  applyClock();
  io_.write(Sig::RST_N, false);
  io_.write(Sig::DIE_EN, true);
  uint32_t waited = 0;
  while (!io_.read(Sig::DIE_PG)) {
    if (waited >= kPowerGoodTimeoutMs) {
      io_.write(Sig::DIE_EN, false);
      latchFault();
      return PowerResult::NoPowerGood;
    }
    io_.delayMs(kPowerGoodPollMs);
    waited += kPowerGoodPollMs;
  }
  clockOn_ = true;
  applyClock();
  io_.delayMs(kResetLowMs);
  io_.write(Sig::RST_N, true);
  io_.delayUs(settleUs());
  powerOn_ = true;
  selZero_ = clearSelectRegister();
  if (!selZero_) {
    powerOff();
    latchFault();
    return PowerResult::NoAnswer;
  }
  if (!configureCurrentMonitor()) {
    latchFault();
  }
  applyLedOutputs();
  return PowerResult::Ok;
}

bool BoardController::resetDie() {
  disarmHv();
  const bool wasOn = clockOn_;
  clockOn_ = true;
  applyClock();
  io_.write(Sig::RST_N, false);
  io_.delayMs(kResetLowMs);
  io_.write(Sig::RST_N, true);
  io_.delayUs(settleUs());
  selZero_ = clearSelectRegister();
  clockOn_ = wasOn;
  applyClock();
  if (!selZero_) {
    latchFault();
  }
  return selZero_;
}

void BoardController::transfer(Select select, const uint8_t *mosi, uint8_t *miso, size_t n) {
  if (ledsEnabled_) {
    if (!spiLedActive_) {
      spiLedActive_ = true;
      io_.write(Sig::SPI_LED, true);
    }
    spiLedOffAtMs_ = io_.nowMs() + kSpiLedStretchMs;
  }
  const auto index = static_cast<uint8_t>(select);
  const uint32_t dieWait = settleUs();
  // Allow the calibration mezzanine to observe both edges of chip select.
  io_.delayUs(kMinSpiSelectUs);
  selectHigh_[index] = false;
  io_.write(kSelectSigs[index], false);
  io_.delayUs(dieWait < kMinSpiSelectUs ? kMinSpiSelectUs : dieWait);
  io_.shift(mosi, miso, n, sclkHz(), dieWait);
  io_.delayUs(dieWait);
  selectHigh_[index] = true;
  io_.write(kSelectSigs[index], true);
  io_.delayUs(dieWait);
}

bool BoardController::clearSelectRegister() {
  const uint8_t frames[4][2] = {
      {static_cast<uint8_t>(kRegWrite | kSelRegisterSel0), 0x00},
      {static_cast<uint8_t>(kRegWrite | kSelRegisterSel1), 0x00},
      {kSelRegisterSel0, 0x00},
      {kSelRegisterSel1, 0x00},
  };
  uint8_t miso[2] = {};
  bool zero = true;
  for (size_t i = 0; i < 4; ++i) {
    transfer(Select::SEL, frames[i], miso, 2);
    if (i >= 2 && miso[1] != 0) {
      zero = false;
    }
  }
  return zero;
}

int BoardController::monitorMillivolts(Sig sig, int32_t num, int32_t den) {
  const int64_t scaled = static_cast<int64_t>(io_.adcMillivolts(sig)) * num / den;
  return scaled > INT32_MAX ? INT32_MAX : scaled < 0 ? 0 : static_cast<int>(scaled);
}

bool BoardController::configureCurrentMonitor() {
  const uint8_t config[2] = {0x00, kCurrentMonitorAdcRange1};
  return io_.i2cWrite(kCurrentMonitorAddress, kCurrentMonitorConfigRegister, config, sizeof(config));
}

bool BoardController::currentNanoamps(int32_t &nanoamps) {
  uint8_t config[2] = {};
  if (!io_.i2cRead(kCurrentMonitorAddress, kCurrentMonitorConfigRegister, config, sizeof(config))) {
    return false;
  }
  if ((config[1] & kCurrentMonitorAdcRange1) == 0 && !configureCurrentMonitor()) {
    return false;
  }
  uint8_t data[3] = {};
  if (!io_.i2cRead(kCurrentMonitorAddress, kShuntVoltageRegister, data, sizeof(data))) {
    return false;
  }
  const uint32_t raw = (static_cast<uint32_t>(data[0]) << 16) | (static_cast<uint32_t>(data[1]) << 8) | data[2];
  const int32_t lsb = signExtend(raw >> 4, 20);
  nanoamps = static_cast<int32_t>(
      static_cast<int64_t>(lsb) * kShuntLsbNumerator * 1000 /
      (kShuntLsbDenominator * WS_SHUNT_MILLIOHMS));
  return true;
}

bool BoardController::temperatureMillidegrees(int32_t &millidegrees) {
  uint8_t data[2] = {};
  if (!io_.i2cRead(kTemperatureAddress, kTemperatureRegister, data, sizeof(data))) {
    return false;
  }
  const int32_t raw = signExtend((static_cast<uint32_t>(data[0]) << 8) | data[1], 16);
  millidegrees = raw * 1000 / 256;
  return true;
}

const char *BoardController::formatStatus() {
  char cs[kSelectCount + 1] = {};
  for (uint8_t i = 0; i < kSelectCount; ++i) {
    cs[i] = selectHigh_[i] ? 'H' : 'L';
  }
  snprintf(reply_, kMaxReply,
           "OK STATUS pwr=%s clk=%s clk_khz=%lu cs=%s hv_vpp=%s hv_vprog=%s pump=%s sel_zero=%u lid=%s leds=%s",
           powerOn_ ? "on" : "off", clockOn_ ? "on" : "off", static_cast<unsigned long>(reportedKhz()), cs,
           hvVppArmed_ ? "armed" : "disarmed", hvVprogArmed_ ? "armed" : "disarmed",
           pumpMeasuring_ ? "measuring" : "shorted", selZero_ ? 1 : 0, lidClosed() ? "closed" : "open",
           ledsEnabled_ ? "on" : "off");
  return reply_;
}

const char *BoardController::execute(const Command &cmd) {
  switch (cmd.op) {
    case Op::Identify:
      snprintf(reply_, kMaxReply, "OK IDN %s,%s,%s,%s,%u", kVendor, kModel, io_.serialNumber(),
               kFirmwareVersion, static_cast<unsigned>(kProtocolVersion));
      return reply_;
    case Op::Status:
      return formatStatus();
    case Op::Safe:
      safeState();
      return "OK SAFE";
    case Op::Power:
      if (!cmd.flag) {
        powerOff();
        return "OK PWR DOWN";
      }
      switch (powerUp()) {
        case PowerResult::Ok:
          return "OK PWR UP";
        case PowerResult::NoPowerGood:
          formatError(reply_, kMaxReply, Err::Timeout);
          return reply_;
        default:
          formatError(reply_, kMaxReply, Err::NotReady);
          return reply_;
      }
    case Op::PowerQuery:
      snprintf(reply_, kMaxReply, "OK PWR %s", powerOn_ ? "ON" : "OFF");
      return reply_;
    case Op::Reset:
      if (!powerOn_) {
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      if (!resetDie()) {
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      return "OK RST";
    case Op::Clock:
      if (cmd.flag && !powerOn_) {
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      clockOn_ = cmd.flag;
      applyClock();
      return cmd.flag ? "OK CLK ON" : "OK CLK OFF";
    case Op::ClockFreq:
      clockKhz_ = cmd.arg;
      applyClock();
      snprintf(reply_, kMaxReply, "OK CLK %lu", static_cast<unsigned long>(reportedKhz()));
      return reply_;
    case Op::ClockQuery:
      snprintf(reply_, kMaxReply, "OK CLK %s %lu", clockOn_ ? "ON" : "OFF",
               static_cast<unsigned long>(reportedKhz()));
      return reply_;
    case Op::Transfer: {
      if (!dieReady()) {
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      uint8_t miso[kMaxFrame] = {};
      const auto select = static_cast<Select>(cmd.select);
      if (select == Select::SEL && (cmd.data[0] & kRegWrite)) {
        selZero_ = false;
      }
      transfer(select, cmd.data, miso, cmd.dataLen);
      strcpy(reply_, "OK XFER ");
      appendHex(reply_, kMaxReply, miso, cmd.dataLen);
      return reply_;
    }
    case Op::RingOscillator: {
      if (!powerOn_) {
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      uint32_t count = 0;
      const WaitStatus status = io_.countEdges(Sig::RO_OUT, cmd.arg, count);
      if (status != WaitStatus::Ok) {
        return abortWait(status);
      }
      const auto freq = static_cast<unsigned long>(static_cast<uint64_t>(count) * 1000U / cmd.arg);
      snprintf(reply_, kMaxReply, "OK RO count=%lu gate_ms=%lu freq_hz=%lu",
               static_cast<unsigned long>(count), static_cast<unsigned long>(cmd.arg), freq);
      return reply_;
    }
    case Op::Ready:
      if (!powerOn_) {
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      snprintf(reply_, kMaxReply, "OK READY %u", io_.read(Sig::READY) ? 1 : 0);
      return reply_;
    case Op::Monitors:
      snprintf(reply_, kMaxReply, "OK MON VDIE_MON=%d", monitorMillivolts(Sig::VDIE_MON, WS_DIV_VDIE_MON_NUM, WS_DIV_VDIE_MON_DEN));
      append(reply_, kMaxReply, " VPP_MON=%d", monitorMillivolts(Sig::VPP_MON, WS_DIV_VPP_MON_NUM, WS_DIV_VPP_MON_DEN));
      append(reply_, kMaxReply, " VPROG_MON=%d", monitorMillivolts(Sig::VPROG_MON, WS_DIV_VPROG_MON_NUM, WS_DIV_VPROG_MON_DEN));
      append(reply_, kMaxReply, " PUMP_MON=%d", monitorMillivolts(Sig::PUMP_MON, WS_DIV_PUMP_MON_NUM, WS_DIV_PUMP_MON_DEN));
      return reply_;
    case Op::Supplies: {
      int32_t nanoamps = 0;
      if (!currentNanoamps(nanoamps)) {
        latchFault();
        formatError(reply_, kMaxReply, Err::NotFitted);
        return reply_;
      }
      snprintf(reply_, kMaxReply, "OK SUPPLIES VDIE_MON=%d i_nA=%ld",
               monitorMillivolts(Sig::VDIE_MON, WS_DIV_VDIE_MON_NUM, WS_DIV_VDIE_MON_DEN),
               static_cast<long>(nanoamps));
      return reply_;
    }
    case Op::Temperature: {
      int32_t millidegrees = 0;
      if (!temperatureMillidegrees(millidegrees)) {
        latchFault();
        formatError(reply_, kMaxReply, Err::NotFitted);
        return reply_;
      }
      snprintf(reply_, kMaxReply, "OK TEMP %ld", static_cast<long>(millidegrees));
      return reply_;
    }
    case Op::HvArm:
      if (!powerOn_) {
        latchFault();
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      if (!lidClosed()) {
        latchFault();
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      if (cmd.path != Path::Vprog) {
        hvVppArmed_ = true;
      }
      if (cmd.path != Path::Vpp) {
        hvVprogArmed_ = true;
      }
      applyHvOutputs();
      snprintf(reply_, kMaxReply, "OK HV %s ARMED", cmd.path == Path::Vpp ? "VPP" : "VPROG");
      return reply_;
    case Op::HvDisarm:
      if (cmd.path != Path::Vprog) {
        hvVppArmed_ = false;
      }
      if (cmd.path != Path::Vpp) {
        hvVprogArmed_ = false;
      }
      applyHvOutputs();
      if (cmd.path == Path::Both) {
        return "OK HV DISARMED";
      }
      snprintf(reply_, kMaxReply, "OK HV %s DISARMED", cmd.path == Path::Vpp ? "VPP" : "VPROG");
      return reply_;
    case Op::HvQuery:
      snprintf(reply_, kMaxReply, "OK HV VPP %s VPROG %s", hvVppArmed_ ? "ARMED" : "DISARMED",
               hvVprogArmed_ ? "ARMED" : "DISARMED");
      return reply_;
    case Op::Pump:
      pumpMeasuring_ = cmd.flag;
      applyHvOutputs();
      return cmd.flag ? "OK PUMP MEASURING" : "OK PUMP SHORTED";
    case Op::PumpQuery:
      return pumpMeasuring_ ? "OK PUMP MEASURING" : "OK PUMP SHORTED";
    case Op::LidQuery:
      return lidClosed() ? "OK LID CLOSED" : "OK LID OPEN";
    case Op::Led:
      ledsEnabled_ = cmd.flag;
      applyLedOutputs();
      return cmd.flag ? "OK LED ON" : "OK LED OFF";
    case Op::LedQuery:
      return ledsEnabled_ ? "OK LED ON" : "OK LED OFF";
    case Op::Quiet: {
      // Never suspend the Faraday-lid HV safety poll loop while HV is armed.
      if (hvVppArmed_ || hvVprogArmed_) {
        formatError(reply_, kMaxReply, Err::NotReady);
        return reply_;
      }
      forceAllLedsDark();
      io_.clock(false, 0);
      const WaitStatus status = io_.quietSleepMs(cmd.arg);
      if (status != WaitStatus::Ok) {
        return abortWait(status);
      }
      if (powerOn_ && !io_.read(Sig::DIE_PG)) {
        return abortWait(WaitStatus::PowerLost);
      }
      applyClock();
      applyLedOutputs();
      poll();
      snprintf(reply_, kMaxReply, "OK QUIET %lu", static_cast<unsigned long>(cmd.arg));
      return reply_;
    }
  }
  formatError(reply_, kMaxReply, Err::Internal);
  return reply_;
}

}
