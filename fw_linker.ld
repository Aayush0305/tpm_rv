

OUTPUT_ARCH("riscv")
ENTRY(_start)

/* Default base if the Makefile doesn't override it. */
PROVIDE(FW_BASE = 0x80100000);

__heap_size  = 4M;
__stack_size = 256K;

SECTIONS
{
    . = FW_BASE;

    .text : ALIGN(4) {
        KEEP(*(.init))           /* _start must be first */
        *(.text .text.*)
    }

    .rodata : ALIGN(4) {
        *(.rodata .rodata.*)
        *(.srodata .srodata.*)
    }

    .data : ALIGN(4) {
        __global_pointer$ = . + 0x800;
        *(.data .data.*)
        *(.sdata .sdata.*)
    }

    .bss : ALIGN(4) {
        _bss_start = .;
        *(.bss .bss.*)
        *(.sbss .sbss.*)
        *(COMMON)
        . = ALIGN(4);
        _bss_end = .;
    }

    . = ALIGN(16);
    _end = .;                    /* used by _sbrk */

    .heap (NOLOAD) : ALIGN(16) {
        _heap_start = .;
        . = . + __heap_size;
        _heap_end = .;
    }

    .stack (NOLOAD) : ALIGN(16) {
        _stack_bottom = .;
        . = . + __stack_size;
        _stack_top = .;
    }
}
