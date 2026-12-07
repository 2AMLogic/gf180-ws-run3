// SPDX-License-Identifier: Apache-2.0
(* blackbox *)
module gf180mcu_ws_ip__bare_hv_pad (
    PAD
`ifdef USE_POWER_PINS
    , DVDD
    , DVSS
    , VDD
    , VSS
`endif
);
    inout PAD;
`ifdef USE_POWER_PINS
    inout DVDD;
    inout DVSS;
    inout VDD;
    inout VSS;
`endif
endmodule
