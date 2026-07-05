#!/usr/bin/env python3
"""
benchmark_uart_tpm.py — Performance benchmark for the bare-metal UART TPM.

Usage:
    # Terminal 1: start QEMU
    qemu-system-riscv32 -machine virt -bios none -kernel boot.elf \\
        -nographic -serial pty -monitor none
    # Note the /dev/pts/N it prints.

    # Terminal 2: run benchmark
    python3 benchmark_uart_tpm.py /dev/pts/4

Output: results/uart_tpm_results.json + a human-readable summary.
"""

import os, sys, struct, time, json, statistics, fcntl, termios, tty, pathlib

# ── UART framing ──────────────────────────────────────────────────────────────

def open_pty(path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
    tty.setraw(fd)
    fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL))
    return fd

def read_exact(fd, n, timeout=60.0):
    buf = b''
    deadline = time.monotonic() + timeout
    while len(buf) < n:
        if time.monotonic() > deadline:
            raise TimeoutError(f"timeout: wanted {n}, got {len(buf)}")
        try:
            chunk = os.read(fd, n - len(buf))
            if chunk:
                buf += chunk
        except BlockingIOError:
            time.sleep(0.001)
    return buf

def send_cmd(fd, cmd_bytes, timeout=60.0):
    os.write(fd, struct.pack('>I', len(cmd_bytes)))
    os.write(fd, cmd_bytes)
    rsp_len = struct.unpack('>I', read_exact(fd, 4, timeout))[0]
    if rsp_len == 0:
        return b''
    return read_exact(fd, rsp_len, timeout)

def drain_banner(fd):
    deadline = time.monotonic() + 8.0
    buf = b''
    # Set non-blocking temporarily
    flags = fcntl.fcntl(fd, fcntl.F_GETFL)
    fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    while time.monotonic() < deadline:
        try:
            chunk = os.read(fd, 256)
            if chunk:
                buf += chunk
                if b'TPM-RV ready' in buf:
                    break
        except (BlockingIOError, OSError):
            time.sleep(0.05)
    fcntl.fcntl(fd, fcntl.F_SETFL, flags)
    return buf

def get_rc(rsp):
    if len(rsp) < 10:
        return 0xFFFFFFFF
    return struct.unpack('>I', rsp[6:10])[0]

def get_handle_from_createprimary(rsp):
    """The TPM2_CreatePrimary response begins (after the 10-byte header) with
    the 4-byte handle of the newly created transient object."""
    if len(rsp) < 14 or get_rc(rsp) != 0:
        return None
    return struct.unpack('>I', rsp[10:14])[0]

def build_flush_context(handle):
    """TPM2_FlushContext(handle) — frees a transient object/session slot.
    CC = 0x00000165, tag = NO_SESSIONS (0x8001)."""
    return struct.pack('>HII', 0x8001, 14, 0x00000165) + struct.pack('>I', handle)

# ── TPM 2.0 command builders ──────────────────────────────────────────────────

def build_startup_clear():
    return struct.pack('>HIIH', 0x8001, 12, 0x00000144, 0x0000)

def build_selftest_full():
    return struct.pack('>HII', 0x8001, 11, 0x00000143) + b'\x01'

def build_getrandom(n=32):
    return struct.pack('>HIIH', 0x8001, 12, 0x0000017B, n)

def build_hash_sha256(data):
    # TPM2_Hash(data, SHA-256, hierarchy=TPM_RH_NULL)
    hdr = struct.pack('>HII', 0x8001, 0, 0x0000017D)
    payload = struct.pack('>H', len(data)) + data
    payload += struct.pack('>H', 0x000B)   # TPM_ALG_SHA256
    payload += struct.pack('>I', 0x40000007)  # TPM_RH_NULL
    full = hdr + payload
    full = full[:2] + struct.pack('>I', len(full)) + full[6:]
    return full

def pwap_auth():
    """Standard empty-password authorization area (PWAP / TPM_RS_PW session).

    Layout (9 bytes of content, preceded by a 4-byte authorizationSize):
        authorizationSize = 9              (UINT32)
        sessionHandle     = 0x40000009     (TPM_RS_PW, 4 bytes)
        nonceSize         = 0              (UINT16)
        sessionAttributes = 0x00           (1 byte)
        hmac/password size= 0              (UINT16)
    """
    content  = struct.pack('>I', 0x40000009)  # TPM_RS_PW — FULL 4-byte handle
    content += struct.pack('>H', 0)           # nonce size = 0
    content += b'\x00'                         # sessionAttributes
    content += struct.pack('>H', 0)           # hmac size = 0  (empty password)
    return struct.pack('>I', len(content)) + content

