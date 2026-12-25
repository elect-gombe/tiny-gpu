# tm8.py FILE.fs NETLIST.vg PLACED.db TOP GRAPH.bin OUT.pickle : Gowin's own routing as trees, with
# only the taps that end at a pin of the net
import sys, os, re, collections, pickle

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from chip import C
from connections import export_nets
from switches import follow_inputs, glob, read_switches

A = sys.argv[1:7]
R = export_nets(*A[1:5], A[5] + '.net')
cells, pos, nets, learn, names, W = R.cells, R.pos, R.nets, R.learn, R.names, R.W
# two of the small ones share a tile: pins by half
FIX = {
    (i, p): R.block(i, p, 'out' if R.isout(p) else 'in')
    for n, ps in nets.items()
    for i, p in ps
    if cells[i][1] == 'MULT12X12' and pos[i] and not p.startswith('CLK')
}
if A[0] == '-':
    pickle.dump(
        dict(
            par={},
            fan={},
            cells=cells,
            pos=pos,
            nets={n: list(p) for n, p in nets.items()},
            learn=learn,
            fix=FIX,
        ),
        open(A[5], 'wb'),
    )
    sys.exit()
S = read_switches(A[0])
drv = S.drv
follow_inputs(S)
par = {}
for d, (a, b, s, dd) in drv.items():
    if s not in ('VCC', 'VSS'):
        par[d] = (glob(a, b, s), a, b)


def nn(k):
    return glob(k // W // C, k // W % C, names[k % W])


kids = collections.defaultdict(set)
ok = bad = 0
why = collections.Counter()
for s, t in R.L:
    o = nn(s)
    for alt in t:
        hit = 0
        for q in alt:
            cur = nn(q)
            path = []
            k = 0
            while cur in par and cur != o and k < 200:
                path.append(cur)
                cur = par[cur][0]
                k += 1
            if cur == o:
                hit = 1
                for w in path:
                    kids[par[w][0]].add(w)
        if hit:
            ok += 1
        else:
            bad += 1
            why[
                re.sub(r'\d+', '#', names[s % W]) + ' > ' + re.sub(r'\d+', '#', names[alt[0] % W])
            ] += 1
print('connections traced', ok, 'not found', bad, why.most_common(6))
pickle.dump(
    dict(
        par=par,
        fan={w: len(v) for w, v in kids.items()},
        cells=cells,
        pos=pos,
        nets={n: list(p) for n, p in nets.items()},
        learn=learn,
        fix=FIX,
    ),
    open(A[5], 'wb'),
)
