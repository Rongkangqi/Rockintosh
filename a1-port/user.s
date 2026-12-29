// SPDX-License-Identifier: MIT
// A freestanding ARM64 Mach-O test for our small EL1 harness. No libraries.
// SVC 0x80 / x16=4 and 1 use the write/exit register convention only.
.text
.p2align 2
.globl _start
_start:
    mov x8,#0x30000000
    mov x9,#0x123
    str x9,[sp,#-16]!
    ldr x0,[sp],#16
    cmp x0,x9
    b.ne fail
    mov x0,#1
    adr x1,msg
    mov x2,#24
    mov x16,#4
    svc #0x80
    cmp x0,#24
    b.ne fail
    // The harness acknowledges only these three deliberate protection tests.
    mov x10,#0
    mov x9,#0x6000000
    movk x9,#0xfe00,lsl #32
    movk x9,#0xffff,lsl #48
    ldr x11,[x9]
    cmp x10,#1
    b.ne fail
    mov x9,#0x100000000
    str xzr,[x9]
    cmp x10,#2
    b.ne fail
    blr x8
    cmp x10,#3
    b.ne fail
    // LSE is absent on the real A53. Expect 64 undefined instructions plus
    // two scalar CAS attempts (including mismatch) and one paired CAS.
    mov x1,#1
    mov x3,#0
    stp xzr,xzr,[x8]
loop:
    ldaddal x1,x2,[x8]
    cmp x2,x3
    b.ne fail
    add x3,x3,#1
    cmp x3,#64
    b.lo loop
    mov x0,#63
    mov x1,#65
    casal x0,x1,[x8]
    cmp x0,#64
    b.ne fail
    casal x0,x1,[x8]
    cmp x0,#64
    b.ne fail
    mov x0,#65
    mov x1,#0
    mov x2,#0x135
    mov x3,#0x246
    caspal x0,x1,x2,x3,[x8]
    cmp x0,#65
    b.ne fail
    cbnz x1,fail
    ldp x0,x1,[x8]
    cmp x0,x2
    b.ne fail
    cmp x1,x3
    b.ne fail
    mov x0,#0
    b exit
fail:
    mov x0,#1
exit:
    mov x16,#1
    svc #0x80
    brk #0
msg:
    .ascii "[EL0] Mach-O on RK3576\r\n"
end_msg:
.if (end_msg-msg) != 24
.error "test message length"
.endif