def build_pcr_extend_sha256(pcr_index=16):
    # Extend PCR 16 (resettable) with a 32-byte digest of zeros
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000182)
    # PCR handle + PWAP auth
    hdr += struct.pack('>I', pcr_index)  # PCR handle
    # Authorization area (correct 4-byte TPM_RS_PW handle)
    auth = pwap_auth()
    # TPML_DIGEST_VALUES: count=1, hashAlg=SHA256, digest=32 bytes
    digests = struct.pack('>I', 1)
    digests += struct.pack('>H', 0x000B)  # SHA-256
    digests += b'\xAB' * 32              # dummy measurement
    payload = hdr + auth + digests
    payload = payload[:2] + struct.pack('>I', len(payload)) + payload[6:]
    return payload

def build_pcr_read_sha256_0():
    hdr = struct.pack('>HII', 0x8001, 0, 0x0000017E)
    sel = struct.pack('>IHBBBB', 1, 0x000B, 3, 0x01, 0x00, 0x00)
    payload = hdr + sel
    payload = payload[:2] + struct.pack('>I', len(payload)) + payload[6:]
    return payload

def build_create_primary_ecc256():
    # TPM2_CreatePrimary under Owner, ECC P-256 unrestricted signing key
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000131)
    hdr += struct.pack('>I', 0x40000001)  # TPM_RH_OWNER
    # Auth area (empty password, correct 4-byte TPM_RS_PW handle)
    auth = pwap_auth()
    # inSensitive (empty)
    sensitive = struct.pack('>H', 4) + struct.pack('>HH', 0, 0)
    # inPublic: ECC P-256 signing key (TPMT_PUBLIC)
    pub_area  = struct.pack('>H', 0x0023)   # type = TPM_ALG_ECC
    pub_area += struct.pack('>H', 0x000B)   # nameAlg = SHA-256
    # objectAttributes: fixedTPM|fixedParent|sensitiveDataOrigin|userWithAuth|sign
    pub_area += struct.pack('>I', 0x00040472)
    pub_area += struct.pack('>H', 0)        # authPolicy size = 0
    # --- TPMS_ECC_PARMS (parameters[2]) ---
    pub_area += struct.pack('>H', 0x0010)   # symmetric = TPM_ALG_NULL
    pub_area += struct.pack('>H', 0x0018)   # scheme = TPM_ALG_ECDSA
    pub_area += struct.pack('>H', 0x000B)   #   scheme hashAlg = SHA-256
    pub_area += struct.pack('>H', 0x0003)   # curveID = TPM_ECC_NIST_P256
    pub_area += struct.pack('>H', 0x0010)   # kdf = TPM_ALG_NULL
    # --- TPMS_ECC_POINT unique (empty x, empty y) ---
    pub_area += struct.pack('>H', 0)        # unique.x size = 0
    pub_area += struct.pack('>H', 0)        # unique.y size = 0
    inPublic = struct.pack('>H', len(pub_area)) + pub_area
    # outsideInfo, creationPCR empty
    outside = struct.pack('>H', 0)
    pcr_sel = struct.pack('>I', 0)
    payload = hdr + auth + sensitive + inPublic + outside + pcr_sel
    payload = payload[:2] + struct.pack('>I', len(payload)) + payload[6:]
    return payload

