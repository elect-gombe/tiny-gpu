#!/bin/bash
# syn/feature_cost.sh <tag> "<-G overrides>" "<cell types to remove>" "<-D defines>"
# Flat synthesis of the band board build (fpga_band_hdmi) with one feature removed; prints the
# LUT4 count nextpnr would report (LUT + ALU + 9 per LUT RAM cell), LUT RAM, DFF, BSRAM, MULT18.
# Removed cells keep the logic that feeds them; their outputs become free inputs.
# Needs prog.hex / boot.hex from SYS=1 BAND=1 ... sim/raster/run_raster.py in $HEXDIR.
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd $ROOT
O=${HEXDIR:-$ROOT/sim/build/sys1}; H=$ROOT/syn/build/cost/$1; mkdir -p $H
G="-G WARPS_PER_CORE=4 -G FP_LANES=2 -G LOGIC=1 -G HAS_DIV=0 -G RCP=1 -G DCH=4 -G BHB=4 -G PP=1 -G TCTS=3 -G TCWAYS=1 -G TEX_WORDS=2048 -G BOOT_WORDS=2304 -G PROG_HEX=\"$O/prog.hex\" -G BOOT_HEX=\"$O/boot.hex\""
for kv in $2; do [ "$kv" = "-G" ] && continue; k=${kv%%=*}; if echo "$G" | grep -q -- "-G $k="; then G=$(echo "$G" | sed "s/-G $k=[^ ]*/-G $kv/"); else G="$G -G $kv"; fi; done
DEL=""; for t in $3; do DEL="$DEL setattr -set keep 1 t:$t %ci1 w:* %i; delete t:$t; "; done
SRC="$(ls src/*.sv | tr '\n' ' ')"
yowasp-yosys -q -l $H/yosys.log -p "read_slang --keep-hierarchy -j 1 $4 --top fpga_band_hdmi $G $SRC syn/gowin_prims.sv syn/band_system.sv syn/fpga_band_hdmi.sv; hierarchy -top fpga_band_hdmi; $DEL proc; flatten; setundef -undriven -expose; setattr -set fsm_encoding \"none\" w:*; synth_gowin -top fpga_band_hdmi -family gw2a -json $H/top.json; tee -q -o $H/stat.txt stat" > $H/run.log 2>&1
python3 - $H <<'P'
import re,sys
h=sys.argv[1]; s=open(h+'/stat.txt').read()
y=lambda k: sum(map(int,re.findall(r'^\s+(\d+)\s+'+k+r'\s*$',s,re.M)))
L=sum(y(x) for x in ['LUT1','LUT2','LUT3','LUT4']); A=y('ALU'); R=y('RAM16SDP4')
D=sum(y(x) for x in ['DFF','DFFE','DFFR','DFFRE','DFFS','DFFSE','DFFP','DFFPE','DFFC','DFFCE','DFFN','DFFNE'])
B=sum(y(x) for x in ['DPB','DPX9B','SDPB','SDPX9B','SP','SPX9','pROM','pROMX9'])
M=y('MULT18X18')+y('MULT9X9')/2
print(f"{h.split('/')[-1]} LUT4est={L+A+9*R} LUT={L} ALU={A} RAM16={R} DFF={D} BSRAM={B} MULT18={M}")
P
