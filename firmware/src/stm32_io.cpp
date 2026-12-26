// SPDX-License-Identifier: Apache-2.0
//
// Low-noise STM32G431RBT6 (LQFP-64) BoardIO hardware implementation:
//   * Pure linear internal LDO regulator (no SMPS switching noise).
//   * 25.000 MHz external quartz crystal (HSE on PF0/PF1) -> 150.000 MHz PLL + HSI48/CRS USB FS.
//   * Dual-mode PA8 (Pin 42) die clock:
//       - Direct zero-PLL-jitter RCC_MCO = HSE / {1,2,4,8,16} for 25 / 12.5 / 6.25 / 3.125 / 1.5625 MHz
//       - 150.000 MHz / N TIM1_CH1 50%-duty hardware PWM for arbitrary sweep frequencies
//   * 32-bit TIM2_ETR hardware external edge counter on PA0 (Pin 12) for RO_OUT.
//   * Factory-trimmed VREFINT-calibrated 12-bit ADC1 on PC0..PC3 (Pins 8..11).
//   * Hardware Mode-0 SPI2 on PB13/PB14/PB15 (returned to GPIO LOW when idle) & I2C3 on PC8/PC9.
//   * QUIET clock-halt window gating off peripheral clocks & entering WFI CPU sleep during <20 fA sweeps.

#include "stm32_io.h"

#include <Arduino.h>
#include <SPI.h>
#include <Wire.h>
#include <stdio.h>
#include <string.h>

#ifdef ARDUINO_ARCH_STM32
#include "stm32g4xx_hal.h"
#include "stm32g4xx_ll_adc.h"
#else
#include <FreqCount.h>
#endif

#ifdef ARDUINO_ARCH_STM32
extern "C" void SystemClock_Config(void) {
  RCC_OscInitTypeDef osc = {};
  RCC_ClkInitTypeDef clk = {};
  RCC_CRSInitTypeDef crs = {};

  HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1);

  osc.OscillatorType = RCC_OSCILLATORTYPE_HSE | RCC_OSCILLATORTYPE_HSI48;
  osc.HSEState = RCC_HSE_ON;
  osc.HSI48State = RCC_HSI48_ON;
  osc.PLL.PLLState = RCC_PLL_ON;
  osc.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  osc.PLL.PLLM = RCC_PLLM_DIV5;   // 25 MHz / 5 = 5 MHz PFD
  osc.PLL.PLLN = 60;              // 5 MHz * 60 = 300 MHz VCO
  osc.PLL.PLLP = RCC_PLLP_DIV2;
  osc.PLL.PLLQ = RCC_PLLQ_DIV6;
  osc.PLL.PLLR = RCC_PLLR_DIV2;   // 300 MHz / 2 = 150.000 MHz SYSCLK
  if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
    Error_Handler();
  }

  clk.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
  clk.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  clk.AHBCLKDivider = RCC_SYSCLK_DIV1;
  clk.APB1CLKDivider = RCC_HCLK_DIV1;
  clk.APB2CLKDivider = RCC_HCLK_DIV1;
  if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_4) != HAL_OK) {
    Error_Handler();
  }

  __HAL_RCC_CRS_CLK_ENABLE();
  crs.Prescaler = RCC_CRS_SYNC_DIV1;
  crs.Source = RCC_CRS_SYNC_SOURCE_USB;
  crs.Polarity = RCC_CRS_SYNC_POLARITY_RISING;
  crs.ReloadValue = __HAL_RCC_CRS_RELOADVALUE_CALCULATE(48000000U, 1000U);
  crs.ErrorLimitValue = RCC_CRS_ERRORLIMIT_DEFAULT;
  crs.HSI48CalibrationValue = RCC_CRS_HSI48CALIBRATION_DEFAULT;
  HAL_RCCEx_CRSConfig(&crs);
}
#endif

