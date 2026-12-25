"""slotcheck.py NET.vg NET.db WANT.slots : did Gowin keep the slots?"""

import sys, os
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from netlist import read_netlist, read_places

# cell numbers as in ../export.py
a = sys.argv
cells = read_netlist(a[1], as_gowin=False).cells
pos = read_places(a[2], cells, as_gowin=False)
W = {int(q[0]): tuple(map(int, q[1:])) for q in (l.split() for l in open(a[3]))}
r = Counter()
ex = []
for i, w in W.items():
    p = pos[i]
    k = cells[i][1][:4]
    v = (
        'same'
        if p == w
        else 'none'
        if not p
        else 'same tile, other slot'
        if p[:2] == w[:2]
        else 'other tile'
    )
    r[k, v] += 1
    if v != 'same' and len(ex) < 4:
        ex.append((cells[i][1], w, p))
print('kept', sum(n for (k, v), n in r.items() if v == 'same'), 'of', len(W))
print({k: n for k, n in r.items() if k[1] != 'same'}, ex)
