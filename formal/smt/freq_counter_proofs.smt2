; SPDX-License-Identifier: Apache-2.0
; Multi-clock / async-clear CDC & protocol proofs for src/freq_counter.sv.
; Appended after Yosys `read_verilog -sv src/freq_counter.sv; prep -top freq_counter -nordff; clk2fflogic; write_smt2 -wires`.

(define-fun is_valid_johnson8 ((j (_ BitVec 8))) Bool (or
  (= j #x00) (= j #x01) (= j #x03) (= j #x07)
  (= j #x0f) (= j #x1f) (= j #x3f) (= j #x7f)
  (= j #xff) (= j #xfe) (= j #xfc) (= j #xf8)
  (= j #xf0) (= j #xe0) (= j #xc0) (= j #x80)
))

(define-fun popcount8 ((x (_ BitVec 8))) (_ BitVec 4)
  (bvadd
    (bvadd (bvadd (concat #b000 ((_ extract 0 0) x)) (concat #b000 ((_ extract 1 1) x)))
           (bvadd (concat #b000 ((_ extract 2 2) x)) (concat #b000 ((_ extract 3 3) x))))
    (bvadd (bvadd (concat #b000 ((_ extract 4 4) x)) (concat #b000 ((_ extract 5 5) x)))
           (bvadd (concat #b000 ((_ extract 6 6) x)) (concat #b000 ((_ extract 7 7) x))))))

(declare-const s0 |freq_counter_s|)
(declare-const s1 |freq_counter_s|)
(declare-const s2 |freq_counter_s|)
(declare-const s3 |freq_counter_s|)
(assert (|freq_counter_h| s0))
(assert (|freq_counter_u| s0))
(assert (|freq_counter_h| s1))
(assert (|freq_counter_u| s1))
(assert (|freq_counter_h| s2))
(assert (|freq_counter_u| s2))
(assert (|freq_counter_h| s3))
(assert (|freq_counter_u| s3))
(assert (|freq_counter_t| s0 s1))
(assert (|freq_counter_t| s1 s2))
(assert (|freq_counter_t| s2 s3))

; 1. Stopped-oscillator reset trap immunity: even with all 8 osc_in channels completely stopped (0 Hz)
;    and starting from ANY corrupted non-Johnson power-up state, asserting rst_n=0 across one clk rising
;    edge sets osc_rst_n_q=0 and asynchronously clears all 8 Johnson rings to 0.
(push 1)
(assert (= (|freq_counter_n osc_in| s0) #x00))
(assert (= (|freq_counter_n osc_in| s1) #x00))
(assert (= (|freq_counter_n osc_in| s2) #x00))
(assert (= (|freq_counter_n osc_in| s3) #x00))
(assert (not (|freq_counter_n rst_n| s0)))
(assert (not (|freq_counter_n rst_n| s1)))
(assert (not (|freq_counter_n rst_n| s2)))
(assert (not (|freq_counter_n clk| s0)))
(assert (not (|freq_counter_n clk| s1)))
(assert (|freq_counter_n clk| s2))
(assert (|freq_counter_n clk| s3))
(assert (not (and
  (not (|freq_counter_n osc_rst_n_q| s2))
  (= (|freq_counter_n osc_johnson| s3) #x0000000000000000)
)))
(echo "CHECK:fc_stopped_oscillator_async_clear")
(check-sat)
(pop 1)

; 2. Johnson ring closure & 1-bit Gray Hamming property across arbitrary asynchronous ticks.
(push 1)
(assert (|freq_counter_n osc_rst_n_q| s0))
(assert (|freq_counter_n osc_rst_n_q| s1))
(assert (|freq_counter_n osc_rst_n_q| s2))
(assert (is_valid_johnson8 (|freq_counter_n gen_osc[0].osc_j_ch| s1)))
(define-fun j1 () (_ BitVec 8) (|freq_counter_n gen_osc[0].osc_j_ch| s1))
(define-fun j2 () (_ BitVec 8) (|freq_counter_n gen_osc[0].osc_j_ch| s2))
(define-fun osc0_rise () Bool (and
  (= ((_ extract 0 0) (|freq_counter_n osc_in| s1)) #b0)
  (= ((_ extract 0 0) (|freq_counter_n osc_in| s2)) #b1)
))
(assert (not (and
  (is_valid_johnson8 j2)
  (bvule (popcount8 (bvxor j1 j2)) #x1)
  (=> osc0_rise
      (and (= (popcount8 (bvxor j1 j2)) #x1)
           (= j2 (concat ((_ extract 6 0) j1) (bvnot ((_ extract 7 7) j1))))))
  (=> (not osc0_rise)
      (= j2 j1))
)))
(echo "CHECK:fc_johnson_ring_closure_and_gray_hamming1")
(check-sat)
(pop 1)

; 3. Exact bijectivity of synthesized RTL `johnson8_to_bin(j_sync)` across all 16 ring states.
(push 1)
(define-fun js () (_ BitVec 8) (|freq_counter_n j_sync| s1))
(define-fun bc () (_ BitVec 4) (|freq_counter_n bin_curr| s1))
(assert (not (and
  (=> (= js #x00) (= bc #x0))
  (=> (= js #x01) (= bc #x1))
  (=> (= js #x03) (= bc #x2))
  (=> (= js #x07) (= bc #x3))
  (=> (= js #x0f) (= bc #x4))
  (=> (= js #x1f) (= bc #x5))
  (=> (= js #x3f) (= bc #x6))
  (=> (= js #x7f) (= bc #x7))
  (=> (= js #xff) (= bc #x8))
  (=> (= js #xfe) (= bc #x9))
  (=> (= js #xfc) (= bc #xa))
  (=> (= js #xf8) (= bc #xb))
  (=> (= js #xf0) (= bc #xc))
  (=> (= js #xe0) (= bc #xd))
  (=> (= js #xc0) (= bc #xe))
  (=> (= js #x80) (= bc #xf))
)))
(echo "CHECK:fc_johnson8_to_bin_exact_bijection")
(check-sat)
(pop 1)

; 4. BUSY lockout freezes in_sel_q, gate_len_q, and standing result_q until final gate cycle.
(push 1)
(assert (|freq_counter_n rst_n| s1))
(assert (or
  (= (|freq_counter_n state_q| s1) #b01)
  (and (= (|freq_counter_n state_q| s1) #b10)
       (not (= (|freq_counter_n gate_rem_q| s1) #x00000001)))
))
(assert (not (and
  (|freq_counter_n busy| s1)
  (= (|freq_counter_n in_sel_q| s2)   (|freq_counter_n in_sel_q| s1))
  (= (|freq_counter_n gate_len_q| s2) (|freq_counter_n gate_len_q| s1))
  (= (|freq_counter_n result_q| s2)   (|freq_counter_n result_q| s1))
)))
(echo "CHECK:fc_busy_lockout_freezes_config_and_result")
(check-sat)
(pop 1)

; 5. Idle stability: without a CTRL.START write, vigorous osc_in oscillations never alter result_q or done.
(push 1)
(assert (|freq_counter_n rst_n| s1))
(assert (= (|freq_counter_n state_q| s1) #b00))
(assert (not (and
  (|freq_counter_n we| s1)
  (= (|freq_counter_n addr| s1) #b0000000)
  (= ((_ extract 0 0) (|freq_counter_n wdata| s1)) #b1)
)))
(assert (not (and
  (= (|freq_counter_n state_q| s2)  #b00)
  (= (|freq_counter_n result_q| s2) (|freq_counter_n result_q| s1))
  (= (|freq_counter_n done| s2)     (|freq_counter_n done| s1))
  (= (|freq_counter_n ovf_q| s2)    (|freq_counter_n ovf_q| s1))
)))
(echo "CHECK:fc_idle_oscillations_preserve_result")
(check-sat)
(pop 1)