def build_create_primary_rsa2048():
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000131)
    hdr += struct.pack('>I', 0x40000001)   # TPM_RH_OWNER
    auth = pwap_auth()
    sensitive = struct.pack('>H', 4) + struct.pack('>HH', 0, 0)
    # RSA-2048 restricted decryption (storage) key
    pub_area = struct.pack('>H', 0x0001)   # TPM_ALG_RSA
    pub_area += struct.pack('>H', 0x000B)  # SHA-256
    pub_area += struct.pack('>I', 0x00030072)  # fixedTPM|fixedParent|sensitiveDat|decrypt
    pub_area += struct.pack('>H', 0)
    pub_area += struct.pack('>HH', 0x0006, 0x0080)  # sym=AES, symSize=128
    pub_area += struct.pack('>H', 0x0043)  # symMode=CFB
    pub_area += struct.pack('>H', 0x0010)  # scheme=NULL
    pub_area += struct.pack('>H', 2048)    # keyBits
    pub_area += struct.pack('>I', 0)       # exponent=0 (use 65537)
    pub_area += struct.pack('>H', 0)       # unique size = 0
    inPublic = struct.pack('>H', len(pub_area)) + pub_area
    outside = struct.pack('>H', 0)
    pcr_sel = struct.pack('>I', 0)
    payload = hdr + auth + sensitive + inPublic + outside + pcr_sel
    payload = payload[:2] + struct.pack('>I', len(payload)) + payload[6:]
    return payload

# ── Extended command builders: RSA / AES / Sign / Verify / Seal / Unseal ──────
# These mirror the verified structures from bench_swtpm.py.

def build_create_primary_rsa_unrestricted():
    """RSA-2048 unrestricted decrypt+sign primary (for RSA_Encrypt/Decrypt)."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000131) + struct.pack('>I', 0x40000001)
    auth = pwap_auth()
    sens = struct.pack('>H', 4) + struct.pack('>HH', 0, 0)
    pub  = struct.pack('>H', 0x0001) + struct.pack('>H', 0x000B)
    pub += struct.pack('>I', 0x00060072)          # decrypt|sign|fixedTPM|fixedParent|SDO|UWA
    pub += struct.pack('>H', 0)
    pub += struct.pack('>HH', 0x0010, 0x0010)     # sym=NULL, scheme=NULL
    pub += struct.pack('>H', 2048) + struct.pack('>IH', 0, 0)
    inP  = struct.pack('>H', len(pub)) + pub
    p = hdr + auth + sens + inP + struct.pack('>HI', 0, 0)
    return p[:2] + struct.pack('>I', len(p)) + p[6:]

def build_create_primary_ecc_sign():
    """ECC P-256 signing key with NULL scheme (so Sign specifies the scheme)."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000131) + struct.pack('>I', 0x40000001)
    auth = pwap_auth()
    sens = struct.pack('>H', 4) + struct.pack('>HH', 0, 0)
    pub  = struct.pack('>H', 0x0023) + struct.pack('>H', 0x000B)
    pub += struct.pack('>I', 0x00040472)          # sign|noDA|fixedTPM|fixedParent|SDO|UWA
    pub += struct.pack('>H', 0)
    pub += struct.pack('>H', 0x0010)              # sym=NULL
    pub += struct.pack('>H', 0x0010)              # scheme=NULL
    pub += struct.pack('>H', 0x0003)              # P-256
    pub += struct.pack('>H', 0x0010)              # kdf=NULL
    pub += struct.pack('>HH', 0, 0)
    inP  = struct.pack('>H', len(pub)) + pub
    p = hdr + auth + sens + inP + struct.pack('>HI', 0, 0)
    return p[:2] + struct.pack('>I', len(p)) + p[6:]

def build_rsa_encrypt(key_handle, message):
    """TPM2_RSA_Encrypt — public op, no auth. RSAES padding."""
    hdr = struct.pack('>HII', 0x8001, 0, 0x00000174) + struct.pack('>I', key_handle)
    p = struct.pack('>H', len(message)) + message
    p += struct.pack('>H', 0x0015)                 # scheme = RSAES
    p += struct.pack('>H', 0)                      # label size = 0
    full = hdr + p
    return full[:2] + struct.pack('>I', len(full)) + full[6:]

