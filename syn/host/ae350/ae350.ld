/* code and constants in the block RAM (ae350_mem.sv, 8 KB); variables in the GPU's memory, all starting at 0 (no initialised ones) */
MEMORY { rom : ORIGIN = 0x80000000, LENGTH = 8K
         ram : ORIGIN = 0x007E0000, LENGTH = 60K }
SECTIONS {
    .text : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) } > rom
    .data : { *(.data*) *(.sdata*) } > ram
    ASSERT(SIZEOF(.data) == 0, "no initialised variables: only the program is loaded")
    .bss (NOLOAD) : { __bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > ram
}
