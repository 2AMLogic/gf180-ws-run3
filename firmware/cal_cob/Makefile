CXX ?= g++
CXXFLAGS := -std=c++17 -O2 -g -Wall -Wextra -Werror
STM32_CXX ?= arm-none-eabi-g++

CORE_SRC := src/cal_cob_core.cpp
CORE_HDR := src/cal_cob_core.h
CAPI_SRC := native/cal_cob_c_api.cpp
CAPI_HDR := native/cal_cob_c_api.h
STM32_SRC := stm32g031/main.cpp
STM32_HDR := stm32g031/target.h stm32g031/hardware.h
STM32_STARTUP := stm32g031/startup.S
STM32_LINKER := stm32g031/memory.ld
TEST_SRC := test/test_cal_cob_core.cpp

SHARED_LIB := build/native/libcal_cob_fw.so
TEST_BIN := build/native/test_cal_cob_core
PINS_TEST := build/native/test_stm32g031_pins
STM32_OBJ := build/native/stm32g031_main.o
STM32_ELF := build/stm32g031/cal_cob.elf

.DEFAULT_GOAL := native
.PHONY: native stm32 check clean

native: $(SHARED_LIB) $(TEST_BIN) $(PINS_TEST) $(STM32_OBJ) ## Build native shared library and test the core and STM32 target logic
	./$(TEST_BIN)
	./$(PINS_TEST)

stm32: $(STM32_ELF) ## Build the STM32G031G8 SWD-programmable ELF

check: native

$(SHARED_LIB): $(CORE_SRC) $(CAPI_SRC) $(CORE_HDR) $(CAPI_HDR)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -fPIC -shared -Isrc -Inative $(CORE_SRC) $(CAPI_SRC) -o $@

$(STM32_OBJ): $(STM32_SRC) $(STM32_HDR) $(CORE_HDR)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -DSTM32G031xx -Isrc -c $(STM32_SRC) -o $@

$(STM32_ELF): $(STM32_SRC) $(STM32_HDR) $(CORE_SRC) $(CORE_HDR) $(STM32_STARTUP) $(STM32_LINKER)
	@mkdir -p $(dir $@)
	$(STM32_CXX) $(CXXFLAGS) -mcpu=cortex-m0plus -mthumb -DSTM32G031xx -Isrc \
	    -ffreestanding -fno-exceptions -fno-rtti -ffunction-sections -fdata-sections \
	    -nostdlib -Wl,--gc-sections,-T,$(STM32_LINKER) \
	    $(STM32_STARTUP) $(STM32_SRC) $(CORE_SRC) -lc -lgcc -o $@

$(TEST_BIN): $(TEST_SRC) $(CORE_SRC) $(CAPI_SRC) $(CORE_HDR) $(CAPI_HDR) $(STM32_HDR)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -Isrc -Inative -Istm32g031 $(TEST_SRC) $(CORE_SRC) $(CAPI_SRC) -o $@

$(PINS_TEST): test/test_stm32g031_pins.cpp $(CORE_SRC) $(CORE_HDR) $(STM32_HDR)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -Isrc -Istm32g031 $< $(CORE_SRC) -o $@

clean: ## Remove native build outputs
	rm -rf build
