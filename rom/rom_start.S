/*
 * rom/rom_start.S — first-stage (ROM) reset vector.
 *
 * This is what runs FIRST at hardware reset.  On QEMU it is the ELF entry
 * point; on the real SoC the CV32E40P boot_addr_i pin points here (ROM base).
 *
 * Job: set up a temporary stack, then call rom_main() in C.  rom_main()
 * never returns — it jumps directly into the firmware it loaded into SRAM.
 *
 * CV32E40P note: only mcycle/minstret CSRs exist; no mtime/CLINT.  We avoid
 * touching mie/mip beyond a defensive clear (QEMU accepts it; harmless on
 * real CV32E40P which still has the M-mode CSRs).
 */

    .section .text.init, "ax"
    .global  _rom_start
    .type    _rom_start, @function

_rom_start:
    /* Defensive: mask interrupts during ROM stage. */
    csrw    mie, zero
    csrw    mip, zero

    /* Global pointer (needed for linker relaxation of .sdata refs). */
    .option push
    .option norelax
    la      gp, __global_pointer$
    .option pop

    /* Temporary ROM-stage stack (separate from firmware stack). */
    la      sp, _rom_stack_top

    /* Zero the ROM stub's BSS. */
    la      t0, _rom_bss_start
    la      t1, _rom_bss_end
1:
    bgeu    t0, t1, 2f
    sw      zero, 0(t0)
    addi    t0, t0, 4
    j       1b
2:
    /* Enter C. rom_main() does the OTP read, flash copy, verify, and
       jumps to firmware. It must never return. */
    call    rom_main

    /* If it ever returns, hang. */
3:
    wfi
    j       3b

    .size   _rom_start, . - _rom_start
