#!/bin/sh
# syn/x138/cpu.sh PROGRAM.hex: top_cpu.sv (the chip's RISC-V alone) through Gowin's synthesis, placement and routing; syn/build/cpu138/prj/impl/pnr/prj.fs
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd); HEX=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); OUT=$ROOT/syn/build/cpu138; mkdir -p "$OUT/src"
IDE=${GOWIN:-/Applications/GowinIDE-Standard.app/Contents/Resources/Gowin_EDA/IDE}
X=$ROOT/syn/x138
cp $X/ae350_apb.sv $X/ae350_mem.sv $X/ae350_ddr.sv $X/ae350_cpu.sv "$OUT/src"
sed "s|parameter CPU_ROM = \"\"|parameter CPU_ROM = \"$HEX\"|" $X/top_cpu.sv > "$OUT/src/top_cpu.sv"
cat > "$OUT/run.tcl" <<T
create_project -name prj -dir $OUT -pn GW5AST-LV138PG484AC1/I0 -device_version ${DEVV:-C} -force
add_file -type verilog $OUT/src/ae350_apb.sv
add_file -type verilog $OUT/src/ae350_mem.sv
add_file -type verilog $OUT/src/ae350_ddr.sv
add_file -type verilog $OUT/src/ae350_cpu.sv
add_file -type verilog $OUT/src/top_cpu.sv
set_option -verilog_std sysv2017
set_option -top_module top_cpu
set_option -use_cpu_as_gpio 1
add_file -type cst $X/top_cpu.cst
add_file -type sdc $X/top_cpu.sdc
set_option -output_base_name prj
set_option -timing_driven 1
run all
T
DYLD_FRAMEWORK_PATH=$IDE/lib DYLD_LIBRARY_PATH=$IDE/lib "$IDE/bin/gw_sh" "$OUT/run.tcl" > "$OUT/run.log" 2>&1 || true
grep -E 'ERROR' "$OUT/run.log" | head; grep -E 'Logic  |Register  |BSRAM  |CLS  ' "$OUT/prj/impl/pnr/prj.rpt.txt"
ls "$OUT/prj/impl/pnr"
