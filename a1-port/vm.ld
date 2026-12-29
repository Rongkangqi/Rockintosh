/* SPDX-License-Identifier: MIT */
ENTRY(_start)
SECTIONS {
    . = 0x50c00000;
    .text : { KEEP(*(.text.start)) *(.text .text.*) }
    .rodata : { *(.rodata .rodata.*) }
    .guest ALIGN(2048) : {
        guest_begin = .;
        KEEP(*(.guest))
        . = ALIGN(64);
        guest_end = .;
    }
    .data : { *(.data .data.*) }
    ASSERT(SIZEOF(.data) == 0, "monitor cannot depend on mutable load data")
    ASSERT(guest_begin == start_guest, "guest does not start at its entry")
    ASSERT(guest_vectors == guest_begin + 0x800, "EL1 exception vector offset")
    ASSERT(SIZEOF(.guest) <= 0x4000, "test payload over one guest page")
    ASSERT(. <= 0x50c10000, "monitor binary too big")
    .bss ALIGN(16) (NOLOAD) : {
        bss_start = .; *(.bss .bss.* COMMON) . = ALIGN(16); bss_end = .;
    }
    ASSERT(. <= 0x50c18000, "monitor would overlap report")
    /DISCARD/ : { *(.comment .note* .eh_frame*) }
}
