#!/bin/sh
# Synthesis of syn/x138 (8 lanes, 1 or 2 cores, DDR3 ports on a register chain: top_x138.sv) for the Tang Console 138K, chip version C.
# Usage: [STEP=syn|all] [CORES=1] [WARPS=8] [T=8] [FP_LANES=T] [SLW=10] [IW=32] [RB=5] [I32=0] syn/x138/syn.sh NAME
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd); cd "$ROOT"
IDE=${GOWIN:-/Applications/GowinIDE-Standard.app/Contents/Resources/Gowin_EDA/IDE}
OUT=$ROOT/syn/build/c138_$1; mkdir -p "$OUT"
# MCU=2 CPU_ROM=<program .hex, full path> DDR=1: the chip's RISC-V gives the commands (MCU=1: the soft one)
# DDR=1: top_ddr.sv, with the memory ports and Gowin's DDR3 controller
TOPM=top_x138; NCP=NC=${CORES:-1}; IPT=
if [ "${DDR:-0}" = 1 ]; then sh syn/x138/ddr3ip.sh "$OUT/ip" ${DDRBUF:-EBR}; TOPM=top_ddr; NCP=; IPT=$(printf 'add_file -type verilog %s/ip/DDR3_TOP.v\nadd_file -type verilog %s/ip/ddr3_1_4code_hs.v\nset_option -include_path {%s/ip}' "$OUT" "$OUT" "$OUT"); fi
SRC=$(X138=1 GW5A=1 TOP=syn/x138/$TOPM.sv python3 syn/gowin/rtl_src.py "$OUT/src" $NCP T=${T:-8} WARPS_PER_CORE=${WARPS:-8} FP_LANES=${FP_LANES:-${T:-8}} SLW=${SLW:-10} IX=${IX:-9} IW=${IW:-32} RB=${RB:-5} I32=${I32:-0} DUAL=${DUAL:-0} LEAN=${LEAN:-0} CRW=${CRW:-0} ${MCU:+MCU=$MCU} ${CPU_ROM:+CPU_ROM=$CPU_ROM})
cat > "$OUT/run.tcl" <<T
create_project -name prj -dir $OUT -pn GW5AST-LV138PG484AC1/I0 -device_version ${DEVV:-C} -force
$(for f in $SRC; do echo "add_file -type verilog $f"; done)
set_option -verilog_std sysv2017
set_option -top_module $TOPM
$IPT
add_file -type cst $ROOT/syn/x138/x138.cst
$([ "${MCU:-0}" = 2 ] && echo "add_file -type cst $ROOT/syn/x138/x138_cpu.cst")
add_file -type sdc $ROOT/syn/x138/${SDC:-x138.sdc}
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
