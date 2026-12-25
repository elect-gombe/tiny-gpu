# gwown.sh DIR [LINES] (Ubuntu-24.04): OUR timing on GOWIN's routing of a 16-thread run (its .fs and
# .db), and the comparison with its report
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
P=gw/$1/prj/impl/pnr
N=g_$1
python3 timing/tm8.py $P/net.fs gw/$1/net.vg $P/net.db top_x138 rt/graph.bin $H/$N.pickle \
  > $H/tm8_$N.txt 2>&1
tail -1 $H/tm8_$N.txt | cut -c1-300
[ -f $H/${N}_tr.pickle ] ||
  python3 timing/tm9.py $P/net.tr $H/${N}_tr.pickle 2>&1 | tail -2 | cut -c1-300
HOLD=1 python3 timing/sta.py $H/$N.pickle gw/$1/net.vg $H/${N}_tr.pickle > $H/$N.txt 2>&1
grep -vE 'np.float' $H/$N.txt | cut -c1-260 | head -${2:-60}
