# rcheck.py GRAPH.names NETS ROUTE : independent check of a routing, from Apicula's own switch lists only (not from graph.bin):
# every step must be a switch that exists, no wire carries two nets, no wire is driven twice, every sink hangs on its own source
import sys, os, re, collections
sys.path.insert(0, os.path.expanduser('~/oss/py')); from apycula import chipdb
nmf, nf, rf = sys.argv[1:4]; db = chipdb.load_chipdb(os.path.expanduser('~/oss/py/apycula/GW5AST-138C.msgpack.xz')); H, C = db.rows, db.cols; nm = open(nmf).read().split()
W = next(i for i, n in enumerate(nm) if re.match(r'[NESW]\d\d[1248]$', n))          # first name that is only read, never driven here
hop = {'N': (1, 0), 'S': (-1, 0), 'E': (0, -1), 'W': (0, 1)}; tap = collections.defaultdict(list)
def g(r, c, w):                               # the wire's one name in the whole chip
    if re.match(r'(N1[12]|S1[12])1$', w): r += 1 if w[0] == 'N' else -1; return (r, c, 'SN' + w[2] + '0') if 0 <= r < H else ('edge', r, c, w)
    if re.match(r'(E1[12]|W1[12])1$', w): c += 1 if w[0] == 'W' else -1; return (r, c, 'EW' + w[2] + '0') if 0 <= c < C else ('edge', r, c, w)
    if re.match(r'[NESW][128]\d\d$', w): x = chipdb.wire2global(r + 1, c + 1, db, w); m = re.match(r'R(\d+)C(\d+)_(\w+)$', x); return int(m[1]) - 1, int(m[2]) - 1, m[3] + '0'
    return r, c, w
def name(n): t = n // W; return t // C, t % C, nm[n % W]
rev = {}                                      # per tile: chip-wide wire -> its local names
def local(r, c):
    if (r, c) not in rev:
        d = collections.defaultdict(list)
        for w in {s for v in db[r, c].pips.values() for s in v}: d[g(r, c, w)].append(w)
        rev[r, c] = d
    return rev[r, c]
own = {}; bad = collections.Counter(); steps = sinks = 0; edge = 0
for i, (a, b) in enumerate(zip(open(nf).read().split('\n')[1:], open(rf).read().split('\n'))):
    if not a: continue
    f = a.split(); s = int(f[0]); par = {}
    for e in b.split()[2:]:
        x, y = map(int, e.split('>')); steps += 1; r, c, w = name(y)
        if y in par: bad['driven twice by its own net'] += 1
        par[y] = x; o = own.setdefault(y, i)
        if o != i: bad['wire with two nets'] += 1
        X = name(x); p = db[r, c].pips.get(w, {}); ok = any(z in p for z in local(r, c).get(X, ()))
        if not ok:                            # wires that turn round at the chip's edge get their names there
            bad['no such switch ' + ('near the edge' if min(r, c, H - 1 - r, C - 1 - c) < 9 else 'inside')] += 1
            if bad.total() < 6: print('  no switch', X, '->', (r, c, w))
    for t in f[2:]:
        sinks += 1; z = [int(q) for q in t.split('|') if int(q) in par]
        if not z: bad['sink not reached'] += 1; continue
        x, k = z[0], 0
        while x in par and k < 5000: x = par[x]; k += 1
        if x != s: bad['sink hangs on nothing'] += 1
print('steps', steps, 'sinks', sinks, 'wires', len(own), '| faults', dict(bad) or 'none')
