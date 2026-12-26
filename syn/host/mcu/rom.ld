/* the program and its data are words 32 .. 511 of rv_min's memory; the stack comes down from the end */
SECTIONS { . = 128; .all : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) *(.data*) *(.sdata*) *(.bss*) *(.sbss*) *(COMMON) } end = .; ASSERT(end <= 1920, "too long: 128 bytes of stack are wanted") }
