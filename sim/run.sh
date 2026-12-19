#!/bin/sh
# Usage: sim/run.sh <NUM_CORES> <WARPS_PER_CORE>   (run from the repo root)
# Converts the SystemVerilog to plain Verilog with yosys (read_slang), then runs
# matadd and a 4x4 matmul at several data-memory latencies with Icarus Verilog.
set -e
NC=${1:-1}; NW=${2:-1}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$ROOT/sim/build; mkdir -p "$OUT"
NET=$OUT/gpu_${NC}c${NW}w.v
GPARAMS="-G NUM_CORES=$NC"
grep -q WARPS_PER_CORE "$ROOT/src/gpu.sv" && GPARAMS="$GPARAMS -G WARPS_PER_CORE=$NW"
yowasp-yosys -q -p "read_slang -j 1 --top gpu $GPARAMS $(ls $ROOT/src/*.sv | tr '\n' ' '); hierarchy -top gpu; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $NET"
DEFS=""; [ "$NC" = 1 ] && grep -q WARPS_PER_CORE "$ROOT/src/gpu.sv" && DEFS="-DCORE_STATS -DNW=$NW"
for T in 0 1; do for L in 0 2 4 8 16; do
  iverilog -g2005 $DEFS -o "$OUT/sim_${NC}c${NW}w" -P tb.LAT=$L -P tb.TEST=$T "$ROOT/sim/tb.v" "$NET"
  (cd "$ROOT/sim" && vvp -n "$OUT/sim_${NC}c${NW}w" | grep RESULT | sed "s/^/cores=$NC warps=$NW /")
done; done
