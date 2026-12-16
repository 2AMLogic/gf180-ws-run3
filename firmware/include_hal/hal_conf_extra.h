// SPDX-License-Identifier: Apache-2.0
// Overrides Nucleo-G431RB's 24 MHz default with our on-board 25.000 MHz Y1 quartz HSE crystal.
#pragma once

#ifdef HSE_VALUE
#undef HSE_VALUE
#endif
#define HSE_VALUE 25000000U
