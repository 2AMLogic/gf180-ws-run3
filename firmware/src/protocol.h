// SPDX-License-Identifier: Apache-2.0

#pragma once

#include <stddef.h>
#include <stdint.h>

namespace ws {

constexpr uint16_t kProtocolVersion = 1;
constexpr size_t kMaxLine = 128;
constexpr size_t kMaxFrame = 16;
constexpr size_t kMaxReply = 160;

constexpr uint32_t kMinClockKhz = 100;
constexpr uint32_t kMaxClockKhz = 25000;
constexpr uint32_t kDefaultClockKhz = 25000;
constexpr uint32_t kMaxSclkHz = 1000000;
constexpr uint32_t kDefaultGateMs = 1000;
constexpr uint32_t kMaxGateMs = 60000;
constexpr uint32_t kMaxQuietMs = 60000;

enum class Err : uint8_t {
  None = 0,
  UnknownCommand = 1,
  ArgCount = 2,
  BadArgument = 3,
  OutOfRange = 4,
  NotReady = 5,
  NotFitted = 6,
  TooLong = 7,
  Timeout = 8,
  Internal = 9,
};

enum class Op : uint8_t {
  Identify,
  Status,
  Safe,
  Power,
  PowerQuery,
  Reset,
  Clock,
  ClockFreq,
  ClockQuery,
  Transfer,
  RingOscillator,
  Ready,
  Monitors,
  Supplies,
  Temperature,
  HvArm,
  HvDisarm,
  HvQuery,
  Pump,
  PumpQuery,
  LidQuery,
  Led,
  LedQuery,
  Quiet,
};

enum class Path : uint8_t { Vpp = 0, Vprog = 1, Both = 2 };

struct Command {
  Op op = Op::Identify;
  bool flag = false;
  uint32_t arg = 0;
  uint8_t select = 0;
  Path path = Path::Both;
  uint8_t data[kMaxFrame] = {};
  size_t dataLen = 0;
};

class LineReader {
public:
  enum class Result : uint8_t { Incomplete, Line, TooLong };

  Result feed(char c);
  const char *line() const { return buf_; }
  void reset();

private:
  char buf_[kMaxLine + 1] = {};
  size_t len_ = 0;
  bool overflow_ = false;
  bool lastCr_ = false;
};

const char *errorMessage(Err err);
void formatError(char *buf, size_t cap, Err err);
Err parseLine(const char *line, Command &cmd);

}
