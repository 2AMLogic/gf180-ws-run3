// SPDX-License-Identifier: Apache-2.0

#include "teensy_io.h"

#include <Arduino.h>
#include <FreqCount.h>
#include <SPI.h>
#include <Wire.h>

namespace ws {

namespace {

constexpr uint32_t kAdcFullScale = 4095;
constexpr int32_t kAdcReferenceMillivolts = 3300;
constexpr uint32_t kPwmResolution = 16;
constexpr int kPwmHalfDuty = 1 << (kPwmResolution - 1);
constexpr uint32_t kGateMicrosPerMs = 1000;

}  // namespace

void TeensyIO::begin() {
  analogWriteRes(kPwmResolution);
  analogReadResolution(12);
  for (int i = 0; i < static_cast<int>(Sig::SigCount); ++i) {
    const int p = WS_PINS[i];
    switch (WS_SIG_KINDS[i]) {
      case SigKind::Out:
        digitalWrite(p, LOW);
        pinMode(p, OUTPUT);
        break;
      case SigKind::In:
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
  digitalWrite(pin(sig), level ? HIGH : LOW);
}

bool TeensyIO::read(Sig sig) {
  return digitalRead(pin(sig)) == HIGH;
}

uint32_t TeensyIO::clock(bool on, uint32_t hz) {
  const uint32_t divisor = (F_BUS_ACTUAL + hz / 2) / hz;
  if (on) {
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
}

void TeensyIO::shift(const uint8_t *mosi, uint8_t *miso, size_t n, uint32_t sclkHz, uint32_t) {
  SPI.begin();
  SPI.beginTransaction(SPISettings(sclkHz, MSBFIRST, SPI_MODE0));
  SPI.transfer(mosi, miso, static_cast<uint32_t>(n));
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

}
