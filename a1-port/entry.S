// SPDX-License-Identifier: MIT
// Fixed test guest, not a general exception ABI. Guest and C never use x18.
#include "layout.h"
.text
.global _start
_start:
    mrs x0, CurrentEL
    cmp x0, #8
    b.ne fail
    mrs x0, SPSel
    cbz x0, fail
    adr x0, _start
    mov x1, #BASE
    cmp x0, x1
    b.ne fail
    mrs x0, daif
    msr daifset, #15
    stp x0, x30, [sp,#-16]!
.macro pushsys a,b
    mrs x0, \a
    mrs x1, \b
    stp x0, x1, [sp,#-16]!
.endm
.macro popsys a,b
    ldp x0, x1, [sp],#16
    msr \a, x0
    msr \b, x1
.endm
    pushsys vbar_el2, hcr_el2
    pushsys elr_el2, spsr_el2
    pushsys vtcr_el2, vttbr_el2
    pushsys esr_el2, far_el2
    pushsys vbar_el1, sctlr_el1
    pushsys elr_el1, spsr_el1
    pushsys esr_el1, far_el1
    pushsys tcr_el1, mair_el1
    pushsys ttbr0_el1, ttbr1_el1
    pushsys sp_el1, tpidr_el1
    bl prepare
    cbnz x0, finish
    adr x0, vectors
    msr vbar_el2, x0
    adr x0, guest_vectors
    msr vbar_el1, x0
    ldr x0, =EL1_TOP
    msr sp_el1,x0
    ldr x0, =0x80023559  // 39-bit IPA, level 1, inner-shareable WB, 40-bit PA
    msr vtcr_el2, x0
    ldr x0, =S2_L1
    msr vttbr_el2, x0
    ldr x0, =0x80000039  // EL1 AArch64, AMO/IMO/FMO, VM
    msr hcr_el2, x0
    isb
    mov x0, #0xff
    msr mair_el1, x0
    ldr x0, =0x2b5103510 // 48-bit VA on both halves, both 4 KiB
    msr tcr_el1, x0
    ldr x0, =LOW_L0
    msr ttbr0_el1, x0
    ldr x0, =HIGH_L0
    msr ttbr1_el1, x0
    dsb sy
    isb
    tlbi vmalls12e1is
    dsb sy
    isb
    ldr x0, =0x30d01805
    msr sctlr_el1, x0
    mov x0, #0x3c5
    msr spsr_el2, x0
    adr x0, guest
    msr elr_el2, x0
    isb
    eret
fail:
    mov x0, #1
    ret
lower_sync:
    // Test guest treats x0..x17 and LR as volatile across each event.
    bl handle
    cbnz x0, finish
    eret
unexpected:
    ldr x0, =REPORT
    mrs x1, esr_el2
    mrs x2, elr_el2
    stp x1, x2, [x0,#64]
    mov x0, #2
finish:
    mov x9, x0
    dsb sy
    tlbi vmalls12e1is
    dsb sy
    isb
    popsys sp_el1, tpidr_el1
    popsys ttbr0_el1, ttbr1_el1
    popsys tcr_el1, mair_el1
    popsys esr_el1, far_el1
    popsys elr_el1, spsr_el1
    popsys vbar_el1, sctlr_el1
    popsys esr_el2, far_el2
    popsys vtcr_el2, vttbr_el2
    popsys elr_el2, spsr_el2
    popsys vbar_el2, hcr_el2
    isb
    ldp x0, x30, [sp],#16
    msr daif, x0
    cmp x9, #0x55
    csel x0, xzr, x9, eq
    ret
.macro sample id
    ldr x5, =ALIAS
    ldr x0, [x5]
    ldr x1, [x5,#4096]
    ldr x2, [x5,#8192]
    ldr x3, [x5,#12288]
    mrs x4, CurrentEL
    hvc #\id
.endm
guest:
    sample 0x11
    ldr x1, =(PAGE_B | PTE_ATTR)
    ldr x2, =G_SLOT
.global update_pte
update_pte:
    str x1, [x2]
    dsb sy
    isb
    sample 0x12
    // The following six instructions must take an EL1 undefined trap on A53.
    // Verify both the previous value and new memory, including a failed CAS.
    ldr x8, =ATOM
    mov x0, #1
    mov x1, #3
    stp x0,x1,[x8]
    .arch_extension lse
    ldaddal x1,x2,[x8]
    cmp x2,#1
    b.ne bad_atomic
    mov x0,#4
    mov x1,#7
    casal x0,x1,[x8]
    cmp x0,#4
    b.ne bad_atomic
    mov x1,#23
    casal x0,x1,[x8]
    cmp x0,#7
    b.ne bad_atomic
    mov x0,#8
    swpal w0,w1,[x8]
    cmp w1,#7
    b.ne bad_atomic
    mov x0,#2
    ldaddalb w0,w1,[x8]
    cmp w1,#8
    b.ne bad_atomic
    mov x0,#10
    mov x1,#3
    mov x2,#0x51
    mov x3,#0x52
    caspal x0,x1,x2,x3,[x8]
    cmp x0,#10
    b.ne bad_atomic
    cmp x1,#3
    b.ne bad_atomic
    ldp x0,x1,[x8]
    ldr x2,[x8,#16]
    hvc #0x13
bad_atomic:
    hvc #0xff
    .arch armv8-a
guest_sync:
    sub sp, sp, #160
    stp x0,x1,[sp]
    stp x2,x3,[sp,#16]
    stp x4,x5,[sp,#32]
    stp x6,x7,[sp,#48]
    stp x8,x9,[sp,#64]
    stp x10,x11,[sp,#80]
    stp x12,x13,[sp,#96]
    stp x14,x15,[sp,#112]
    stp x16,x17,[sp,#128]
    stp x18,x30,[sp,#144]
    mrs x1, esr_el1
    lsr w1,w1,#26
    cbnz w1,guest_error
    mrs x1, elr_el1
    mov x0,sp
    bl emulate
    cbz w0,guest_error
    mrs x1,elr_el1
    add x1,x1,#4
    msr elr_el1,x1
    ldp x0,x1,[sp]
    ldp x2,x3,[sp,#16]
    ldp x4,x5,[sp,#32]
    ldp x6,x7,[sp,#48]
    ldp x8,x9,[sp,#64]
    ldp x10,x11,[sp,#80]
    ldp x12,x13,[sp,#96]
    ldp x14,x15,[sp,#112]
    ldp x16,x17,[sp,#128]
    ldp x18,x30,[sp,#144]
    add sp,sp,#160
    eret
guest_error:
    mrs x0, esr_el1
    mrs x1, far_el1
    mrs x2, elr_el1
    hvc #0xee
.ltorg
.balign 2048, 0
vectors:
.rept 8
    b unexpected
    .space 124
.endr
    b lower_sync
    .space 124
.rept 7
    b unexpected
    .space 124
.endr
guest_vectors:
.rept 4
    b guest_error
    .space 124
.endr
    b guest_sync
    .space 124
.rept 11
    b guest_error
    .space 124
.endr
