#!/bin/sh
# Usage: [XG="-G RASTER=1 ..." XTAG=_r] sim/run.sh <NUM_CORES> <WARPS_PER_CORE> [PIPELINE=0] [PROGRAM_CHANNELS=1] [ICACHE=0] [WIDE=0]   (from the repo root)
# Converts the SystemVerilog to plain Verilog with yosys (read_slang), then runs
# matadd and a 4x4 matmul at several data-memory latencies with Verilator (SIM=iv: Icarus Verilog), through sim/vcc and sim/vrun.
set -e
NC=${1:-1}; NW=${2:-1}; PIPE=${3:-0}; PCH=${4:-1}; IC=${5:-0}; WIDE=${6:-0}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$ROOT/sim/build; mkdir -p "$OUT"
TAG=${NC}c${NW}w_p${PIPE}_ch${PCH}_ic${IC}_w${WIDE}
TAG=${TAG}${XTAG:-}
NET=$OUT/gpu_$TAG.v
yowasp-yosys -q -p "read_slang -j 1 --top gpu -G NUM_CORES=$NC -G WARPS_PER_CORE=$NW -G PIPELINE=$PIPE -G PROGRAM_MEM_NUM_CHANNELS=$PCH -G ICACHE=$IC -G WIDE=$WIDE ${XG:-} $( [ "$WIDE" = 1 ] && echo "-G DATA_MEM_DATA_BITS=16 -G PROGRAM_MEM_DATA_BITS=32" ) $(ls $ROOT/src/*.sv | tr '\n' ' '); hierarchy -top gpu; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $NET"
DEFS="-DPCH=$PCH -DNW=$NW"; [ "$WIDE" = 1 ] && DEFS="$DEFS -DWIDE"
if [ "$NC" = 1 ]; then
  if [ "$PIPE" = 1 ]; then DEFS="$DEFS -DPIPE_STATS -DANY_STATS"; else DEFS="$DEFS -DCORE_STATS -DANY_STATS"; fi
fi
$ROOT/sim/vcc -g2005 $DEFS -o "$OUT/sim_$TAG" "$ROOT/sim/tb.v" "$NET"
for T in 0 1; do for L in ${LATS:-0 2 4 8 16}; do
  (cd "$ROOT/sim" && { $ROOT/sim/vrun "$OUT/sim_$TAG" +LAT=$L +TEST=$T || echo "RESULT TIMEOUT/error rc=$?"; } | grep RESULT | sed "s/^/cores=$NC warps=$NW pipe=$PIPE pch=$PCH ic=$IC wide=$WIDE /")
done; done
