// SPDX-License-Identifier: MIT
// EL2 firmware for the QEMU virt machine only. Not executable on the A1 CPU.
// All cryptographic operations are the emulated CPU's architectural instructions.
#include "a1vm.h"
#ifdef VIRT_MONTEREY
// 21G115 VMApple uses a 64-byte slot. Leave 26B131 unchanged.
#undef XNU_ENTRY
#define XNU_ENTRY 0x6359d488
#define VIRT_SEED_OFFSET 3276
#define VIRT_SEED_BYTES 64
#else
#define VIRT_SEED_OFFSET 5272
#define VIRT_SEED_BYTES 256
#endif
#ifdef VIRT_UPPER
// Relocate the whole one-GiB EL1 region by 3 GiB, in QEMU virt only.
// Keep the EL2 shim, stack, framebuffer and all MMIO at their usual addresses.
#undef GUEST_BASE
#undef GUEST_CODE
#undef XNU_ENTRY
#undef XNU_DT
#undef XNU_ARGS
#define GUEST_BASE 0x122f04000
#define GUEST_CODE 0x123004000
#define XNU_ENTRY  0x125ed0480
#define XNU_DT     0x128000000
#define XNU_ARGS   0x128040000
#endif
#ifndef VIRT_ADT_SIZE
#define VIRT_ADT_SIZE 166428
#endif
.arch armv8.3-a
.text
.global _start
_start:
    msr daifset,#15
    mrs x0,CurrentEL
    cmp x0,#8
    b.ne halt
    msr spsel,#1
    mov x0,#0x40300000
    mov sp,x0
    adr x0,vectors
    msr vbar_el2,x0
    isb
#ifdef A1_CPUS
    mrs x0,mpidr_el1
    and x0,x0,#255
    cbz x0,1f
    cmp x0,#A1_CPUS
    b.hs halt
    mov x1,#0x40300000
    add x1,x1,x0,lsl #16
    mov sp,x1
    b setup_core
1:
#endif
    adr x0,banner
    bl puts
    mrs x0,id_aa64isar0_el1
    bl hex
    mrs x0,id_aa64isar1_el1
    bl hex
    mrs x0,id_aa64mmfr0_el1
    bl hex
    mrs x0,cntfrq_el0
    bl hex
    bl nl
    mrs x0,id_aa64isar0_el1
    ubfx x1,x0,#20,#4
    cmp x1,#2
    b.lo unsupported
    lsr x1,x0,#60
    cbz x1,unsupported
    mrs x0,id_aa64isar1_el1
    ubfx x1,x0,#4,#4
    cbz x1,unsupported
    ubfx x1,x0,#24,#4
    cbz x1,unsupported
    mrs x0,id_aa64mmfr0_el1
    ubfx x1,x0,#20,#4
    cbz x1,unsupported
    ldr x1,=62500000
    mrs x0,cntfrq_el0
    cmp x0,x1
    b.ne unsupported
setup_core:
    mov x0,#15
    msr S3_4_C12_C9_5,x0 // ICC_SRE_EL2
    isb
    mov x0,#1
    msr S3_0_C12_C12_5,x0 // ICC_SRE_EL1
    isb
    // EL1 AArch64, direct architectural authentication, keys managed at EL2.
    // EL1 owns this isolated VM's emulated GICv3 and timer directly.
    // Keep SMC interception. WFI/WFE must wait for the guest's interrupts.
    ldr x0,=0x0000020080080000
    msr hcr_el2,x0
    mrs x0,midr_el1
    msr vpidr_el2,x0
    mrs x0,mpidr_el1
    msr vmpidr_el2,x0
    mov x0,#3
    msr cnthctl_el2,x0
    msr cntvoff_el2,xzr
    msr vbar_el1,xzr
    msr sp_el0,xzr
    msr sp_el1,xzr
    ldr x0,=0x30d00800
    msr sctlr_el1,x0
    msr tpidr_el2,xzr
    isb
#ifdef VIRT_CONTEXT_TEST
    adr x0,ctx_begin
    msr elr_el2,x0
    mov x0,#0x3c5
    msr spsr_el2,x0
    eret
#endif
#ifdef A1_CPUS
    mrs x0,mpidr_el1
    and x0,x0,#255
    cbnz x0,secondary
