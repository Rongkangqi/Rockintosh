// SPDX-License-Identifier: MIT
// Independent 16 KiB translation and protection control. QEMU virt only.
.text
.global _start
_start:
    msr daifset,#15
    mrs x0,CurrentEL
    cmp x0,#8
    b.ne halt
    mov x0,#0x80000000
    msr hcr_el2,x0
    ldr x0,=0x30d00800
    msr sctlr_el1,x0
    adr x0,vectors
    msr vbar_el1,x0
    adr x0,lower
    msr elr_el2,x0
    mov x0,#0x3c5
    msr spsr_el2,x0
    eret
lower:
    mov x0,#0x40600000
    mov sp,x0
    bl prepare_pages
halt:
    wfi
    b halt

.global start_space
start_space:
    // x0 is the root plus its ASID, x1 the run count, x2 the workload ID.
    mov x28,x3
    msr ttbr0_el1,x0
    isb
    mov x0,#0x40600000
    mov sp,x0
    msr tpidr_el0,x2
    mov x21,x1
    ldr x0,=0x100040000
    msr sp_el0,x0
    ldr x0,=0x100000000
    msr elr_el1,x0
    mov x0,#0x3c0
    msr spsr_el1,x0
    eret
.ltorg

.balign 2048
vectors:
    .rept 8
    b halt
    .balign 128
    .endr
    b user_sync
    .balign 128
    .rept 7
    b halt
    .balign 128
    .endr
user_sync:
    // User state that must survive a fault is kept in x19-x28 (callee saved).
    mrs x0,esr_el1
    mrs x1,far_el1
    mrs x2,elr_el1
    mov x3,x30
    mov x4,x19
    mov x5,x25
    mov x6,x24
    bl page_trap
    msr elr_el1,x0
    mov x27,#1
    eret

.balign 16384
.global user_blob
user_blob:
    mrs x26,tpidr_el0
    lsl x26,x26,#32
    cbz x28,first_stack
    ldur x0,[sp,#-16]
    cmp x0,x26
    b.ne bad
first_stack:
    str x26,[sp,#-16]!
    ldr x20,=0x100004000
    mov x24,#0
next_group:
    ldr x19,[x20]
    ldp w22,w23,[x20,#8]
    add x20,x20,#16
    mov x27,#0
    cmp w23,#3
    b.eq nx
    mov x25,#2
    str xzr,[x19,#16]          // denied on RX or R
    cbz x27,bad
    cmp w23,#5
    b.eq each
nx:
    mov x27,#0
    mov x25,#3
    blr x19                     // denied on RW or R
    cbz x27,bad
each:
    add x26,x26,#1
    ldr x0,[x19,#8]
    cmp x0,x26
    b.ne bad
    ldr x0,[x19,#16376]
    mvn x0,x0
    cmp x0,x26
    b.ne bad
    cmp w23,#5
    b.ne data_page
    blr x19                     // each RX page contains our tiny return stub
    cmp w0,#42
    b.ne bad
    b counted
data_page:
    cmp w23,#3
    b.ne counted
    add x1,x19,#16
    .arch_extension lse
    // First visit stores a distinct page cookie. Re-entry validates it
    // after the other ASIDs have modified their own copies of the same VA.
    cmp x28,#0
    csel x2,x26,x28,eq
    csel x5,xzr,x26,eq
    ldaddal x2,x3,[x1]
    cmp x3,x5
    b.ne bad
    ldar x4,[x1]
    add x5,x26,x28
    cmp x4,x5
    b.ne bad
counted:
    add x24,x24,#1
    add x19,x19,#4,lsl #12
    subs w22,w22,#1
    b.ne each
    mov x25,#1
    mov x27,#0
    ldr x0,[x19]                // one absent leaf after each group
    cbz x27,bad
    subs x21,x21,#1
    b.ne next_group
    ldr x0,[sp],#16
    sub x1,x26,x24
    cmp x1,x0
    b.ne bad
    mov x25,#4
    svc #0
bad:
    svc #1
    b bad
.ltorg

.balign 16384
.global test_stub
test_stub:
    mov w0,#42
    ret
