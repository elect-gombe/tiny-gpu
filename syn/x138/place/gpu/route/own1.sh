# own1.sh RUN NAME (Ubuntu-24.04): our router on the placement Gowin made in gw/RUN: nets, wires
# that stay, first urgencies
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
R=$1
N=$2
V=gw/$R/net.vg
P=gw/$R/prj/impl/pnr
mkdir -p $F
python3 timing/tm8.py - $V $P/net.db top_x138 rt/graph.bin $H/$N.pickle |
  grep -E '^(cells|left|single|sources)' | cut -c1-500
[ -s $F/g_$R.let ] ||
  python3 bitstream/letters.py $F/g_$R.let $H/g_$R.pickle $V $H/t8g_tr.pickle > $F/g_$R.lett 2>&1
python3 bitstream/fsprep.py $P/net.fs $F/g_$R.let rt/graph.bin.names $H/$N.pickle.net $F/$N 2>&1 |
  tail -30 | cut -c1-600
cp $F/$N.net $F/$N.block rt/
: > rt/empty.route
HOLD=0 NAMES=rt/graph.bin.names CRITOUT=rt/$N.crit0 python3 timing/sta.py \
  $H/$N.pickle $V $H/t8g_tr.pickle rt/empty.route rt/graph.bin.names > $H/${N}_est.txt 2>&1
grep -E '^(gpu|rf) to|rror' $H/${N}_est.txt | cut -c1-200
