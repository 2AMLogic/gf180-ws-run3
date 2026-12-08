CXX ?= g++
CXXFLAGS := -std=c++17 -O2 -g -Wall -Wextra -Werror

CORE_SRC := src/cal_cob_core.cpp
CORE_HDR := src/cal_cob_core.h
CAPI_SRC := native/cal_cob_c_api.cpp
CAPI_HDR := native/cal_cob_c_api.h
STM32_SRC := stm32g031/main.cpp
TEST_SRC := test/test_cal_cob_core.cpp

SHARED_LIB := build/native/libcal_cob_fw.so
TEST_BIN := build/native/test_cal_cob_core
STM32_OBJ := build/native/stm32g031_main.o

.DEFAULT_GOAL := native
.PHONY: native check clean

native: $(SHARED_LIB) $(TEST_BIN) $(STM32_OBJ) ## Build native shared library, syntax-check STM32G031 target stub, and run C++17 unit tests
	./$(TEST_BIN)

check: native

$(SHARED_LIB): $(CORE_SRC) $(CAPI_SRC) $(CORE_HDR) $(CAPI_HDR)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -fPIC -shared -Isrc -Inative $(CORE_SRC) $(CAPI_SRC) -o $@

$(STM32_OBJ): $(STM32_SRC) $(CORE_HDR)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -DSTM32G031xx -Isrc -c $(STM32_SRC) -o $@

$(TEST_BIN): $(TEST_SRC) $(CORE_SRC) $(CAPI_SRC) $(CORE_HDR) $(CAPI_HDR)
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -Isrc -Inative $(TEST_SRC) $(CORE_SRC) $(CAPI_SRC) -o $@

clean: ## Remove native build outputs
	rm -rf build
