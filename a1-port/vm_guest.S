// SPDX-License-Identifier: MIT
// Runs at EL1 with its own 16 KiB page tables, direct serial access forbidden.
// Copied into the same physical window planned for the kernel.
#include "a1vm.h"
.section .guest,"ax"
.global start_guest, guest_vectors
.balign 64
start_guest:
    mov x14,#1
    mov x15,#0
    mrs x0,CurrentEL
    cmp x0,#4
    b.ne failed
    mrs x0,id_aa64mmfr0_el1
    ubfx x0,x0,#20,#4
    cmp x0,#1
    b.ne failed
    mov x0,#0xff
    msr mair_el1,x0
    ldr x0,=TCR16
    msr tcr_el1,x0
    isb
    mrs x1,tcr_el1
    cmp x0,x1
    b.ne failed
    // 8-bit ASIDs occupy TTBR0_EL1[55:48]. The upper byte is unused.
    ldr x3,=(ROOT_A | (1<<48))
    ldr x4,=(ROOT_B | (2<<48))
    ldr x5,=ROOT_H
    msr ttbr0_el1,x3
    msr ttbr1_el1,x5
    isb
    mov x14,#2
    ldr x0,=0x30d01805
    msr sctlr_el1,x0
    isb
    mrs x0,ttbr1_el1
    cmp x0,x5
    b.ne failed
    ldr x1,=GUEST_VA
    adr x2,high_start
    adr x0,start_guest
    sub x2,x2,x0
    add x1,x1,x2
    br x1
high_start:
    mov x14,#3
    hvc #0x21
    // This L2 slot was initially empty. Install a table above 2 GiB,
    // populate a leaf, then remove it and observe a real EL1 fault.
    ldr x0,=L2_A+8*(EXTRA_VA>>25)
    ldr x1,=TABLE_EXTRA+3
    str x1,[x0]
    ldr x2,=TABLE_EXTRA
    ldr x1,=DATA_B+0xf03
    stlr x1,[x2]
    dsb ishst
    tlbi vmalle1is
    dsb ish
    isb
    mov x6,#EXTRA_VA
    ldr x7,[x6]
    cmp x7,#0xb00
    b.ne failed
    mov x14,#4
    str xzr,[x2]
    dsb ishst
    lsr x8,x6,#12
    tlbi vaae1is,x8
    dsb ish
    isb
    mov x13,#0
expected_fault:
    ldr x7,[x6]
    cmp x13,#1
    b.ne failed
    // Retire the table, recycle it as data and reattach it. The first store
    // needs stage 2 to drop its stale write protection then retry the store.
    mov x14,#5
    str xzr,[x0]
    dsb ish
    tlbi vmalle1is
    dsb ish
    isb
    ldr x1,=DATA_A+0xf03
    str x1,[x2]
    ldr x1,=TABLE_EXTRA+3
    str x1,[x0]
    dsb ish
    isb
    ldr x7,[x6]
    cmp x7,#0xa00
    b.ne failed
    mov x14,#6
    mov x6,#LOW_VA
    ldr x7,=GUEST_DATA
    ldr x8,=L3_H
    ldr x9,=((GUEST_DATA>>12)&0xfffffffffff)
    mov x15,#0
loop:
    // Two different low maps at the same VA; mappings are non-global.
    tst x15,#1
    csel x10,x4,x3,eq
    msr ttbr0_el1,x10
    isb
    mrs x0,ttbr0_el1
    cmp x0,x10
    b.ne failed
    mov x1,#0xa00
    mov x2,#0xb00
    tst x15,#1
    csel x12,x2,x1,eq
    ldr x0,[x6]
    cmp x0,x12
    b.ne failed
    // Change a live kernel mapping using break-before-make.
    str xzr,[x8]
    dsb ishst
    tlbi vaae1is,x9
    dsb ish
    isb
    ldr x1,=DATA_A+0x703
    ldr x2,=DATA_B+0x703
    tst x15,#1
    csel x11,x2,x1,eq
    stlr x11,[x8]
    dsb ish
    isb
    ldr x0,[x7]
    cmp x0,x12
    b.ne failed
    ldr x0,[x7,#4096]
    add x12,x12,#1
    cmp x0,x12
    b.ne failed
    ldr x0,[x7,#8192]
    add x12,x12,#1
    cmp x0,x12
    b.ne failed
    ldr x0,[x7,#12288]
    add x12,x12,#1
    cmp x0,x12
    b.ne failed
    add x15,x15,#1
    cmp x15,#N_ROUNDS
    b.lo loop
    mov x14,#7
    mov x0,x15
    mrs x1,CurrentEL
    hvc #0x23
#ifdef A1_USER
    // The monitor has supplied the checked LC_MAIN virtual entry in x0.
    mov x14,#11
    msr elr_el1,x0
    mov x1,#0x3c0
    msr spsr_el1,x1
    ldr x1,=LOW_VA+0x4000
    msr sp_el0,x1
    isb
    eret
from_el0:
    hvc #0x25
    eret
#endif
#ifdef A1_IRQ
    mov x14,#8
    ldr x19,=UART_PA
    adr x20,reply
1:  ldrb w21,[x20],#1
    cbz w21,2f
    ldr w22,[x19,#20]
    tbz w22,#5,failed
    str w21,[x19]
    b 1b
2:  mov x14,#9
    ldr x19,=GICC_PA
    mov x20,#0
    mov x21,#0
    mov x25,#IRQ_TICKS
    mov x26,#0
    mov x27,#0
    mrs x28,cntvct_el0
    msr daifclr,#2
timer_round:
    add x21,x21,#1
    mrs x22,cntvct_el0
    msr cntv_tval_el0,x25
    mov x23,#1
    msr cntv_ctl_el0,x23
    isb
timer_wait:
    mrs x23,cntvct_el0
    sub x23,x23,x22
    cmp x23,x25,lsl #5
    b.hs failed
    cmp x20,x21
    b.ne timer_wait
    cmp x23,x25
    b.lo timer_wait
    cmp x23,x26
    csel x26,x23,x26,hi
    cmp x20,#IRQ_ROUNDS
    b.lo timer_round
    msr daifset,#2
    mrs x3,cntvct_el0
    sub x3,x3,x28
    mov x0,x20
    mov x1,x27
    mov x2,x26
    mov x14,#10
    hvc #0x24
guest_irq:
    ldr w27,[x19,#12]
    cmp w27,#27
    b.ne bad_vector
    msr cntv_ctl_el0,xzr
    isb
    str w27,[x19,#16]
    dsb sy
    add x20,x20,#1
    eret
reply:
    .asciz "[EL1] UART0 via stage 2\r\n"
    .balign 4
#endif
failed:
    hvc #0xfe
    b failed
guest_sync:
    mrs x16,esr_el1
    mrs x17,far_el1
    mrs x11,elr_el1
    ldr x12,=GUEST_VA+(expected_fault-start_guest)
    cmp x11,x12
    b.ne bad_vector
    cmp x14,#4
    b.ne bad_vector
    hvc #0x22
    mov x13,#1
    add x11,x11,#4
    msr elr_el1,x11
    eret
bad_vector:
    hvc #0xfd
    b bad_vector
.ltorg
.balign 2048,0
guest_vectors:
.rept 4
    b bad_vector
    .space 124
.endr
    b guest_sync
    .space 124
#ifdef A1_IRQ
    b guest_irq
#else
    b bad_vector
#endif
    .space 124
.rept 2
    b bad_vector
    .space 124
.endr
#ifdef A1_USER
    b from_el0
#else
    b bad_vector
#endif
    .space 124
.rept 7
    b bad_vector
    .space 124
.endr
