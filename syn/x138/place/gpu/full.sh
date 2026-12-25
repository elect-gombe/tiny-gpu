# full.sh NAME ROUTE (Ubuntu-24.04): everything about a routing: independent routing check, setup, hold, clocks
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); cd $S; export PYTHONPATH=~/oss/py W=141
( python3 rcheck.py rt/graph.bin.names rt/$1.net rt/$2.route > ~/oss/rt/$2.chk 2>&1 ) &
HOLD=1 python3 sta.py ~/oss/rt/$1.pickle ${VG:-gw/f4/net.vg} ~/oss/rt/t8g_tr.pickle rt/$2.route rt/graph.bin.names > ~/oss/rt/$2.full 2>&1; wait
tail -1 ~/oss/rt/$2.chk | cut -c1-300; grep -E '^(gpu|rf) to|^hold|^clock|rror|in a loop' ~/oss/rt/$2.full | cut -c1-230
grep -- '->' ~/oss/rt/$2.full | grep logic | cut -c1-240 | head -7; grep np.float ~/oss/rt/$2.full | head -16 | cut -c1-120
