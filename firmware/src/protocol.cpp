// SPDX-License-Identifier: Apache-2.0

#include "protocol.h"

#include <stdio.h>
#include <string.h>

namespace ws {

namespace {

constexpr size_t kMaxTokens = 4;
constexpr uint8_t kSelectCount = 5;
const char *const kSelectNames[kSelectCount] = {"AF", "EF", "AUX", "SEL", "RF"};

struct Tokens {
  const char *items[kMaxTokens] = {};
  size_t count;
  bool more;
};

void tokenize(char *text, Tokens &tokens) {
  tokens.count = 0;
  tokens.more = false;
  char *p = text;
  while (*p != '\0') {
    while (*p == ' ' || *p == '\t') {
      ++p;
    }
    if (*p == '\0') {
      break;
    }
    if (tokens.count == kMaxTokens) {
      tokens.more = true;
      return;
    }
    tokens.items[tokens.count++] = p;
    while (*p != '\0' && *p != ' ' && *p != '\t') {
      ++p;
    }
    if (*p != '\0') {
      *p++ = '\0';
    }
  }
}

void toUpper(char *s) {
  for (; *s != '\0'; ++s) {
    if (*s >= 'a' && *s <= 'z') {
      *s = static_cast<char>(*s - 'a' + 'A');
    }
  }
}

enum class Number : uint8_t { Ok, Bad, Range };

Number parseU32(const char *s, uint32_t &value) {
  if (*s == '\0') {
    return Number::Bad;
  }
  uint64_t acc = 0;
  for (; *s != '\0'; ++s) {
    if (*s < '0' || *s > '9') {
      return Number::Bad;
    }
    acc = acc * 10 + static_cast<unsigned>(*s - '0');
    if (acc > 0xFFFFFFFFULL) {
      return Number::Range;
    }
  }
  value = static_cast<uint32_t>(acc);
  return Number::Ok;
}

Err parseNumber(const char *s, uint32_t &value, uint32_t low, uint32_t high) {
  switch (parseU32(s, value)) {
    case Number::Ok:
      return value < low || value > high ? Err::OutOfRange : Err::None;
    case Number::Range:
      return Err::OutOfRange;
    default:
      return Err::BadArgument;
  }
}

int hexDigit(char c) {
  if (c >= '0' && c <= '9') {
    return c - '0';
  }
  if (c >= 'A' && c <= 'F') {
    return c - 'A' + 10;
  }
  return -1;
}

Err parseHex(const char *s, Command &cmd) {
  const size_t n = strlen(s);
  if (n == 0 || n % 2 != 0) {
    return Err::BadArgument;
  }
  for (size_t i = 0; i < n; ++i) {
    if (hexDigit(s[i]) < 0) {
      return Err::BadArgument;
    }
  }
  if (n > 2 * kMaxFrame) {
    return Err::OutOfRange;
  }
  for (size_t i = 0; i < n; i += 2) {
    cmd.data[i / 2] = static_cast<uint8_t>(hexDigit(s[i]) * 16 + hexDigit(s[i + 1]));
  }
  cmd.dataLen = n / 2;
  return Err::None;
}

Err parseSelect(const char *s, uint8_t &select) {
  for (uint8_t i = 0; i < kSelectCount; ++i) {
    if (strcmp(s, kSelectNames[i]) == 0) {
      select = i;
      return Err::None;
    }
  }
  return Err::BadArgument;
}

Err parseSwitch(const char *s, bool &flag, const char *on, const char *off) {
  if (strcmp(s, on) == 0) {
    flag = true;
    return Err::None;
  }
  if (strcmp(s, off) == 0) {
    flag = false;
    return Err::None;
  }
  return Err::BadArgument;
}

Err parsePath(const char *s, Path &path) {
  if (strcmp(s, "VPP") == 0) {
    path = Path::Vpp;
    return Err::None;
  }
  if (strcmp(s, "VPROG") == 0) {
    path = Path::Vprog;
    return Err::None;
  }
  return Err::BadArgument;
}

Err parseQuery(const Tokens &t, Op op, Command &cmd) {
  if (t.count != 1 || t.more) {
    return Err::ArgCount;
  }
  cmd.op = op;
  return Err::None;
}

Err parseSwitchCommand(const Tokens &t, Op op, Command &cmd, const char *on, const char *off) {
  if (t.count != 2 || t.more) {
    return Err::ArgCount;
  }
  cmd.op = op;
  return parseSwitch(t.items[1], cmd.flag, on, off);
}

}  // namespace

LineReader::Result LineReader::feed(char c) {
  if (c == '\n' && lastCr_) {
    lastCr_ = false;
    return Result::Incomplete;
  }
  lastCr_ = c == '\r';
  if (c == '\n' || c == '\r') {
    buf_[len_] = '\0';
    len_ = 0;
    if (overflow_) {
      overflow_ = false;
      return Result::TooLong;
    }
    return Result::Line;
  }
  if (len_ < kMaxLine) {
    buf_[len_++] = c;
  } else {
    overflow_ = true;
  }
  return Result::Incomplete;
}

void LineReader::reset() {
  len_ = 0;
  overflow_ = false;
  lastCr_ = false;
}

const char *errorMessage(Err err) {
  switch (err) {
    case Err::None:
      return "";
    case Err::UnknownCommand:
      return "UNKNOWN COMMAND";
    case Err::ArgCount:
      return "BAD ARGUMENT COUNT";
    case Err::BadArgument:
      return "BAD ARGUMENT";
    case Err::OutOfRange:
      return "OUT OF RANGE";
    case Err::NotReady:
      return "NOT READY";
    case Err::NotFitted:
      return "NOT FITTED";
    case Err::TooLong:
      return "TOO LONG";
    case Err::Timeout:
      return "TIMEOUT";
    default:
      return "INTERNAL";
  }
}

void formatError(char *buf, size_t cap, Err err) {
  snprintf(buf, cap, "ERR %u %s", static_cast<unsigned>(err), errorMessage(err));
}

Err parseLine(const char *line, Command &cmd) {
  char buf[kMaxLine + 1];
  strncpy(buf, line, kMaxLine);
  buf[kMaxLine] = '\0';
  Tokens t;
  tokenize(buf, t);
  cmd.flag = false;
  cmd.arg = 0;
  cmd.select = 0;
  cmd.path = Path::Both;
  cmd.dataLen = 0;
  if (t.count == 0) {
    return Err::UnknownCommand;
  }
  for (size_t i = 0; i < t.count; ++i) {
    toUpper(const_cast<char *>(t.items[i]));
  }
  const char *verb = t.items[0];
  const bool one = t.count == 1 && !t.more;
  const bool three = t.count == 3 && !t.more;

  if (strcmp(verb, "*IDN?") == 0) {
    return parseQuery(t, Op::Identify, cmd);
  }
  if (strcmp(verb, "STATUS?") == 0) {
    return parseQuery(t, Op::Status, cmd);
  }
  if (strcmp(verb, "SAFE") == 0) {
    return parseQuery(t, Op::Safe, cmd);
  }
  if (strcmp(verb, "PWR?") == 0) {
    return parseQuery(t, Op::PowerQuery, cmd);
  }
  if (strcmp(verb, "CLK?") == 0) {
    return parseQuery(t, Op::ClockQuery, cmd);
  }
  if (strcmp(verb, "READY?") == 0) {
    return parseQuery(t, Op::Ready, cmd);
  }
  if (strcmp(verb, "MON?") == 0) {
    return parseQuery(t, Op::Monitors, cmd);
  }
  if (strcmp(verb, "SUPPLIES?") == 0) {
    return parseQuery(t, Op::Supplies, cmd);
  }
  if (strcmp(verb, "TEMP?") == 0) {
    return parseQuery(t, Op::Temperature, cmd);
  }
  if (strcmp(verb, "HV?") == 0) {
    return parseQuery(t, Op::HvQuery, cmd);
  }
  if (strcmp(verb, "PUMP?") == 0) {
    return parseQuery(t, Op::PumpQuery, cmd);
  }
  if (strcmp(verb, "LID?") == 0) {
    return parseQuery(t, Op::LidQuery, cmd);
  }
  if (strcmp(verb, "LED?") == 0) {
    return parseQuery(t, Op::LedQuery, cmd);
  }
  if (strcmp(verb, "RST") == 0) {
    return parseQuery(t, Op::Reset, cmd);
  }
  if (strcmp(verb, "PWR") == 0) {
    return parseSwitchCommand(t, Op::Power, cmd, "UP", "DOWN");
  }
  if (strcmp(verb, "HV") == 0) {
    if (one) {
      return Err::ArgCount;
    }
    if (strcmp(t.items[1], "ARM") == 0) {
      if (!three) {
        return Err::ArgCount;
      }
      cmd.op = Op::HvArm;
      return parsePath(t.items[2], cmd.path);
    }
    if (strcmp(t.items[1], "DISARM") == 0) {
      if (t.more || t.count > 3) {
        return Err::ArgCount;
      }
      cmd.op = Op::HvDisarm;
      return t.count == 3 ? parsePath(t.items[2], cmd.path) : Err::None;
    }
    return Err::BadArgument;
  }
  if (strcmp(verb, "PUMP") == 0) {
    return parseSwitchCommand(t, Op::Pump, cmd, "MEASURE", "SHORT");
  }
  if (strcmp(verb, "LED") == 0) {
    return parseSwitchCommand(t, Op::Led, cmd, "ON", "OFF");
  }
  if (strcmp(verb, "QUIET") == 0) {
    if (t.count != 2 || t.more) {
      return Err::ArgCount;
    }
    cmd.op = Op::Quiet;
    return parseNumber(t.items[1], cmd.arg, 1, kMaxQuietMs);
  }
  if (strcmp(verb, "CLK") == 0) {
    if (one) {
      return Err::ArgCount;
    }
    if (strcmp(t.items[1], "FREQ") == 0) {
      if (!three) {
        return Err::ArgCount;
      }
      cmd.op = Op::ClockFreq;
      return parseNumber(t.items[2], cmd.arg, kMinClockKhz, kMaxClockKhz);
    }
    return parseSwitchCommand(t, Op::Clock, cmd, "ON", "OFF");
  }
  if (strcmp(verb, "XFER") == 0) {
    if (!three) {
      return Err::ArgCount;
    }
    cmd.op = Op::Transfer;
    const Err err = parseSelect(t.items[1], cmd.select);
    return err == Err::None ? parseHex(t.items[2], cmd) : err;
  }
  if (strcmp(verb, "RO?") == 0) {
    cmd.op = Op::RingOscillator;
    cmd.arg = kDefaultGateMs;
    if (one) {
      return Err::None;
    }
    if (strcmp(t.items[1], "GATE") != 0) {
      return Err::BadArgument;
    }
    if (!three) {
      return Err::ArgCount;
    }
    return parseNumber(t.items[2], cmd.arg, 1, kMaxGateMs);
  }
  return Err::UnknownCommand;
}

}  // namespace ws
