#!/bin/sh
# Place, route and time a Yosys synthesis with Gowin's own tool (Education edition, macOS app).
# Usage: [PLACE=0..4] [ROUTE=0..2] [TAG=x] syn/gowin/run.sh NAME      uses syn/build/lutexp_NAME/top.json -> syn/build/gowin_NAME$TAG/
#        NET=x.vg CST=x.cst: another synthesis result and constraints (syn/gowin/place/run.sh)
#        RTL=1 syn/gowin/run.sh NAME: Gowin's own synthesis from the sources (the configuration of docs/speed.md 24)
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd); G=$ROOT/syn/gowin
IDE=${GOWIN:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE}
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
OUT=$ROOT/syn/build/gowin_$1${TAG-}; mkdir -p "$OUT"; cd "$ROOT"
TYPE=verilog; RUN=${STEP:-all}
if [ -n "${NET-}" ]; then
  cp "$NET" "$OUT/prj.vg"; SRC=$OUT/prj.vg; TYPE=netlist; RUN=pnr
elif [ "${RTL:-0}" = 1 ]; then
  SRC=$(python3 "$G/rtl_src.py" "$OUT/src" WARPS_PER_CORE=${WARPS:-4} FP_LANES=${FP_LANES:-4} HAS_DIV=0 RCP=1 LOGIC=1 DCH=4 BHB=3 PP=1 TCTS=3 TCWAYS=1 \
    ATTR=0 FMA=1 SUBMIT=${SUBMIT:-0} HASCMP=${HASCMP:-0} PAIRS=${PAIRS:-1} LIT=${LIT:-1} FP_IREG=0 FP_FPIPE=${FP_FPIPE:-3} SB=2 SBX=0 VM=1 HALF=${HALF:-0} FP16=0 FPRF=1 ${PARX:-})
else
  yowasp-yosys -q -p "read_json syn/build/lutexp_$1/top.json; write_verilog -simple-lhs -decimal -noattr -defparam -renameprefix gen $OUT/top.v"
  python3 "$G/fix_tlvds.py" "$OUT/top.v"
  SRC=$OUT/top.v
fi
# RTL=1: the block RAMs and multipliers at the sites of syn/gowin/place/run.sh (SITES=0: where the tool puts them)
{ cat "${CST:-$G/band_host.cst}"; [ "${RTL:-0}${SITES:-1}" = 11 ] && [ -f "$G/sites.cst" ] && cat "$G/sites.cst"; true; } > "$OUT/x.cst"
# RF2X=2 reads the register files at the edge between (rf_u2x.sv): half a cycle from one clock to the other, no exceptions
case " ${PARX:-} " in *" RF2X=2 "*) grep -v '^set_multicycle_path' "$G/band_host.sdc";; *) cat "$G/band_host.sdc";; esac > "$OUT/x.sdc"
cat > "$OUT/run.tcl" <<T
create_project -name prj -dir $OUT -pn GW2AR-LV18QN88C8/I7 -device_version C -force
$(for f in $SRC; do echo "add_file -type $TYPE $f"; done)
$([ $TYPE = netlist ] || echo "set_option -verilog_std sysv2017")
add_file -type cst $OUT/x.cst
add_file -type sdc $OUT/x.sdc
$([ $TYPE = netlist ] || echo "set_option -top_module fpga_band_host")
set_option -output_base_name prj
set_option -timing_driven 1
set_option -place_option ${PLACE:-1}
set_option -route_option ${ROUTE:-1}
$(echo "$IDE" | grep -q Standard || echo "set_option -gen_text_timing_rpt 1")
set_option -gen_verilog_sim_netlist 1
set_option -use_sspi_as_gpio 1
set_option -use_mspi_as_gpio 1
run $RUN
T
DYLD_FRAMEWORK_PATH=$IDE/lib DYLD_LIBRARY_PATH=$IDE/lib "$IDE/bin/gw_sh" "$OUT/run.tcl" > "$OUT/run.log" 2>&1 || { tail -20 "$OUT/run.log"; exit 1; }
tail -5 "$OUT/run.log"
