"""which slots does Gowin itself use? read from fp6.db (its own legal placement)"""

import sys, os
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from netlist import OUTP, read_netlist, read_places

# cell numbers as in ../export.py
N = read_netlist('data/net.vg', as_gowin=False)
cells, nets = N.cells, N.nets
pos = read_places('data/fp6.db', cells, as_gowin=False)
drv = {n: (i, p) for n, ps in nets.items() for i, p in ps if p in OUTP}
pin = defaultdict(dict)
for n, ps in nets.items():
    for i, p in ps:
        pin[i][p] = n
print('cells', len(cells), 'placed', sum(q is not None for q in pos))
by = defaultdict(Counter)
for (t, tn, _, _), q in zip(cells, pos):
    if q:
        by[tn][q[2]] += 1
for t, c in sorted(by.items()):
    print(t, len(c), sorted(c.items())[:20])
at = defaultdict(list)
for i, q in enumerate(pos):
    if q and cells[i][1][:3] in ('LUT', 'DFF', 'ALU', 'MUX', 'RAM'):
        at[q[:2]].append((q[2], cells[i][1], i))
# multiplexers: slot of the mux against slots of its inputs
m = Counter()
for i, c in enumerate(cells):
    if c[1][:4] == 'MUX2' and pos[i]:
        z = []
        for p in ('I0', 'I1'):
            d = drv.get(pin[i].get(p))
            z.append(
                (
                    cells[d[0]][1][:9],
                    pos[d[0]][2],
                    pos[d[0]][0] - pos[i][0],
                    pos[d[0]][1] - pos[i][1],
                )
                if d and pos[d[0]]
                else None
            )
        m[(c[1], pos[i][2], *z)] += 1
for k, v in sorted(m.items(), key=lambda q: (q[0][0], -q[1]))[:70]:
    print('mux', v, k)
r = Counter()
for i, c in enumerate(cells):
    if c[1][:3] == 'DFF' and pos[i]:
        d = drv.get(pin[i].get('D'))
        o = [cells[j][1][:5] for s, _, j in at[pos[i][:2]] if s == pos[i][2] and j != i]
        if d and pos[d[0]]:
            r[
                (
                    cells[d[0]][1][:9],
                    'same tile' if pos[d[0]][:2] == pos[i][:2] else 'other',
                    pos[i][2] - pos[d[0]][2] if pos[d[0]][:2] == pos[i][:2] else None,
                    tuple(o),
                )
            ] += 1
for k, v in r.most_common(30):
    print('reg', v, k)
ram = [t for t, v in at.items() if any('RAM' in n for _, n, _ in v)]
print('ram tiles', len(ram))
for t in ram[:4]:
    print(t, sorted(at[t]))
print('beside ram', Counter((s, n[:3]) for t in ram for s, n, _ in at[t] if 'RAM' not in n))
ch = [
    i
    for i, c in enumerate(cells)
    if c[1] == 'ALU'
    and not (
        pin[i].get('CIN') in drv
        and cells[drv[pin[i]['CIN']][0]][1] == 'ALU'
        and drv[pin[i]['CIN']][1] == 'COUT'
    )
]
print('chain heads slot', Counter((pos[i][2], pin[i].get('CIN') is None) for i in ch if pos[i]))
print('example', cells[ch[0]][2:], pos[ch[0]])
