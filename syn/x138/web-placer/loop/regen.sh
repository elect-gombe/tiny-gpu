# regen.sh NEW NETDIR TITLE START : the steps of prep.sh after h.pl (slots, page data, the controller's room), then sitefix.mjs -> results/START.place
cd "$(dirname "$0")"; SC=/c/fpga/work; R=/c/fpga/runtime; PY=$R/python/python.exe; A=/c/fpga/gpu-place; N=$1; W=prep_$N
printf 'cd "$(dirname "$0")"; export SWAP=1 SHR=3 LEFT=3 HOLE=11,73,1,30\n(cd rt; python3 -I ../tools/slots.py net.vg npair h.pl ../free > slots.cst 2> slots.log); tail -5 rt/slots.log | cut -c1-300\n' > $W/gen3.sh
MSYS_NO_PATHCONV=1 timeout 900 wsl.exe -d Ubuntu-24.04 -- bash -l /mnt/c/fpga/work$W/gen3.sh; date +%T
{ grep -E '^IO_|^INS_LOC "(pll|vpll|gc.cpu_pll)"' run1/x.cst; grep '^INS_LOC' $W/rt/slots.cst; } > $W/run/x.cst; rm -f $A/data/$N/design.bin
(cd $A; LEFT=3 NAME="$3" timeout 900 $PY -X utf8 tools/build.py tools/netlist $SC/o1/$W/run data/$N 2>&1 | grep -E 'worst|loops|rror|free block|two cells|without' | cut -c1-200)
timeout 300 $R/node/bin/node.exe $SC/rt/room.mjs $N 11,73,1,30 N1.rams $W/room.place; cp $W/room.place $A/data/$N/start.place; cp $W/room.place $A/results/$4.0.place; echo '[]' > $A/data/$N/routes.json
$R/node/bin/node.exe sitefix.mjs $N C:${A#/c}/results/$4.0.place C:${A#/c}/results/$4.place | grep -vE "^RAM"; $R/node/bin/node.exe where.mjs $N $4 | head -2 | cut -c1-200; date +%T; echo "REGEN done"
