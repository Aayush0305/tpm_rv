# =============================================================================
#  Makefile — Path A two-stage boot (ROM stub + TPM firmware) on QEMU virt
# =============================================================================
#
#  This is your working single-stage Makefile, extended to build a two-stage
#  boot image.  It assumes the SAME directory layout as your working build:
#  you run `make` from INSIDE tpm-baremetal/, and the scaffold files
#  (uart.c, syscalls.c, platform/, user_settings.h, start.S, main.c) are
#  right here in this directory.
#
#  ADDED on top of your working Makefile:
#    rom/            ROM stub (rom_start.S, rom_main.c, rom.ld)
#    shared/         soc_map.h (memory map + boot_info ABI)
#    fw_linker.ld    relocatable firmware linker script (base = FW_BASE)
#    boot.elf        ROM stub + embedded firmware blob (the QEMU target)
#
#  Files to add into THIS directory before building:
#    rom/rom_start.S   rom/rom_main.c   rom/rom.ld
#    shared/soc_map.h
#    fw_linker.ld
#  Your existing start.S and main.c are patched per the guide (start.S
#  preserves a0; main.c takes the boot_info pointer).

# ---------- toolchain ----------
CROSS  ?= riscv-none-elf-
CC      = $(CROSS)gcc
OBJCOPY = $(CROSS)objcopy
SIZE    = $(CROSS)size

# ---------- paths ----------
MS_TPM ?= ../ms-tpm-20-ref
WOLF   ?= ../wolfssl

TPM_SRC      = $(MS_TPM)/TPMCmd/tpm/src
TPM_INC      = $(MS_TPM)/TPMCmd/tpm/include
PLAT_SRC     = $(MS_TPM)/TPMCmd/Platform/src
PLAT_INC     = $(MS_TPM)/TPMCmd/Platform/include

WOLF_SRC     = $(WOLF)/wolfcrypt/src
WOLF_INC     = $(WOLF)

# ---------- addresses (keep in sync with shared/soc_map.h) ----------
FW_LOAD_ADDR = 0x80100000

# ---------- flags ----------
ARCHFLAGS = -march=rv32imac_zicsr_zifencei -mabi=ilp32 -mcmodel=medany

WARN      = -Wall -Wno-unused-parameter -Wno-unused-function \
            -Wno-unused-variable -Wno-missing-braces

DEFS      = -DWOLFSSL_USER_SETTINGS \
            -DHASH_LIB=Wolf -DSYM_LIB=Wolf -DMATH_LIB=TpmBigNum -DBN_MATH_LIB=Wolf \
            -DEMBEDDED_MODE=1  -DFILE_BACKED_NV=NO \
            -DALG_SM3=NO

INCS      = -I. \
            -Ishared \
            -I$(MS_TPM)/TPMCmd/TpmConfiguration \
            -I$(MS_TPM)/TPMCmd/tpm/cryptolibs/wolf/include \
            -I$(MS_TPM)/TPMCmd/tpm/cryptolibs/TpmBigNum/include \
            -I$(MS_TPM)/TPMCmd/tpm/cryptolibs/common/include \
            -I$(TPM_INC) \
            -I$(TPM_INC)/public/prototypes \
            -I$(TPM_INC)/public \
            -I$(TPM_INC)/private/prototypes \
            -I$(TPM_INC)/private \
            -I$(TPM_INC)/platform_interface/prototypes \
            -I$(TPM_INC)/platform_interface \
            -I$(PLAT_INC) \
            -I$(WOLF_INC) \
            -I$(WOLF_INC)/wolfssl

CFLAGS    = $(ARCHFLAGS) -ffreestanding -nostartfiles -fno-builtin \
            -ffunction-sections -fdata-sections \
            -Os -g $(WARN) $(DEFS) $(INCS) \
            -include user_settings.h

ASFLAGS   = $(ARCHFLAGS) -Ishared

# Firmware links at FW_LOAD_ADDR via the FW_BASE defsym in fw_linker.ld
FW_LDFLAGS = $(ARCHFLAGS) -nostartfiles -nostdlib \
             -T fw_linker.ld -Wl,--defsym,FW_BASE=$(FW_LOAD_ADDR) \
             -Wl,--gc-sections -Wl,-Map=tpm_fw.map \
             -lc -lgcc -lm

# ---------- ROM stub flags (no libc, no scaffold includes) ----------
ROM_CFLAGS  = $(ARCHFLAGS) -ffreestanding -nostartfiles -fno-builtin \
              -ffunction-sections -fdata-sections -Os -g -Wall -Ishared
ROM_LDFLAGS = $(ARCHFLAGS) -nostartfiles -nostdlib \
              -T rom/rom.ld -Wl,--gc-sections -Wl,-Map=rom/rom.map -lgcc

# =============================================================================
#  SOURCES (Stage 2: TPM firmware)
# =============================================================================
LOCAL_S   = start.S
LOCAL_C   = main.c uart.c syscalls.c \
            platform/NVMem.c platform/Clock.c platform/Entropy.c

