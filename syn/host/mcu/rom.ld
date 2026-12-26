/* the program and its data start at byte 128 of rv_min's memory; the stack comes down from the loader (boot.S) at byte 1920 */
SECTIONS { . = 128; .all : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) *(.data*) *(.sdata*) *(.bss*) *(.sbss*) *(COMMON) } end = .; ASSERT(end <= 1728, "too long: 192 bytes of stack are wanted")
    .tail 1664 : { *(.tail) } }       /* (load.c: what is still there when the next program comes in) */
