// SPDX-License-Identifier: Apache-2.0
// Minimal Teensy 4.1 Arduino hardware-pin stub for native HIL & cold-COB verification.
#pragma once

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#define LOW 0
#define HIGH 1
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define INPUT_PULLDOWN 3

#define MSBFIRST 1
#define LSBFIRST 0
#define SPI_MODE0 0x00
#define SPI_MODE1 0x04
#define SPI_MODE2 0x08
#define SPI_MODE3 0x0C

extern uint32_t F_BUS_ACTUAL;
extern uint32_t HW_OCOTP_MAC0;

void pinMode(int pin, int mode);
void digitalWrite(int pin, int val);
int digitalRead(int pin);
void analogWriteRes(uint32_t bits);
void analogReadResolution(uint32_t bits);
void analogWriteFrequency(int pin, float hz);
void analogWrite(int pin, int duty);
int analogRead(int pin);
void delay(uint32_t ms);
void delayMicroseconds(uint32_t us);
uint32_t millis();
void yield();

struct FakeUsbSerial {
  bool connected = true;
  bool clearCalled = false;
  explicit operator bool() const { return connected; }
  void clear() { clearCalled = true; }
};

extern FakeUsbSerial Serial;
