# vm.sh NAME BASE.db NEW (Ubuntu-24.04): the router's result for NAME (rt/NAME.moved, .moved.net,
# .moved.route) as design NEW, everything worked out again by the Python programs
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
export VG=gw/f4/net.vg
case $3 in o8* | e8* | t8*) VG=gw/e8/net.vg ;; esac
python3 slots/mvdb.py $2 rt/$1.moved w3d/$3.db
python3 timing/tm8.py - $VG w3d/$3.db top_x138 rt/graph.bin $H/$3.pickle > $H/$3.log
cp $H/$3.pickle.net rt/$3.net
python3 route/fixadd.py rt/$3.net
python3 slots/slotrule.py $H/$3.pickle
python3 route/reorder.py rt/$1.moved.net rt/$1.moved.route rt/$3.net rt/$3.route
bash route/all1.sh $3 $3
