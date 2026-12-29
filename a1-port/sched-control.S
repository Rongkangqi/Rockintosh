// SPDX-License-Identifier: MIT
// Synthetic EL1 trace. Only for the QEMU virt loader, never a board payload.
.section .text
.global _start
_start:
    msr daifset,#15
    mrs x0, CurrentEL
    cmp x0,#8
    b.ne stop
    mov x0,#0x80000000
    msr hcr_el2,x0
    mov x0,#0x3c5
    msr spsr_el2,x0
    adr x0,lower
    msr elr_el2,x0
    eret
lower:
    mov x9,#11
    mov x10,#22
    msr tpidr_el1,x9
    isb
    bl search
#ifdef A1_WAIT
    mov x0,#0
    bl lookup
    msr tpidr_el1,x10
    isb
    mov x0,#2
    bl lookup
    mov x0,#17
    mov x1,#41
    bl lock_sleep
prior_resume:
    mov x0,#31
    bl service_stub
    mov x1,#-1
    bl match_stub
    bl ref
    msr tpidr_el1,x9
    isb
    b after_peer
prior_set:
    msr tpidr_el1,x9
    isb
#endif
    bl attributes
    bl update
    bl get
#ifdef A1_ORIGIN
    mov x0,#17
    mov x1,#41
    bl wake
    mov x0,#41
    bl primitive
#ifdef A1_WAIT
    msr tpidr_el1,x10
    isb
    br x15
after_peer:
#endif
    mov x0,#17
#endif
    mov x1,#41
    bl lock_sleep
    bl ref
    msr tpidr_el1,x10
    isb
    bl ref
    bl update
    msr tpidr_el1,x9
    isb
#ifdef A1_ORIGIN
    mov x0,#18
    mov x1,#44
    bl wake
    mov x0,#44
    bl primitive
    mov x0,#19
#endif
    mov x1,#42
    bl lock_sleep
    bl ref
stop:
    wfi
    b stop
.org 0x1000
search: ret
.org 0x1010
attributes: b attr_inner
.org 0x1050
update: ret
.org 0x1060
ref: ret
.org 0x1080
get: ret
#ifdef A1_WAIT
.org 0x10c0
lookup: ret
#endif
.org 0x11a0
waitcall: ret
.org 0x1220
mutex: ret
.org 0x1260
lock_sleep: b sleep_inner
#ifdef A1_WAIT
.org 0x1360
match_stub: ret
#endif
.org 0x13b0
wake: ret
.org 0x13c0
primitive: ret
#ifdef A1_WAIT
.org 0x1400
service_stub:
    mov x0,#91
    ret
#endif
.org 0x2000
attr_inner:
    mov x12,x30
    bl ref
    msr tpidr_el1,x10
    isb
    bl ref
    msr tpidr_el1,x9
    isb
    ret x12
sleep_inner:
#ifdef A1_WAIT
    mrs x14,tpidr_el1
    cmp x14,x10
    b.ne normal_sleep
    mov x15,x30
    b prior_set
normal_sleep:
#endif
    mov x12,x30
    mov x2,x1
    bl mutex
    mov x0,x1
    bl waitcall
    msr tpidr_el1,x10
    isb
    mov x1,#41
    bl wake
    mov x0,#41
    bl primitive
    cmp x2,#42
    b.eq other_only
    msr tpidr_el1,x9
    isb
    ret x12
other_only:
    // The second sleep returns on the wrong tag and never matches.
    ret x12
