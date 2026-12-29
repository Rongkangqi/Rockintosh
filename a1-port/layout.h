// SPDX-License-Identifier: MIT
// Single 2 MiB, aligned, temporary physical window. No MMIO handed to EL1.
#define BASE       0x50800000
#define REPORT     0x50803000
#define G_L1       0x50804000
#define G_L2       0x50808000
#define G_L3       0x5080c000
#define LOW_L0     0x50810000
#define LOW_L1     0x50811000
#define LOW_L2     0x50812000
#define HIGH_L0    0x50813000
#define HIGH_L1    0x50814000
#define HIGH_L2    0x50815000
#define HIGH_L3    0x50816000
#define S2_L1      0x50817000
#define S2_L2      0x50818000
#define S2_L3      0x50819000
#define PAGE_A     0x50820000
#define PAGE_B     0x50824000
#define ATOM       0x50828000
#define EL1_TOP    0x5082a000
#define ALIAS      0xfffffe0007004000
#define PTE_ATTR   0x703
#define G_SLOT     (G_L3 + (((ALIAS >> 14) & 2047) * 8))

