/*
 * rom/rom.ld — linker script for the first-stage ROM stub.
 *
 * The ROM stub lives at ROM_BASE (0x8000_0000) — the QEMU entry point.
 * The firmware binary is embedded as a blob right after the ROM code, via
 * the .firmware section (filled by the Makefile with objcopy).  The ROM
 * stub copies that blob to FW_LOAD_ADDR (0x8010_0000) at runtime.
 *
 * Layout:
 *   0x8000_0000  .text.init (_rom_start)  .text  .rodata  .data
 *   ...          .firmware  (embedded firmware image blob)
 *   ...          .bss
 *   0x8002_0000  _rom_stack_top (grows down)
 */

OUTPUT_ARCH("riscv")
ENTRY(_rom_start)

MEMORY
{
    ROM (rwx) : ORIGIN = 0x80000000, LENGTH = 0x00020000  /* 128 KB code */
    BLOB(r)   : ORIGIN = 0x80020000, LENGTH = 0x000E0000  /* up to 896KB blob */
}

__rom_stack_size = 16K;

SECTIONS
{
    . = ORIGIN(ROM);

    .text : ALIGN(4) {
        KEEP(*(.text.init))      /* _rom_start must be first */
        *(.text .text.*)
    } > ROM

    .rodata : ALIGN(4) {
        *(.rodata .rodata.*)
        *(.srodata .srodata.*)
    } > ROM

    .data : ALIGN(4) {
        __global_pointer$ = . + 0x800;
        *(.data .data.*)
        *(.sdata .sdata.*)
    } > ROM

    .bss : ALIGN(4) {
        _rom_bss_start = .;
        *(.bss .bss.*)
        *(.sbss .sbss.*)
        *(COMMON)
        . = ALIGN(4);
        _rom_bss_end = .;
    } > ROM

    /* ROM-stage stack lives just above bss, still inside ROM region. */
    .stack (NOLOAD) : ALIGN(16) {
        . = . + __rom_stack_size;
        _rom_stack_top = .;
    } > ROM

    /* The embedded firmware image. The Makefile produces firmware.bin
       and links it into this section as a blob. */
    .firmware : ALIGN(16) {
        _firmware_blob_start = .;
        KEEP(*(.firmware))
        _firmware_blob_end = .;
    } > BLOB
}
