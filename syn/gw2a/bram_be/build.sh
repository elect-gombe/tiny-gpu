#!/bin/sh
# build.sh OUT [SLOW INV KIND]: top.v synthesised, placed and routed in OUT with Gowin's Education edition (about 30 s); the circuit is OUT/prj/impl/pnr/prj.fs
H=$(cd "$(dirname "$0")" && pwd); mkdir -p "$1"; cd "$1" || exit 1; O=$PWD; rm -rf prj
sed "s/SLOW = 0, parameter INV = 0, parameter KIND = 0/SLOW = ${2:-0}, parameter INV = ${3:-0}, parameter KIND = ${4:-0}/" "$H/top.v" > top.v; cp "$H/board.cst" "$H/board.sdc" .
cat > run.tcl <<F
create_project -name prj -dir $O -pn GW2AR-LV18QN88C8/I7 -device_version C -force
add_file -type verilog $O/top.v
add_file -type cst $O/board.cst
add_file -type sdc $O/board.sdc
set_option -top_module top
set_option -output_base_name prj
set_option -gen_text_timing_rpt 1
run all
F
I=${EDA:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE}; DYLD_FRAMEWORK_PATH=$I/lib DYLD_LIBRARY_PATH=$I/lib "$I/bin/gw_sh" run.tcl > run.log 2>&1; ls "$O"/prj/impl/pnr/prj.fs || { grep -i error run.log; exit 1; }
