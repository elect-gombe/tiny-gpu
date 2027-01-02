# placed.sh A_NAME B_NAME DATA NETDIR BOARD FS : waits for the page's placement A, sets the interrupt chain and the multipliers -> B, rates it, routes it
cd "$(dirname "$0")"; A=C:/fpga/gpu-place; R=/c/${A#C:/}/results; N=/c/fpga/bin/node.exe
for i in $(seq 1 1800); do [ -f $R/$1.place ] && break; sleep 3; done; [ -f $R/$1.place ] || { echo "FAILED no placement"; exit 1; }; sleep 2
bash intfix3.sh $3 $1 $2 | grep -E "worst|stays|rror"; $N gpinear.mjs $3 $A/results/$2.place $A/results/$2.place | grep -E 'gpi|i3|broken'; bash rvofix.sh $3 $2; $N dspfix.mjs $3 $A/results/$2.place
$N crowd.mjs $3 $A/results/$2.place | tail -1; $N slowlist.mjs $3 $A/results/$2.place 11.5 | cut -c1-150 | head -12; date +%T
bash slot.sh && bash lapb.sh $2 $3 $4 $5 $6 "14.2857 13.3333 12.9870 12.5"
