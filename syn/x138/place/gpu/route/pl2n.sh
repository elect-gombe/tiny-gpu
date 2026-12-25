# pl2n.sh NAME (Ubuntu-24.04): router nets, design pickle and first urgencies (by distance) of
# w3d/NAME.db pl2n.sh base: only w3d/f4.pos, the table pl1n.sh starts from
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
V=gw/f4/net.vg
: > rt/empty.route
[ -s w3d/f4.pos ] || python3 slots/basepos.py $H/f4.pickle w3d/f4.pos
[ "$1" = base ] && exit 0

python3 timing/tm8.py - $V w3d/$1.db top_x138 rt/graph.bin $H/$1.pickle | cut -c1-600
cp $H/$1.pickle.net rt/$1.net
python3 route/fixadd.py rt/$1.net
HOLD=0 NAMES=rt/graph.bin.names CRITOUT=rt/$1.crit0 python3 timing/sta.py \
  $H/$1.pickle $V $H/t8g_tr.pickle rt/empty.route rt/graph.bin.names > $H/${1}_est.txt 2>&1
grep -E '^(gpu|rf) to|rror' $H/${1}_est.txt | cut -c1-200
