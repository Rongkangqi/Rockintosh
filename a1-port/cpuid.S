// SPDX-License-Identifier: MIT
// Linux arm64 HWCAP_CPUID view. Pin with taskset; Linux may mask features.
.text
.global _start
_start:
    sub sp,sp,#48
    mrs x3,midr_el1
    mrs x4,id_aa64isar0_el1
    mrs x5,id_aa64isar1_el1
    mrs x6,S3_0_C0_C6_2 // ID_AA64ISAR2_EL1 on older assemblers
    mrs x7,id_aa64mmfr0_el1
    stp x3,x4,[sp]
    stp x5,x6,[sp,#16]
    str x7,[sp,#32]
    mov x0,#1
    mov x1,sp
    mov x2,#40
    mov x8,#64
    svc #0
    cmp x0,#40
    cset x0,ne
    mov x8,#93
    svc #0