def build_rsa_decrypt(key_handle, ct):
    """TPM2_RSA_Decrypt — private op, needs auth."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000159) + struct.pack('>I', key_handle)
    auth = pwap_auth()
    p = struct.pack('>H', len(ct)) + ct
    p += struct.pack('>H', 0x0015) + struct.pack('>H', 0)
    full = hdr + auth + p
    return full[:2] + struct.pack('>I', len(full)) + full[6:]

def build_create_aes(parent):
    """TPM2_Create: AES-128-CFB child key."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000153) + struct.pack('>I', parent)
    auth = pwap_auth()
    sens = struct.pack('>H', 4) + struct.pack('>HH', 0, 0)
    pub  = struct.pack('>H', 0x0025) + struct.pack('>H', 0x000B)
    pub += struct.pack('>I', 0x00060072)          # decrypt|sign|fixedTPM|fixedParent|SDO|UWA
    pub += struct.pack('>H', 0)
    pub += struct.pack('>HHH', 0x0006, 128, 0x0043)  # AES-128-CFB
    pub += struct.pack('>H', 0)
    inP  = struct.pack('>H', len(pub)) + pub
    p = hdr + auth + sens + inP + struct.pack('>HI', 0, 0)
    return p[:2] + struct.pack('>I', len(p)) + p[6:]

def build_load(parent, priv_blob, pub_blob):
    """TPM2_Load."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000157) + struct.pack('>I', parent)
    auth = pwap_auth()
    full = hdr + auth + priv_blob + pub_blob
    return full[:2] + struct.pack('>I', len(full)) + full[6:]

def build_aes_op(key_handle, data, iv, decrypt=False):
    """TPM2_EncryptDecrypt (CC=0x148): decrypt flag, mode, ivIn, inData."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000148) + struct.pack('>I', key_handle)
    auth = pwap_auth()
    p  = struct.pack('>B', 1 if decrypt else 0)
    p += struct.pack('>H', 0x0043)                 # mode = CFB
    p += struct.pack('>H', len(iv)) + iv
    p += struct.pack('>H', len(data)) + data
    full = hdr + auth + p
    return full[:2] + struct.pack('>I', len(full)) + full[6:]

def build_sign(key_handle, digest):
    """TPM2_Sign ECDSA-SHA256 (key has NULL scheme → specify here)."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x0000015D) + struct.pack('>I', key_handle)
    auth = pwap_auth()
    p  = struct.pack('>H', len(digest)) + digest
    p += struct.pack('>HH', 0x0018, 0x000B)        # ECDSA, SHA-256
    p += struct.pack('>H', 0x8024)                  # TPM_ST_HASHCHECK
    p += struct.pack('>I', 0x40000007)              # TPM_RH_NULL
    p += struct.pack('>H', 0)                       # digest size=0
    full = hdr + auth + p
    return full[:2] + struct.pack('>I', len(full)) + full[6:]

def build_verify(key_handle, digest, sig_r, sig_s):
    """TPM2_VerifySignature ECDSA-SHA256."""
    hdr = struct.pack('>HII', 0x8001, 0, 0x00000177) + struct.pack('>I', key_handle)
    p  = struct.pack('>H', len(digest)) + digest
    p += struct.pack('>HH', 0x0018, 0x000B)
    p += struct.pack('>H', len(sig_r)) + sig_r
    p += struct.pack('>H', len(sig_s)) + sig_s
    full = hdr + p
    return full[:2] + struct.pack('>I', len(full)) + full[6:]

def build_create_sealed(parent, secret):
    """TPM2_Create: keyed-hash sealed object."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x00000153) + struct.pack('>I', parent)
    auth = pwap_auth()
    si = struct.pack('>H', 0) + struct.pack('>H', len(secret)) + secret
    sens = struct.pack('>H', len(si)) + si
    pub  = struct.pack('>H', 0x0008) + struct.pack('>H', 0x000B)
    pub += struct.pack('>I', 0x00000072)           # fixedTPM|fixedParent|SDO|UWA
    pub += struct.pack('>H', 0)
    pub += struct.pack('>H', 0x0010)               # scheme=NULL
    pub += struct.pack('>H', 0)
    inP  = struct.pack('>H', len(pub)) + pub
    p = hdr + auth + sens + inP + struct.pack('>HI', 0, 0)
    return p[:2] + struct.pack('>I', len(p)) + p[6:]

def build_unseal(handle):
    """TPM2_Unseal."""
    hdr = struct.pack('>HII', 0x8002, 0, 0x0000015E) + struct.pack('>I', handle)
    auth = pwap_auth()
    full = hdr + auth
    return full[:2] + struct.pack('>I', len(full)) + full[6:]

# ── Response parsers for the extended commands ────────────────────────────────

