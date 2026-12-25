# pl2.sh NAME (Ubuntu-24.04): router nets, design pickle and first urgencies (by distance) of w3d/NAME.db
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); cd $S; export PYTHONPATH=~/oss/py W=141; V=gw/f4/net.vg; : > rt/empty.route
[ -s w3d/f4.pos ] || python3 -c "
import pickle,os
D=pickle.load(open(os.path.expanduser('~/oss/rt/f4.pickle'),'rb'))
open('w3d/f4.pos','w').write(''.join('%d %d %d %d\n'%((c[0],)+tuple(p[:3] if p else (0,0,0))) for c,p in zip(D['cells'],D['pos'])))"
[ "$1" = base ] && exit 0
python3 tm8.py - $V w3d/$1.db top_x138 rt/graph.bin ~/oss/rt/$1.pickle | cut -c1-600; cp ~/oss/rt/$1.pickle.net rt/$1.net; python3 fixadd.py rt/$1.net
HOLD=0 NAMES=rt/graph.bin.names CRITOUT=rt/$1.crit0 python3 sta.py ~/oss/rt/$1.pickle $V ~/oss/rt/t8g_tr.pickle rt/empty.route rt/graph.bin.names > ~/oss/rt/${1}_est.txt 2>&1; grep -E '^(gpu|rf) to|rror' ~/oss/rt/${1}_est.txt | cut -c1-200
