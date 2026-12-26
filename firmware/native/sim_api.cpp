// SPDX-License-Identifier: Apache-2.0

#include <new>
#include <string.h>

#include "board.h"
#include "sim_api.h"

namespace {

struct Sim final : ws::BoardIO {
  const ws_callbacks &cb;
  uint64_t timeUs = 0;

  explicit Sim(const ws_callbacks &callbacks) : cb(callbacks) {}

  void write(ws::Sig sig, bool level) override {
    cb.write(cb.ctx, static_cast<int>(sig), level ? 1 : 0);
  }

  bool read(ws::Sig sig) override { return cb.read(cb.ctx, static_cast<int>(sig)) != 0; }

  uint32_t clock(bool on, uint32_t hz) override {
    cb.clock(cb.ctx, on ? 1 : 0, hz);
    return hz;
  }

  void shift(const uint8_t *mosi, uint8_t *miso, size_t n, uint32_t sclkHz, uint32_t csUs) override {
    if (sclkHz > 0) {
      timeUs += (static_cast<uint64_t>(n) * 8ULL * 1000000ULL + sclkHz - 1ULL) / sclkHz;
    }
    cb.shift(cb.ctx, mosi, miso, n, sclkHz, csUs);
  }

  int adcMillivolts(ws::Sig sig) override { return cb.adc(cb.ctx, static_cast<int>(sig)); }

  bool i2cRead(uint8_t address, uint8_t reg, uint8_t *data, size_t n) override {
    return cb.i2c_read(cb.ctx, address, reg, data, n) != 0;
  }

  bool i2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, size_t n) override {
    return cb.i2c_write(cb.ctx, address, reg, data, n) != 0;
  }

  ws::WaitStatus countEdges(ws::Sig sig, uint32_t gateMs, uint32_t &count) override {
    timeUs += static_cast<uint64_t>(gateMs) * 1000ULL;
    count = cb.count_edges(cb.ctx, static_cast<int>(sig), gateMs);
    return read(ws::Sig::DIE_PG) ? ws::WaitStatus::Ok : ws::WaitStatus::PowerLost;
  }

  void delayMs(uint32_t ms) override {
    timeUs += static_cast<uint64_t>(ms) * 1000ULL;
    cb.delay_ms(cb.ctx, ms);
  }

  void delayUs(uint32_t us) override {
    timeUs += us;
    cb.delay_us(cb.ctx, us);
  }

  uint32_t nowMs() override { return static_cast<uint32_t>(timeUs / 1000ULL); }

  const char *serialNumber() override { return "SIM"; }
};

}  // namespace

struct ws_sim {
  Sim io;
  ws::BoardController board;
  ws::LineReader reader;
  char error[ws::kMaxReply] = {};
  bool linkUp = false;

  explicit ws_sim(const ws_callbacks &callbacks) : io(callbacks), board(io) { board.begin(); }
};

extern "C" {

static bool complete(const ws_callbacks *callbacks) {
  return callbacks != nullptr && callbacks->write != nullptr && callbacks->read != nullptr &&
         callbacks->clock != nullptr && callbacks->shift != nullptr && callbacks->adc != nullptr &&
         callbacks->i2c_read != nullptr && callbacks->i2c_write != nullptr &&
         callbacks->count_edges != nullptr &&
         callbacks->delay_ms != nullptr && callbacks->delay_us != nullptr;
}

ws_sim *ws_sim_new(const ws_callbacks *callbacks, int link_up) {
  if (!complete(callbacks)) {
    return nullptr;
  }
  ws_sim *sim = new (std::nothrow) ws_sim(*callbacks);
  if (sim != nullptr) {
    ws_sim_link(sim, link_up);
  }
  return sim;
}

void ws_sim_free(ws_sim *sim) { delete sim; }

void ws_sim_link(ws_sim *sim, int up) {
  if (up != 0) {
    sim->linkUp = true;
    sim->reader.reset();
    return;
  }
  if (sim->linkUp) {
    sim->linkUp = false;
    sim->board.setLink(false);
  }
}

void ws_sim_poll(ws_sim *sim) { sim->board.poll(); }

const char *ws_sim_feed(ws_sim *sim, const char *line) {
  if (!sim->linkUp || line == nullptr) {
    return nullptr;
  }
  if (strlen(line) > ws::kMaxLine) {
    ws::formatError(sim->error, ws::kMaxReply, ws::Err::TooLong);
    return sim->error;
  }
  return sim->board.handleLine(line);
}

const char *ws_sim_putc(ws_sim *sim, int ch) {
  if (!sim->linkUp) {
    return nullptr;
  }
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

int ws_sig_count() { return static_cast<int>(ws::Sig::SigCount); }

const char *ws_sig_name(int sig) {
  return sig >= 0 && sig < ws_sig_count() ? ws::WS_SIG_NAMES[sig] : nullptr;
}

int ws_sig_kind(int sig) {
  return sig >= 0 && sig < ws_sig_count() ? static_cast<int>(ws::WS_SIG_KINDS[sig]) : -1;
}

int ws_sig_pin(int sig) {
  return sig >= 0 && sig < ws_sig_count() ? ws::WS_PINS[sig] : -1;
}

int ws_sig_mezz_pin(int sig) {
  return sig >= 0 && sig < ws_sig_count() ? ws::WS_MEZZ_PINS[sig] : -1;
}

uint16_t ws_protocol_version() { return ws::kProtocolVersion; }

}
