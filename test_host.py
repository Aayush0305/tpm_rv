
import os, sys, struct, time, textwrap


def open_pty(path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
    # put in raw mode so bytes pass through unchanged
    import termios, tty
    tty.setraw(fd)
    return fd

def read_exact(fd, n, timeout=5.0):
    buf = b''
    deadline = time.time() + timeout
    while len(buf) < n:
        if time.time() > deadline:
            raise TimeoutError(f"timeout waiting for {n} bytes (got {len(buf)})")
        try:
            chunk = os.read(fd, n - len(buf))
            if chunk:
                buf += chunk
        except BlockingIOError:
            time.sleep(0.005)
    return buf

def send_cmd(fd, cmd_bytes):
    os.write(fd, struct.pack('>I', len(cmd_bytes)))
    os.write(fd, cmd_bytes)
    rsp_len = struct.unpack('>I', read_exact(fd, 4))[0]
    if rsp_len == 0:
        return b''
    return read_exact(fd, rsp_len)


# TPM_RC values (common ones)
TPM_RC = {
    0x000: "TPM_RC_SUCCESS",
    0x100: "TPM_RC_INITIALIZE",
    0x101: "TPM_RC_FAILURE",
    0x10B: "TPM_RC_DISABLED",
    0x120: "TPM_RC_COMMAND_CODE",
    0x12D: "TPM_RC_AUTHSIZE",
    0x14A: "TPM_RC_INSUFFICIENT",
    0x909: "TPM_RC_NEEDS_TEST",
}

def rc_name(rc):
    base = rc & 0x0FF  if (rc & 0x100) else rc & 0x97F
    return TPM_RC.get(rc, TPM_RC.get(base, f"0x{rc:08x}"))

def decode_response(rsp, extra_fn=None):
    if len(rsp) < 10:
        print(f"  [short response: {rsp.hex()}]")
        return
    tag  = struct.unpack('>H', rsp[0:2])[0]
    size = struct.unpack('>I', rsp[2:6])[0]
    rc   = struct.unpack('>I', rsp[6:10])[0]
    tag_name = {0x8001: "NO_SESSIONS", 0x8002: "SESSIONS"}.get(tag, f"0x{tag:04x}")
    print(f"  tag:  {tag_name}")
    print(f"  size: {size} bytes")
    print(f"  RC:   {rc_name(rc)}")
    if rc == 0 and extra_fn:
        extra_fn(rsp[10:])

#  command definitions 

def build_startup(su_type=0x0000):
    # H=tag(2) I=size(4) I=CC(4) H=SU_type(2) → 12 bytes
    return struct.pack('>HIIH', 0x8001, 12, 0x00000144, su_type)

def build_shutdown(su_type=0x0000):
    return struct.pack('>HIIH', 0x8001, 12, 0x00000145, su_type)

def build_getrandom(n_bytes=32):
    # H=tag(2) I=size(4) I=CC(4) H=bytesReq(2) → 12 bytes
    return struct.pack('>HIIH', 0x8001, 12, 0x0000017B, n_bytes)

def build_selftestfull():
    # H=tag(2) I=size(4) I=CC(4) B=fullTest(1) → 11 bytes
    return struct.pack('>HIIБ'.replace('Б','B'), 0x8001, 11, 0x00000143, 1)
    # simpler:
    return struct.pack('>HII', 0x8001, 11, 0x00000143) + b'\x01'

def build_getcapability_tpmproperties():
    # H=tag(2) I=size(4) I=CC(4) I=capability(4) I=property(4) I=count(4) → 22 bytes
    return struct.pack('>HIIIII', 0x8001, 22, 0x0000017A,
                       6,       # TPM_CAP_TPM_PROPERTIES
                       0x100,   # TPM_PT_FAMILY_INDICATOR
                       8)       # count

def build_pcrread_sha256_pcr0():
    # H=tag(2) I=size(4) I=CC(4) = 10 byte header
    # then TPML_PCR_SELECTION: I=count(4) H=hash(2) B=sizeofSelect(1) BBB=pcrSelect(3)
    # total = 10 + 4 + 2 + 1 + 3 = 20 bytes
    hdr = struct.pack('>HII',  0x8001, 20, 0x0000017E)
    sel = struct.pack('>IHBBBB', 1, 0x000B, 3, 0x01, 0x00, 0x00)
    return hdr + sel


def build_pcreventseq_start():
    pass  # skipped — needs auth

def build_readpublic_ek():
    # We don't have an EK handle yet — placeholder to show the pattern
    pass

#  extra response decoders 

def decode_getrandom(payload):
    if len(payload) < 2:
        return
    n = struct.unpack('>H', payload[0:2])[0]
    data = payload[2:2+n]
    print(f"  random ({n} bytes): {data.hex()}")

def decode_getcap_tpmprops(payload):
    if len(payload) < 5:
        return
    # moreData(1) + capability(4) + count(4) + [TPMS_TAGGED_PROPERTY * count]
    more = payload[0]
    cap  = struct.unpack('>I', payload[1:5])[0]
    cnt  = struct.unpack('>I', payload[5:9])[0]
    print(f"  moreData={more}, capability={cap}, count={cnt}")
    for i in range(cnt):
        off = 9 + i * 8
        if off + 8 > len(payload):
            break
        prop, val = struct.unpack('>II', payload[off:off+8])
        prop_names = {
            0x100: "FAMILY_INDICATOR",
            0x101: "LEVEL",
            0x102: "REVISION",
            0x103: "DAY_OF_YEAR",
            0x104: "YEAR",
            0x105: "MANUFACTURER",
            0x106: "VENDOR_STRING_1",
        }
        name = prop_names.get(prop, f"0x{prop:08x}")
        if prop == 0x105:
            # Manufacturer is a 4-char ASCII string packed into a uint32
            s = struct.pack('>I', val).decode('ascii', errors='replace')
            print(f"    {name} = '{s}'")
        elif prop == 0x100:
            s = struct.pack('>I', val).decode('ascii', errors='replace')
            print(f"    {name} = '{s.strip(chr(0))}'")
        else:
            print(f"    {name} = {val} (0x{val:08x})")

def decode_pcrread(payload):
    if len(payload) < 4:
        return
    update_cnt = struct.unpack('>I', payload[0:4])[0]
    print(f"  PCR update count: {update_cnt}")
    # skip TPML_PCR_SELECTION (variable length) and print digest list
    # minimal: just hexdump remaining bytes
    print(f"  raw payload: {payload[4:].hex()}")

# ── command table ────────────────────────────────────────────────────────────

COMMANDS = {
    "startup":       (lambda: build_startup(0x0000),   None,
                      "TPM2_Startup(SU_CLEAR)  — must be first command"),
    "startup_state": (lambda: build_startup(0x0001),   None,
                      "TPM2_Startup(SU_STATE)  — resume saved state"),
    "shutdown":      (lambda: build_shutdown(0x0000),  None,
                      "TPM2_Shutdown(SU_CLEAR)"),
    "getrandom":     (lambda: build_getrandom(32),     decode_getrandom,
                      "TPM2_GetRandom(32)      — get 32 random bytes"),
    "getcap":        (lambda: build_getcapability_tpmproperties(), decode_getcap_tpmprops,
                      "TPM2_GetCapability      — read TPM properties"),
    "pcrread":       (lambda: build_pcrread_sha256_pcr0(), decode_pcrread,
                      "TPM2_PCR_Read(SHA256,PCR0)"),
}

# ── main shell ───────────────────────────────────────────────────────────────

BANNER = r"""
  bare-metal RISC-V  |  UART command shell
  type 'help' for commands, 'quit' to exit
"""

def drain_banner(fd):
    """Read and print anything the firmware sends at boot."""
    print("Waiting for firmware banner (5s)...")
    deadline = time.time() + 5.0
    buf = b''
    while time.time() < deadline:
        try:
            chunk = os.read(fd, 256)
            if chunk:
                buf += chunk
                if b'TPM-RV ready' in buf:
                    break
        except (BlockingIOError, OSError):
            time.sleep(0.05)
    if buf:
        print("Firmware says:", buf.decode(errors='replace').strip())
    else:
        print("(no banner received — firmware may already be running)")

def print_help():
    print("\nAvailable commands:")
    for name, (_, _, desc) in COMMANDS.items():
        print(f"  {name:<16} {desc}")
    print("  raw <hex>        send raw hex bytes as a TPM command")
    print("  help             show this list")
    print("  quit / exit      disconnect and exit\n")

def run_command(fd, name, args):
    name = name.lower().strip()

    if name in ('quit', 'exit'):
        return False

    if name == 'help':
        print_help()
        return True

    if name == 'raw':
        if not args:
            print("  usage: raw <hex bytes, no spaces>  e.g. raw 80010000000c000001440000")
            return True
        try:
            cmd = bytes.fromhex(args.replace(' ', ''))
        except ValueError as e:
            print(f"  bad hex: {e}")
            return True
        print(f"  sending: {cmd.hex()}")
        rsp = send_cmd(fd, cmd)
        print(f"  response ({len(rsp)} bytes): {rsp.hex()}")
        decode_response(rsp)
        return True

    if name not in COMMANDS:
        print(f"  unknown command '{name}' — type 'help' for list")
        return True

    build_fn, decode_fn, _ = COMMANDS[name]
    cmd = build_fn()
    if cmd is None:
        print("  command not yet implemented in this shell")
        return True

    print(f"  → sending {name} ({len(cmd)} bytes): {cmd.hex()}")
    try:
        rsp = send_cmd(fd, cmd)
    except TimeoutError as e:
        print(f"  TIMEOUT: {e}")
        return True

    print(f"  ← response ({len(rsp)} bytes): {rsp.hex()}")
    decode_response(rsp, decode_fn)
    return True

def main():
    # paste temporarily at start of main(), remove after confirming
    print("startup hex:", build_startup().hex())
    # expect: 80010000000c000001440000

    print("getrandom hex:", build_getrandom(32).hex())
    # expect: 80010000000c0000017b0020

    print("getcap hex:", build_getcapability_tpmproperties().hex())
    # expect: 800100000016000001 7a000000060000010000000008
    print(BANNER)
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} /dev/pts/N")
        sys.exit(1)

    path = sys.argv[1]
    print(f"Opening {path}...")
    fd = open_pty(path)

    # set non-blocking for the banner drain
    import fcntl
    flags = fcntl.fcntl(fd, fcntl.F_GETFL)
    fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    drain_banner(fd)
    # back to blocking for commands
    fcntl.fcntl(fd, fcntl.F_SETFL, flags)

    print_help()
    print("IMPORTANT: first command must be 'startup'\n")

    while True:
        try:
            line = input("tpm> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nbye.")
            break
        if not line:
            continue
        parts = line.split(None, 1)
        cmd  = parts[0]
        args = parts[1] if len(parts) > 1 else ''
        if not run_command(fd, cmd, args):
            print("bye.")
            break

    os.close(fd)

if __name__ == '__main__':
    main()