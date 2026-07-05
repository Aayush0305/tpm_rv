/*
 * firmware/main.c — bare-metal TPM entry, now boot-info aware.
 *
 * CHANGES FROM THE ORIGINAL:
 *  1. main() now takes a uintptr_t argument: the boot_info pointer the ROM
 *     stub passed in a0.
 *  2. We validate boot_info->magic.  If valid (two-stage boot), we report
 *     the OTP lifecycle / device ID and use boot_info->lifecycle to decide
 *     whether to run TPM_Manufacture.  If invalid (standalone QEMU boot),
 *     we fall back to the original always-manufacture behaviour.
 *  3. The PUF key from boot_info is available to seed entropy / NV (wired
 *     here as a demonstration; full use is future work).
 *
 * Everything else (the UART command loop) is unchanged.
 */

#include <stdint.h>
#include "uart.h"
#include "soc_map.h"

/* ---- TPM core / platform entry points (forward-declared) ---- */
extern int  _plat__NVEnable(void *platParameter, unsigned long size);
extern void _plat__SetNvAvail(void);
extern void _plat__Signal_PowerOn(void);
extern void _plat__Signal_Reset(void);
extern int  TPM_Manufacture(int firstTime);
extern void _TPM_Init(void);
extern void ExecuteCommand(uint32_t, unsigned char *, uint32_t *, unsigned char **);

/* Lets platform/Entropy.c mix the PUF key into the seed (optional). */
extern void plat_set_puf_seed(const uint8_t *key, unsigned len);

#define TPM_MAX_CMD 4096
static unsigned char cmd_buf[TPM_MAX_CMD];
static unsigned char rsp_storage[TPM_MAX_CMD];

static void puts_raw(const char *s) { while (*s) uart_putc(*s++); }
static void puthex(uint32_t v) {
    const char *h = "0123456789abcdef";
    puts_raw("0x");
    for (int i = 28; i >= 0; i -= 4) uart_putc(h[(v >> i) & 0xF]);
}

int main(uintptr_t boot_info_ptr)
{
    uart_init();
    puts_raw("\r\n[FW] TPM firmware started in SRAM\r\n");

    /* --- Inspect the ROM handoff --- */
    const boot_info_t *bi = (const boot_info_t *)boot_info_ptr;
    int two_stage = (bi && bi->magic == BOOT_INFO_MAGIC);
    int already_manufactured = 0;

    if (two_stage) {
        puts_raw("[FW] Boot info valid. lifecycle=");
        puthex(bi->lifecycle);
        puts_raw(" sig_verified=");
        puthex(bi->sig_verified);
        puts_raw("\r\n[FW] device_id[0..3]=");
        for (int i = 0; i < 4; i++) {
            uart_putc("0123456789abcdef"[bi->device_id[i] >> 4]);
            uart_putc("0123456789abcdef"[bi->device_id[i] & 15]);
        }
        puts_raw("\r\n");

        /* Feed the PUF-derived key into the entropy seed (demonstration). */
        plat_set_puf_seed(bi->puf_key, sizeof bi->puf_key);

        /* lifecycle 1 = OTP says device already manufactured. With
           persistent NV (future work) we would skip TPM_Manufacture here.
           Path A NV is still RAM-only, so we must manufacture regardless,
           but we report the intent. */
        already_manufactured = (bi->lifecycle == 1);
    } else {
        puts_raw("[FW] No ROM boot info (standalone QEMU). Manufacturing.\r\n");
    }

    /* --- Platform + TPM bring-up --- */
    _plat__NVEnable(0, 0);

    if (already_manufactured) {
        puts_raw("[FW] OTP lifecycle=manufactured; NV is RAM-only in Path A,\r\n");
        puts_raw("[FW] so re-running TPM_Manufacture (persistent NV = future work).\r\n");
    }
    if (TPM_Manufacture(1) != 0) {
        puts_raw("[FW] FATAL: TPM_Manufacture failed.\r\n");
        for (;;) __asm__ volatile("wfi");
    }

    _plat__SetNvAvail();
    _plat__Signal_PowerOn();
    _plat__Signal_Reset();
    _TPM_Init();

    puts_raw("\r\nTPM-RV ready\r\n");

    /* --- Command loop (unchanged) --- */
    for (;;) {
        uint32_t cmd_size = uart_read_be32();
        if (cmd_size == 0) { uart_write_be32(0); continue; }
        if (cmd_size > sizeof cmd_buf) {
            for (uint32_t i = 0; i < cmd_size; i++) (void)uart_getc();
            uart_write_be32(0);
            continue;
        }
        uart_read(cmd_buf, cmd_size);

        unsigned char *rsp_ptr = rsp_storage;
        uint32_t rsp_size = sizeof rsp_storage;
        ExecuteCommand(cmd_size, cmd_buf, &rsp_size, &rsp_ptr);

        uart_write_be32(rsp_size);
        if (rsp_size) uart_write(rsp_ptr, rsp_size);
    }
    return 0;
}
