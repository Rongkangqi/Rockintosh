// SPDX-License-Identifier: MIT
// QEMU virt: PSCI CPU_ON via HVC (EL1) and SMC (EL2). One start per CPU.
// Stack, entry and context are distinct for each non-boot Aff0 in cluster 0.
.balign 4
smp_on:
    cbz x1,smp_already
    cmp x1,#A1_CPUS
    b.hs smp_invalid
    tst x2,#3
    b.ne smp_bad_pc
    ldr x4,=GUEST_BASE
    cmp x2,x4
    b.lo smp_bad_pc
    ldr x4,=GUEST_END
    cmp x2,x4
    b.hs smp_bad_pc
    adr x5,smp_slots
    add x5,x5,x1,lsl #6
1:  ldaxr x6,[x5]
    cbnz x6,smp_busy
    mov x6,#1
    stxr w7,x6,[x5]
    cbnz w7,1b
    stp x2,x3,[x5,#16]
    mov x6,#2
    stlr x6,[x5]
    dsb sy
    adr x2,_start
    mov x3,xzr
    smc #0
    b smp_result
smp_busy:
    clrex
smp_already:
    mov x0,#-4
    b smp_result
smp_invalid:
    mov x0,#-2
    b smp_result
smp_bad_pc:
    mov x0,#-9
    b smp_result

secondary:
    adr x1,smp_slots
    add x1,x1,x0,lsl #6
    ldar x2,[x1]
    cmp x2,#2
    b.ne halt
    ldp x2,x3,[x1,#16]
    msr elr_el2,x2
    mov x1,#0x3c5
    msr spsr_el2,x1
    mov x0,x3
    .irp r,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30
    mov x\r,xzr
    .endr
    isb
    eret
.balign 64
smp_slots: .space 64*A1_CPUS
