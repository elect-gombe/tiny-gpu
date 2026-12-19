#!/bin/sh
# Usage: [LIGHT=1] [FP_LANES=2] [FP32=1] [HAS_DIV=1] syn/run.sh <NUM_CORES> <WARPS_PER_CORE> <PIPELINE> <PROGRAM_CHANNELS> [ICACHE] [WIDE]   (from the repo root)
# 1) synth_gowin of the bare gpu (resource counts, memories outside)
# 2) synth + nextpnr place & route of syn/fpga_top.sv for GW2AR-LV18QN88C8/I7 (Fmax estimate)
set -e
NC=$1; NW=$2; PIPE=$3; PCH=$4; IC=${5:-0}; WIDE=${6:-0}; LIGHT=${LIGHT:-0}
FPL=${FP_LANES:-0}; F32=${FP32:-1}; DIV=${HAS_DIV:-1}   # FP options (environment), with WIDE=1
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$ROOT/syn/build; mkdir -p "$OUT"
TAG=${NC}c${NW}w_p${PIPE}_ch${PCH}_ic${IC}_w${WIDE}_l${LIGHT}_fp${FPL}_s${F32}_div${DIV}
SRC="$(ls $ROOT/src/*.sv | tr '\n' ' ')"
G="-G NUM_CORES=$NC -G WARPS_PER_CORE=$NW -G PIPELINE=$PIPE -G PROGRAM_MEM_NUM_CHANNELS=$PCH -G ICACHE=$IC -G WIDE=$WIDE -G FP_LANES=$FPL -G FP32=$F32 -G HAS_DIV=$DIV"
[ "$WIDE" = 1 ] && G="$G -G DATA_MEM_DATA_BITS=16 -G PROGRAM_MEM_DATA_BITS=32"
yowasp-yosys -q -p "read_slang -j 1 --top gpu $G $SRC; hierarchy -top gpu; proc; setattr -set fsm_encoding \"none\" w:*; synth_gowin -top gpu -family gw2a -noiopads; tee -q -o $OUT/stat_$TAG.txt stat"
G2="-G NUM_CORES=$NC -G WARPS_PER_CORE=$NW -G PIPELINE=$PIPE -G PCH=$PCH -G ICACHE=$IC -G WIDE=$WIDE -G LIGHT_MEM=$LIGHT -G FP_LANES=$FPL -G FP32=$F32 -G HAS_DIV=$DIV"
yowasp-yosys -q -p "read_slang -j 1 --top fpga_top $G2 $SRC $ROOT/syn/fpga_top.sv; hierarchy -top fpga_top; proc; setattr -set fsm_encoding \"none\" w:*; synth_gowin -top fpga_top -family gw2a -json $OUT/top_$TAG.json"
yowasp-nextpnr-himbaechel-gowin --json $OUT/top_$TAG.json --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=$ROOT/syn/tangnano20k.cst --freq 27 > $OUT/pnr_$TAG.log 2>&1 || true
grep -E "Max frequency for clock" $OUT/pnr_$TAG.log | tail -1   # last line = after routing
grep -E "Device utilisation" -A 30 $OUT/pnr_$TAG.log | grep -E "LUT|DFF|ALU|MULT|BSRAM|SSRAM|RAM16" || true