namespace ws {

namespace {

constexpr uint32_t kClockSourceHz = 150000000U;
constexpr uint32_t kAdcFullScale = 4095;
constexpr int32_t kDefaultVrefMillivolts = 3300;
constexpr int32_t kMinDieMillivolts = 2700;
constexpr uint32_t kGateMicrosPerMs = 1000;
#ifndef ARDUINO_ARCH_STM32
constexpr uint32_t kPwmResolution = 16;
constexpr int kPwmHalfDuty = 1 << (kPwmResolution - 1);
#endif
constexpr Sig kSelectSigs[kSelectCount] = {
    Sig::CS_N_AF, Sig::CS_N_EF, Sig::CS_N_AUX, Sig::CS_N_SEL, Sig::CS_N_RF,
};

#ifdef ARDUINO_ARCH_STM32
constexpr uint32_t kHseCrystalHz = 25000000U;

int parseStm32PinName(const char *name) {
  if (name == nullptr || name[0] != 'P' || name[1] < 'A' || name[1] > 'G') {
    return -1;
  }
  uint32_t bit = 0;
  for (const char *p = name + 2; *p != '\0'; ++p) {
    if (*p < '0' || *p > '9') {
      return -1;
    }
    bit = bit * 10U + static_cast<uint32_t>(*p - '0');
  }
  const uint32_t portIdx = static_cast<uint32_t>(name[1] - 'A');
  const PinName pn = static_cast<PinName>((portIdx << 4) | (bit & 0x0FU));
  return static_cast<int>(pinNametoDigitalPin(pn));
}

bool matchDirectHseMcoDiv(uint32_t hz, uint32_t &halMcoDiv) {
  struct Entry {
    uint32_t freq;
    uint32_t div;
  };
  constexpr Entry kTable[] = {
      {kHseCrystalHz / 1U, RCC_MCODIV_1},
      {kHseCrystalHz / 2U, RCC_MCODIV_2},
      {kHseCrystalHz / 4U, RCC_MCODIV_4},
      {kHseCrystalHz / 8U, RCC_MCODIV_8},
      {kHseCrystalHz / 16U, RCC_MCODIV_16},
  };
  for (const auto &e : kTable) {
    if (hz == e.freq) {
      halMcoDiv = e.div;
      return true;
    }
  }
  return false;
}

void stopTim1Clock() {
  __HAL_RCC_TIM1_CLK_ENABLE();
  TIM1->CR1 &= ~TIM_CR1_CEN;
  TIM1->BDTR &= ~TIM_BDTR_MOE;
}

void startTim1PwmPa8(uint32_t divisor) {
  if (divisor < 2U) {
    divisor = 2U;
  }
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_TIM1_CLK_ENABLE();
  TIM1->CR1 = 0U;
  TIM1->PSC = 0U;
  TIM1->ARR = divisor - 1U;
  TIM1->CCR1 = divisor / 2U;
  TIM1->CCMR1 = (6U << TIM_CCMR1_OC1M_Pos) | TIM_CCMR1_OC1PE;
  TIM1->CCER = TIM_CCER_CC1E;
  TIM1->BDTR = TIM_BDTR_MOE;
  TIM1->EGR = TIM_EGR_UG;

  GPIO_InitTypeDef gpio = {};
  gpio.Pin = GPIO_PIN_8;
  gpio.Mode = GPIO_MODE_AF_PP;
  gpio.Pull = GPIO_NOPULL;
  gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
  gpio.Alternate = GPIO_AF6_TIM1;
  HAL_GPIO_Init(GPIOA, &gpio);

  TIM1->CR1 = TIM_CR1_ARPE | TIM_CR1_CEN;
}
#endif

}  // namespace

int Stm32IO::pin(Sig sig) {
  const int idx = static_cast<int>(sig);
#ifdef ARDUINO_ARCH_STM32
  return parseStm32PinName(WS_PIN_NAMES[idx]);
#else
  return WS_PINS[idx];
#endif
}

int Stm32IO::selectIndex(Sig sig) {
  for (size_t i = 0; i < kSelectCount; ++i) {
    if (kSelectSigs[i] == sig) {
      return static_cast<int>(i);
    }
  }
  return -1;
}

bool Stm32IO::isDieNonSelectOut(Sig sig) {
  return sig == Sig::CLK || sig == Sig::RST_N || sig == Sig::SPI_SCLK || sig == Sig::SPI_MOSI;
}

void Stm32IO::syncSelectPin(int idx) {
  const int p = pin(kSelectSigs[idx]);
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

void Stm32IO::syncAllSelectPins() {
  for (size_t i = 0; i < kSelectCount; ++i) {
    syncSelectPin(static_cast<int>(i));
  }
}

void Stm32IO::clampColdDiePins() {
#ifdef ARDUINO_ARCH_STM32
  stopTim1Clock();
#endif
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

void Stm32IO::begin() {
  dieEn_ = false;
  diePg_ = false;
  for (size_t i = 0; i < kSelectCount; ++i) {
    selectLevel_[i] = true;
  }
#ifdef ARDUINO_ARCH_STM32
  Serial.begin(115200);
#else
  analogWriteRes(kPwmResolution);
#endif
  analogReadResolution(12);
  for (int i = 0; i < static_cast<int>(Sig::SigCount); ++i) {
    const Sig s = static_cast<Sig>(i);
    const int p = pin(s);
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
  SPI.setSCLK(pin(Sig::SPI_SCLK));
  Wire.setSDA(pin(Sig::SDA0));
  Wire.setSCL(pin(Sig::SCL0));
  Wire.begin();

#ifdef ARDUINO_ARCH_STM32
  uint32_t uidHash = (HAL_GetUIDw0() ^ HAL_GetUIDw1() ^ HAL_GetUIDw2()) & 0xFFFFFFU;
#else
  uint32_t uidHash = HW_OCOTP_MAC0 & 0xFFFFFFU;
#endif
  if (uidHash < 10000000U) {
    uidHash *= 10U;
  }
  snprintf(serial_, sizeof(serial_), "%lu", static_cast<unsigned long>(uidHash));
}

void Stm32IO::write(Sig sig, bool level) {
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

bool Stm32IO::switchedPowerGood() {
  return dieEn_ && digitalRead(pin(Sig::DIE_PG)) == HIGH &&
      adcMillivolts(Sig::VDIE_MON) * WS_DIV_VDIE_MON_NUM >= kMinDieMillivolts * WS_DIV_VDIE_MON_DEN;
}

WaitStatus Stm32IO::waitStatus() {
  if (dieEn_ && !switchedPowerGood()) {
    return WaitStatus::PowerLost;
  }
  return linkUp() ? WaitStatus::Ok : WaitStatus::LinkLost;
}

bool Stm32IO::read(Sig sig) {
  if (sig == Sig::DIE_PG) {
    // DIE_PG belongs to the regulator even when JP4 selects J7. Keep the
    // die pins clamped until the switched supply beyond Q1 is also present.
    const bool newPg = switchedPowerGood();
    if (newPg != diePg_) {
      diePg_ = newPg;
      if (!diePg_) {
        clampColdDiePins();
      } else {
        syncAllSelectPins();
      }
    }
    return newPg;
  }
  return digitalRead(pin(sig)) == HIGH;
}

uint32_t Stm32IO::clock(bool on, uint32_t hz) {
  const uint32_t safeHz = hz > 0U ? hz : 1U;
  const uint32_t divisor = (kClockSourceHz + safeHz / 2U) / safeHz;
  const uint32_t actualHz = kClockSourceHz / (divisor > 0U ? divisor : 1U);
  if (on && diePowered() && hz > 0U) {
#ifdef ARDUINO_ARCH_STM32
    uint32_t mcoDiv = 0U;
    if (matchDirectHseMcoDiv(actualHz, mcoDiv)) {
      // Zero-PLL-jitter path: route the 25.000 MHz quartz crystal directly out PA8 (RCC_MCO).
      stopTim1Clock();
      HAL_RCC_MCOConfig(RCC_MCO1, RCC_MCO1SOURCE_HSE, mcoDiv);
    } else {
      startTim1PwmPa8(divisor);
    }
#else
    analogWriteFrequency(pin(Sig::CLK), static_cast<float>(actualHz));
    analogWrite(pin(Sig::CLK), kPwmHalfDuty);
#endif
  } else {
#ifdef ARDUINO_ARCH_STM32
    stopTim1Clock();
#endif
    pinMode(pin(Sig::CLK), OUTPUT);
    digitalWrite(pin(Sig::CLK), LOW);
  }
  return actualHz;
}

void Stm32IO::busIdle() {
  SPI.end();
  pinMode(pin(Sig::SPI_MOSI), OUTPUT);
  digitalWrite(pin(Sig::SPI_MOSI), LOW);
  pinMode(pin(Sig::SPI_SCLK), OUTPUT);
  digitalWrite(pin(Sig::SPI_SCLK), LOW);
  digitalWrite(pin(Sig::SPI_MISO), LOW);
  pinMode(pin(Sig::SPI_MISO), INPUT);
}

void Stm32IO::shift(const uint8_t *mosi, uint8_t *miso, size_t n, uint32_t sclkHz, uint32_t) {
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
    const uint8_t tx = (mosi != nullptr) ? mosi[i] : 0U;
    const uint8_t rx = SPI.transfer(tx);
    if (miso != nullptr) {
      miso[i] = rx;
    }
    if (i + 1 < n) {
      // Allow the calibration mezzanine to decode the address before loading its reply byte.
      delayMicroseconds(16);
    }
  }
  SPI.endTransaction();
  busIdle();
}

int Stm32IO::adcMillivolts(Sig sig) {
#ifdef ARDUINO_ARCH_STM32
  int32_t vrefMv = kDefaultVrefMillivolts;
#ifdef AVREF
  const int32_t vrefRaw = analogRead(AVREF);
  if (vrefRaw > 100) {
    vrefMv = static_cast<int32_t>(__LL_ADC_CALC_VREFANALOG_VOLTAGE(vrefRaw, LL_ADC_RESOLUTION_12B));
  }
#endif
  int32_t sum = 0;
  for (int i = 0; i < 4; ++i) {
    sum += analogRead(pin(sig));
  }
  const int32_t raw = (sum + 2) / 4;
  return static_cast<int>(static_cast<int64_t>(raw) * vrefMv / kAdcFullScale);
#else
  const int32_t raw = analogRead(pin(sig));
  return static_cast<int>(static_cast<int64_t>(raw) * kDefaultVrefMillivolts / kAdcFullScale);
#endif
}

bool Stm32IO::i2cRead(uint8_t address, uint8_t reg, uint8_t *data, size_t n) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }
  if (static_cast<size_t>(Wire.requestFrom(address, static_cast<size_t>(n))) != n) {
    return false;
  }
  for (size_t i = 0; i < n; ++i) {
    data[i] = static_cast<uint8_t>(Wire.read());
  }
  return true;
}

bool Stm32IO::i2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, size_t n) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  for (size_t i = 0; i < n; ++i) {
    Wire.write(data[i]);
  }
  return Wire.endTransmission(true) == 0;
}

