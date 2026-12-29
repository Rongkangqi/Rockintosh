// SPDX-License-Identifier: MIT
// EL2h, U-Boot go ABI. Keep U-Boot's EL2 stage 1 while running this monitor.
#include "a1vm.h"
.section .text.start,"ax"
.global _start
_start:
    mrs x0,CurrentEL
    cmp x0,#8
    b.ne reject
    mrs x0,SPSel
    cbz x0,reject
    mrs x0,sctlr_el2
    tbz x0,#0,reject
    tbz x0,#2,reject
    adr x0,_start
    mov x1,#MONITOR
    cmp x0,x1
    b.ne reject
    mrs x0,daif
    msr daifset,#15
    stp x0,x30,[sp,#-16]!
.macro pushsys a,b
    mrs x0,\a
    mrs x1,\b
    stp x0,x1,[sp,#-16]!
.endm
.macro popsys a,b
    ldp x0,x1,[sp],#16
    msr \a,x0
    msr \b,x1
.endm
    stp x18,x19,[sp,#-16]!
    stp x20,x21,[sp,#-16]!
    stp x22,x23,[sp,#-16]!
    stp x24,x25,[sp,#-16]!
    stp x26,x27,[sp,#-16]!
    stp x28,x29,[sp,#-16]!
    pushsys vbar_el2,hcr_el2
    pushsys elr_el2,spsr_el2
    pushsys vtcr_el2,vttbr_el2
    pushsys esr_el2,far_el2
    pushsys vbar_el1,sctlr_el1
    pushsys elr_el1,spsr_el1
    pushsys esr_el1,far_el1
    pushsys tcr_el1,mair_el1
    pushsys ttbr0_el1,ttbr1_el1
    pushsys sp_el1,contextidr_el1
    pushsys par_el1,tpidr_el1
#if defined(A1_USER) || defined(A1_BOOT)
    pushsys sp_el0,tpidr_el0
#endif
#ifdef A1_BOOT
    pushsys cpacr_el1,tpidrro_el0
    pushsys cntkctl_el1,mdcr_el2
    pushsys cntv_ctl_el0,cntv_cval_el0
    pushsys cnthctl_el2,cntvoff_el2
    pushsys vpidr_el2,vmpidr_el2
    pushsys amair_el1,cptr_el2
#endif
    adr x0,bss_start
    adr x1,bss_end
1:  cmp x0,x1
    b.hs 2f
    stp xzr,xzr,[x0],#16
    b 1b
2:  ldr x0,=RESULTS
    mov x1,#16
3:  stp xzr,xzr,[x0],#16
    subs x1,x1,#1
    b.ne 3b
    mov x1,sp
    stur x1,[x0,#-8]
    adr x0,vectors
    msr vbar_el2,x0
    isb
    bl prepare_guest
    ldr x0,=0x80023559
    msr vtcr_el2,x0
    ldr x0,=S2_L1_PA
    msr vttbr_el2,x0
#ifdef A1_BOOT
    msr sp_el0,xzr
    msr sp_el1,xzr
    msr esr_el1,xzr
    msr far_el1,xzr
    msr elr_el1,xzr
    msr spsr_el1,xzr
    msr tpidr_el0,xzr
    msr tpidr_el1,xzr
    msr tpidrro_el0,xzr
    msr cntvoff_el2,xzr
    msr cntkctl_el1,xzr
    msr ttbr0_el1,xzr
    msr ttbr1_el1,xzr
    msr mair_el1,xzr
    msr tcr_el1,xzr
    mrs x0,midr_el1
    msr vpidr_el2,x0
    mrs x0,mpidr_el1
    msr vmpidr_el2,x0
    mov x0,#3
    msr cnthctl_el2,x0
    mov x0,#0
#else
    ldr x0,=GUEST_CODE+0x800
#endif
    msr vbar_el1,x0
    ldr x0,=0x30d00800
    msr sctlr_el1,x0
    // RW, TRVM, TVM, TTLB, TID3, DC, AMO/IMO/FMO and VM.
#ifdef A1_BOOT
    // Also intercept SMC, WFE and WFI. No forwarding into board firmware.
    ldr x0,=0xc60c7039
#else
    ldr x0,=0xc6041039
#endif
    msr hcr_el2,x0
    dsb sy
    isb
    tlbi vmalls12e1is
    dsb sy
    isb
    mov x0,#0x3c5
    msr spsr_el2,x0
#ifdef A1_BOOT
    ldr x0,=XNU_ENTRY
    msr elr_el2,x0
    bl arm_deadline
    ldr x0,=XNU_ARGS
    .irp r,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30
    mov x\r,xzr
    .endr
#else
    ldr x0,=GUEST_CODE
    msr elr_el2,x0
#endif
    isb
    eret
reject:
    mov x0,#1
    ret
lower_sync:
    sub sp,sp,#272
    stp x0,x1,[sp,#0]
    stp x2,x3,[sp,#16]
    stp x4,x5,[sp,#32]
    stp x6,x7,[sp,#48]
    stp x8,x9,[sp,#64]
    stp x10,x11,[sp,#80]
    stp x12,x13,[sp,#96]
    stp x14,x15,[sp,#112]
    stp x16,x17,[sp,#128]
    stp x18,x19,[sp,#144]
    stp x20,x21,[sp,#160]
    stp x22,x23,[sp,#176]
    stp x24,x25,[sp,#192]
    stp x26,x27,[sp,#208]
    stp x28,x29,[sp,#224]
    mrs x0,elr_el2
    mrs x1,spsr_el2
    stp x30,x0,[sp,#240]
    str x1,[sp,#256]
    mov x0,sp
    bl vm_trap
trap_return:
    cbnz x0,finish
    ldp x30,x0,[sp,#240]
    ldr x1,[sp,#256]
    msr elr_el2,x0
    msr spsr_el2,x1
    ldp x28,x29,[sp,#224]
    ldp x26,x27,[sp,#208]
    ldp x24,x25,[sp,#192]
    ldp x22,x23,[sp,#176]
    ldp x20,x21,[sp,#160]
    ldp x18,x19,[sp,#144]
    ldp x16,x17,[sp,#128]
    ldp x14,x15,[sp,#112]
    ldp x12,x13,[sp,#96]
    ldp x10,x11,[sp,#80]
    ldp x8,x9,[sp,#64]
    ldp x6,x7,[sp,#48]
    ldp x4,x5,[sp,#32]
    ldp x2,x3,[sp,#16]
    ldp x0,x1,[sp,#0]
    add sp,sp,#272
    eret
#if defined(A1_IRQ) || defined(A1_BOOT)
lower_irq:
    // The C handler uses the general-purpose register ABI only.
    sub sp,sp,#272
    stp x0,x1,[sp,#0]
    stp x2,x3,[sp,#16]
    stp x4,x5,[sp,#32]
    stp x6,x7,[sp,#48]
    stp x8,x9,[sp,#64]
    stp x10,x11,[sp,#80]
    stp x12,x13,[sp,#96]
    stp x14,x15,[sp,#112]
    stp x16,x17,[sp,#128]
    stp x18,x19,[sp,#144]
    stp x20,x21,[sp,#160]
    stp x22,x23,[sp,#176]
    stp x24,x25,[sp,#192]
    stp x26,x27,[sp,#208]
    stp x28,x29,[sp,#224]
    mrs x0,elr_el2
    mrs x1,spsr_el2
    stp x30,x0,[sp,#240]
    str x1,[sp,#256]
#ifdef A1_BOOT
    mov x0,sp
#endif
    bl irq_forward
    b trap_return
#endif
unexpected:
    ldr x0,=RESULTS
    mrs x1,esr_el2
    mrs x2,elr_el2
    stp x1,x2,[x0,#16]
    mrs x1,far_el2
    str x1,[x0,#32]
.global a1_stop
a1_stop:
    mov x0,#0x7f
finish:
#if defined(A1_IRQ) || defined(A1_BOOT)
    ldr x1,=RESULTS
    ldr x1,[x1,#248]
    mov sp,x1
    bl irq_cleanup
#endif
    mov x9,x0
    ldr x0,=RESULTS
    str x9,[x0,#8]
    ldr x1,[x0,#248]
    mov sp,x1
    dsb sy
    tlbi vmalls12e1is
    dsb sy
    isb
#ifdef A1_BOOT
    popsys amair_el1,cptr_el2
    popsys vpidr_el2,vmpidr_el2
    popsys cnthctl_el2,cntvoff_el2
    popsys cntv_ctl_el0,cntv_cval_el0
    popsys cntkctl_el1,mdcr_el2
    popsys cpacr_el1,tpidrro_el0
#endif
#if defined(A1_USER) || defined(A1_BOOT)
    popsys sp_el0,tpidr_el0
#endif
    popsys par_el1,tpidr_el1
    popsys sp_el1,contextidr_el1
    popsys ttbr0_el1,ttbr1_el1
    popsys tcr_el1,mair_el1
    popsys esr_el1,far_el1
    popsys elr_el1,spsr_el1
    popsys vbar_el1,sctlr_el1
    popsys esr_el2,far_el2
    popsys vtcr_el2,vttbr_el2
    popsys elr_el2,spsr_el2
    popsys vbar_el2,hcr_el2
    isb
    ldp x28,x29,[sp],#16
    ldp x26,x27,[sp],#16
    ldp x24,x25,[sp],#16
    ldp x22,x23,[sp],#16
    ldp x20,x21,[sp],#16
    ldp x18,x19,[sp],#16
    ldp x0,x30,[sp],#16
    msr daif,x0
    cmp x9,#0x55
    csel x0,xzr,x9,eq
    ret
.ltorg
.balign 2048,0
vectors:
.rept 8
    b unexpected
    .space 124
.endr
    b lower_sync
    .space 124
#if defined(A1_IRQ) || defined(A1_BOOT)
    b lower_irq
#else
    b unexpected
#endif
    .space 124
.rept 6
    b unexpected
    .space 124
.endr
#ifdef A1_USER
.section .rodata,"a"
.balign 8
.global macho_start,macho_end
macho_start:
    .incbin "build/user.macho"
macho_end:
#endif
