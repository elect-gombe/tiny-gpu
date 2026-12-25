# full.sh NAME ROUTE (Ubuntu-24.04): everything about a routing: independent routing check, setup,
# hold, clocks
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
NAMES=rt/graph.bin.names
python3 route/rcheck.py $NAMES rt/$1.net rt/$2.route > $H/$2.chk 2>&1 &
HOLD=1 python3 timing/sta.py $H/$1.pickle ${VG:-gw/f4/net.vg} $H/t8g_tr.pickle rt/$2.route $NAMES \
  > $H/$2.full 2>&1
wait
tail -1 $H/$2.chk | cut -c1-300
grep -E '^(gpu|rf) to|^hold|^clock|rror|in a loop' $H/$2.full | cut -c1-230
grep -- '->' $H/$2.full | grep logic | cut -c1-240 | head -7
grep np.float $H/$2.full | head -16 | cut -c1-120