TPM_C     = $(shell find $(TPM_SRC) -name '*.c')

PLAT_C    = $(filter-out \
              $(PLAT_SRC)/NVMem.c \
              $(PLAT_SRC)/Clock.c \
              $(PLAT_SRC)/Entropy.c, \
              $(wildcard $(PLAT_SRC)/*.c))

WOLF_C    = $(WOLF_SRC)/aes.c          \
            $(WOLF_SRC)/asn.c          \
            $(WOLF_SRC)/coding.c       \
            $(WOLF_SRC)/ecc.c          \
            $(WOLF_SRC)/hash.c         \
            $(WOLF_SRC)/hmac.c         \
            $(WOLF_SRC)/integer.c      \
            $(WOLF_SRC)/logging.c      \
            $(WOLF_SRC)/memory.c       \
            $(WOLF_SRC)/random.c       \
            $(WOLF_SRC)/rsa.c          \
            $(WOLF_SRC)/sha.c          \
            $(WOLF_SRC)/sha256.c       \
            $(WOLF_SRC)/sha512.c       \
            $(WOLF_SRC)/tfm.c          \
            $(WOLF_SRC)/wc_encrypt.c   \
            $(WOLF_SRC)/wc_port.c      \
            $(WOLF_SRC)/wolfmath.c

CRYPTOLIB_C = \
  $(shell find $(MS_TPM)/TPMCmd/tpm/cryptolibs/TpmBigNum \
               -name '*.c' -not -path '*/include/*') \
  $(shell find $(MS_TPM)/TPMCmd/tpm/cryptolibs/wolf \
               -name '*.c' -not -path '*/include/*') \
  $(shell find $(MS_TPM)/TPMCmd/tpm/cryptolibs/common \
               -name '*.c' -not -path '*/include/*')

ALL_C     = $(LOCAL_C) $(TPM_C) $(PLAT_C) $(WOLF_C) $(CRYPTOLIB_C)
ALL_S     = $(LOCAL_S)

FW_OBJS   = $(ALL_C:.c=.o) $(ALL_S:.S=.o)

ROM_OBJS  = rom/rom_start.o rom/rom_main.o

# =============================================================================
#  RULES
# =============================================================================
.PHONY: all clean run run-pty debug fw

all: boot.elf

# ---- final boot image: ROM stub + embedded firmware blob ----
boot.elf: $(ROM_OBJS) tpm_fw_blob.o rom/rom.ld
	$(CC) $(ROM_OBJS) tpm_fw_blob.o -o $@ $(ROM_LDFLAGS)
	@echo "--- boot.elf size ---"
	$(SIZE) $@

# ---- Stage 2: firmware ELF at FW_LOAD_ADDR ----
fw: tpm_fw.elf

tpm_fw.elf: $(FW_OBJS) fw_linker.ld
	$(CC) $(FW_OBJS) -o $@ $(FW_LDFLAGS)
	@echo "--- firmware size ---"
	$(SIZE) $@

tpm_fw.bin: tpm_fw.elf
	$(OBJCOPY) -O binary $< $@

# Wrap the flat firmware binary into a linkable object whose bytes land in
# the .firmware section (rom.ld places it between _firmware_blob_start/_end).
tpm_fw_blob.o: tpm_fw.bin
	$(OBJCOPY) -I binary -O elf32-littleriscv -B riscv \
	  --rename-section .data=.firmware,alloc,load,readonly,data,contents \
	  $< $@

# ---- generic compile rules (firmware sources) ----
# ROM stub objects have their OWN explicit rules below, so this generic
# rule effectively applies only to firmware .c / .S sources.
%.o: %.c
	$(CC) $(CFLAGS) -c $< -o $@

%.o: %.S
	$(CC) $(ASFLAGS) -c $< -o $@

# ---- ROM stub: explicit rules ----
rom/rom_start.o: rom/rom_start.S
	$(CC) $(ARCHFLAGS) -Ishared -c $< -o $@

rom/rom_main.o: rom/rom_main.c
	$(CC) $(ROM_CFLAGS) -c $< -o $@

# ---- housekeeping ----
clean:
	find . $(TPM_SRC) $(PLAT_SRC) $(WOLF_SRC) \
	     $(MS_TPM)/TPMCmd/tpm/cryptolibs -name '*.o' -delete 2>/dev/null || true
	rm -f tpm_fw.elf tpm_fw.bin tpm_fw_blob.o tpm_fw.map \
	      rom/rom.map boot.elf

# ---- run / debug ----
QEMU       ?= qemu-system-riscv32
QEMU_FLAGS  = -machine virt -nographic -bios none -kernel boot.elf

run: boot.elf
	$(QEMU) $(QEMU_FLAGS) -serial mon:stdio

run-pty: boot.elf
	$(QEMU) $(QEMU_FLAGS) -serial pty -monitor none

debug: boot.elf
	$(QEMU) $(QEMU_FLAGS) -serial mon:stdio -s -S
