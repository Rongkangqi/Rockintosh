// SPDX-License-Identifier: MIT
// EL2 probe for the dedicated single-vCPU QEMU virt test machine only.
// Preserve SCTLR_EL1, vary only CP15BEN and ITD, never enter an OS.
.text
.global _start
_start:
    mov x20,#0x09000000
    mrs x0,CurrentEL
    cmp x0,#8
    b.ne failed
    mrs x19,sctlr_el1
    mrs x21,id_aa64pfr0_el1
    adr x0,ident
    bl puts
    mov x22,#3
1:  and x0,x21,#15
    bl digit
    lsr x21,x21,#4
    subs x22,x22,#1
    b.ne 1b
    adr x0,values
    bl puts
    mov x23,#0xa0
    bic x24,x19,x23
    mov x22,#0
2:  and x0,x22,#1
    orr x0,x24,x0,lsl #5
    and x1,x22,#2
    orr x0,x0,x1,lsl #6
    msr sctlr_el1,x0
    isb
    mrs x1,sctlr_el1
    bic x2,x1,x23
    cmp x2,x24
    b.ne restore_fail
    ubfx x0,x1,#5,#1
    ubfx x2,x1,#7,#1
    orr x0,x0,x2,lsl #1
    bl digit
    add x22,x22,#1
    cmp x22,#4
    b.lo 2b
    msr sctlr_el1,x19
    isb
    mrs x0,sctlr_el1
    cmp x0,x19
    b.ne failed
    adr x0,done
    b finish
restore_fail:
    msr sctlr_el1,x19
    isb
failed:
    adr x0,bad
finish:
    bl puts
    movz x0,#8
    movk x0,#0x8400,lsl #16
    smc #0
3:  wfi
    b 3b
digit:
    add x0,x0,#48
    str w0,[x20]
    ret
puts:
    ldrb w1,[x0],#1
    cbz w1,4f
    str w1,[x20]
    b puts
4:  ret
ident: .asciz "A1SCTLR el012="
values: .asciz " cases="
done: .asciz " other=same restored=yes\r\n"
bad: .asciz " FAIL\r\n"
