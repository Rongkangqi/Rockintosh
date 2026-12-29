// SPDX-License-Identifier: MIT
// Self-contained EL1 control. No Apple image or QEMU add-on required.
.text
.global _start
_start:
    mrs x21,CurrentEL
    cmp x21,#4
    b.ne fail
    mrs x21,mpidr_el1
    tst x21,#255
    b.ne fail
    mov x1,#0x08000000
    ldr w2,[x1]
    orr w2,w2,#2
    str w2,[x1]
    dsb sy
    mov x4,xzr
    bl setup_gic
    mov x20,#4
    bl launch
    cmn x0,#2
    b.ne fail
    mov x20,#1
    ldr x0,=0xc4000003
    mov x1,x20
    mov x2,#0
    hvc #0
    cmn x0,#9
    b.ne fail
loop:
    bl launch
    cbnz x0,fail
    adr x21,status
    add x21,x21,x20,lsl #6
    mrs x22,cntpct_el0
    mrs x23,cntfrq_el0
    add x22,x22,x23,lsl #1
1:  ldar x24,[x21]
    cmp x24,x20
    b.eq 2f
    mrs x25,cntpct_el0
    cmp x25,x22
    b.hs fail
    b 1b
2:  bl launch
    cmn x0,#4
    b.ne fail
    // Send SGI 1 to the selected secondary. Require its SGI 2 response.
    mov x18,xzr
    mov x1,#1
    lsl x1,x1,x20
    orr x1,x1,#0x1000000
    dsb sy
    msr S3_0_C12_C11_5,x1
    isb
3:  cmp x18,#2
    b.eq 4f
    mrs x25,cntpct_el0
    cmp x25,x22
    b.hs fail
    b 3b
4:
    add x20,x20,#1
    cmp x20,#4
    b.lo loop
    adr x0,pass
    b puts
fail:
    adr x0,bad
puts:
    mov x1,#0x09000000
1:  ldrb w2,[x0],#1
    cbz w2,idle
    str w2,[x1]
    b 1b
idle:
    wfi
    b idle
launch:
    ldr x0,=0xc4000003
    mov x1,x20
    adr x2,worker
    add x3,x20,#0x735
    hvc #0
    ret
worker:
    mrs x4,CurrentEL
    cmp x4,#4
    b.ne idle
    mrs x4,mpidr_el1
    and x4,x4,#255
    sub x5,x0,#0x735
    cmp x4,x5
    b.ne idle
    cmp x4,#4
    b.hs idle
    mrs x5,cntfrq_el0
    ldr x6,=62500000
    cmp x5,x6
    b.ne idle
    bl setup_gic
    adr x5,status
    add x5,x5,x4,lsl #6
    stlr x4,[x5]
1:  cmp x18,#1
    b.ne 1b
    mov x1,#0x2000000
    orr x1,x1,#1
    dsb sy
    msr S3_0_C12_C11_5,x1
    isb
    b idle
setup_gic:
    adr x0,vectors
    msr vbar_el1,x0
    mov x0,#0x080a0000
    add x0,x0,x4,lsl #17
    str wzr,[x0,#0x14]
    dsb sy
1:  ldr w1,[x0,#0x14]
    tbnz w1,#2,1b
    add x0,x0,#0x10000
    mov w1,#6
    str w1,[x0,#0x80]
    str w1,[x0,#0x100]
    mov w1,#0x8000
    movk w1,#0x0080,lsl #16
    str w1,[x0,#0x400]
    dsb sy
    mov x1,#255
    msr S3_0_C4_C6_0,x1
    mov x1,#1
    msr S3_0_C12_C12_7,x1
    isb
    mov x18,xzr
    msr daifclr,#2
    ret
pass: .asciz "A1SMP el1=4 context=3 timer=3 invalid=2 duplicate=3 sgi=6 pass\n"
bad: .asciz "A1SMP fail\n"
.ltorg
.balign 64
status: .space 256
.balign 2048
vectors:
.rept 5
    b fail
    .space 124
.endr
    // EL1h IRQ vector. x9 and x18 are reserved for the interrupt handler.
    mrs x9,S3_0_C12_C12_0
    cmp x9,#1
    b.lo fail
    cmp x9,#2
    b.hi fail
    msr S3_0_C12_C12_1,x9
    isb
    mov x18,x9
    eret
    .space 92
.rept 10
    b fail
    .space 124
.endr
