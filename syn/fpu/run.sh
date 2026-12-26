#!/bin/sh
# Usage: syn/fpu/run.sh <name> <params for alu_top, e.g. "-G KIND=32 -G HAS32=1">   (from the repo root)
# Prints resource counts of the bare lane ALU (synth_gowin) and the nextpnr Fmax of syn/fpu/alu_top.sv.
set -e
NAME=$1; G=$2
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=$ROOT/syn/fpu/build; mkdir -p "$OUT"
SRC="$ROOT/src/fpu16.sv $ROOT/src/addsub.sv $ROOT/src/fpu32r.sv $ROOT/syn/fpu/alu_top.sv"
yowasp-yosys -q -l $OUT/syn_$NAME.log -p "read_slang -j 1 --top alu_top $G $SRC; hierarchy -top alu_top; proc; synth_gowin -top alu_top -family gw2a -json $OUT/top_$NAME.json; tee -q -o $OUT/stat_$NAME.txt stat"
yowasp-nextpnr-himbaechel-gowin --json $OUT/top_$NAME.json --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=$ROOT/syn/tangnano20k.cst --freq 27 --seed 1 > $OUT/pnr_$NAME.log 2>&1 || true
F=$(grep -E "Max frequency for clock" $OUT/pnr_$NAME.log | tail -1 | sed -E 's/.*: ([0-9.]+) MHz.*/\1/')
S=$OUT/stat_$NAME.txt
c() { awk -v pat="$1" '$2 ~ pat {s+=$1} END {print s+0}' $S; }
LUT=$(c '^LUT[1-4]$'); ALU=$(c '^ALU$'); FF=$(c '^DFF'); M9=$(c '^MULT9X9$'); M18=$(c '^MULT18X18$'); R16=$(c '^RAM16SDP4$')
M5=$(c '^MUX2_LUT[5-8]$')
yowasp-yosys -p "read_json $OUT/top_$NAME.json; hierarchy -top alu_top; flatten; ltp -noff" 2>/dev/null | grep -E "Longest topological path" | head -1 > $OUT/ltp_$NAME.txt || true
DEPTH=$(sed -E 's/.*length=([0-9]+).*/\1/' $OUT/ltp_$NAME.txt)
echo "SYN $NAME LUT=$LUT MUX=$M5 ALU=$ALU FF=$FF MULT9X9=$M9 MULT18X18=$M18 RAM16=$R16 depth=$DEPTH Fmax_nextpnr=$F"
