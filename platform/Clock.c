/*
 * platform/Clock.c — TPM clock from RISC-V mtime
 * Replaces TPMCmd/Platform/src/Clock.c, which uses host gettimeofday().
 *
 * On QEMU virt the CLINT is at 0x02000000 with mtime at 0x0200_BFF8.
 * mtime ticks at 10 MHz on QEMU (10 ns per tick), so dividing by 10000
 * gives milliseconds.  The TPM expects milliseconds since power-on for
 * _plat__TimerRead().
 */

#include <stdint.h>
#include "Tpm.h"

#define CLINT_MTIME_ADDR    0x0200BFF8u

/* QEMU virt timebase = 10 MHz → 10 000 ticks per ms */
#define MTIME_HZ            10000000ull
#define TICKS_PER_MS        (MTIME_HZ / 1000ull)

static uint64_t s_boot_mtime = 0;
static int      s_timer_was_reset   = 1;
static int      s_timer_was_stopped = 1;

static uint64_t read_mtime(void)
{
#if __riscv_xlen == 32
    /* 32-bit: read hi, lo, hi again to defeat carry race. */
    volatile uint32_t *p = (volatile uint32_t *)CLINT_MTIME_ADDR;
    uint32_t lo, hi, hi2;
    do {
        hi  = p[1];
        lo  = p[0];
        hi2 = p[1];
    } while (hi != hi2);
    return ((uint64_t)hi << 32) | lo;
#else
    return *(volatile uint64_t *)CLINT_MTIME_ADDR;
#endif
}

LIB_EXPORT void
_plat__TimerReset(void)
{
    s_boot_mtime = read_mtime();
    s_timer_was_reset   = 1;
    s_timer_was_stopped = 1;
}

LIB_EXPORT uint64_t
_plat__TimerRead(void)
{
    if (s_boot_mtime == 0) s_boot_mtime = read_mtime();
    uint64_t now = read_mtime();
    return (now - s_boot_mtime) / TICKS_PER_MS;
}

LIB_EXPORT int
_plat__TimerWasReset(void)
{
    int v = s_timer_was_reset;
    s_timer_was_reset = 0;
    return v;
}

LIB_EXPORT int
_plat__TimerWasStopped(void)
{
    int v = s_timer_was_stopped;
    s_timer_was_stopped = 0;
    return v;
}

LIB_EXPORT void _plat__ClockRateAdjust(_plat__ClockAdjustStep adjust)
{
    /* No rate adjustment on this platform. */
    (void)adjust;
}
