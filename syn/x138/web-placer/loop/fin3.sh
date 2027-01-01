# fin3.sh NAME DATA ECODIR : results/NAME.place of data/DATA -> NAME.cst with the controller's places (data/DATA/ddr.cst) and the flash pins; then what can be checked in seconds before Gowin
cd "$(dirname "$0")"; SC=/c/fpga/work; A=/c/fpga/gpu-place; R=/c/fpga/runtime; n=$1
timeout 60 $R/node/bin/node.exe $SC/d2/cst.mjs $2 $A/results/$n.place ${n}a.cst; cp ${n}a.cst $n.cst; tail -8 ../eco/rt/n_c/x.cst >> $n.cst
echo "names given twice: $(grep '^INS_LOC' $n.cst | cut -d' ' -f2 | sort | uniq -d | wc -l)"; echo "controller's lines: $(grep -c '^INS_LOC "ddr/' $n.cst) of $(grep -c '^INS_LOC "ddr/' $A/data/$2/ddr.cst)"
cmp <(grep -v '^INS_LOC' $n.cst) <(grep -v '^INS_LOC' $A/results/board-m1/x.cst) && echo "pins as on the board"
$R/python/python.exe $A/tools/preflight.py ../eco/rt/$3/net.vg $A/results/board-m1/net.vg $n.cst $A/results/board-m1/x.cst; $R/python/python.exe $A/tools/dangling.py ../eco/rt/$3/net.vg
