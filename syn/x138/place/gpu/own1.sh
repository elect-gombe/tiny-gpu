# own1.sh RUN NAME (Ubuntu-24.04): our router on the placement Gowin made in gw/RUN: nets, wires that stay, first urgencies
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); cd $S; export PYTHONPATH=~/oss/py W=141; R=$1; N=$2; V=gw/$R/net.vg; H=~/oss/rt; P=gw/$R/prj/impl/pnr; mkdir -p ~/oss/fs
python3 tm8.py - $V $P/net.db top_x138 rt/graph.bin $H/$N.pickle | grep -E '^(cells|left|single|sources)' | cut -c1-500
[ -s ~/oss/fs/g_$R.let ] || python3 letters.py ~/oss/fs/g_$R.let $H/g_$R.pickle $V $H/t8g_tr.pickle > ~/oss/fs/g_$R.lett 2>&1
python3 fsprep.py $P/net.fs ~/oss/fs/g_$R.let rt/graph.bin.names $H/$N.pickle.net ~/oss/fs/$N 2>&1 | tail -30 | cut -c1-600
cp ~/oss/fs/$N.net ~/oss/fs/$N.block rt/; : > rt/empty.route
HOLD=0 NAMES=rt/graph.bin.names CRITOUT=rt/$N.crit0 python3 sta.py $H/$N.pickle $V $H/t8g_tr.pickle rt/empty.route rt/graph.bin.names > $H/${N}_est.txt 2>&1; grep -E '^(gpu|rf) to|rror' $H/${N}_est.txt | cut -c1-200