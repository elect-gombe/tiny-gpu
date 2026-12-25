# fsmprep.sh RUN BASE NAME MOVED ROUTE_FILE (Ubuntu-24.04): a design in which the router moved cells away from Gowin's placement (run RUN, prepared as BASE by own1.sh), ready for fsall.sh RUN NAME ROUTE
# MOVED = rt/MOVED.moved and rt/MOVED.moved.net ; ROUTE_FILE is copied to rt/NAME_0.route. Everything is copied, so a later run of the router does not change it
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); cd $S; export PYTHONPATH=~/oss/py W=141; R=$1; B=$2; N=$3; M=$4; RF=$5; H=~/oss/rt; F=~/oss/fs; V=gw/$R/net.vg
cp rt/$M.moved rt/$N.moved; cp rt/$M.moved.net rt/$N.net; [ "$RF" -ef rt/${N}_0.route ] || cp $RF rt/${N}_0.route; cp $F/$B.pre $F/$N.pre; echo $B > rt/$N.base
python3 fsmoved.py $H/$B.pickle rt/$N.moved | cut -c1-600
python3 mvdb.py gw/$R/prj/impl/pnr/net.db rt/$N.moved w3d/$N.db; python3 tm8.py - $V w3d/$N.db top_x138 rt/graph.bin $H/$N.pickle > $F/$N.tm8 2>&1; grep -E '^(cells|left|single|sources)|rror' $F/$N.tm8 | cut -c1-300; python3 slotrule.py $H/$N.pickle
python3 - rt/$N.net $H/$N.pickle.net rt/${N}_0.route <<'E'
import sys
a, b = [{int(l.split()[0]): l.split()[2:] for l in open(f).read().split('\n')[1:] if l.strip()} for f in sys.argv[1:3]]
sub = lambda x, y: len(x) == len(y) and all(any(set(p.split('|')) <= set(q.split('|')) for q in y) for p in x); bad = [k for k in set(a) | set(b) if k not in a or k not in b or not sub(a[k], b[k])]
print('nets of the mover', len(a), 'worked out again from the placement', len(b), 'that do not fit', len(bad), [(k, a.get(k), b.get(k)) for k in bad[:2]]); r = [int(l.split()[0]) for l in open(sys.argv[3])]; print('route: nets', len(r), 'in the order of the net list', r == [int(l.split()[0]) for l in open(sys.argv[1]).read().split('\n')[1:] if l.strip()])
E
python3 fsadd.py $B rt/$N.net rt/${N}_0.route || echo "NOT USABLE: the router was given a net list without fixed adder inputs. Use ~/oss/fs/$B.net (own1.sh copies it to rt/$B.net), not $B.pickle.net"
