/* SPDX-License-Identifier: MIT */
ENTRY(_start)
SECTIONS {
    . = 0x50c00000;
    .text : { KEEP(*(.text.start)) *(.text .text.*) }
    .rodata : { *(.rodata .rodata.*) }
    .data : { *(.data .data.*) }
    ASSERT(SIZEOF(.data) == 0, "mutable load data")
    ASSERT(. <= 0x50c10000, "monitor binary too big")
    .bss ALIGN(16) (NOLOAD) : {
        bss_start = .; *(.bss .bss.* COMMON) . = ALIGN(16); bss_end = .;
    }
    ASSERT(. <= 0x50c18000, "monitor overlaps report")
    /DISCARD/ : { *(.comment .note* .eh_frame*) }
}
