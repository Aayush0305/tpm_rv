/*
 * soc_map.h — SoC memory map and boot ABI shared between ROM stub and firmware.
 *
 * Path A models the proposed CV32E40P TPM SoC on the existing QEMU virt
 * machine.  We keep QEMU's real peripherals (UART at 0x1000_0000) but
 * carve DRAM (0x8000_0000) into the address regions the real SoC will have:
 *
 *      0x8000_0000  ROM stub region    (first-stage bootloader)
 *      0x8002_0000  ROM stub stack/bss
 *      0x8010_0000  Firmware load addr  (SRAM equivalent — TPM firmware)
 *      0x8800_0000  Top of usable RAM
 *
 * On the real SoC these become ROM, SRAM, and the APB peripheral addresses
 * from the block diagram.  Only this header changes when porting.
 */

#ifndef SOC_MAP_H
#define SOC_MAP_H

#include <stdint.h>

/* ---- Region bases (Path A: all inside QEMU DRAM) ---- */
#define ROM_BASE          0x80000000u   /* ROM stub: QEMU entry point      */
#define ROM_SIZE          0x00100000u   /* 1 MB reserved for ROM stage     */

#define FW_LOAD_ADDR      0x80100000u   /* SRAM equivalent: firmware runs here */
#define FW_MAX_SIZE       0x00700000u   /* 7 MB window for firmware         */

#define RAM_TOP           0x88000000u   /* 128 MB DRAM end                  */

/* ---- Peripherals (Path A keeps QEMU virt addresses) ---- *
 * On the real SoC: UART/SPI/OTP/PUF/TRNG move to APB addresses.           */
#define UART_BASE         0x10000000u   /* QEMU NS16550A                    */
#define CLINT_MTIME_ADDR  0x0200BFF8u   /* QEMU CLINT mtime (firmware clock)*/

/* ---- Boot handoff structure ----
 * The ROM stub fills this in low RAM and passes its address to the
 * firmware in register a0.  On the real SoC this carries the PUF-derived
 * key, OTP device ID, and lifecycle state into the TPM firmware.
 */
#define BOOT_INFO_ADDR    0x800F0000u   /* just below firmware load addr    */
#define BOOT_INFO_MAGIC   0x42544D52u   /* "BTMR" — Boot TpM Rom            */

typedef struct {
    uint32_t magic;          /* BOOT_INFO_MAGIC if valid                   */
    uint32_t version;        /* boot ABI version                          */
    uint32_t lifecycle;      /* 0=blank, 1=manufactured (from OTP)         */
    uint32_t fw_size;        /* bytes of firmware copied                  */
    uint8_t  device_id[16];  /* OTP device unique ID                      */
    uint8_t  puf_key[32];    /* PUF-derived device unique key (DUK)       */
    uint8_t  root_key_hash[32]; /* OTP-stored root public key hash        */
    uint32_t sig_verified;   /* 1 if firmware signature passed            */
} boot_info_t;

#endif /* SOC_MAP_H */
