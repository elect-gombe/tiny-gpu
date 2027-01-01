# pick.sh DATA MORE.json NETDIR BOARD FS OUT P1 P2 .. : waits for the placements, takes the one with the best estimate under the extra times (ties: fewer late), routes it at 80 MHz
cd "$(dirname "$0")"; A=C:/fpga/gpu-place/results; N=/c/fpga/bin/node.exe; d=$1 m=$2 r=$3 b=$4 f=$5 o=$6; shift 6
for p in "$@"; do for i in $(seq 1 400); do [ -f $A/$p.place ] && break; sleep 3; done; done; sleep 2
for p in "$@"; do [ -f $A/$p.place ] && echo "$p $($N margin.mjs $d $A/$p.place $A/$m pick.tmp.json | grep 'with them' | sed 's/with them//; s/worst//; s/late//') $($N crowd.mjs $d $A/$p.place | tail -n 1 | cut -c1-90)"; done | tee pick_$o.txt
w=$(sort -k3,3gr -k4,4g pick_$o.txt | head -n 1 | cut -d' ' -f1); echo "chosen $w"; cmp $A/$w.place $A/kB3.place && { echo "FAILED same as kB3"; exit 1; }; bash placed.sh $w $o $d $r $b $f
