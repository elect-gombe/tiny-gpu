"""check20.py NETLIST.vg DELAYS PLACEMENT: the timing of a placement once more in plain Python,
straight from the netlist, to compare with what the GPU counts; then the six worst paths."""

import array
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
from graph20 import PERIOD, Timing, load  # noqa: E402

netlist, delays, placement = sys.argv[1:4]
g = load(netlist)
P = [tuple(map(int, l.split()[1:3])) for l in open(placement)]
T = Timing(g, P, array.array('f', open(delays, 'rb').read()))
R = sorted(T.end_slacks(), key=lambda q: q[0])
for c in T.at:
    for e in T.at:
        v = [q[0] for q in R if q[1:3] == (c, e)]
        print(
            '%s->%s ends %5d worst %.3f below 0 %d' % (c, e, len(v), min(v), sum(x < 0 for x in v))
        )
worst = min(q[0] for q in R if q[1:3] != ('ser', 'ser'))
print('estimate %.1f MHz' % (1000 / (PERIOD - worst)))
seen = set()
for s, c, e, n, i, pn in R:
    k = re.sub(r'\d+', '#', g.cells[i][3])
    if k in seen:
        continue
    seen.add(k)
    x = n
    wires = [T.wire(n, i, pn)]
    while (c, x) in T.come:
        _, a, p = T.come[c, x]
        wires.append(T.wire(a, g.drv[x][0], p))
        x = a
    print(
        '  %.2f %s->%s %s %s <- %s, %d cells, wires %.2f in %d'
        % (
            s,
            c,
            e,
            g.cells[i][3][-24:],
            pn,
            g.cells[g.drv[x][0]][3][-20:],
            len(wires) - 1,
            sum(wires),
            sum(z > 0.01 for z in wires),
        )
    )
    if len(seen) == 6:
        break