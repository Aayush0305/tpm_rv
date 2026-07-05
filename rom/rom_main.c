/*
 * rom/rom_main.c — first-stage bootloader logic.
 *
 * Models the ROM boot sequence of the proposed TPM SoC:
 *   1. Read OTP fuses (device ID, root key hash, lifecycle state).
 *   2. Derive a PUF key (faked deterministically in Path A).
 *   3. Warm up / read the TRNG (faked in Path A).
 *   4. Copy the TPM firmware image from "SPI flash" into SRAM (uDMA).
 *   5. Verify the firmware signature (stubbed; real ECC-521 on silicon).
 *   6. Fill the boot_info handoff struct and jump to the firmware entry.
 *
 * In Path A everything is in DRAM and the "flash" is an embedded blob, but
 * the SEQUENCE and the handoff ABI exactly match what the real ROM will do.
 */

#include <stdint.h>
#include "soc_map.h"

/* ---- Freestanding mem helpers ----
 * A ROM bootloader must not depend on libc.  We provide tiny local copies
 * of memcpy/memset so the ROM stub links with -nostdlib and no newlib.
 */
static void *rom_memcpy(void *d, const void *s, unsigned long n) {
    uint8_t *dp = d; const uint8_t *sp = s;
    while (n--) *dp++ = *sp++;
    return d;
}
static void *rom_memset(void *d, int c, unsigned long n) {
    uint8_t *dp = d;
    while (n--) *dp++ = (uint8_t)c;
    return d;
}
#define memcpy rom_memcpy
#define memset rom_memset

/* ---- Minimal UART (ROM stage has its own copy; firmware has another) ---- */
static volatile uint8_t *const UART = (volatile uint8_t *)UART_BASE;
#define LSR_THRE 0x20
static void rom_putc(char c) {
    while (!(UART[5] & LSR_THRE)) ;
    UART[0] = (uint8_t)c;
}
static void rom_puts(const char *s) { while (*s) rom_putc(*s++); }
static void rom_puthex(uint32_t v) {
    const char *h = "0123456789abcdef";
    rom_puts("0x");
    for (int i = 28; i >= 0; i -= 4) rom_putc(h[(v >> i) & 0xF]);
}

/* ---- Symbols provided by the linker: the embedded firmware blob ---- *
 * The firmware ELF's loadable image is linked into the ROM image as a
 * binary blob between these two symbols (see rom.ld and the Makefile).   */
extern const uint8_t _firmware_blob_start[];
extern const uint8_t _firmware_blob_end[];

/* ---- Fake OTP (Path A) ----
 * On silicon these are physical one-time-programmable fuses on the APB bus.
 * lifecycle 1 = "manufactured": OTP has been provisioned with identity.
 */
static const uint8_t OTP_DEVICE_ID[16] = {
    /* "CV32E40P-TPM-001" device identity, fixed for repeatable emulation */
    0xC0,0x32,0xE4,0x0F, 0x00,0x01,0x02,0x03,
    0x04,0x05,0x06,0x07, 0x08,0x09,0x0A,0x0B
};
static const uint8_t OTP_ROOT_KEY_HASH[32] = {
    /* SHA-256 of the (fake) firmware signing public key.  On silicon this
       is burned into OTP at provisioning time. */
    0xA1,0xB2,0xC3,0xD4,0xE5,0xF6,0x07,0x18,
    0x29,0x3A,0x4B,0x5C,0x6D,0x7E,0x8F,0x90,
    0x11,0x22,0x33,0x44,0x55,0x66,0x77,0x88,
    0x99,0xAA,0xBB,0xCC,0xDD,0xEE,0xFF,0x00,
};
#define OTP_LIFECYCLE  1u   /* 1 = manufactured */

/* ---- Fake PUF (Path A) ----
 * On silicon the PUF produces a device-unique response from physical
 * variation; here we derive a deterministic key so emulation is repeatable.
 */
static void puf_derive_key(uint8_t out[32]) {
    for (int i = 0; i < 32; i++)
        out[i] = (uint8_t)(0x5A ^ (i * 7) ^ OTP_DEVICE_ID[i & 15]);
}

/* ---- Fake TRNG warm-up (Path A) ----
 * On silicon: poll the TRNG status register until entropy is healthy.
 * Here: just simulate a few reads.
 */
static void trng_warmup(void) {
    volatile uint32_t junk = 0;
    for (int i = 0; i < 16; i++) junk += i;   /* placeholder */
    (void)junk;
}

/* ---- Fake crypto self-test (Path A) ----
 * On silicon: run Known-Answer-Tests against AES-256, SHA3-256, ECC-521.
 * Here: always pass.
 */
