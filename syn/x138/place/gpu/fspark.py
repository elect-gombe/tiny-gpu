# fspark.py VOC : what do Gowin's files hold on the wires of the general wiring, constant by constant?
import sys, os, pickle, collections, re; V = sys.argv[1]; sys.argv = ['x']; here = os.path.dirname(os.path.abspath(__file__)); exec(open(here + '/fsvocab.py').read().split("def look(")[0]); U, W_, ub, us, nf = pickle.load(open(V, 'rb'))
T = collections.defaultdict(collections.Counter)
for (ty, kind, d, p), n in U.items():
    if kind != 'switch': continue
    t = db[P[ty][0]]; idx = {b: i for i, b in enumerate(G[ty][kind, d])}; q = 'other'
    if not any(p): q = 'empty'
    else:
        for s in ('VCC', 'VSS'):
            if s in t.pips[d]:
                on = t.pips[d][s] | set().union(*[z for ss, z in t.alonenode.get(d, []) if s not in ss], set()); a = np.zeros(len(idx), np.uint8); a[[idx[z] for z in on]] = 1
                if on and bytes(np.packbits(a)) == p: q = s
    T[ty, d][q] += n
pickle.dump({k: dict(v) for k, v in T.items()}, open(V + '.park', 'wb')); print('wires', len(T))
