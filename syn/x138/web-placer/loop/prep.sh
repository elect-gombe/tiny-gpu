# prep.sh NEW NETDIR OLD OLDPLACE TITLE : a new netlist (eco/rt/NETDIR) -> page data data/NEW, started from data/OLD/OLDPLACE by the parts' names; the controller's room is kept empty
cd "$(dirname "$0")"; SC=/c/fpga/work; R=/c/fpga/runtime; PY=$R/python/python.exe; A=/c/fpga/gpu-place; N=$1; V=$SC/eco/rt/$2; W=prep_$N
mkdir -p $W/rt $W/run $A/data/$N; cp -r new/tools new/mknew.py new/gen2.sh new/mkhard.py new/emit.py new/free $W/; cp $V/net.vg $W/rt/; cp $V/net.vg $W/run/
sed "s#data/one16n/names.txt#data/$3/names.txt#; s#data/one16n/n5.place#data/$3/$4#" newm/prev.py > $W/prev.py; (cd $W; $PY prev.py); [ -n "$MATCH" ] && cp $MATCH/prev.names $MATCH/prev.pl $W/ && echo "places carried by connections: $(wc -l < $W/prev.pl)"
rm -f $A/data/$N/design.bin; MSYS_NO_PATHCONV=1 timeout ${SLOW:-110} wsl.exe -d Ubuntu-24.04 -- bash -l /mnt/c/fpga/work$W/gen2.sh 2>&1 | tail -9
{ grep -E '^IO_|^INS_LOC "(pll|vpll|gc.cpu_pll)"' run1/x.cst; grep '^INS_LOC' $W/rt/slots.cst; } > $W/run/x.cst
(cd $A; LEFT=3 NAME="$5" timeout ${SLOW:-110} $PY -X utf8 tools/build.py tools/netlist $SC/o1/$W/run data/$N 2>&1 | grep -E 'worst|loops|rror|free block|two cells|without' | cut -c1-200)
timeout ${SLOW:-60} $R/node/bin/node.exe $SC/rt/room.mjs $N 11,73,1,30 N1.rams $W/room.place; cp $W/room.place $A/data/$N/start.place; echo '[]' > $A/data/$N/routes.json; cp $V/ddr.cst $A/data/$N/ddr.cst; sed "s/one16m/$N/g" djm.py > $W/dj.py; $PY $W/dj.py