WaitStatus Stm32IO::countEdges(Sig sig, uint32_t gateMs, uint32_t &count) {
  static_assert(WS_PINS[static_cast<int>(Sig::RO_OUT)] == 12, "RO_OUT sits on PA0 (LQFP-64 pin 12, TIM2_ETR)");
  if (sig != Sig::RO_OUT) {
    count = 0;
    return WaitStatus::Ok;
  }
#ifdef ARDUINO_ARCH_STM32
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_TIM2_CLK_ENABLE();

  GPIO_InitTypeDef gpio = {};
  gpio.Pin = GPIO_PIN_0;
  gpio.Mode = GPIO_MODE_AF_PP;
  gpio.Pull = GPIO_NOPULL;
  gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
  gpio.Alternate = GPIO_AF14_TIM2;  // TIM2_ETR external clock input
  HAL_GPIO_Init(GPIOA, &gpio);

  TIM2->CR1 = 0U;
  TIM2->PSC = 0U;
  TIM2->ARR = 0xFFFFFFFFU;
  TIM2->SMCR = TIM_SMCR_ECE;  // External Clock Mode 2 (asynchronous 32-bit ETR counter)
  TIM2->EGR = TIM_EGR_UG;
  TIM2->CNT = 0U;

  const uint32_t gateUs = gateMs * kGateMicrosPerMs;
  const uint32_t startUs = micros();
  uint32_t lastCheckUs = startUs;
  WaitStatus status = WaitStatus::Ok;
  TIM2->CR1 = TIM_CR1_CEN;
  for (;;) {
    const uint32_t now = micros();
    const uint32_t elapsedUs = now - startUs;
    if (elapsedUs >= gateUs) {
      break;
    }
    // Leave the final millisecond for stopping TIM2 on time. Check power at gate close.
    if (now - lastCheckUs >= kGateMicrosPerMs && gateUs - elapsedUs > kGateMicrosPerMs) {
      lastCheckUs = now;
      status = waitStatus();
      if (status != WaitStatus::Ok) {
        break;
      }
    }
  }
  TIM2->CR1 = 0U;
  count = TIM2->CNT;
  pinMode(pin(Sig::RO_OUT), INPUT);
  return status == WaitStatus::Ok ? waitStatus() : status;
#else
  FreqCount.begin(gateMs * kGateMicrosPerMs);
  while (!FreqCount.available()) {
    const WaitStatus status = waitStatus();
    if (status != WaitStatus::Ok) {
      FreqCount.end();
      return status;
    }
    yield();
  }
  count = FreqCount.read();
  FreqCount.end();
  return waitStatus();
#endif
}

