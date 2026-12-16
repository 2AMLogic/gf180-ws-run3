/* SPDX-License-Identifier: Apache-2.0 */
.syntax unified
.cpu cortex-m0plus
.thumb

.section .isr_vector, "a", %progbits
.word _stack_top
.word Reset_Handler
.rept 46
.word Default_Handler
.endr

.section .text.Reset_Handler, "ax", %progbits
.thumb_func
.global Reset_Handler
Reset_Handler:
    ldr r0, =_data_load
    ldr r1, =_data_start
    ldr r2, =_data_end
copy_data:
    cmp r1, r2
    bhs clear_bss
    ldmia r0!, {r3}
    stmia r1!, {r3}
    b copy_data
clear_bss:
    ldr r1, =_bss_start
    ldr r2, =_bss_end
    movs r3, #0
zero_word:
    cmp r1, r2
    bhs run_main
    stmia r1!, {r3}
    b zero_word
run_main:
    bl main
    b Default_Handler

.thumb_func
Default_Handler:
    b Default_Handler
