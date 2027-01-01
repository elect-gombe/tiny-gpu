ENTRY(_start)
SECTIONS {
    . = FW_BASE;
    .text : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) }
    .data : { . = ALIGN(16); *(.data*) *(.sdata*) . = ALIGN(16); __file_end = .; }
    .bss (NOLOAD) : { . = ALIGN(16); __bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(16); __bss_end = .; . += 8192; __stack_top = .; }
}
