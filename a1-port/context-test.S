// SPDX-License-Identifier: MIT
// EL1 and EL0 positive interoperability checks on our own pointers.
// No source image, secrets, signed pointer values or addresses are printed.
.macro ctx_call id
    mov x0,#0xc1000000
    add x0,x0,#\id
    hvc #0
    cbnz x0,ctx_fail
.endm
.macro ctx_verify op,reg
    \op \reg,x10
    cmp \reg,x9
    b.ne ctx_fail
.endm
ctx_begin:
    adr x0,ctx_vectors
    msr vbar_el1,x0
    isb
    ctx_call 0
    mrs x1,sctlr_el1
    ldr x2,=0xc8002000
    orr x1,x1,x2
    msr sctlr_el1,x1
    isb
    mrs x1,sctlr_el1
    and x1,x1,x2
    cmp x1,x2
    b.ne ctx_fail
    adr x9,ctx_user
    mov x10,#512
    mov x11,x9
    pacia x11,x10
    mov x1,#31
    ctx_call 3
    mov x12,x9
    mov x13,x9
    pacib x12,x10
    pacdb x13,x10
    mov x1,#32
    ctx_call 3
    mov x14,x9
    pacib x14,x10
    mov x1,#31
    ctx_call 3
    ctx_verify autib,x12
    ctx_verify autdb,x13
    mov x1,#32
    ctx_call 3
    ctx_verify autib,x14
    mov x1,#41
    ctx_call 4
    mov x1,#1
    mov x2,#41
    ctx_call 5
    mov x15,x9
    mov x16,x9
    pacia x15,x10
    pacda x16,x10
    mov x1,xzr
    mov x2,xzr
    ctx_call 5
    mov x1,#42
    ctx_call 4
    mov x1,#41
    ctx_call 4
    msr elr_el1,x9
    mov x0,#0x3c0
    msr spsr_el1,x0
    eret
ctx_user:
    autia x15,x10
    autda x16,x10
    mov x17,x9
    pacia x17,x10
    svc #0
    b .
ctx_back:
    mrs x0,esr_el1
    lsr x0,x0,#26
    cmp x0,#0x15
    b.ne ctx_fail
    cmp x15,x9
    b.ne ctx_fail
    cmp x16,x9
    b.ne ctx_fail
    ctx_verify autia,x11
    mov x1,#1
    mov x2,#41
    ctx_call 5
    ctx_verify autia,x17
    mov x1,xzr
    mov x2,xzr
    ctx_call 5
    adr x0,ctx_ok
    b ctx_report
ctx_fail:
    adr x0,ctx_bad
ctx_report:
    bl puts
    mov x0,#0x84000000
    add x0,x0,#8
    hvc #0
    b halt
ctx_ok: .asciz "[A1CTX] B restore, EL1 restore, EL0 SVC and user A round trip OK\r\n"
ctx_bad: .asciz "[A1CTX] FAIL\r\n"
.ltorg
.balign 2048
ctx_vectors:
.rept 8
    b ctx_fail
    .space 124
.endr
    b ctx_back
    .space 124
.rept 7
    b ctx_fail
    .space 124
.endr
