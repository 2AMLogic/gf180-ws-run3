; SPDX-License-Identifier: Apache-2.0
; Formal proofs for Release A.2 `formal/rtl_a2/cryo_char_ctrl.sv` (`1,024`-address decoder +
; `306` `CUT_PATHS` + Decision 0005 `RO_READ` / `RO_READ_B` + 8-channel `/1024` RO divider):
;   1. Stopped-clock async clear (`!rst_n || !meas_en`) & complementary T-gate PMOS/NMOS polarity.
;   2. Unbounded k-induction across all 1,024 10-bit addresses: at most ONE `(bank, member)`
;      DUT switch conducts onto `F1..S4` (`(x & (x - 1)) == 0`), plus mandatory 1-CLK all-open
;      break-before-make blank cycle whenever `addr` changes!
;   3. Complete 1,024-address population & 306-code `CUT_PATHS` audit: all 306 cut codes
;      (`1..152`, `249..400`, `454`, `455`) and all 638 unpopulated/unreplicated codes
;      force `ready == 0` and all switch/ring enables `== 0`, while all 80 populated codes
;      (`68` primary + `12` replica) assert `ready == 1` and exact one-hot coordinates.
;   4. Decision 0005 `ro_read` / `ro_read_b` complementary gating & `ring_enable` / `ro_out` isolation.
;   5. Bit-exact symbolic equivalence miter against Lean 4 `cryoStep`.
;
; Lowered via:
;   `read_verilog -sv formal/rtl_a2/cryo_char_ctrl.sv; prep -top cryo_char_ctrl -nordff; clk2fflogic; write_smt2 -wires`

