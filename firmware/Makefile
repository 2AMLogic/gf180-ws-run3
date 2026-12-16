PYTHON ?= python3
CXX ?= g++
PIO ?= pio

GEN := tools/gen_pins.py
PINS := src/generated/board_pins.h
CORE := src/protocol.cpp src/board.cpp
HEADERS := src/protocol.h src/board.h $(PINS) native/sim_api.h
NATIVE := build/native/libwsboard_fw.so
MCU_HW_NATIVE := build/native/libwsboard_teensy_hw.so
NATIVE_FLAGS := -std=c++17 -O1 -g -Wall -Wextra -Werror -fPIC -shared

.DEFAULT_GOAL := stm32

.PHONY: stm32 teensy native pins check clean

stm32: $(PINS) ## Build the controller firmware for the on-board STM32G431RBT6 with PlatformIO
	$(PIO) run

teensy: stm32 ## Backward-compatible target alias for CI / scripts

native: $(NATIVE) $(MCU_HW_NATIVE) ## Build the protocol core and pin-level Stm32IO shared libraries
	$(MAKE) -C cal_cob native

pins: $(PINS) ## Regenerate the pin header from the pin map and the board

check: ## Fail when the committed pin header is not what gen_pins.py writes
	$(PYTHON) $(GEN)

$(PINS): $(GEN) ../docs/board/pinmap.csv ../scripts/board_schematic.py
	$(PYTHON) $(GEN) --write

$(NATIVE): $(CORE) native/sim_api.cpp $(HEADERS)
	@mkdir -p $(dir $@)
	$(CXX) $(NATIVE_FLAGS) -Isrc $(CORE) native/sim_api.cpp -o $@

$(MCU_HW_NATIVE): $(CORE) src/stm32_io.cpp src/stm32_io.h native/teensy_hw_sim.cpp native/teensy_hw_sim.h native/arduino_stub/Arduino.h native/arduino_stub/SPI.h native/arduino_stub/Wire.h native/arduino_stub/FreqCount.h $(HEADERS)
	@mkdir -p $(dir $@)
	$(CXX) $(NATIVE_FLAGS) -Isrc -Inative/arduino_stub $(CORE) src/stm32_io.cpp native/teensy_hw_sim.cpp -o $@

clean: ## Remove the build outputs
	rm -rf build .pio
	$(MAKE) -C cal_cob clean
