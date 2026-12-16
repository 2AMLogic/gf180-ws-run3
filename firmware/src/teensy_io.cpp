// SPDX-License-Identifier: Apache-2.0

#include "teensy_io.h"

#include <Arduino.h>
#include <FreqCount.h>
#include <SPI.h>
#include <Wire.h>
#include <stdio.h>
#include <string.h>

namespace ws {

namespace {

constexpr uint32_t kAdcFullScale = 4095;
constexpr int32_t kAdcReferenceMillivolts = 3300;
constexpr uint32_t kPwmResolution = 16;
constexpr int kPwmHalfDuty = 1 << (kPwmResolution - 1);
constexpr uint32_t kGateMicrosPerMs = 1000;
constexpr Sig kTeensySelectSigs[kSelectCount] = {
    Sig::CS_N_AF, Sig::CS_N_EF, Sig::CS_N_AUX, Sig::CS_N_SEL, Sig::CS_N_RF,
};

}  // namespace

int TeensyIO::selectIndex(Sig sig) {
  for (size_t i = 0; i < kSelectCount; ++i) {
    if (kTeensySelectSigs[i] == sig) {
      return static_cast<int>(i);
    }
  }
  return -1;
}

bool TeensyIO::isDieNonSelectOut(Sig sig) {
  return sig == Sig::CLK || sig == Sig::RST_N || sig == Sig::SPI_SCLK || sig == Sig::SPI_MOSI;
}

void TeensyIO::syncSelectPin(int idx) {
  const int p = pin(kTeensySelectSigs[idx]);
  if (diePowered()) {
    digitalWrite(p, selectLevel_[idx] ? HIGH : LOW);
    pinMode(p, OUTPUT);
  } else if (!selectLevel_[idx]) {
    digitalWrite(p, LOW);
    pinMode(p, OUTPUT);
  } else {
    // Keep active-low CS_N_* Hi-Z (with internal pull-ups disabled) whenever
    // DVDD is off or ramping so the five 0R translator bypass bridges never
    // back-power an unpowered COB via the 10k DVDD pull-ups or pad ESD diodes.
    digitalWrite(p, LOW);
    pinMode(p, INPUT);
  }
}

void TeensyIO::syncAllSelectPins() {
  for (size_t i = 0; i < kSelectCount; ++i) {
    syncSelectPin(static_cast<int>(i));
  }
}

void TeensyIO::clampColdDiePins() {
  busIdle();
  pinMode(pin(Sig::CLK), OUTPUT);
  digitalWrite(pin(Sig::CLK), LOW);
  pinMode(pin(Sig::RST_N), OUTPUT);
  digitalWrite(pin(Sig::RST_N), LOW);
  const Sig dieInputs[] = {Sig::SPI_MISO, Sig::RO_OUT, Sig::READY, Sig::BUSY_AF};
  for (Sig s : dieInputs) {
    digitalWrite(pin(s), LOW);
    pinMode(pin(s), INPUT);
  }
  syncAllSelectPins();
}

void TeensyIO::begin() {
  dieEn_ = false;
  diePg_ = false;
  for (size_t i = 0; i < kSelectCount; ++i) {
    selectLevel_[i] = true;
  }
  analogWriteRes(kPwmResolution);
  analogReadResolution(12);
  for (int i = 0; i < static_cast<int>(Sig::SigCount); ++i) {
    const Sig s = static_cast<Sig>(i);
    const int p = WS_PINS[i];
    switch (WS_SIG_KINDS[i]) {
      case SigKind::Out:
        digitalWrite(p, LOW);
        if (selectIndex(s) >= 0) {
          pinMode(p, INPUT);
        } else {
          pinMode(p, OUTPUT);
        }
        break;
      case SigKind::In:
        digitalWrite(p, LOW);
        pinMode(p, INPUT);
        break;
      case SigKind::Adc:
      case SigKind::I2c:
        break;
    }
  }
  SPI.setMOSI(pin(Sig::SPI_MOSI));
  SPI.setMISO(pin(Sig::SPI_MISO));
  SPI.setSCK(pin(Sig::SPI_SCLK));
  Wire.setSDA(pin(Sig::SDA0));
  Wire.setSCL(pin(Sig::SCL0));
  Wire.begin();
  uint32_t number = HW_OCOTP_MAC0 & 0xFFFFFF;
  if (number < 10000000) {
    number *= 10;
  }
  snprintf(serial_, sizeof(serial_), "%lu", static_cast<unsigned long>(number));
}

void TeensyIO::write(Sig sig, bool level) {
  if (sig == Sig::DIE_EN) {
    if (!level) {
      dieEn_ = false;
      diePg_ = false;
      clampColdDiePins();
      digitalWrite(pin(Sig::DIE_EN), LOW);
    } else {
      dieEn_ = true;
      diePg_ = false;
      clampColdDiePins();
      digitalWrite(pin(Sig::DIE_EN), HIGH);
    }
    return;
  }
  const int idx = selectIndex(sig);
  if (idx >= 0) {
    selectLevel_[idx] = level;
    syncSelectPin(idx);
    return;
  }
  if (isDieNonSelectOut(sig) && !diePowered()) {
    pinMode(pin(sig), OUTPUT);
    digitalWrite(pin(sig), LOW);
    return;
  }
  digitalWrite(pin(sig), level ? HIGH : LOW);
}

bool TeensyIO::read(Sig sig) {
  const bool val = digitalRead(pin(sig)) == HIGH;
  if (sig == Sig::DIE_PG) {
    const bool newPg = dieEn_ && val;
    if (newPg != diePg_) {
      diePg_ = newPg;
      if (!diePg_) {
        clampColdDiePins();
      } else {
        syncAllSelectPins();
      }
    }
  }
  return val;
}

uint32_t TeensyIO::clock(bool on, uint32_t hz) {
  const uint32_t divisor = (F_BUS_ACTUAL + hz / 2) / hz;
  if (on && diePowered()) {
    analogWriteFrequency(pin(Sig::CLK), static_cast<float>(hz));
    analogWrite(pin(Sig::CLK), kPwmHalfDuty);
  } else {
    pinMode(pin(Sig::CLK), OUTPUT);
    digitalWrite(pin(Sig::CLK), LOW);
  }
  return F_BUS_ACTUAL / divisor;
}

void TeensyIO::busIdle() {
  SPI.end();
  pinMode(pin(Sig::SPI_MOSI), OUTPUT);
  digitalWrite(pin(Sig::SPI_MOSI), LOW);
  pinMode(pin(Sig::SPI_SCLK), OUTPUT);
  digitalWrite(pin(Sig::SPI_SCLK), LOW);
  digitalWrite(pin(Sig::SPI_MISO), LOW);
  pinMode(pin(Sig::SPI_MISO), INPUT);
}

void TeensyIO::shift(const uint8_t *mosi, uint8_t *miso, size_t n, uint32_t sclkHz, uint32_t) {
  if (!diePowered()) {
    if (miso != nullptr && n > 0) {
      memset(miso, 0, n);
    }
    busIdle();
    return;
  }
  SPI.begin();
  SPI.beginTransaction(SPISettings(sclkHz, MSBFIRST, SPI_MODE0));
  for (size_t i = 0; i < n; ++i) {
    SPI.transfer(mosi == nullptr ? nullptr : mosi + i, miso == nullptr ? nullptr : miso + i, 1);
    if (i + 1 < n) {
      // The calibration mezzanine decodes the address before loading its reply byte.
      delayMicroseconds(16);
    }
  }
  SPI.endTransaction();
  busIdle();
}

int TeensyIO::adcMillivolts(Sig sig) {
  const int32_t raw = analogRead(pin(sig));
  return static_cast<int>(static_cast<int64_t>(raw) * kAdcReferenceMillivolts / kAdcFullScale);
}

bool TeensyIO::i2cRead(uint8_t address, uint8_t reg, uint8_t *data, size_t n) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }
  if (Wire.requestFrom(address, static_cast<size_t>(n)) != static_cast<int>(n)) {
    return false;
  }
  for (size_t i = 0; i < n; ++i) {
    data[i] = static_cast<uint8_t>(Wire.read());
  }
  return true;
}

bool TeensyIO::i2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, size_t n) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  for (size_t i = 0; i < n; ++i) {
    Wire.write(data[i]);
  }
  return Wire.endTransmission(true) == 0;
}

uint32_t TeensyIO::countEdges(Sig sig, uint32_t gateMs) {
  static_assert(WS_PINS[static_cast<int>(Sig::RO_OUT)] == 9, "FreqCount counts pin 9");
  if (sig != Sig::RO_OUT) {
    return 0;
  }
  FreqCount.begin(gateMs * kGateMicrosPerMs);
  while (!FreqCount.available()) {
    if (!linkUp()) {
      FreqCount.end();
      return 0;
    }
    yield();
  }
  const uint32_t count = FreqCount.read();
  FreqCount.end();
  return count;
}

void TeensyIO::delayMs(uint32_t ms) { delay(ms); }

void TeensyIO::delayUs(uint32_t us) { delayMicroseconds(us); }

const char *TeensyIO::serialNumber() { return serial_; }

bool TeensyIO::linkUp() { return static_cast<bool>(Serial); }

void TeensyIO::flushInput() { Serial.clear(); }

}  // namespace ws
