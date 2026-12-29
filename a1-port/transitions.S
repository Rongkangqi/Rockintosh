// SPDX-License-Identifier: MIT
// Positive control for QEMU exception logging. QEMU virt only. No Apple inputs.
.text
.global _start
_start:
    msr daifset,#15
    mov x0,#0x80000000
    msr hcr_el2,x0
    ldr x0,=0x30d00800
    msr sctlr_el1,x0
    adr x0,vectors
    msr vbar_el1,x0
    adr x0,kernel
    msr elr_el2,x0
    mov x0,#0x3c5
    msr spsr_el2,x0
    eret
kernel:
    adr x0,user
    msr elr_el1,x0
    mov x0,#0x3c0
    msr spsr_el1,x0
    mov x1,#3
    eret
user:
    svc #0
    b user
.align 11
vectors:
    .rept 8
    b halt
    .balign 128
    .endr
    mrs x0,esr_el1
    lsr x0,x0,#26
    cmp x0,#0x15
    b.ne halt
    subs x1,x1,#1
    b.eq halt
    eret
halt:
    wfi
    b halt
