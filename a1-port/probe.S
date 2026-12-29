// SPDX-License-Identifier: MIT
// AArch64 U-Boot "go" application. Use a fresh 1 KiB, 64-byte aligned
// executable RAM window. Returns to the caller. No device or sysreg writes.
.text
.balign 64
.global _start
_start:
    adr x8, _start
    add x8, x8, #0x200
    mrs x0, CurrentEL
    mrs x1, MIDR_EL1
    mrs x2, MPIDR_EL1
    mrs x3, CNTFRQ_EL0
    stp x0, x1, [x8]
    stp x2, x3, [x8, #16]
    mrs x4, ID_AA64MMFR0_EL1
    mrs x5, ID_AA64ISAR0_EL1
    mrs x6, ID_AA64PFR0_EL1
    mrs x7, CTR_EL0
    stp x4, x5, [x8, #32]
    stp x6, x7, [x8, #48]
    mov x1, #0
    mov x2, #0
    mov x3, #0
    mov x4, #0
    cmp x0, #8
    b.ne 1f
    mrs x1, SCTLR_EL2
    mrs x2, HCR_EL2
    mrs x3, TCR_EL2
    mrs x4, VBAR_EL2
1:
    stp x1, x2, [x8, #64]
    stp x3, x4, [x8, #80]
    dsb sy
    mov w0, #0
    ret
