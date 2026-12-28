/* rv_pipe.sv: the program and its data lie in the SDRAM from byte 0x7F0000 on; the stack comes down from 0x7FFF00, the loader is above */
SECTIONS { . = 0x7F0000; .all : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) *(.data*) *(.sdata*) *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); LONG(0) __image_end = .; } }
