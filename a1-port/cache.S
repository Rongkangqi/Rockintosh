// SPDX-License-Identifier: MIT
// A1, U-Boot, 64-byte lines. Publish writes in the VM load area only.
.global _start
.text
_start:
    mov x0,#0x50c00000
    mov x1,#0x50c10000
1:  dc cvau,x0
    add x0,x0,#64
    cmp x0,x1
    b.lo 1b
    dsb ish
    mov x0,#0x50c00000
2:  ic ivau,x0
    add x0,x0,#64
    cmp x0,x1
    b.lo 2b
    dsb ish
    isb
    mov w0,#0
    ret
