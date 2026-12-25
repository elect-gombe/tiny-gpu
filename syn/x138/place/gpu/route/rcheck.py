# rcheck.py GRAPH.names NETS ROUTE : independent check of a routing, from Apicula's own switch lists
# only (not from graph.bin):
# every step must be a switch that exists, no wire carries two nets, no wire is driven twice, every
# sink hangs on its own source
import sys, os, re, collections

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from chip import C, H, Wires, db

nmf, nf, rf = sys.argv[1:4]
nm = open(nmf).read().split()
# first name that is only read, never driven here
W = next(i for i, n in enumerate(nm) if re.match(r'[NESW]\d\d[1248]$', n))
wires = Wires(nm, W)
name, local = wires.name, wires.local
own = {}
bad = collections.Counter()
steps = sinks = 0
edge = 0
for i, (a, b) in enumerate(zip(open(nf).read().split('\n')[1:], open(rf).read().split('\n'))):
    if not a:
        continue
    f = a.split()
    s = int(f[0])
    par = {}
    for e in b.split()[2:]:
        x, y = map(int, e.split('>'))
        steps += 1
        r, c, w = name(y)
        if y in par:
            bad['driven twice by its own net'] += 1
        par[y] = x
        o = own.setdefault(y, i)
        if o != i:
            bad['wire with two nets'] += 1
        X = name(x)
        p = db[r, c].pips.get(w, {})
        ok = any(z in p for z in local(r, c).get(X, ()))
        # wires that turn round at the chip's edge get their names there
        if not ok:
            bad[
                'no such switch '
                + ('near the edge' if min(r, c, H - 1 - r, C - 1 - c) < 9 else 'inside')
            ] += 1
            if bad.total() < 6:
                print('  no switch', X, '->', (r, c, w))
    for t in f[2:]:
        sinks += 1
        z = [int(q) for q in t.split('|') if int(q) in par]
        if not z:
            bad['sink not reached'] += 1
            continue
        x, k = z[0], 0
        while x in par and k < 5000:
            x = par[x]
            k += 1
        if x != s:
            bad['sink hangs on nothing'] += 1
print('steps', steps, 'sinks', sinks, 'wires', len(own), '| faults', dict(bad) or 'none')
