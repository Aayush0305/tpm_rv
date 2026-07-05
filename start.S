/*
 * firmware/start.S — TPM firmware entry (second stage).
 *
 * CHANGE FROM THE ORIGINAL:
 * The ROM stub calls us as  fw_entry(BOOT_INFO_ADDR)  so a0 holds a pointer
 * to the boot_info_t handoff struct.  We must preserve a0 across the BSS
 * clear (which uses t0/t1) and pass it to main() so the firmware can read
 * the PUF key, device ID, and lifecycle state.
 *
 * When built for standalone QEMU (no ROM stage), a0 is whatever QEMU left
 * in it (garbage); main() checks boot_info->magic before trusting it, so
 * this is safe either way.
 */

    .section .init, "ax"
    .global  _start
    .type    _start, @function

_start:
    /* Preserve the boot_info pointer the ROM stub passed in a0. */
    mv      s0, a0

    csrw    mie, zero
    csrw    mip, zero

    .option push
    .option norelax
    la      gp, __global_pointer$
    .option pop

    la      sp, _stack_top

    /* Zero firmware BSS. */
    la      t0, _bss_start
    la      t1, _bss_end
1:
    bgeu    t0, t1, 2f
    sw      zero, 0(t0)
    addi    t0, t0, 4
    j       1b
2:
    /* Restore boot_info pointer into a0 and call main(boot_info). */
    mv      a0, s0
    call    main

3:
    wfi
    j       3b

    .size   _start, . - _start
