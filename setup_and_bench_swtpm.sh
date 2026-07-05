#!/bin/bash
# setup_and_bench_swtpm.sh — Install swtpm, run it, benchmark with tpm2-tools,
#   output results/swtpm_results.json.
#
# Run this on the same machine as QEMU.
# Requires: swtpm, tpm2-tools, tpm2-tss, python3, bc
#
# Usage:  bash setup_and_bench_swtpm.sh

set +e

SOCK_DIR="/tmp/swtpm_bench"
STATEDIR="$SOCK_DIR/state"
SOCK="$SOCK_DIR/tpm.sock"
RESULT_FILE="results/swtpm_results.json"

# ── Colour output ─────────────────────────────────────────────────────────────
G="\033[32m" Y="\033[33m" R="\033[31m" N="\033[0m"
info()  { echo -e "${G}[INFO]${N} $*"; }
warn()  { echo -e "${Y}[WARN]${N} $*"; }
error() { echo -e "${R}[ERR ]${N} $*"; exit 1; }

# ── Install dependencies ──────────────────────────────────────────────────────
info "Checking dependencies..."
NEED=()
for pkg in swtpm tpm2-tools tpm2-tss python3 bc; do
    dpkg -s "$pkg" &>/dev/null || NEED+=("$pkg")
done
if [ ${#NEED[@]} -gt 0 ]; then
    info "Installing: ${NEED[*]}"
    sudo apt-get install -y "${NEED[@]}"
fi

# ── Prepare state directory ───────────────────────────────────────────────────
rm -rf "$SOCK_DIR"
mkdir -p "$STATEDIR"
mkdir -p results

# ── Start swtpm ───────────────────────────────────────────────────────────────
info "Starting swtpm on $SOCK ..."
swtpm socket \
    --tpmstate dir="$STATEDIR" \
    --ctrl type=unixio,path="$SOCK" \
    --tpm2 \
    --daemon \
    --log level=0

sleep 1

# Verify swtpm is running
if ! pgrep -x swtpm >/dev/null; then
    error "swtpm failed to start"
fi
info "swtpm PID: $(pgrep -x swtpm)"

# ── Set the TCTI ──────────────────────────────────────────────────────────────
export TPM2TOOLS_TCTI="swtpm:path=$SOCK"

# ── Timing helper ─────────────────────────────────────────────────────────────
TMPOUT=$(mktemp)

# time_cmd <name> <iterations> <command...>
# time_cmd <name> <iterations> <command...>
time_cmd() {
    local name="$1"
    local iters="$2"
    shift 2
    local cmd=("$@")

    printf "  %-42s" "$name"

    local times=()
    
    # FIX: Only run warmup if doing multiple iterations
    if [ "$iters" -gt 1 ]; then
        "${cmd[@]}" >/dev/null 2>&1 || true
    fi

    local i
    for ((i=0; i<iters; i++)); do
        local timing_out elapsed
        
        TIMEFORMAT="%3R"
        timing_out=$( { time "${cmd[@]}" >/dev/null 2>&1; } 2>&1 )
        elapsed=$(awk '{print $1 * 1000}' <<< "$timing_out")
        times+=("$elapsed")
    done

    # Compute stats in Python
    local stats
    stats=$(python3 - "${times[@]}" << 'PYEOF'
import sys, statistics
t = [float(x) for x in sys.argv[1:]]
print(f"mean={statistics.mean(t):.2f} min={min(t):.2f} max={max(t):.2f} n={len(t)} stdev={statistics.stdev(t):.2f}" if len(t)>1 else f"mean={t[0]:.2f} min={t[0]:.2f} max={t[0]:.2f} n=1 stdev=0.00")
PYEOF
)
    echo "  $stats"

    # Emit JSON-friendly line
    python3 - "$name" "${times[@]}" >> "$TMPOUT" << 'PYEOF'
import sys, statistics, json
name = sys.argv[1]
t = [float(x) for x in sys.argv[2:]]
obj = {"name": name, "ok": True, "n": len(t),
       "mean_ms": round(statistics.mean(t),2),
       "min_ms": round(min(t),2),
       "max_ms": round(max(t),2),
       "median_ms": round(statistics.median(t),2),
       "stdev_ms": round(statistics.stdev(t),2) if len(t)>1 else 0.0}
print(json.dumps(obj))
PYEOF
}


# ── Benchmark suite ───────────────────────────────────────────────────────────
echo ""
echo "  ============================================================"
echo "  swtpm (libtpms-based software TPM on localhost)"
echo "  ============================================================"
printf "  %-42s  %s\n" "Command" "Timing"
printf "  %-42s  %s\n" "$(printf '%0.s-' {1..42})" "$(printf '%0.s-' {1..38})"

time_cmd "Startup (SU_CLEAR)"          1   tpm2_startup -c
time_cmd "GetRandom 32B"               20  tpm2_getrandom 32
time_cmd "GetRandom 64B"               20  tpm2_getrandom 64
time_cmd "Hash SHA-256 (64B data)"     10  tpm2_hash -g sha256 -o /dev/null /dev/null
time_cmd "PCR_Read SHA-256 PCR0"       20  tpm2_pcrread sha256:0
time_cmd "PCR_Extend SHA-256 PCR16"    10  tpm2_pcrextend 16:sha256=0xabababababababababababababababababababababababababababababababababab
time_cmd "CreatePrimary RSA-2048"      10   tpm2_createprimary -C o -G rsa2048 -c /tmp/rsap.ctx

# ── Assemble JSON ─────────────────────────────────────────────────────────────
python3 - "$TMPOUT" "$RESULT_FILE" << 'PYEOF'
import sys, json, time
tmpfile = sys.argv[1]
outfile = sys.argv[2]
results = []
with open(tmpfile) as f:
    for line in f:
        line = line.strip()
        if line:
            results.append(json.loads(line))
out = {"source": "swtpm", "device": "localhost-socket",
       "timestamp": time.strftime('%Y-%m-%dT%H:%M:%S'), "results": results}
with open(outfile, 'w') as f:
    json.dump(out, f, indent=2)
print(f"\n  Results saved to {outfile}")
PYEOF

# ── Clean up ──────────────────────────────────────────────────────────────────
pkill swtpm 2>/dev/null || true
rm -f "$TMPOUT"
info "swtpm stopped."
