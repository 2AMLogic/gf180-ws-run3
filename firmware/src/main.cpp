// SPDX-License-Identifier: Apache-2.0

#include <Arduino.h>

#include "board.h"
#include "protocol.h"
#include "stm32_io.h"

namespace {

ws::Stm32IO io;
ws::BoardController controller(io);
ws::LineReader reader;
bool linkUp = false;

void reply(const char *text) {
  Serial.write(text);
  Serial.write("\r\n");
#ifdef ARDUINO_ARCH_STM32
  Serial.flush();
#else
  Serial.send_now();
#endif
}

void pollLink() {
  const bool up = io.linkUp();
  if (up == linkUp) {
    return;
  }
  linkUp = up;
  if (up) {
    reader.reset();
    io.flushInput();
    controller.setLink(true);
  } else {
    controller.setLink(false);
  }
}

}  // namespace

void setup() {
  io.begin();
  controller.begin();
}

void loop() {
  controller.poll();
  pollLink();
  if (!linkUp) {
    delay(5);
    return;
  }
  while (Serial.available() > 0) {
    const int c = Serial.read();
    if (c < 0) {
      break;
    }
    switch (reader.feed(static_cast<char>(c))) {
      case ws::LineReader::Result::Incomplete:
        break;
      case ws::LineReader::Result::Line:
        reply(controller.handleLine(reader.line()));
        break;
      case ws::LineReader::Result::TooLong: {
        char text[ws::kMaxReply];
        ws::formatError(text, sizeof(text), ws::Err::TooLong);
        reply(text);
        break;
      }
    }
  }
}
