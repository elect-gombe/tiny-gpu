# tm8.py FILE.fs NETLIST.vg PLACED.db TOP GRAPH.bin OUT.pickle : Gowin's own routing as trees, with only the taps that end at a pin of the net
import sys, os, re, collections, pickle
A = sys.argv[1:7]; here = os.path.dirname(os.path.abspath(__file__))
R = {'__file__': here + '/rexport2.py', '__name__': 'x'}; sys.argv = ['rexport2.py', A[1], A[2], A[3], A[4], A[5] + '.net']; exec(open(here + '/rexport2.py').read(), R)
FIX = {(i, p): R['block'](i, p, 'out' if R['isout'](p) else 'in') for n, ps in R['nets'].items() for i, p in ps if R['cells'][i][1] == 'MULT12X12' and R['pos'][i] and not p.startswith('CLK')}   # two of the small ones share a tile: pins by half
if A[0] == '-': pickle.dump(dict(par={}, fan={}, cells=R['cells'], pos=R['pos'], nets={n: list(p) for n, p in R['nets'].items()}, learn=R['learn'], fix=FIX), open(A[5], 'wb')); sys.exit()
sys.argv = ['rt1.py', A[0]]; exec(open(here + '/rt1.py').read())
names, W, C = R['names'], R['W'], R['C']
par = {}
for d, (a, b, s, dd) in drv.items():
    if s not in ('VCC', 'VSS'): par[d] = (glob(a, b, s), a, b)
nn = lambda k: glob(k // W // C, k // W % C, names[k % W])
kids = collections.defaultdict(set); ok = bad = 0; why = collections.Counter()
for s, t in R['L']:
    o = nn(s)
    for alt in t:
        hit = 0
        for q in alt:
            cur = nn(q); path = []; k = 0
            while cur in par and cur != o and k < 200: path.append(cur); cur = par[cur][0]; k += 1
            if cur == o:
                hit = 1
                for w in path: kids[par[w][0]].add(w)
        if hit: ok += 1
        else: bad += 1; why[re.sub(r'\d+', '#', names[s % W]) + ' > ' + re.sub(r'\d+', '#', names[alt[0] % W])] += 1
print('connections traced', ok, 'not found', bad, why.most_common(6))
pickle.dump(dict(par=par, fan={w: len(v) for w, v in kids.items()}, cells=R['cells'], pos=R['pos'], nets={n: list(p) for n, p in R['nets'].items()}, learn=R['learn'], fix=FIX), open(A[5], 'wb'))