static int crypto_selftest(void) {
    return 0;   /* 0 = pass */
}

/* ---- Firmware signature verification (STUBBED in Path A) ----
 * On silicon: hash the firmware image with SHA3-256, verify an ECC-521
 * signature appended to the image against the OTP root key hash.
 * Path A returns "verified" so the boot proceeds; the call site and the
 * handoff field are real so the silicon version is a drop-in.
 */
static int verify_firmware(const uint8_t *img, uint32_t len) {
    (void)img; (void)len;
    /* Real implementation:
     *   sha3_256(img, len, digest);
     *   return ecc521_verify(digest, sig, root_pubkey) ? 0 : -1;
     */
    return 0;   /* 0 = signature valid */
}

/* ---- DMA copy (Path A: plain memcpy; silicon: uDMA descriptor) ---- */
static void udma_copy(void *dst, const void *src, uint32_t len) {
    /* On silicon: program uDMA channel src/dst/len and wait for done IRQ.
       Path A: synchronous copy. */
    memcpy(dst, src, len);
}

void rom_main(void) {
    rom_puts("\r\n[ROM] CV32E40P TPM SoC boot (Path A model)\r\n");

    /* --- Stage 1.2: read OTP --- */
    rom_puts("[ROM] Reading OTP... lifecycle=");
    rom_puthex(OTP_LIFECYCLE);
    rom_puts("\r\n");

    /* --- Stage 1.3: PUF key derivation --- */
    uint8_t puf_key[32];
    puf_derive_key(puf_key);
    rom_puts("[ROM] PUF key derived (DUK)\r\n");

    /* --- Stage 1.4: TRNG warm-up --- */
    trng_warmup();
    rom_puts("[ROM] TRNG warmed up\r\n");

    /* --- Stage 1.5: crypto accelerator self-test --- */
    if (crypto_selftest() != 0) {
        rom_puts("[ROM] FATAL: crypto self-test failed. Halting.\r\n");
        for (;;) __asm__ volatile("wfi");
    }
    rom_puts("[ROM] Crypto self-test passed\r\n");

    /* --- Stage 1.6/1.7: copy firmware from "flash" into SRAM --- */
    uint32_t fw_size = (uint32_t)(_firmware_blob_end - _firmware_blob_start);
    rom_puts("[ROM] Copying firmware to SRAM @ ");
    rom_puthex(FW_LOAD_ADDR);
    rom_puts(" size=");
    rom_puthex(fw_size);
    rom_puts("\r\n");

    if (fw_size == 0 || fw_size > FW_MAX_SIZE) {
        rom_puts("[ROM] FATAL: bad firmware size. Halting.\r\n");
        for (;;) __asm__ volatile("wfi");
    }
    udma_copy((void *)FW_LOAD_ADDR, _firmware_blob_start, fw_size);

    /* --- Stage 1.8: verify firmware signature --- */
    int sig_ok = verify_firmware((const uint8_t *)FW_LOAD_ADDR, fw_size);
    if (sig_ok != 0) {
        rom_puts("[ROM] FATAL: firmware signature INVALID. Locking down.\r\n");
        for (;;) __asm__ volatile("wfi");
    }
    rom_puts("[ROM] Firmware signature verified (stub)\r\n");

    /* --- Fill boot handoff structure --- */
    boot_info_t *bi = (boot_info_t *)BOOT_INFO_ADDR;
    memset(bi, 0, sizeof *bi);
    bi->magic        = BOOT_INFO_MAGIC;
    bi->version      = 1;
    bi->lifecycle    = OTP_LIFECYCLE;
    bi->fw_size      = fw_size;
    bi->sig_verified = 1;
    memcpy(bi->device_id,     OTP_DEVICE_ID,      sizeof bi->device_id);
    memcpy(bi->puf_key,       puf_key,            sizeof bi->puf_key);
    memcpy(bi->root_key_hash, OTP_ROOT_KEY_HASH,  sizeof bi->root_key_hash);

    /* --- Stage 1.9: jump to firmware --- */
    rom_puts("[ROM] Jumping to firmware @ ");
    rom_puthex(FW_LOAD_ADDR);
    rom_puts("\r\n\r\n");

    /* Pass boot_info pointer in a0 (RISC-V calling convention). The
       firmware entry (_start) ignores it today but can read it later. */
    void (*fw_entry)(uint32_t) = (void (*)(uint32_t))FW_LOAD_ADDR;
    fw_entry(BOOT_INFO_ADDR);

    /* Should never return. */
    for (;;) __asm__ volatile("wfi");
}
