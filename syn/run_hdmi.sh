#!/bin/sh
# Usage: [BAND=1 [BHB=3] [PP=1] [TCTS=3] [TCWAYS=1]] [WARPS=4] [FP_LANES=2] [LOGIC=1] [HAS_DIV=0] [RCP=1] [SCENE=scene] [SHADER=tex] [SEED=1] [DCH=4] syn/run_hdmi.sh   (from the repo root)
# Board build with HDMI: ROM / texture / command files, synthesis of syn/fpga_raster_hdmi.sv,
# place & route on GW2AR-LV18QN88C8/I7, and a bitstream (needs apycula's gowin_pack).
set -e
NW=${WARPS:-4}; FPL=${FP_LANES:-2}; LG=${LOGIC:-1}; DIV=${HAS_DIV:-0}; RC=${RCP:-1}; SC=${SCENE:-scene}; DC=${DCH:-4}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
FREQ=${FREQ:-63}   # nextpnr target for every clock (the GPU clock is 63 MHz)
SFX=""; [ "$DIV" = 1 ] && SFX="${SFX}_div1"; [ "$RC" = 0 ] && SFX="${SFX}_rcp0"; [ "$SC" != scene ] && SFX="${SFX}_$SC"; [ "$DC" != 4 ] && SFX="${SFX}_dch$DC"; true
OUT=$ROOT/syn/build/hdmi_w${NW}_fp${FPL}_lg${LG}${SFX}_${SHADER:-tex}_f${FREQ}; mkdir -p "$OUT"
if [ "${BAND:-0}" = 1 ]; then
  BH=${BHB:-3}; P=${PP:-1}; TS=${TCTS:-3}; TWY=${TCWAYS:-1}
  OUT=$ROOT/syn/build/band_b${BH}_pp${P}_t${TS}w${TWY}_${SC}_${SHADER:-tex}_s${SEED:-1}; mkdir -p "$OUT"
  NOSIM=1 BAND=1 BHB=$BH PP=$P TCTS=$TS TCWAYS=$TWY OUT=$OUT python3 "$ROOT/sim/raster/run_raster.py"
  NTW=$(wc -l < "$OUT/texw.hex" | tr -d '[:space:]')
  TOP=fpga_band_hdmi
  G="-G WARPS_PER_CORE=$NW -G FP_LANES=$FPL -G LOGIC=$LG -G HAS_DIV=$DIV -G RCP=$RC -G DCH=$DC -G BHB=$BH -G PP=$P -G TCTS=$TS -G TCWAYS=$TWY -G TEX_WORDS=$NTW -G PROG_HEX=\"$OUT/prog.hex\" -G CMD_HEX=\"$OUT/bcmd.hex\" -G TEX_HEX=\"$OUT/texw.hex\""
  EXTRA="$ROOT/syn/band_system.sv $ROOT/syn/fpga_band_hdmi.sv"
else
NOSIM=1 OUT=$OUT python3 "$ROOT/sim/raster/run_raster.py"
TOP=fpga_raster_hdmi
EXTRA="$ROOT/syn/raster_system.sv $ROOT/syn/fpga_raster_hdmi.sv"
fi
SRC="$(ls $ROOT/src/*.sv | tr '\n' ' ')"
[ "$TOP" = fpga_raster_hdmi ] && G="-G WARPS_PER_CORE=$NW -G FP_LANES=$FPL -G LOGIC=$LG -G HAS_DIV=$DIV -G RCP=$RC -G DCH=$DC -G PROG_HEX=\"$OUT/prog.hex\" -G CMD_HEX=\"$OUT/cmd.hex\" -G TEX_HEX=\"$OUT/tex.hex\""
yowasp-yosys -q -l $OUT/yosys.log -p "read_slang -j 1 --top $TOP $G $SRC $ROOT/syn/gowin_prims.sv $EXTRA; hierarchy -top $TOP; proc; setattr -set fsm_encoding \"none\" w:*; synth_gowin -top $TOP -family gw2a -json $OUT/top.json; tee -q -o $OUT/stat.txt stat"
yowasp-nextpnr-himbaechel-gowin --json $OUT/top.json --write $OUT/pnr.json --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=$ROOT/syn/tangnano20k_hdmi.cst --freq $FREQ --seed ${SEED:-1} > $OUT/pnr.log 2>&1 || true
grep -E "Max frequency for clock" $OUT/pnr.log | tail -3
grep -E "Device utilisation" -A 30 $OUT/pnr.log | grep -E "LUT4|DFF|ALU|BSRAM|RAM16|MULT18X18:|OSER|PLL|CLKDIV" || true
grep -E "ERROR" $OUT/pnr.log | head -3 || true
if [ -f $OUT/pnr.json ] && command -v gowin_pack >/dev/null; then
  gowin_pack -d GW2A-18C -o $OUT/tiny_gpu_raster.fs $OUT/pnr.json && ls -l $OUT/tiny_gpu_raster.fs
fi
