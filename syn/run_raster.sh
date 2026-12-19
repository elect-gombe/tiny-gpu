#!/bin/sh
# Usage: [WARPS=4] [FP_LANES=2] [FP32=1] [HAS_DIV=1] [LOGIC=1] [DCH=4] [SHADER=tex] syn/run_raster.sh   (from the repo root)
# Builds the ROM / texture / command files with sim/raster/run_raster.py, then synthesizes
# syn/fpga_raster.sv and places and routes it on GW2AR-LV18QN88C8/I7 (Tang Nano 20K).
set -e
NW=${WARPS:-4}; FPL=${FP_LANES:-2}; F32=${FP32:-1}; DIV=${HAS_DIV:-1}; LG=${LOGIC:-1}; DCH=${DCH:-4}; BK=${BANKED:-1}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TAG=w${NW}_fp${FPL}_s${F32}_div${DIV}_lg${LG}_dch${DCH}_bk${BK}
OUT=$ROOT/syn/build/raster_$TAG; mkdir -p "$OUT"
NOSIM=1 OUT=$OUT python3 "$ROOT/sim/raster/run_raster.py"
SRC="$(ls $ROOT/src/*.sv | tr '\n' ' ')"
G="-G WARPS_PER_CORE=$NW -G FP_LANES=$FPL -G FP32=$F32 -G HAS_DIV=$DIV -G LOGIC=$LG -G DCH=$DCH -G BANKED=$BK -G PROG_HEX=\"$OUT/prog.hex\" -G CMD_HEX=\"$OUT/cmd.hex\" -G TEX_HEX=\"$OUT/tex.hex\""
yowasp-yosys -q -l $OUT/yosys.log -p "read_slang -j 1 --top fpga_raster $G $SRC $ROOT/syn/raster_system.sv $ROOT/syn/fpga_raster.sv; hierarchy -top fpga_raster; proc; setattr -set fsm_encoding \"none\" w:*; synth_gowin -top fpga_raster -family gw2a -json $OUT/top.json; tee -q -o $OUT/stat.txt stat"
yowasp-nextpnr-himbaechel-gowin --json $OUT/top.json --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=$ROOT/syn/tangnano20k.cst --freq 27 > $OUT/pnr.log 2>&1 || true
grep -E "Max frequency for clock" $OUT/pnr.log | tail -1
grep -E "Device utilisation" -A 30 $OUT/pnr.log | grep -E "LUT|DFF|ALU|MULT|BSRAM|SSRAM|RAM16" || true
grep -E "ERROR|failed" $OUT/pnr.log | head -3 || true
