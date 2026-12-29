#!/bin/sh
# Synthesis of the GPU for the Tang Console 138K with Gowin's Standard edition (the Education edition's licence was not tried for this part).
# DEVV: the version printed on the chip. Gowin has no LUT RAM for version B (it becomes registers, and slower); C has it.
# STEP=all: place and route too, for the GPU's clock only: SDRAM and SPI pins are not the board's (fpga_console138k.sv).
# Usage: [STEP=syn] [WARPS=4] [DEVV=C|B] syn/console138k/syn.sh NAME
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd); cd "$ROOT"
IDE=${GOWIN:-/Applications/GowinIDE-Standard.app/Contents/Resources/Gowin_EDA/IDE}
OUT=$ROOT/syn/build/c138_$1; mkdir -p "$OUT"
SRC=$(GW5A=1 TOP=syn/console138k/fpga_console138k.sv python3 syn/gowin/rtl_src.py "$OUT/src" WARPS_PER_CORE=${WARPS:-4} FP_LANES=4 HAS_DIV=0 RCP=1 LOGIC=1 DCH=4 BHB=3 PP=1 \
  TCTS=3 TCWAYS=1 ATTR=0 FMA=1 SUBMIT=0 HASCMP=0 PAIRS=1 FP_IREG=0 FP_FPIPE=3 SB=2 SBX=0 VM=1 HALF=0 FP16=0 FPRF=1)
cat > "$OUT/run.tcl" <<T
create_project -name prj -dir $OUT -pn GW5AST-LV138PG484AC1/I0 -device_version ${DEVV:-C} -force
$(for f in $SRC; do echo "add_file -type verilog $f"; done)
set_option -verilog_std sysv2017
set_option -top_module fpga_console138k
add_file -type cst $ROOT/syn/console138k/console138k.cst
add_file -type sdc $ROOT/syn/console138k/console138k.sdc
set_option -output_base_name prj
set_option -timing_driven 1
set_option -place_option 1
set_option -route_option 1
run ${STEP:-syn}
T
DYLD_FRAMEWORK_PATH=$IDE/lib DYLD_LIBRARY_PATH=$IDE/lib "$IDE/bin/gw_sh" "$OUT/run.tcl" > "$OUT/run.log" 2>&1 || true
if grep -E 'ERROR' "$OUT/run.log" | head -20 | grep .; then exit 1; fi
R=$OUT/prj/impl/gwsynthesis/prj_syn.rpt.html
[ -f "$R" ] || { echo "no report: $OUT/run.log"; exit 1; }
sed 's/<[^>]*>/ /g' "$R" | tr -s ' \n' ' ' | grep -oE 'Logic [0-9]+[(][^)]*[)] / [0-9]+|Register [0-9]+ / [0-9]+|BSRAM [0-9]+ / [0-9]+|[0-9.]+[(]MHz[)] [0-9.]+[(]MHz[)] [0-9]+|(MULT[A-Z0-9]+|RAM16[A-Z0-9]*|SSRAM[^ ]*) [0-9]+' | sort -u
P=$OUT/prj/impl/pnr
if [ "${STEP:-syn}" = all ]; then           # (this edition writes the timing report as HTML only)
  [ -f "$P/prj.rpt.txt" ] && ls "$P"/*tr*.html > /dev/null 2>&1 || { echo "not routed: $OUT/run.log"; tail -5 "$OUT/run.log"; exit 1; }
  echo "placed and routed:"; grep -E 'Logic  |SSRAM|Register  |BSRAM  |DSP  |CLS  ' "$P/prj.rpt.txt"
  cat "$P"/*tr*.html | sed 's/<[^>]*>/ /g; s/&nbsp;*/ /g' | tr -s ' \n' ' ' | grep -oE 'Numbers of (Setup|Hold) Violated Endpoints:? *[0-9]+|[0-9]+ clk_[a-z]+ [0-9.]+[(]MHz[)] [0-9.]+[(]MHz[)] [0-9]+' | sort -u
fi