void Stm32IO::delayMs(uint32_t ms) { delay(ms); }

void Stm32IO::delayUs(uint32_t us) { delayMicroseconds(us); }

uint32_t Stm32IO::nowMs() { return millis(); }

WaitStatus Stm32IO::quietSleepMs(uint32_t ms) {
#ifdef ARDUINO_ARCH_STM32
  // Gate off switching peripheral clocks and sleep the Cortex-M4F core via WFI across the quiet window
  // while keeping all GPIO output latches fixed and USB enumeration alive.
  stopTim1Clock();
  __HAL_RCC_TIM1_CLK_DISABLE();
  __HAL_RCC_TIM2_CLK_DISABLE();
  __HAL_RCC_SPI2_CLK_DISABLE();
  __HAL_RCC_I2C3_CLK_DISABLE();
#endif
  // The switched-rail ADC stays available. SysTick wakes WFI every millisecond.
  const uint32_t startMs = nowMs();
  uint32_t lastCheckMs = startMs;
  WaitStatus status = WaitStatus::Ok;
  while (lastCheckMs - startMs < ms) {
#ifdef ARDUINO_ARCH_STM32
    __WFI();
#else
    delay(1);
#endif
    const uint32_t now = nowMs();
    if (now == lastCheckMs) {
      continue;  // USB can wake the core between SysTicks.
    }
    lastCheckMs = now;
    status = waitStatus();
    if (status != WaitStatus::Ok) {
      break;
    }
  }
#ifdef ARDUINO_ARCH_STM32
  __HAL_RCC_I2C3_CLK_ENABLE();
  __HAL_RCC_SPI2_CLK_ENABLE();
#endif
  return status;
}

const char *Stm32IO::serialNumber() { return serial_; }

bool Stm32IO::linkUp() { return static_cast<bool>(Serial); }

void Stm32IO::flushInput() {
#ifdef ARDUINO_ARCH_STM32
  while (Serial.available() > 0) {
    (void)Serial.read();
  }
#else
  Serial.clear();
#endif
}

}  // namespace ws
