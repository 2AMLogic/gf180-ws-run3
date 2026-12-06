// SPDX-License-Identifier: Apache-2.0
//
// Simulation only. The RTL carries no `timescale of its own, so the first
// file of a simulation supplies one to the modules that would otherwise get
// the simulator default. The full-die simulation inherits the PDK models'
// timescale instead.

`timescale 1ns/1ps
