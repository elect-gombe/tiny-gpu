#!/bin/bash
# syn/band_pnr.sh <tag> "<-G overrides>" "<extra nextpnr args>"
# Synthesis + place & route of the band board build (fpga_band_hdmi) for the Tang Nano 20K,
# general-shader configuration (ATTR = 0, FMA = 1, no FRCP). Needs prog.hex / boot.hex from
#   SYS=1 GEN=1 FMA=1 TEXGEN=1 SHADER=gtex BAND=1 TEXC=1 SD2X=1 TCTS=3 BHB=4 PP=1 SCENE=scene \
#   OUT=sim/build/sysf python3 sim/raster/run_raster.py      (NOSIM=1 to skip the ~20 min sim)
# in $HEXDIR (default sim/build/sysf). Output in syn/build/pnr/<tag>; synthesis is skipped when
# top.json is there. Placement at 80% LUT4 ran ~35 min and failed.
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd $ROOT
O=${HEXDIR:-$ROOT/sim/build/sysf}; H=$ROOT/syn/build/pnr/$1; mkdir -p $H
G="-G WARPS_PER_CORE=4 -G FP_LANES=2 -G LOGIC=1 -G HAS_DIV=0 -G RCP=0 -G DCH=4 -G BHB=4 -G PP=1 -G TCTS=3 -G TCWAYS=1 -G TEX_GEN=1 -G TEX_WORDS=0 -G BOOT_WORDS=$(wc -l < $O/boot.hex) -G ATTR=0 -G FMA=1 -G PROG_HEX=\"$O/prog.hex\" -G BOOT_HEX=\"$O/boot.hex\""
for kv in $2; do [ "$kv" = "-G" ] && continue; k=${kv%%=*}; if echo "$G" | grep -q -- "-G $k="; then G=$(echo "$G" | sed "s/-G $k=[^ ]*/-G $kv/"); else G="$G -G $kv"; fi; done
SRC="$(ls src/*.sv | tr '\n' ' ')"
if [ ! -f $H/top.json ]; then
yowasp-yosys -q -l $H/yosys.log -p "read_slang -j 1 --top fpga_band_hdmi $G $SRC syn/gowin_prims.sv syn/band_system.sv syn/fpga_band_hdmi.sv; hierarchy -top fpga_band_hdmi; proc; setattr -set fsm_encoding \"none\" w:*; synth_gowin -top fpga_band_hdmi -family gw2a -json $H/top.json; tee -q -o $H/stat.txt stat" > $H/run.log 2>&1
fi
yowasp-nextpnr-himbaechel-gowin --json $H/top.json --write $H/pnr.json --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=syn/tangnano20k_hdmi.cst --freq 60 --seed ${SEED:-1} $3 > $H/pnr.log 2>&1
echo "exit $?" >> $H/pnr.log
grep -E "LUT4:|DFF:|RAM16SDP4:|BSRAM:|Max frequency|ERROR" $H/pnr.log
