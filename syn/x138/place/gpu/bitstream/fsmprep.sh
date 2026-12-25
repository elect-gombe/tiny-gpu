# fsmprep.sh RUN BASE NAME MOVED ROUTE_FILE (Ubuntu-24.04): a design in which the router moved cells
# away from Gowin's placement (run RUN, prepared as BASE by own1.sh), ready for fsall.sh RUN NAME
# ROUTE. MOVED = rt/MOVED.moved and rt/MOVED.moved.net ; ROUTE_FILE is copied to rt/NAME_0.route.
# Everything is copied, so a later run of the router does not change it
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
R=$1
B=$2
N=$3
M=$4
RF=$5
cp rt/$M.moved rt/$N.moved
cp rt/$M.moved.net rt/$N.net
[ "$RF" -ef rt/${N}_0.route ] || cp $RF rt/${N}_0.route
cp $F/$B.pre $F/$N.pre
echo $B > rt/$N.base

python3 bitstream/fsmoved.py $H/$B.pickle rt/$N.moved | cut -c1-600
python3 slots/mvdb.py gw/$R/prj/impl/pnr/net.db rt/$N.moved w3d/$N.db
python3 timing/tm8.py - gw/$R/net.vg w3d/$N.db top_x138 rt/graph.bin $H/$N.pickle > $F/$N.tm8 2>&1
grep -E '^(cells|left|single|sources)|rror' $F/$N.tm8 | cut -c1-300
python3 slots/slotrule.py $H/$N.pickle

python3 bitstream/fsnets.py rt/$N.net $H/$N.pickle.net rt/${N}_0.route
python3 bitstream/fsadd.py $B rt/$N.net rt/${N}_0.route ||
  echo "NOT USABLE: the router was given a net list without fixed adder inputs." \
    "Use ~/oss/fs/$B.net (own1.sh copies it to rt/$B.net), not $B.pickle.net"
