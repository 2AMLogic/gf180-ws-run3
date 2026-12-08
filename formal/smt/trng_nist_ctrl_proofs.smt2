; SPDX-License-Identifier: Apache-2.0
; Unbounded k-induction, NIST SP 800-90B health-test cutoff, 1,024-sample startup gate,
; taint-free immediate flush, and disjoint-index 32-bit pop-on-read proofs for
; formal/rtl_a4/trng_nist_ref.sv (`trng_nist_ctrl_ref`).

(define-fun trng_inv ((s |trng_nist_ctrl_ref_s|)) Bool (and
  (|trng_nist_ctrl_ref_h| s)
  (|trng_nist_ctrl_ref_u| s)
  (bvule (|trng_nist_ctrl_ref_n startup_cnt_q| s) (_ bv1024 11))
  (bvule (|trng_nist_ctrl_ref_n accum_cnt_q| s) (_ bv512 10))
  (bvule (|trng_nist_ctrl_ref_n fifo_count_q| s) (_ bv4 3))
  ; Disabled controller has flushed datapath & zeroed startup counter
  (=> (not (|trng_nist_ctrl_ref_n en_q| s))
      (and (= (|trng_nist_ctrl_ref_n startup_cnt_q| s) (_ bv0 11))
           (= (|trng_nist_ctrl_ref_n accum_cnt_q| s) (_ bv0 10))
           (not (|trng_nist_ctrl_ref_n sha_busy_q| s))
           (= (|trng_nist_ctrl_ref_n fifo_count_q| s) (_ bv0 3))
           (= (|trng_nist_ctrl_ref_n rd_ptr_q| s) (_ bv0 2))))
  ; 1,024-sample startup gate suppresses conditioning, SHA-256, and FIFO output
  (=> (bvult (|trng_nist_ctrl_ref_n startup_cnt_q| s) (_ bv1024 11))
      (and (= (|trng_nist_ctrl_ref_n accum_cnt_q| s) (_ bv0 10))
           (not (|trng_nist_ctrl_ref_n sha_busy_q| s))
           (= (|trng_nist_ctrl_ref_n fifo_count_q| s) (_ bv0 3))
           (= (|trng_nist_ctrl_ref_n rd_ptr_q| s) (_ bv0 2))))
  ; Sticky health-test failure enforces flushed accumulator, SHA-256, and FIFO
  (=> (or (|trng_nist_ctrl_ref_n ht_fail_rct_q| s)
          (|trng_nist_ctrl_ref_n ht_fail_apt_q| s))
      (and (= (|trng_nist_ctrl_ref_n accum_cnt_q| s) (_ bv0 10))
           (not (|trng_nist_ctrl_ref_n sha_busy_q| s))
           (= (|trng_nist_ctrl_ref_n fifo_count_q| s) (_ bv0 3))
           (= (|trng_nist_ctrl_ref_n rd_ptr_q| s) (_ bv0 2))))
  ; Non-empty FIFO pointer/count & clean global `(epoch - 1, lane)` word-ID invariant
  (=> (not (= (|trng_nist_ctrl_ref_n fifo_count_q| s) (_ bv0 3)))
      (and (= (bvadd (concat #b0 (|trng_nist_ctrl_ref_n rd_ptr_q| s))
                     (|trng_nist_ctrl_ref_n fifo_count_q| s))
              (_ bv4 3))
           (bvuge (|trng_nist_ctrl_ref_n epoch_q| s) (_ bv1 30))
           (= (|trng_nist_ctrl_ref_n fifo_id0_q| s)
              (concat (bvsub (|trng_nist_ctrl_ref_n epoch_q| s) (_ bv1 30)) #b00))
           (= (|trng_nist_ctrl_ref_n fifo_id1_q| s)
              (concat (bvsub (|trng_nist_ctrl_ref_n epoch_q| s) (_ bv1 30)) #b01))
           (= (|trng_nist_ctrl_ref_n fifo_id2_q| s)
              (concat (bvsub (|trng_nist_ctrl_ref_n epoch_q| s) (_ bv1 30)) #b10))
           (= (|trng_nist_ctrl_ref_n fifo_id3_q| s)
              (concat (bvsub (|trng_nist_ctrl_ref_n epoch_q| s) (_ bv1 30)) #b11))
           (|trng_nist_ctrl_ref_n fifo_clean0_q| s)
           (|trng_nist_ctrl_ref_n fifo_clean1_q| s)
           (|trng_nist_ctrl_ref_n fifo_clean2_q| s)
           (|trng_nist_ctrl_ref_n fifo_clean3_q| s)))
  ; Strict monotonic global word-ID ordering across all lifetime pops
  (=> (and (|trng_nist_ctrl_ref_n ever_popped_q| s)
           (not (= (|trng_nist_ctrl_ref_n fifo_count_q| s) (_ bv0 3))))
      (bvult (|trng_nist_ctrl_ref_n last_popped_id_q| s)
             (concat (bvsub (|trng_nist_ctrl_ref_n epoch_q| s) (_ bv1 30))
                     (|trng_nist_ctrl_ref_n rd_ptr_q| s))))
  (=> (and (|trng_nist_ctrl_ref_n ever_popped_q| s)
           (= (|trng_nist_ctrl_ref_n fifo_count_q| s) (_ bv0 3)))
      (bvult (|trng_nist_ctrl_ref_n last_popped_id_q| s)
             (concat (|trng_nist_ctrl_ref_n epoch_q| s) #b00)))
  (not (|trng_nist_ctrl_ref_n pop_replayed_sticky_q| s))
  (not (|trng_nist_ctrl_ref_n pop_tainted_sticky_q| s))
  (|trng_nist_ctrl_ref_n formal_no_replay_ok_o| s)
))

(declare-const s0 |trng_nist_ctrl_ref_s|)
(declare-const s1 |trng_nist_ctrl_ref_s|)
(declare-const s2 |trng_nist_ctrl_ref_s|)
(assert (|trng_nist_ctrl_ref_h| s0))
(assert (|trng_nist_ctrl_ref_u| s0))
(assert (|trng_nist_ctrl_ref_h| s1))
(assert (|trng_nist_ctrl_ref_u| s1))
(assert (|trng_nist_ctrl_ref_h| s2))
(assert (|trng_nist_ctrl_ref_u| s2))

; 1. Reset & 1,024-Sample Startup Gate Proof:
;    (a) Synchronous reset establishes `trng_inv` with empty FIFO and `word_valid_o == 0`.
;    (b) Whenever `startup_cnt_q < 1024`, conditioned accumulation (`accum_cnt_q`),
;        `sha_start`, `sha_busy_q`, `fifo_count_q`, `word_valid_o`, and `0x74..0x77` readback
;        are strictly suppressed (`0`).
(push 1)
(assert (|trng_nist_ctrl_ref_t| s0 s1))
(assert (or
  (and (not (|trng_nist_ctrl_ref_n rst_n| s0))
       (not (and (trng_inv s1)
                 (not (|trng_nist_ctrl_ref_n en_q| s1))
                 (= (|trng_nist_ctrl_ref_n startup_cnt_q| s1) (_ bv0 11))
                 (= (|trng_nist_ctrl_ref_n fifo_count_q| s1) (_ bv0 3))
                 (not (|trng_nist_ctrl_ref_n word_valid_o| s1)))))
  (and (trng_inv s0)
       (|trng_nist_ctrl_ref_n rst_n| s0)
       (bvult (|trng_nist_ctrl_ref_n startup_cnt_q| s0) (_ bv1024 11))
       (or (|trng_nist_ctrl_ref_n sha_start| s0)
           (not (= (|trng_nist_ctrl_ref_n accum_cnt_q| s1) (_ bv0 10)))
           (|trng_nist_ctrl_ref_n sha_busy_q| s1)
           (not (= (|trng_nist_ctrl_ref_n fifo_count_q| s1) (_ bv0 3)))
           (|trng_nist_ctrl_ref_n word_valid_o| s0)
           (and (bvuge (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv116 7))
                (bvule (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv119 7))
                (not (= (|trng_nist_ctrl_ref_n reg_rdata| s0) #x00)))))
))
(echo "CHECK:trng_reset_and_startup_1024_gate_blocks_conditioning")
(check-sat)
(pop 1)

; 2. Unbounded 1-Step k-Induction Proof of `trng_inv`:
(push 1)
(assert (trng_inv s0))
(assert (|trng_nist_ctrl_ref_t| s0 s1))
(assert (not (trng_inv s1)))
(echo "CHECK:trng_invariant_inductive")
(check-sat)
(pop 1)

; 3. Exact NIST SP 800-90B §4.4.1 `C_RCT = 41` & §4.4.2 `C_APT = 411` Cutoffs and Sticky Hold:
;    - `rct_run_cand >= 41` on a repeated bit immediately latches `ht_fail_rct_q == 1`, whereas
;      `rct_run_cand <= 40` does NOT trip `ht_fail_rct_q`.
;    - `apt_match_cand >= 411` (for `apt_win_pos_q != 0`) immediately latches `ht_fail_apt_q == 1`,
;      whereas `apt_match_cand <= 410` (including the broken `325` threshold!) does NOT trip `ht_fail_apt_q`.
;    - Once asserted, `ht_fail_rct_q` and `ht_fail_apt_q` remain sticky across all cycles unless `!rst_n` or `clear_err`.
(push 1)
(assert (trng_inv s0))
(assert (|trng_nist_ctrl_ref_n rst_n| s0))
(assert (not (|trng_nist_ctrl_ref_n clear_err| s0)))
(assert (|trng_nist_ctrl_ref_t| s0 s1))
(assert (not (and
  ; Sticky retention when `rst_n && !clear_err`
  (=> (|trng_nist_ctrl_ref_n ht_fail_rct_q| s0) (|trng_nist_ctrl_ref_n ht_fail_rct_q| s1))
  (=> (|trng_nist_ctrl_ref_n ht_fail_apt_q| s0) (|trng_nist_ctrl_ref_n ht_fail_apt_q| s1))
  ; Exact `C_RCT = 41` trip vs `<= 40` non-trip
  (=> (and (|trng_nist_ctrl_ref_n en_q| s0)
           (|trng_nist_ctrl_ref_n raw_valid| s0)
           (|trng_nist_ctrl_ref_n rct_seeded_q| s0)
           (= (|trng_nist_ctrl_ref_n raw_bit| s0) (|trng_nist_ctrl_ref_n rct_last_q| s0)))
      (= (|trng_nist_ctrl_ref_n rct_trip_now| s0)
         (bvuge (|trng_nist_ctrl_ref_n rct_run_cand| s0) (_ bv41 6))))
  (=> (|trng_nist_ctrl_ref_n rct_trip_now| s0) (|trng_nist_ctrl_ref_n ht_fail_rct_q| s1))
  ; Exact `C_APT = 411` trip vs `<= 410` (including `325`) non-trip
  (=> (and (|trng_nist_ctrl_ref_n en_q| s0)
           (|trng_nist_ctrl_ref_n raw_valid| s0)
           (not (= (|trng_nist_ctrl_ref_n apt_win_pos_q| s0) (_ bv0 9))))
      (= (|trng_nist_ctrl_ref_n apt_trip_now| s0)
         (bvuge (|trng_nist_ctrl_ref_n apt_match_cand| s0) (_ bv411 10))))
  (=> (|trng_nist_ctrl_ref_n apt_trip_now| s0) (|trng_nist_ctrl_ref_n ht_fail_apt_q| s1))
)))
(echo "CHECK:trng_rct_41_and_apt_411_exact_cutoffs_and_sticky")
(check-sat)
(pop 1)

; 4. Taint-Free Immediate Flush & `RAW_DATA` (`0x72`) Diagnostic Liveness Proof:
;    - Any health-test failure (`rct_fail_next || apt_fail_next`), `clear_err`, `mode_toggle`,
;      or `!en_next` asserts `sha_abort` immediately and zeroes `accum_cnt_q`, `sha_busy_q`,
;      `fifo_count_q`, `word_valid_o`, and `0x74..0x77` readback on the very next clock edge.
;    - `raw_shift_q` (`RAW_DATA`, `0x72`) shifts in every `raw_valid` sample regardless of `ht_fail_*`!
(push 1)
(assert (trng_inv s0))
(assert (|trng_nist_ctrl_ref_n rst_n| s0))
(assert (|trng_nist_ctrl_ref_t| s0 s1))
(assert (not (and
  (=> (or (|trng_nist_ctrl_ref_n rct_fail_next| s0)
          (|trng_nist_ctrl_ref_n apt_fail_next| s0)
          (|trng_nist_ctrl_ref_n clear_err| s0)
          (|trng_nist_ctrl_ref_n mode_toggle| s0)
          (not (|trng_nist_ctrl_ref_n en_next| s0)))
      (and (|trng_nist_ctrl_ref_n sha_abort| s0)
           (= (|trng_nist_ctrl_ref_n accum_cnt_q| s1) (_ bv0 10))
           (not (|trng_nist_ctrl_ref_n sha_busy_q| s1))
           (= (|trng_nist_ctrl_ref_n fifo_count_q| s1) (_ bv0 3))
           (not (|trng_nist_ctrl_ref_n word_valid_o| s1))
           (=> (and (bvuge (|trng_nist_ctrl_ref_n reg_addr| s1) (_ bv116 7))
                    (bvule (|trng_nist_ctrl_ref_n reg_addr| s1) (_ bv119 7)))
               (= (|trng_nist_ctrl_ref_n reg_rdata| s1) #x00))))
  (=> (|trng_nist_ctrl_ref_n raw_valid| s0)
      (= (|trng_nist_ctrl_ref_n raw_shift_q| s1)
         (concat ((_ extract 6 0) (|trng_nist_ctrl_ref_n raw_shift_q| s0))
                 (ite (|trng_nist_ctrl_ref_n raw_bit| s0) #b1 #b0))))
)))
(echo "CHECK:trng_taint_free_immediate_flush_and_raw_liveness")
(check-sat)
(pop 1)

; 5. Disjoint-Index 32-Bit Pop-on-Read (`0x77`), Partial-Word Tear-Freedom (`0x74..0x76`), & Empty Underflow:
;    - Reading `0x74`, `0x75`, or `0x76` (`reg_re == 1`, `reg_addr != 0x77`) while healthy and
;      without refill preserves `rd_ptr_q`, `fifo_count_q`, and `active_word` tear-free.
;    - Reading `0x77` (`reg_re == 1`, `reg_addr == 0x77`) when `word_valid_o == 1` and `!flush_now`
;      returns `[31:24]` of `active_word`, advances to a strictly larger global `(epoch, lane)` word ID
;      on the next read (`!pop_replayed_sticky_q && !pop_tainted_sticky_q`, `last_popped_id_q(s1) == active_word_id(s0)`,
;      and if `fifo_count_q(s1) > 0`, `active_word_id(s1) > active_word_id(s0)`!).
;    - Reading `0x77` when `!word_valid_o` and `!clear_err` returns `0x00` and sets `underflow_sticky_q == 1`.
(push 1)
(assert (trng_inv s0))
(assert (|trng_nist_ctrl_ref_n rst_n| s0))
(assert (|trng_nist_ctrl_ref_t| s0 s1))
(assert (not (and
  ; Partial-word byte reads `0x74..0x76` never pop or mutate active front word
  (=> (and (not (|trng_nist_ctrl_ref_n flush_now| s0))
           (|trng_nist_ctrl_ref_n word_valid_o| s0)
           (not (= (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv119 7))))
      (and (= (|trng_nist_ctrl_ref_n rd_ptr_q| s1) (|trng_nist_ctrl_ref_n rd_ptr_q| s0))
           (= (|trng_nist_ctrl_ref_n fifo_count_q| s1) (|trng_nist_ctrl_ref_n fifo_count_q| s0))
           (= (|trng_nist_ctrl_ref_n active_word| s1) (|trng_nist_ctrl_ref_n active_word| s0))))
  ; Valid `0x77` read returns MSB byte `[31:24]` and atomically pops to a strictly newer global word ID
  (=> (and (not (|trng_nist_ctrl_ref_n flush_now| s0))
           (|trng_nist_ctrl_ref_n reg_re| s0)
           (= (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv119 7))
           (|trng_nist_ctrl_ref_n word_valid_o| s0))
      (and (= (|trng_nist_ctrl_ref_n reg_rdata| s0)
              ((_ extract 31 24) (|trng_nist_ctrl_ref_n active_word| s0)))
           (|trng_nist_ctrl_ref_n ever_popped_q| s1)
           (= (|trng_nist_ctrl_ref_n last_popped_id_q| s1)
              (|trng_nist_ctrl_ref_n active_word_id| s0))
           (=> (|trng_nist_ctrl_ref_n ever_popped_q| s0)
               (bvugt (|trng_nist_ctrl_ref_n last_popped_id_q| s1)
                      (|trng_nist_ctrl_ref_n last_popped_id_q| s0)))
           (=> (not (= (|trng_nist_ctrl_ref_n fifo_count_q| s1) (_ bv0 3)))
               (bvugt (|trng_nist_ctrl_ref_n active_word_id| s1)
                      (|trng_nist_ctrl_ref_n active_word_id| s0)))
           (not (|trng_nist_ctrl_ref_n pop_replayed_sticky_q| s1))
           (not (|trng_nist_ctrl_ref_n pop_tainted_sticky_q| s1))))
  ; Empty/faulted `0x77` read returns `0x00` and latches `underflow_sticky_q`
  (=> (and (not (|trng_nist_ctrl_ref_n clear_err| s0))
           (|trng_nist_ctrl_ref_n reg_re| s0)
           (= (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv119 7))
           (not (|trng_nist_ctrl_ref_n word_valid_o| s0)))
      (and (= (|trng_nist_ctrl_ref_n reg_rdata| s0) #x00)
           (|trng_nist_ctrl_ref_n underflow_sticky_q| s1)))
)))
(echo "CHECK:trng_fifo_disjoint_32bit_pop_no_replay_and_tear_free")
(check-sat)
(pop 1)

; 6. Register Map (`0x70..0x7F`), `STATUS`, `FIFO_COUNT`, Out-of-Range Isolation, and Signature `0x90`:
(push 1)
(assert (trng_inv s0))
(assert (not (and
  (=> (not (= ((_ extract 6 4) (|trng_nist_ctrl_ref_n reg_addr| s0)) #b111))
      (= (|trng_nist_ctrl_ref_n reg_rdata| s0) #x00))
  (=> (= (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv127 7))
      (= (|trng_nist_ctrl_ref_n reg_rdata| s0) #x90))
  (=> (= (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv115 7))
      (= (|trng_nist_ctrl_ref_n reg_rdata| s0)
         (concat #b00000 (|trng_nist_ctrl_ref_n fifo_count_q| s0))))
  (=> (and (= (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv116 7))
           (|trng_nist_ctrl_ref_n word_valid_o| s0))
      (= (|trng_nist_ctrl_ref_n reg_rdata| s0)
         ((_ extract 7 0) (|trng_nist_ctrl_ref_n active_word| s0))))
  (=> (and (= (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv117 7))
           (|trng_nist_ctrl_ref_n word_valid_o| s0))
      (= (|trng_nist_ctrl_ref_n reg_rdata| s0)
         ((_ extract 15 8) (|trng_nist_ctrl_ref_n active_word| s0))))
  (=> (and (= (|trng_nist_ctrl_ref_n reg_addr| s0) (_ bv118 7))
           (|trng_nist_ctrl_ref_n word_valid_o| s0))
      (= (|trng_nist_ctrl_ref_n reg_rdata| s0)
         ((_ extract 23 16) (|trng_nist_ctrl_ref_n active_word| s0))))
)))
(echo "CHECK:trng_register_map_status_and_id_0x90")
(check-sat)
(pop 1)