def parse_create(rsp):
    """(priv_blob, pub_blob) from TPM2_Create (sessions response, offset 14)."""
    if get_rc(rsp) != 0:
        return None, None
    off = 14
    psz = struct.unpack('>H', rsp[off:off+2])[0]
    priv = rsp[off:off+2+psz]; off += 2 + psz
    qsz = struct.unpack('>H', rsp[off:off+2])[0]
    pub = rsp[off:off+2+qsz]
    return priv, pub

def parse_rsa_encrypt(rsp):
    """Ciphertext bytes from RSA_Encrypt (no-sessions, offset 10)."""
    if get_rc(rsp) != 0:
        return None
    sz = struct.unpack('>H', rsp[10:12])[0]
    return rsp[12:12+sz]

def parse_aes(rsp):
    """(outData, ivOut) from EncryptDecrypt (sessions, offset 14)."""
    if get_rc(rsp) != 0:
        return None, None
    off = 14
    dsz = struct.unpack('>H', rsp[off:off+2])[0]; off += 2
    d = rsp[off:off+dsz]; off += dsz
    isz = struct.unpack('>H', rsp[off:off+2])[0]; off += 2
    iv = rsp[off:off+isz]
    return d, iv

def parse_sign(rsp):
    """(r, s) from ECDSA Sign (sessions, offset 14)."""
    if get_rc(rsp) != 0:
        return None, None
    off = 14 + 2 + 2          # skip sigAlg + hashAlg
    rsz = struct.unpack('>H', rsp[off:off+2])[0]; off += 2
    r = rsp[off:off+rsz]; off += rsz
    ssz = struct.unpack('>H', rsp[off:off+2])[0]; off += 2
    s = rsp[off:off+ssz]
    return r, s

# ── Benchmark engine ──────────────────────────────────────────────────────────

class BenchmarkResult:
    def __init__(self, name, times_ms, rc_ok):
        self.name = name
        self.times_ms = times_ms
        self.rc_ok = rc_ok

    def summary(self):
        if not self.times_ms:
            return {"name": self.name, "error": "no samples", "ok": False}
        return {
            "name":   self.name,
            "ok":     self.rc_ok,
            "n":      len(self.times_ms),
            "min_ms": round(min(self.times_ms), 2),
            "max_ms": round(max(self.times_ms), 2),
            "mean_ms": round(statistics.mean(self.times_ms), 2),
            "median_ms": round(statistics.median(self.times_ms), 2),
            "stdev_ms": round(statistics.stdev(self.times_ms), 2) if len(self.times_ms) > 1 else 0.0,
        }

def measure(fd, name, build_fn, iterations=5, warmup=1, timeout=90, ok_rcs=(0,),
            flush_after=False, post_fn=None):
    """Run a command multiple times and return timing statistics.

    ok_rcs: tuple of TPM return codes considered success.
    flush_after: if True, extract a CreatePrimary handle and FlushContext it
            after each iteration (prevents TPM_RC_OBJECT_MEMORY).
    post_fn: optional callback post_fn(rsp) run after each iteration (e.g. to
            flush a transient object created by TPM2_Create).
    """
    print(f"  {name:<42}", end='', flush=True)
    times = []
    ok = True
    try:
        for i in range(warmup + iterations):
            cmd = build_fn()
            t0 = time.monotonic()
            rsp = send_cmd(fd, cmd, timeout)
            t1 = time.monotonic()
            rc = get_rc(rsp)
            if rc not in ok_rcs:
                print(f"  FAIL (RC=0x{rc:08x})")
                return BenchmarkResult(name, [], False)
            if i >= warmup:  # skip warmup
                times.append((t1 - t0) * 1000.0)
            # Free the transient object so we don't run out of slots.
            if flush_after:
                h = get_handle_from_createprimary(rsp)
                if h is not None:
                    send_cmd(fd, build_flush_context(h), timeout)
            if post_fn is not None:
                post_fn(rsp)
        r = BenchmarkResult(name, times, ok)
        s = r.summary()
        print(f"  mean={s['mean_ms']:8.1f} ms  "
              f"min={s['min_ms']:7.1f}  max={s['max_ms']:7.1f}  "
              f"±{s['stdev_ms']:6.1f}")
        return r
    except TimeoutError:
        print(f"  TIMEOUT (>{timeout}s)")
        return BenchmarkResult(name, [], False)
    except Exception as e:
        print(f"  ERROR: {e}")
        return BenchmarkResult(name, [], False)

