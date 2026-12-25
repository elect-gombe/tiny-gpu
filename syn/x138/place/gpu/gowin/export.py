"""export.py NETLIST.vg OUT PREV : the synthesized netlist (Gowin's .vg) flattened for anneal.cpp,
OUT.names beside it. Start places: PREV = a placement table of Gowin's (.db, of this very netlist)
or the prefix of an earlier OUT with its PREV.pl: places go over by name, what is new starts at its
neighbours' middle. export.py NETLIST.vg - PLACED.db FREE : only checks a placement: registers whose
input is shut, and the wiring. If one is shut it ends with 3, the cells that feed them and those in
their way are added to the file FREE (emit.py then leaves those alone).
"""

import collections, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from netlist import OUTP, full_name, read_netlist, read_places

N = read_netlist(sys.argv[1])
cells, nets = N.cells, N.nets
prev = sys.argv[3]
if prev.endswith('.db'):
    pos = read_places(prev, cells)
else:
    old = dict(
        zip(
            (l.split(' ', 1)[1] for l in open(prev + '.names').read().split('\n') if l),
            (tuple(map(int, l.split()[1:])) for l in open(prev + '.pl')),
        )
    )
    pos = [old.get(full_name(c)) for c in cells]
print('cells', len(cells), 'with a place', sum(q is not None for q in pos))
drv = {n: i for n, ps in nets.items() for i, pn in ps if pn in OUTP}
if sys.argv[2] == '-':
    # a register is reached only through the LUT or ALU of its own slot: another cell in that slot
    # shuts it, and the net cannot be routed
    at = collections.defaultdict(list)
    shut = 0
    free = []
    wl = 0
    ns = 0
    for i, q in enumerate(pos):
        if q:
            at[q].append(i)
    for n, ps in nets.items():
        q = [pos[i] for i, _ in ps if pos[i]]
        if 2 <= len(q) and len(ps) <= 1500:
            wl += (
                max(a[0] for a in q)
                - min(a[0] for a in q)
                + max(a[1] for a in q)
                - min(a[1] for a in q)
            )
            ns += 1
        for i, pn in ps:
            if pn == 'D' and cells[i][1][:3] == 'DFF' and pos[i] and n in drv:
                o = [j for j in at[pos[i]] if cells[j][1][:3] in ('LUT', 'ALU', 'RAM')]
                d = drv[n]
                if (
                    o
                    and d not in o
                    and not (cells[d][1][:4] == 'MUX2' and pos[d] and pos[d][:2] == pos[i][:2])
                ):
                    shut += 1
                    free += [full_name(cells[j]) for j in [d] + o]
    print('registers shut off: %d; wiring %d tiles, %.1f a net' % (shut, wl, wl / ns))
    open(sys.argv[4], 'a').write(''.join(f + '\n' for f in free))
    sys.exit(3 if shut else 0)
pos = [q and tuple(q[:2]) for q in pos]
nb = collections.defaultdict(list)
for n, ps in nets.items():
    if len(ps) <= 40:
        for i, _ in ps:
            if pos[i] is None:
                nb[i] += [j for j, _ in ps if j != i]
for _ in range(8):
    for i, js in nb.items():
        q = [pos[j] for j in js if pos[j]]
        if q:
            pos[i] = (sorted(a for a, b in q)[len(q) // 2], sorted(b for a, b in q)[len(q) // 2])
K = {'LUT': 0, 'DFF': 1, 'ALU': 2, 'RAM': 3, 'DPB': 4, 'SDP': 4, 'MUX': 7}
# a register that alone reads a LUT, ALU or multiplexer shares its slot (kind 1); any other takes a
# slot of its own (kind 10)
mate = {}
for n, ps in nets.items():
    if len(ps) == 2 and n in drv and cells[drv[n]][1][:3] in ('LUT', 'ALU', 'MUX'):
        for i, pn in ps:
            if pn == 'D' and cells[i][1][:3] == 'DFF':
                mate[drv[n]] = i
kept = set(mate.values())
o = open(sys.argv[2], 'w')
for i, (ty, tn, p, nm) in enumerate(cells):
    k = (
        5
        if tn == 'MULTALU27X18'
        else (
            6
            if tn == 'MULT27X36'
            else (
                9
                if tn == 'MULT12X12'
                else 10
                if tn[:3] == 'DFF' and i not in kept
                else K.get(tn[:3], 8)
            )
        )
    )
    o.write('c %d %d %d\n' % ((k,) + tuple(pos[i] or (58, 90))))
for n, ps in nets.items():
    s = sorted(set(i for i, _ in ps))
    if 2 <= len(s) <= int(os.environ.get('BIG', 200)):
        o.write('n %d %s\n' % (len(s), ' '.join(map(str, s))))
with open(sys.argv[2] + '.names', 'w') as f:
    for c in cells:
        f.write(c[1] + ' ' + full_name(c) + '\n')
# what must stay together: carry chains (6 a tile, along the row), wide multiplexers with their LUTs
# (one tile)
cin = {}
cout = {}
inp = collections.defaultdict(list)
for n, ps in nets.items():
    for i, pn in ps:
        tn = cells[i][1]
        if tn == 'ALU' and pn == 'CIN':
            cin[i] = n
        if tn == 'ALU' and pn == 'COUT':
            cout[n] = i
        if tn.startswith('MUX2') and pn in ('I0', 'I1'):
            inp[i].append((pn, n))
prev = {i: cout[n] for i, n in cin.items() if n in cout}
nxt = {p: i for i, p in prev.items()}
gr = []
ng = 0
for i, x in enumerate(cells):
    if x[1] == 'ALU' and i not in prev:
        q = [i]
        while q[-1] in nxt:
            q.append(nxt[q[-1]])
        gr.append([(c, k // 6) for k, c in enumerate(q)])
top = {}
order = {'MUX2_LUT8': 0, 'MUX2_LUT7': 1, 'MUX2_LUT6': 2, 'MUX2_LUT5': 3}


def tree(i, out, dx=0):
    if i in top:
        return
    top[i] = 1
    out.append((i, dx))
    if cells[i][1].startswith('MUX2'):
        for pn, n in inp[i]:
            # (the largest takes two tiles)
            if n in drv and (
                cells[drv[n]][1].startswith('MUX2') or cells[drv[n]][1].startswith('LUT')
            ):
                tree(drv[n], out, dx + (cells[i][1] == 'MUX2_LUT8' and pn == 'I0'))


for i in sorted(
    (i for i, x in enumerate(cells) if x[1].startswith('MUX2')), key=lambda i: order[cells[i][1]]
):
    if i in top:
        continue
    out = []
    tree(i, out)
    gr.append(out)
seen = {c for q in gr for c, _ in q}
gr += [[(i, 0)] for i in mate if i not in seen]
for q in gr:
    # (the chain or tree first, then its registers)
    q += [(mate[c], dx) for c, dx in q if c in mate]
    if len(q) > 1:
        o.write('g %d %s\n' % (len(q), ' '.join('%d %d' % c for c in q)))
        ng += 1
print('groups', ng, 'registers in a shared slot', len(kept))
o.close()
with open(sys.argv[2] + '.names', 'w') as f:
    for c in cells:
        f.write(c[1] + ' ' + full_name(c) + '\n')