#ifdef A1_SMP_TEST
    ldr x0,=GUEST_CODE
    msr elr_el2,x0
    mov x0,#0x3c5
    msr spsr_el2,x0
    mov x0,xzr
    eret
#endif
#endif
    ldr x0,=XNU_ARGS
    ldr x1,[x0,#16]
    ldr x2,=GUEST_BASE
    cmp x1,x2
    b.ne no_kernel
    ldr x1,=GUEST_CODE
    ldr w2,[x1]
    ldr w3,=0xfeedfacf
    cmp w2,w3
    b.ne no_kernel
    // Template contains no entropy. Fill /chosen/random-seed in guest RAM
    // exactly once for this launch, without serializing it to a file or log.
    ldr w1,[x0,#0x68]
    ldr w2,=VIRT_ADT_SIZE
    cmp w1,w2
    b.ne no_kernel
    ldr x1,=XNU_DT+VIRT_SEED_OFFSET
    ldur w2,[x1,#-4]
    cmp w2,#VIRT_SEED_BYTES
    b.ne no_kernel
    sub x3,x1,#36
    adr x4,seed_name
    mov x5,#12
1:  ldrb w6,[x3],#1
    ldrb w7,[x4],#1
    cmp w6,w7
    b.ne no_kernel
    subs x5,x5,#1
    b.ne 1b
    mov x2,#(VIRT_SEED_BYTES / 8)
2:  mrs x3,S3_3_C2_C4_0
    b.eq entropy_error
#ifdef VIRT_MONTEREY
    // This ADT property is 4-byte aligned. MMU-off stores must be aligned.
    str w3,[x1],#4
    lsr x3,x3,#32
    str w3,[x1],#4
#else
    str x3,[x1],#8
#endif
    subs x2,x2,#1
    b.ne 2b
    mov x3,xzr
    dsb sy
    adr x0,entry
    bl puts
    mov x0,#0x3c5
    msr spsr_el2,x0
    ldr x0,=XNU_ENTRY
    msr elr_el2,x0
    ldr x0,=XNU_ARGS
    .irp r,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30
    mov x\r,xzr
    .endr
    isb
    eret

.macro fresh reg
    // RNDR draws from QEMU's host entropy source. Fail closed on error.
    mrs x1,S3_3_C2_C4_0
    b.eq entropy_error
    msr \reg,x1
    mov x1,xzr
.endm

lower:
    stp x0,x1,[sp,#-16]!
    stp x2,x3,[sp,#-16]!
    stp x4,x5,[sp,#-16]!
    stp x6,x7,[sp,#-16]!
    stp x8,x30,[sp,#-16]!
    mrs x1,esr_el2
    ldr x2,=0x5a000000
    cmp x1,x2
    b.ne stop
    mrs x2,spsr_el2
    and x2,x2,#0xe
    cmp x2,#4
    b.ne stop
    mov x1,#0xc1000000
    cmp x0,x1
    b.ne check_ids
    mrs x2,tpidr_el2
    cbnz x2,unsupported
    // One CPU, one fresh initial authentication context. Only the dedicated
    // VIRT_CONTEXT machine can bind and switch subsequent contexts.
    fresh apiakeylo_el1
    fresh apiakeyhi_el1
    fresh apibkeylo_el1
    fresh apibkeyhi_el1
    fresh apdakeylo_el1
    fresh apdakeyhi_el1
    fresh apdbkeylo_el1
    fresh apdbkeyhi_el1
    fresh apgakeylo_el1
    fresh apgakeyhi_el1
    isb
    ldr x2,=0xc8002000 // SCTLR_EL2.EnIA, EnIB, EnDA, EnDB
    mrs x1,sctlr_el2
    orr x1,x1,x2
    msr sctlr_el2,x1
    isb
    mrs x1,sctlr_el2
    and x1,x1,x2
    cmp x1,x2
    b.ne unsupported
    // Positive interoperability check of the CPU's authentication instructions.
    adr x2,entry
    mov x3,sp
    mov x4,x2
    pacia x4,x3
    autia x4,x3
    cmp x2,x4
    b.ne unsupported
    pacib x4,x3
    autib x4,x3
    cmp x2,x4
    b.ne unsupported
    pacda x4,x3
    autda x4,x3
    cmp x2,x4
    b.ne unsupported
    pacdb x4,x3
    autdb x4,x3
    cmp x2,x4
    b.ne unsupported
    pacga x4,x2,x3
    mov x4,xzr
    // Public identifiers bound to the one initial context. They are
    // independent of all five keys, never derived from key material.
    mrs x1,S3_3_C2_C4_0
    b.eq entropy_error
    cbz x1,entropy_error
    mrs x2,S3_3_C2_C4_0
    b.eq entropy_error
    cbz x2,entropy_error
    cmp x1,x2
    b.eq entropy_error
    adr x3,initial_ids
    stp x1,x2,[x3]
#ifdef VIRT_CONTEXT
    mov x3,#0x0a120000
    str x1,[x3]
    ldr x4,[x3,#48]
    cmp x4,#1
    b.ne unsupported
    str x2,[x3,#8]
    ldr x4,[x3,#48]
    cmp x4,#1
    b.ne unsupported
#endif
    mov x2,#1
    msr tpidr_el2,x2
    adr x0,initialized
    bl puts
    ldp x8,x30,[sp],#16
    ldp x6,x7,[sp],#16
    ldp x4,x5,[sp],#16
    ldp x2,x3,[sp],#16
    ldp x0,x1,[sp],#16
    mov x0,#0
    eret
check_ids:
#ifdef VIRT_CONTEXT
    sub x2,x0,x1
    cmp x2,#3
    b.lo 6f
    cmp x2,#5
    b.hi 6f
    mrs x4,tpidr_el2
    cmp x4,#1
    b.ne unsupported
    mov x3,#0x0a120000
    ldr x1,[sp,#72]
    cmp x2,#5
    b.eq 4f
    // SET_B_KEYS and SET_EL0_DIVERSIFIER use the selector in x1.
    sub x2,x2,#1
    str x1,[x3,x2,lsl #3]
    b 5f
4:  // SET_EL0_DIVERSIFIER_AT_EL1 uses x1 as enable and x2 as selector.
    cmp x1,#1
    b.hi unsupported
    ldr x2,[sp,#48]
    cbz x1,7f
    str x2,[x3,#32]
    b 5f
7:  str x2,[x3,#40]
5:  dsb sy
    ldr x4,[x3,#48]
    cmp x4,#1
    b.ne unsupported
    isb
    mov x0,#0
    b probe_end
6:
#endif
    // VMAPPLE_PAC_NOP is the capability probe. No OEM service provider
    // is installed on virt, so SMCCC OEM UID must report NOT_SUPPORTED.
    add x2,x1,#0xf0
    cmp x0,x2
    b.eq probe_nop
    ldr x2,=0x8300ff01
    cmp x0,x2
    b.eq no_oem
    // QEMU virt advertises PSCI 1.0 via SMC at EL2. Forward only PSCI
    // function IDs in this virtual machine, never arbitrary firmware calls.
    ldr x2,=0x84000000
    sub x3,x0,x2
    cmp x3,#10
    b.ls psci
    ldr x2,=0xc4000000
    sub x3,x0,x2
    cmp x3,#1
    b.eq psci
    cmp x3,#3
    b.lo check_default
    cmp x3,#5
    b.ls psci
check_default:
    add x1,x1,#1
    cmp x0,x1
    b.ne other_service
    mrs x2,tpidr_el2
    cmp x2,#1
    b.ne unsupported
    mrs x2,sctlr_el1
    ldr x3,=0xc8002001
    and x2,x2,x3
    cmp x2,x3
    b.ne unsupported
    adr x0,high
    bl puts
    mrs x0,elr_el2
    bl hex
    mrs x0,sctlr_el1
    bl hex
    bl nl
    ldp x8,x30,[sp],#16
    ldp x6,x7,[sp],#16
    ldp x4,x5,[sp],#16
    ldp x2,x3,[sp],#16
    ldp x0,x1,[sp],#16
    // XNU machine_routines_apple.c consumes default ROP and JOP PIDs.
    adr x0,initial_ids
    ldp x2,x3,[x0]
    mov x0,#0
    eret
psci:
    ldp x2,x3,[sp,#48]
    ldp x0,x1,[sp,#64]
    // QEMU handles the standard power-state call. Preserve all guest
    // registers except the PSCI result in x0.
    stp x9,x10,[sp,#-16]!
    stp x11,x12,[sp,#-16]!
    stp x13,x14,[sp,#-16]!
    stp x15,x16,[sp,#-16]!
    stp x17,x18,[sp,#-16]!
#ifdef A1_CPUS
    ldr x4,=0xc4000003
    cmp x0,x4
    b.eq smp_on
#endif
    smc #0
smp_result:
    ldp x17,x18,[sp],#16
    ldp x15,x16,[sp],#16
    ldp x13,x14,[sp],#16
    ldp x11,x12,[sp],#16
    ldp x9,x10,[sp],#16
    ldr x1,[sp,#64]
    mov x2,#0x84000000
    cmp x1,x2
    b.ne probe_end
    str x0,[sp,#64]
    adr x0,psci_msg
    bl puts
    ldr x0,[sp,#64]
    bl hex
    bl nl
    // Preserve the result across logging.
    ldr x0,[sp,#64]
    b probe_end
probe_nop:
    mrs x2,tpidr_el2
    cmp x2,#1
    b.ne unsupported
    mov x0,#0
    b probe_end
no_oem:
    mov w0,#-1
probe_end:
    ldp x8,x30,[sp],#16
    ldp x6,x7,[sp],#16
    ldp x4,x5,[sp],#16
    ldp x2,x3,[sp],#16
    ldr x1,[sp,#8]
    add sp,sp,#16
    eret
other_service:
    adr x0,service
    bl puts
    ldr x0,[sp,#64]
    bl hex
    bl nl
stop:
    adr x0,stopped
    bl puts
    mrs x0,esr_el2
    bl hex
    mrs x0,elr_el2
    bl hex
    mrs x0,esr_el1
    bl hex
    mrs x0,elr_el1
    bl hex
    mrs x0,sctlr_el1
    bl hex
    mrs x0,vbar_el1
    bl hex
    bl nl
    b halt
unsupported:
    adr x0,missing
    bl puts
    b halt
entropy_error:
    mov x1,xzr
    mov x3,xzr
    adr x0,entropy
    bl puts
    b halt
no_kernel:
    adr x0,noimage
    bl puts
halt:
    wfe
    b halt
puts:
    mov x5,#0x09000000
1:  ldrb w6,[x0],#1
    cbz w6,3f
2:  ldr w7,[x5,#24]
    tbnz w7,#5,2b
    str w6,[x5]
    b 1b
3:  ret
hex:
    sub sp,sp,#32
    adr x1,digits
    mov x2,#16
    mov x3,sp
    strb wzr,[x3,#17]
    mov w4,#32
    strb w4,[x3,#16]
1:  and x4,x0,#15
    ldrb w4,[x1,x4]
    sub x2,x2,#1
    strb w4,[x3,x2]
    lsr x0,x0,#4
    cbnz x2,1b
    mov x0,sp
    mov x8,x30
    bl puts
    add sp,sp,#32
    ret x8
nl:
    adr x0,crlf
    b puts
digits: .ascii "0123456789abcdef"
seed_name: .asciz "random-seed"
crlf: .asciz "\r\n"
banner: .asciz "[VIRT] EL2 ISAR0 ISAR1 MMFR0 Hz "
#ifdef VIRT_MONTEREY
entry: .asciz "[VIRT] EL1 entry 6359d488\r\n"
#else
entry: .asciz "[VIRT] EL1 entry 65ed0480\r\n"
#endif
initialized: .asciz "[VIRT] initial PAuth context ready\r\n"
high: .asciz "[VIRT] initial context IDs PC SCTLR "
psci_msg: .asciz "[VIRT] PSCI version "
service: .asciz "[VIRT] unsupported HVC "
stopped: .asciz "[VIRT] stop ESR2 PC2 ESR1 PC1 SCTLR1 VBAR1 "
noimage: .asciz "[VIRT] no image\r\n"
missing: .asciz "[VIRT] unsupported CPU or service state\r\n"
entropy: .asciz "[VIRT] entropy source failed\r\n"
#ifdef A1_CPUS
#include "smp-psci.h"
#endif
.ltorg
.balign 16
initial_ids: .space 16
.balign 2048
vectors:
.rept 8
    b stop
    .space 124
.endr
    b lower
    .space 124
.rept 7
    b stop
    .space 124
.endr
#ifdef VIRT_CONTEXT_TEST
#include "context-test.S"
#endif