# ── Main ──────────────────────────────────────────────────────────────────────

# Each entry: (display name, build_fn, iterations, timeout_s, ok_rcs, flush_after)
# NOTE: Startup is NOT in this suite — it can only run once per power cycle,
# so it is measured separately in main() before the suite runs.
# flush_after=True for CreatePrimary so each created object is freed,
# preventing TPM_RC_OBJECT_MEMORY (0x902) from filling the object slots.
BENCH_SUITE = [
  #  ("SelfTest (full)",             build_selftest_full,         2,  60,  (0,), False),
    ("GetRandom 32B",               lambda: build_getrandom(32), 20, 10,  (0,), False),
    ("GetRandom 64B",               lambda: build_getrandom(64), 20, 10,  (0,), False),
    ("Hash SHA-256 (64B data)",     lambda: build_hash_sha256(b'A'*64),  10, 10, (0,), False),
    ("Hash SHA-256 (1KB data)",     lambda: build_hash_sha256(b'B'*1024),10, 10, (0,), False),
    ("PCR_Read SHA-256 PCR0",       build_pcr_read_sha256_0,    20, 10,  (0,), False),
    ("PCR_Extend SHA-256 PCR16",    build_pcr_extend_sha256,    10, 15,  (0,), False),
   # ("CreatePrimary ECC P-256",     build_create_primary_ecc256, 1, 120, (0,), True),
    ("CreatePrimary RSA-2048",      build_create_primary_rsa2048,1, 240, (0,), True),
]

