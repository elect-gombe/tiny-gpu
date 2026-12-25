# vm.sh NAME BASE.db NEW (Ubuntu-24.04): the router's result for NAME (rt/NAME.moved, .moved.net, route r3a_NAME) as design NEW, everything worked out again by the Python programs
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); cd $S; export PYTHONPATH=~/oss/py W=141; V=gw/f4/net.vg; case $3 in o8*|e8*|t8*) V=gw/e8/net.vg;; esac; export VG=$V
python3 mvdb.py $2 rt/$1.moved w3d/$3.db; python3 tm8.py - $V w3d/$3.db top_x138 rt/graph.bin ~/oss/rt/$3.pickle > ~/oss/rt/$3.log; cp ~/oss/rt/$3.pickle.net rt/$3.net; python3 fixadd.py rt/$3.net; python3 slotrule.py ~/oss/rt/$3.pickle
python3 - rt/$1.moved.net rt/$3.net <<'E'
import sys
r=[{int(l.split()[0]): set(l.split()[2:]) for l in open(f).read().split('\n')[1:] if l.strip()} for f in sys.argv[1:3]]
print('nets of the mover', len(r[0]), 'worked out again', len(r[1]), 'different', sum(r[0].get(k)!=r[1].get(k) for k in set(r[0])|set(r[1])))
E
# the routing in the order of the new net list
python3 - rt/$1.moved.route rt/$3.net rt/$3.route <<'E'
import sys
r={int(l.split()[0]): l for l in open(sys.argv[1])}; o=open(sys.argv[3],'w'); [o.write(r[int(l.split()[0])]) for l in open(sys.argv[2]).read().split('\n')[1:] if l.strip()]
E
bash all1.sh $3 $3