; Exact SMT-LIB2 specification of the 80 populated v1 10-bit addresses (= primary && (!replica || has_replica) && !cut306)
(define-fun spec_cut306 ((a (_ BitVec 10))) Bool
  (or (and (bvuge a #b0000000001) (bvule a #b0010011000)) ; 1..152   (152 cut codes)
      (and (bvuge a #b0011111001) (bvule a #b0110010000)) ; 249..400 (152 cut codes)
      (= a #b0111000110)                                  ; 454      (1 cut code)
      (= a #b0111000111)))                                ; 455      (1 cut code) -> 306 total!

(define-fun spec_primary ((c (_ BitVec 9))) Bool
  (or (and (bvuge c #b000000001) (bvule c #b010011000)) ; 1..152
      (and (bvuge c #b011111001) (bvule c #b110100010)) ; 249..418
      (and (bvuge c #b110100101) (bvule c #b110101101)) ; 421..429
      (and (bvuge c #b110110100) (bvule c #b110111110)) ; 436..446
      (and (bvuge c #b111000010) (bvule c #b111001111)) ; 450..463
      (and (bvuge c #b111010001) (bvule c #b111010100)) ; 465..468
      (and (bvuge c #b111010111) (bvule c #b111011010)) ; 471..474
      (and (bvuge c #b111011110) (bvule c #b111100100)) ; 478..484
      (= c #b111100111)                                 ; 487
      (= c #b111111110)                                 ; 510
      (= c #b111111111)))                               ; 511

(define-fun spec_ring4 ((c (_ BitVec 9))) (_ BitVec 4)
  (concat (ite (= c #b111100111) #b1 #b0)
  (concat (ite (= c #b111100100) #b1 #b0)
  (concat (ite (= c #b111100011) #b1 #b0)
          (ite (= c #b111100010) #b1 #b0)))))

(define-fun spec_has_rep ((c (_ BitVec 9))) Bool
  (or (and (bvuge c #b111001000) (bvule c #b111001111)) ; 456..463
      (not (= (spec_ring4 c) #x0))))

(define-fun spec_supported ((a (_ BitVec 10))) Bool
  (let ((c ((_ extract 8 0) a))
        (rep (= ((_ extract 9 9) a) #b1)))
    (and (spec_primary c)
         (or (not rep) (spec_has_rep c))
         (not (spec_cut306 a)))))

(define-fun cryo_inv ((s |cryo_char_ctrl_s|)) Bool
  (let ((be (|cryo_char_ctrl_n bank_enable| s))
        (me (|cryo_char_ctrl_n member_enable| s))
        (re (|cryo_char_ctrl_n ring_enable| s))
        (sr (|cryo_selector_n selected_ring| (|cryo_char_ctrl_h select_path| s)))
        (pa (|cryo_selector_n pending_addr| (|cryo_char_ctrl_h select_path| s)))
        (sm (|cryo_selector_n sampled| (|cryo_char_ctrl_h select_path| s))))
    (and
      (|cryo_char_ctrl_h| s)
      (|cryo_char_ctrl_u| s)
      ; Zero-or-one-hot across all 64 banks, 16 members, and 8 rings
      (= (bvand be (bvsub be #x0000000000000001)) #x0000000000000000)
      (= (bvand me (bvsub me #x0001)) #x0000)
      (= (bvand sr (bvsub sr #x01)) #x00)
      (= (bvand re (bvsub re #x01)) #x00)
      ; Bank and member enable iff sampled & supported
      (= (= be #x0000000000000000) (= me #x0000))
      (= (|cryo_char_ctrl_n ready| s) (not (= be #x0000000000000000)))
      ; Complementary T-gate PMOS controls
      (= (|cryo_char_ctrl_n bank_enable_b| s) (bvnot be))
      (= (|cryo_char_ctrl_n member_enable_b| s) (bvnot me))
      ; Whenever any switch conducts, `sampled == 1`, `pending_addr` is a populated uncut code,
      ; and `(bank_enable, member_enable)` match `pending_addr` exactly!
      (=> (not (= be #x0000000000000000))
          (and sm
               (spec_supported pa)
               (= be (bvshl #x0000000000000001 (concat #b0000000000000000000000000000000000000000000000000000000000 ((_ extract 9 4) pa))))
               (= me (bvshl #x0001 (concat #x000 ((_ extract 3 0) pa))))))
      ; If `selected_ring != 0`, `be != 0` and `pending_addr[8:0]` is one of `{482, 483, 484, 487}`
      (=> (not (= sr #x00))
          (and (not (= be #x0000000000000000))
               (not (= (spec_ring4 ((_ extract 8 0) pa)) #x0))))
    )))

(declare-const s0 |cryo_char_ctrl_s|)
(declare-const s1 |cryo_char_ctrl_s|)
(declare-const s2 |cryo_char_ctrl_s|)
(declare-const s3 |cryo_char_ctrl_s|)
(assert (|cryo_char_ctrl_h| s0))
(assert (|cryo_char_ctrl_u| s0))
(assert (|cryo_char_ctrl_h| s1))
(assert (|cryo_char_ctrl_u| s1))
(assert (|cryo_char_ctrl_h| s2))
(assert (|cryo_char_ctrl_u| s2))
(assert (|cryo_char_ctrl_h| s3))
(assert (|cryo_char_ctrl_u| s3))
(assert (|cryo_char_ctrl_t| s0 s1))
(assert (|cryo_char_ctrl_t| s1 s2))
(assert (|cryo_char_ctrl_t| s2 s3))

; 1. Stopped-clock async clear (`!rst_n || !meas_en`) & complementary T-gate PMOS/NMOS polarity.
(push 1)
(assert (not (and (|cryo_char_ctrl_n rst_n| s1) (|cryo_char_ctrl_n meas_en| s1))))
(assert (not (and
  (cryo_inv s1)
  (not (|cryo_char_ctrl_n ready| s1))
  (= (|cryo_char_ctrl_n bank_enable| s1)     #x0000000000000000)
  (= (|cryo_char_ctrl_n member_enable| s1)   #x0000)
  (= (|cryo_char_ctrl_n bank_enable_b| s1)   #xffffffffffffffff)
  (= (|cryo_char_ctrl_n member_enable_b| s1) #xffff)
  (= (|cryo_char_ctrl_n ring_enable| s1)     #x00)
  (not (|cryo_char_ctrl_n ro_out| s1))
)))
(echo "CHECK:cryo_async_clear_and_complementary_tgates")
(check-sat)
(pop 1)

; 2. Unbounded k-induction across all 1,024 10-bit addresses (`cryo_inv` preserved across all transitions)
;    AND mandatory 1-CLK all-open break-before-make blank cycle whenever `addr != pending_addr`!
(push 1)
(assert (cryo_inv s1))
(define-fun sp1 () |cryo_selector_s| (|cryo_char_ctrl_h select_path| s1))
(assert (or
  ; (a) Inductive preservation across arbitrary clock/reset/meas_en/addr transitions
  (and (|cryo_char_ctrl_n rst_n| s0)
       (|cryo_char_ctrl_n meas_en| s0)
       (not (|cryo_char_ctrl_n clk| s1))
       (|cryo_char_ctrl_n clk| s2)
       (not (cryo_inv s2)))
  ; (b) Address change (`addr != pending_addr`) on `posedge clk` opens ALL switches (`ready == 0`)
  (and (|cryo_char_ctrl_n rst_n| s0)
       (|cryo_char_ctrl_n meas_en| s0)
       (|cryo_char_ctrl_n rst_n| s1)
       (|cryo_char_ctrl_n meas_en| s1)
       (|cryo_char_ctrl_n rst_n| s2)
       (|cryo_char_ctrl_n meas_en| s2)
       (not (|cryo_char_ctrl_n clk| s1))
       (|cryo_char_ctrl_n clk| s2)
       (not (= (|cryo_char_ctrl_n addr| s1) (|cryo_selector_n pending_addr| sp1)))
       (or (|cryo_char_ctrl_n ready| s2)
           (not (= (|cryo_char_ctrl_n bank_enable| s2)   #x0000000000000000))
           (not (= (|cryo_char_ctrl_n member_enable| s2) #x0000))
           (not (= (|cryo_char_ctrl_n ring_enable| s2)   #x00))))
))
(echo "CHECK:cryo_1024_addr_mutual_exclusion_and_blank_before_make")
(check-sat)
(pop 1)

; 3. Complete 1,024-address population & 306-code `CUT_PATHS` verification:
;    - `cryo_selector.supported` is bit-identical to `spec_supported(pending_addr)` across ALL 1,024 codes!
;    - Across 2 stable `posedge clk` edges (`s0->s1` sample, `s2->s3` enable) with fixed `addr = A`:
;      * If `A` is any of the 306 cut codes or 638 unpopulated codes (`!spec_supported(A)`),
;        `ready(s3) == 0`, `bank_enable(s3) == 0`, `member_enable(s3) == 0`, `ring_enable(s3) == 0`, `ro_out(s3) == 0`.
;      * If `A` is any of the 80 populated codes (`spec_supported(A)`), `ready(s3) == 1` and exact one-hot closes!
(push 1)
(define-fun sp_s1 () |cryo_selector_s| (|cryo_char_ctrl_h select_path| s1))
(assert (or
  ; (a) Combinational 1,024-address equivalence of RTL `supported` (with 306-bit `CUT_PATHS`) vs `spec_supported`
  (not (= (|cryo_selector_n supported| sp_s1)
          (spec_supported (|cryo_selector_n pending_addr| sp_s1))))
  ; (b) 2-edge end-to-end address presentation (`s0(clk=0)->s1(clk=1)->s2(clk=0)->s3(clk=1)`)
  (and (|cryo_char_ctrl_n rst_n| s0)   (|cryo_char_ctrl_n meas_en| s0)
       (|cryo_char_ctrl_n rst_n| s1)   (|cryo_char_ctrl_n meas_en| s1)
       (|cryo_char_ctrl_n rst_n| s2)   (|cryo_char_ctrl_n meas_en| s2)
       (|cryo_char_ctrl_n rst_n| s3)   (|cryo_char_ctrl_n meas_en| s3)
       (not (|cryo_char_ctrl_n clk| s0))
       (|cryo_char_ctrl_n clk| s1)
       (not (|cryo_char_ctrl_n clk| s2))
       (|cryo_char_ctrl_n clk| s3)
       (= (|cryo_char_ctrl_n addr| s2) (|cryo_char_ctrl_n addr| s0))
       (not (and
         (= (|cryo_char_ctrl_n ready| s3) (spec_supported (|cryo_char_ctrl_n addr| s0)))
         (=> (not (spec_supported (|cryo_char_ctrl_n addr| s0)))
             (and (= (|cryo_char_ctrl_n bank_enable| s3)   #x0000000000000000)
                  (= (|cryo_char_ctrl_n member_enable| s3) #x0000)
                  (= (|cryo_char_ctrl_n ring_enable| s3)   #x00)
                  (not (|cryo_char_ctrl_n ro_out| s3)))))))
))
(echo "CHECK:cryo_306_cut_and_unpopulated_codes_zero_ready_and_switches")
(check-sat)
(pop 1)

; 4. Decision 0005 `ro_read` / `ro_read_b` complementary gating & `ro_en` / `ring_enable` / `ro_out` isolation.
(push 1)
(assert (cryo_inv s1))
(assert (not (and
  (= (|cryo_char_ctrl_n ro_read_b| s1) (not (|cryo_char_ctrl_n ro_read| s1)))
  (not (and (|cryo_char_ctrl_n ro_read| s1) (|cryo_char_ctrl_n ro_read_b| s1)))
  (or (|cryo_char_ctrl_n ro_read| s1) (|cryo_char_ctrl_n ro_read_b| s1))
  (=> (not (|cryo_char_ctrl_n ro_en| s1))
      (and (= (|cryo_char_ctrl_n ring_enable| s1) #x00)
           (not (|cryo_char_ctrl_n ro_out| s1))))
  (=> (= (|cryo_char_ctrl_n ring_enable| s1) #x00)
      (not (|cryo_char_ctrl_n ro_out| s1)))
)))
(echo "CHECK:cryo_decision_0005_ro_read_and_ring_enable_gating")
(check-sat)
(pop 1)

; 5. Bit-exact symbolic equivalence miter between synthesized `cryo_selector` and Lean 4 `cryoStep`.
(push 1)
(assert (|cryo_char_ctrl_n rst_n| s0))
(assert (|cryo_char_ctrl_n meas_en| s0))
(assert (|cryo_char_ctrl_n rst_n| s1))
(assert (|cryo_char_ctrl_n meas_en| s1))
(assert (|cryo_char_ctrl_n rst_n| s2))
(assert (|cryo_char_ctrl_n meas_en| s2))
(assert (not (|cryo_char_ctrl_n clk| s1)))
(assert (|cryo_char_ctrl_n clk| s2))
(define-fun cs1 () |cryo_selector_s| (|cryo_char_ctrl_h select_path| s1))
(define-fun cs2 () |cryo_selector_s| (|cryo_char_ctrl_h select_path| s2))
(define-fun c_pa () (_ BitVec 10) (|cryo_selector_n pending_addr| cs1))
(define-fun c_sm () Bool (|cryo_selector_n sampled| cs1))
(define-fun c_ad () (_ BitVec 10) (|cryo_char_ctrl_n addr| s1))
(define-fun c_hit () Bool (and c_sm (= c_ad c_pa) (spec_supported c_pa)))
(define-fun c_r4 () (_ BitVec 4) (spec_ring4 ((_ extract 8 0) c_pa)))
(assert (not (and
  (= (|cryo_selector_n pending_addr| cs2) c_ad)
  (|cryo_selector_n sampled| cs2)
  (= (|cryo_char_ctrl_n bank_enable| s2)
     (ite c_hit
          (bvshl #x0000000000000001 (concat #b0000000000000000000000000000000000000000000000000000000000 ((_ extract 9 4) c_pa)))
          #x0000000000000000))
  (= (|cryo_char_ctrl_n member_enable| s2)
     (ite c_hit
          (bvshl #x0001 (concat #x000 ((_ extract 3 0) c_pa)))
          #x0000))
  (= (|cryo_selector_n selected_ring| cs2)
     (ite c_hit
          (ite (= ((_ extract 9 9) c_pa) #b1) (concat c_r4 #x0) (concat #x0 c_r4))
          #x00))
)))
(echo "CHECK:cryo_rtl_matches_lean_spec")
(check-sat)
(pop 1)
