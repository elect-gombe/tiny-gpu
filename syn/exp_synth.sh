#!/bin/sh
# Synthesis-only LUT experiment for the band HDMI board top (no place & route).
# Usage: [SRCDIR=dir] [WARPS=3] [FP_LANES=2] [LOGIC=1] [RCP=1] [HAS_DIV=0] [DCH=4] syn/exp_synth.sh NAME
#   SRCDIR: a copy of src/ to synthesize instead of src/ (so experiments do not touch src/)
#   BANDSYS: a copy of syn/band_system.sv to use instead
# Writes syn/build/lutexp_NAME/{stat.txt,yosys.log,top.json} and prints the LUT counts and their sum.
ROOT=$(cd "$(dirname "$0")/.." && pwd)
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
NW=${WARPS:-3}; FPL=${FP_LANES:-2}; LG=${LOGIC:-1}; DIV=${HAS_DIV:-0}; RC=${RCP:-1}; DC=${DCH:-4}; RFS=${RF_BRAM_RS:-1}; RFT=${RF_BRAM_RT:-1}
SD=${SRCDIR:-$ROOT/src}; BS=${BANDSYS:-$ROOT/syn/band_system.sv}
OUT=$ROOT/syn/build/lutexp_$1; mkdir -p "$OUT"
BOUT=$ROOT/syn/build/band_b3_pp1_t3w1_scene_tex_s1
NTW=$(wc -l < "$BOUT/texw.hex" | tr -d '[:space:]')
G="-G WARPS_PER_CORE=$NW -G FP_LANES=$FPL -G LOGIC=$LG -G HAS_DIV=$DIV -G RCP=$RC -G DCH=$DC -G RF_BRAM_RS=$RFS -G RF_BRAM_RT=$RFT -G BHB=3 -G PP=1 -G TCTS=3 -G TCWAYS=1 -G TEX_WORDS=$NTW -G PROG_HEX=\"$BOUT/prog.hex\" -G CMD_HEX=\"$BOUT/bcmd.hex\" -G TEX_HEX=\"$BOUT/texw.hex\""
SRC="$(ls $SD/*.sv | tr '\n' ' ')"
cd "$ROOT" && yowasp-yosys -q -l "$OUT/yosys.log" -p "read_slang -j 1 --top fpga_band_hdmi $G $SRC $ROOT/syn/gowin_prims.sv $BS $ROOT/syn/fpga_band_hdmi.sv; hierarchy -top fpga_band_hdmi; proc; setattr -set fsm_encoding \"none\" w:*; synth_gowin -top fpga_band_hdmi -family gw2a -json $OUT/top.json; tee -q -o $OUT/stat.txt stat" > /dev/null 2>&1
echo "DONE $1 exit=$?"
awk '/^ +[0-9]+ +LUT[1-4]$/{print; s+=$1} /^ +[0-9]+ +(RAM16SDP4|MUX2_LUT5|ALU)$/{print} END{print "LUTSUM", s}' "$OUT/stat.txt"
