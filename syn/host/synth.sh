#!/bin/sh
# Flat synthesis of the SPI-host board top (fpga_band_host.sv + band_host_system.sv + spi_host.sv)
# Usage: [SRCDIR=dir] [SYNOPT=... (default -nowidelut; SYNOPT= for wide LUTs)] syn/host/synth.sh NAME -> syn/build/lutexp_NAME   (then CST=syn/host/tangnano20k_hdmi_spi.cst syn/exp_pnr.sh NAME)
H=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$H/../.." && pwd)
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
SD=${SRCDIR:-$ROOT/src}
OUT=$ROOT/syn/build/lutexp_$1; mkdir -p "$OUT"
G="-G WARPS_PER_CORE=${WARPS:-3} -G FP_LANES=${FP_LANES:-2} -G LOGIC=1 -G HAS_DIV=0 -G RCP=1 -G DCH=4 -G BHB=3 -G PP=1 -G TCTS=3 -G TCWAYS=1 -G RF_BRAM_RS=${RF_BRAM_RS:-1} -G RF_BRAM_RT=${RF_BRAM_RT:-1} -G ATTR=${ATTR:-1} -G FMA=${FMA:-0} -G SUBMIT=${SUBMIT:-1} -G FP_IREG=${FP_IREG:-1} -G FP_FPIPE=${FP_FPIPE:-2} -G SB=${SB:-0} -G SBX=${SBX:-0} -G VM=${VM:-1} -G HALF=${HALF:-0} -G FP16=${FP16:-1} -G FPRF=${FPRF:-0}"
SRC="$(ls $SD/*.sv | tr '\n' ' ')"
# Default: synth_gowin's own delay-driven abc9 run, wide LUTs on. LUTOPT=1 SYNOPT=-nowidelut: LUT mapping by area (about 1,300 LUT4
# less, 10 % slower clock): adders and
# compares of up to ADDLUT bits go to LUTs (each ALU chain costs about 2 LUT4 slots beside its bits),
# and abc9 maps for area, choosing among restructured versions of its own result four times.
ADDLUT=${ADDLUT:-11}
IT='&st;&dch,-f;&if,-a,-K,4;&mfs'
# LUTMAP=speed: abc9 maps for delay within the period (ABCD ps, with ABCW ps a net), recovering area where there is slack
if [ "${LUTMAP:-area}" = speed ]; then IT='&st;&dch,-f;&if,-g,-K,4;&mfs'; fi
if [ "${LUTMAP:-area}" = mixed ]; then IT='&st;&dch,-f;&if,-K,4;&mfs'; fi
SG="synth_gowin -top fpga_band_host -family gw2a ${SYNOPT-}"
if [ "${LUTOPT:-0}" = 0 ]; then MAP="$SG -run map_gates: -json $OUT/top.json"
else MAP="techmap -max_iter 4 -map +/techmap.v t:\$alu r:Y_WIDTH<=$ADDLUT %i; opt -fast; $SG -run map_gates:map_luts; sort; read_verilog -icells -lib -specify -DTIMING=1 +/abc9_model.v; scratchpad -set abc9.D ${ABCD:-15000}; abc9 -maxlut 4 -W ${ABCW:-500} -script +&scorr;&sweep;&dc2;&syn3;&syn3;&dc2;$IT;$IT;$IT;$IT; clean; $SG -run map_cells: -json $OUT/top.json"; fi
cd "$ROOT" && yowasp-yosys -q -l "$OUT/yosys.log" -p "read_slang -j 1 -D TG_ADDSUB --top fpga_band_host $G $SRC $ROOT/syn/gowin_prims.sv $H/spi_host.sv $H/mcu/rv_min.sv $H/dmem_sd.sv $H/band_host_system.sv $H/fpga_band_host.sv; hierarchy -top fpga_band_host; proc; setattr -set fsm_encoding \"none\" w:*; $SG -run :map_gates; techmap -map $ROOT/syn/tg_map.v; $MAP; tee -q -o $OUT/stat.txt stat" > /dev/null 2>&1
echo "DONE $1 exit=$?"
awk '/^ +[0-9]+ +LUT[1-4]$/{print; s+=$1} /^ +[0-9]+ +(RAM16SDP4|MUX2_LUT5|ALU|ALU54D|DPB|DPX9B|SDPB|SDPX9B|SPX9|SP)$/{print; if($2=="ALU")a=$1; if($2=="RAM16SDP4")r=$1} END{print "LUTSUM", s, " packed est", s+a+8*r}' "$OUT/stat.txt"
