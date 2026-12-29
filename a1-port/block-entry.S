// SPDX-License-Identifier: MIT
// QEMU virt only, no firmware or kernel loaded.
.section .text
.global _start
_start:
    msr daifset,#15
    mrs x0,CurrentEL
    cmp x0,#8
    b.ne 1f
    mov x0,#0x40400000
    mov sp,x0
    bl run_disk_test
1:  wfi
    b 1b