def main():
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} /dev/pts/N")
        sys.exit(1)

    path = sys.argv[1]
    print(f"\n{'='*70}")
    print(f"  Bare-Metal UART TPM Benchmark")
    print(f"  Device: {path}")
    print(f"{'='*70}\n")

    fd = open_pty(path)

    print("Waiting for firmware banner...", end='', flush=True)
    banner = drain_banner(fd)
    if b'TPM-RV ready' in banner:
        print(" OK (TPM-RV ready)")
    else:
        print(" (no banner — firmware may already be running)")

    print(f"\n  {'Command':<42}  {'Mean':>10}  {'Min':>8}  {'Max':>8}  {'±StDev':>8}")
    print(f"  {'-'*42}  {'-'*10}  {'-'*8}  {'-'*8}  {'-'*8}")

    results = []

    # ── Startup: measured ONCE (cannot repeat in same power cycle) ──
    # Accept RC 0 (success) and 0x100 (already initialised) as OK.
    print(f"  {'Startup (SU_CLEAR)':<42}", end='', flush=True)
    cmd = build_startup_clear()
    t0 = time.monotonic()
    rsp = send_cmd(fd, cmd, 15)
    t1 = time.monotonic()
    rc = get_rc(rsp)
    if rc in (0, 0x100):
        ms = (t1 - t0) * 1000.0
        status = "already-init" if rc == 0x100 else "OK"
        print(f"  {ms:8.1f} ms  (single run, {status})")
        results.append({"name": "Startup (SU_CLEAR)", "ok": True, "n": 1,
                        "mean_ms": round(ms, 2), "min_ms": round(ms, 2),
                        "max_ms": round(ms, 2), "median_ms": round(ms, 2),
                        "stdev_ms": 0.0})
    else:
        print(f"  FAIL (RC=0x{rc:08x})")
        print("\n  Cannot continue without a successful Startup. Is the TPM running?")
        os.close(fd)
        sys.exit(1)

    # ── Run the rest of the suite ──
    for (name, fn, iters, tmo, ok_rcs, flush_after) in BENCH_SUITE:
        r = measure(fd, name, fn, iters, warmup=1, timeout=tmo,
                    ok_rcs=ok_rcs, flush_after=flush_after)
        results.append(r.summary())

    # ── Extended keyed commands: RSA / AES / Sign / Verify / Seal / Unseal ──
    # Slot budget on ms-tpm-20-ref is ~3 transient objects. We keep at most
    # one storage parent + one working key loaded at a time, flushing between
    # groups so we never hit TPM_RC_OBJECT_MEMORY (0x902).
    print(f"\n  {'--- Extended commands (keyed) ---':<42}")

    def flush(h):
        if h is not None:
            send_cmd(fd, build_flush_context(h), 30)

    # RSA storage parent (used as parent for AES + sealed objects)
    rsp = send_cmd(fd, build_create_primary_rsa2048(), 240)
    rsa_parent = get_handle_from_createprimary(rsp)

    # --- RSA encrypt / decrypt (unrestricted RSA primary) ---
    rsp = send_cmd(fd, build_create_primary_rsa_unrestricted(), 240)
    rsa_key = get_handle_from_createprimary(rsp)
    if rsa_key is not None:
        plain = b'\x42' * 32
        r = measure(fd, "RSA Encrypt (2048 RSAES, 32B)",
                    lambda: build_rsa_encrypt(rsa_key, plain), 20, 1, 30)
        results.append(r.summary())
        # pre-compute ciphertext for decrypt
        ct = parse_rsa_encrypt(send_cmd(fd, build_rsa_encrypt(rsa_key, plain), 30))
        if ct:
            r = measure(fd, "RSA Decrypt (2048 RSAES, 32B)",
                        lambda: build_rsa_decrypt(rsa_key, ct), 5, 1, 180)
            results.append(r.summary())
        flush(rsa_key)

    # --- AES encrypt / decrypt (child of RSA storage parent) ---
    if rsa_parent is not None:
        priv, pub = parse_create(send_cmd(fd, build_create_aes(rsa_parent), 60))
        if priv is not None:
            aes_key = get_handle_from_createprimary(
                send_cmd(fd, build_load(rsa_parent, priv, pub), 60))
            if aes_key is not None:
                data, iv = b'\x55'*64, b'\x00'*16
                r = measure(fd, "AES-128-CFB Encrypt (64B)",
                            lambda: build_aes_op(aes_key, data, iv, False), 20, 1, 30)
                results.append(r.summary())
                ct_aes, iv_out = parse_aes(send_cmd(fd, build_aes_op(aes_key, data, iv, False), 30))
                if ct_aes:
                    r = measure(fd, "AES-128-CFB Decrypt (64B)",
                                lambda: build_aes_op(aes_key, ct_aes, iv_out, True), 20, 1, 30)
                    results.append(r.summary())
                flush(aes_key)

    # --- Sign / Verify (ECC signing primary) ---
    rsp = send_cmd(fd, build_create_primary_ecc_sign(), 120)
    ecc_key = get_handle_from_createprimary(rsp)
    if ecc_key is not None:
        digest = b'\xAB' * 32
        r = measure(fd, "ECDSA Sign (P-256 SHA-256)",
                    lambda: build_sign(ecc_key, digest), 10, 1, 60)
        results.append(r.summary())
        sr, ss = parse_sign(send_cmd(fd, build_sign(ecc_key, digest), 60))
        if sr:
            r = measure(fd, "ECDSA Verify (P-256 SHA-256)",
                        lambda: build_verify(ecc_key, digest, sr, ss), 10, 1, 60)
            results.append(r.summary())
        flush(ecc_key)

    # --- Seal / Unseal (keyed-hash object under RSA storage parent) ---
    if rsa_parent is not None:
        secret = b'bench_secret_data_20'
        r = measure(fd, "Seal (Create keyed-hash, 20B)",
                    lambda: build_create_sealed(rsa_parent, secret), 10, 1, 60)
        results.append(r.summary())
        # load one sealed object, measure Unseal repeatedly
        priv, pub = parse_create(send_cmd(fd, build_create_sealed(rsa_parent, secret), 60))
        if priv is not None:
            sealed = get_handle_from_createprimary(
                send_cmd(fd, build_load(rsa_parent, priv, pub), 60))
            if sealed is not None:
                r = measure(fd, "Unseal (20B secret)",
                            lambda: build_unseal(sealed), 10, 1, 60)
                results.append(r.summary())
                flush(sealed)

    flush(rsa_parent)

    os.close(fd)

    # Save JSON
    pathlib.Path("results").mkdir(exist_ok=True)
    out_path = "results/uart_tpm_results.json"
    with open(out_path, 'w') as f:
        json.dump({"source": "bare_metal_uart_tpm", "device": path,
                   "timestamp": time.strftime('%Y-%m-%dT%H:%M:%S'),
                   "results": results}, f, indent=2)
    print(f"\n  Results saved to {out_path}")
    return results

if __name__ == '__main__':
    main()