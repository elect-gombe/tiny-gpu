"""export20.py NETLIST.vg START.db DELAYS OUTDIR: the circuit as the arrays of the GPU placer.

START.db: Gowin's placement table of the same netlist (any run of its placer): it gives the pads,
the registers beside them and the start. DELAYS: wire delay by distance (delays20.py). What goes
into one group moves as one: a carry chain, a tree of multiplexers, a LUT with its register, a LUT
RAM with the registers behind it.
"""

import array
import collections
import os
import pickle
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
from graph20 import BRAM, N, controls, chains, extra, fixed, graph, is_clb, load  # noqa: E402

netlist, start, delays, OUT = sys.argv[1:5]
os.makedirs(OUT + '/eng', exist_ok=True)
UNIT = 1 << 20  # the timing engine counts in 2^-20 ns
LUT, FF, ALU, RAM16, BSRAM, MULT36, MUX2, FIXED, DSP = 0, 1, 2, 3, 4, 6, 7, 8, 9


def write(name, kind, values):
    with open(OUT + '/' + name, 'wb') as f:
        array.array(kind, values).tofile(f)


def ticks(ns):
    return int(round(ns * UNIT))


def table(name, rows):
    """rows of different length: name0 = where each starts; gives them in one list"""
    at, flat = [0], []
    for r in rows:
        flat += r
        at.append(len(flat))
    write(name + '0', 'i', at)
    return flat


g = load(netlist)
cells, nets, ins, out, drv, first = g.cells, g.nets, g.ins, g.out, g.drv, g.first
P = N.read_places(start, cells)


def kind(i):
    t = cells[i][1]
    if t[:3] == 'LUT':
        return LUT
    if t[:3] == 'DFF':
        return FF if P[i] and is_clb(*P[i][:2]) else FIXED
    if t in BRAM:
        return BSRAM
    if t[:4] == 'MULT' or t == 'PADD18':
        return MULT36 if t == 'MULT36X36' else DSP
    names = {'ALU': ALU, 'RAM1': RAM16, 'MUX2': MUX2}
    return names.get(t[:4], FIXED)


K = [kind(i) for i in range(len(cells))]
pos = [list(p[:2]) if p else [28, 28] for p in P]
for i, k in enumerate(K):  # half a DSP block: 9 columns, the halves' middles at +3 and +6
    if k in (MULT36, DSP):
        half = P[i][2] if cells[i][1] == 'MULTADDALU18X18' else P[i][2] >> 1
        pos[i][1] += 3 + 3 * (0 if k == MULT36 else half)

# ---- groups: [cells, their tiles from the first on, tiles of slots that stay empty]
G = []
group = {}


def add_group(m, dx, empty=()):
    for i in m:
        group[i] = len(G)
    G.append([list(m), list(dx), list(empty)])


START = {}
for z, leaves in chains(g):
    # slot 0 makes the first carry; a chain from slot 0 on would take slots 4 and 5 of the tile on
    # its left. A carry that leaves takes one more slot, in the next tile when this one is full
    # (Gowin refuses a chain whose carry would leave the last column), and only whole slices are taken
    dx = [(k + 1) // 6 for k in range(len(z))]
    START[z[0]] = 1
    add_group(z, dx, [0] + [(len(z) + 1 + k) // 6 for k in range(leaves + (len(z) + 1 + leaves) % 2)])

logic = {n: i for n, (i, pn) in drv.items() if pn in ('F', 'O')}


def tree(i, o):
    o.append(i)
    if K[i] == MUX2:
        for pn in ('I0', 'I1'):
            j = logic.get(ins[i].get(pn))
            if j is not None and K[j] in (LUT, MUX2) and j not in group and j not in o:
                tree(j, o)
    return o


for i in sorted(
    (i for i in range(len(cells)) if K[i] == MUX2), key=lambda i: cells[i][1], reverse=True
):
    if i not in group:
        o = tree(i, [])
        add_group(o, [0] * len(o))
for i in range(len(cells)):
    if i not in group and K[i] in (LUT, RAM16):
        add_group([i], [0])
paired = set()
for n, i in first.items():
    j = drv[n][0]
    if K[i] == FF and j in group and i not in group:
        q = G[group[j]]
        q[1].append(q[1][q[0].index(j)])
        q[0].append(i)
        group[i] = group[j]
        paired.add(i)
pairs = len(paired)
for i in range(len(cells)):
    if i not in group and K[i] == FF:
        add_group([i], [0])
for n, (j, _) in drv.items():  # up to four registers right behind a LUT RAM
    if K[j] != RAM16:
        continue
    q = G[group[j]]
    f = [i for i, p in g.sinks[n] if K[i] == FF and p == 'D' and i not in paired]
    if f and sum(K[i] == FF for i in q[0]) < 4:
        q[0].append(f[0])
        q[1].append(0)
        paired.add(f[0])
        G[group[f[0]]] = None
        group[f[0]] = group[j]
G = [q for q in G if q]
for q in G:  # LUT RAMs only in two rows of nine
    if K[q[0][0]] == RAM16:
        p = pos[q[0][0]]
        p[0] = min((y for y in range(2, 55) if y % 9 in (5, 6)), key=lambda y: abs(y - p[0]))
print(
    'groups', len(G), 'registers behind their logic', pairs, 'chains', len(START),
    'widest', max(max(q[1]) for q in G) + 1,
)  # fmt: skip
G.sort(key=lambda q: (pos[q[0][0]][0] // 6, pos[q[0][0]][1] // 8))

sets = {}
CS = [sets.setdefault(controls(g, i), len(sets)) if K[i] == FF else -1 for i in range(len(cells))]

# ---- nets for the wire length: without clocks and what stays inside a group
cell_group = {i: k for k, q in enumerate(G) for i in q[0]}
NETS = []
for n, ps in nets.items():
    z = sorted({i for i, _ in ps})
    only_clock = all(p in ('CLK', 'CLKA', 'CLKB') for i, p in ps if (i, p) != drv.get(n))
    if 2 <= len(z) <= 300 and not only_clock and len({cell_group.get(i, -1 - i) for i in z}) > 1:
        NETS.append(z)
nets_of = collections.defaultdict(list)
for k, z in enumerate(NETS):
    for i in z:
        nets_of[i].append(k)

LUT_QUARTERS = {LUT: 4, ALU: 4, RAM16: 24}  # a slot counts as 4
cg = [-2 - i for i in range(len(cells))]
cd = [0] * len(cells)
gy, gx, group_nets, load_, regs = [], [], [], [], []
for k, (m, dx, empty) in enumerate(G):
    w = max(dx + empty)
    y, x = pos[m[0]]
    x = min(55 - w, max(2, x - dx[0]))
    y = min(54, max(2, y))
    gy.append(y + (y % 9 == 1))
    gx.append(x)
    span = {}
    for i, d in zip(m, dx):
        cg[i], cd[i] = k, d
        for n in nets_of[i]:
            q = span.get(n, (d, d))
            span[n] = (min(q[0], d), max(q[1], d))
    group_nets.append([(n,) + span[n] for n in sorted(span)])
    t = []
    for o in range(w + 1):
        c = [i for i, d in zip(m, dx) if d == o]
        luts = sum(LUT_QUARTERS.get(K[i], 0) for i in c) + 4 * empty.count(o)
        t.append((luts, 4 * sum(K[i] == FF for i in c)))
        regs.append([CS[i] for i in c if CS[i] >= 0])
    if K[m[0]] == RAM16:
        t[0] = (24, 24)
    load_.append(t)

flat = table('gn', group_nets)
for j, c in enumerate('nab'):
    write('gn' + c, 'i', [z[j] for z in flat])
flat = table('gt', load_)
write('gtl', 'i', [z[0] for z in flat])
write('gtf', 'i', [z[1] for z in flat])
write('gr', 'i', table('gr', regs) + [0])
write('ram', 'i', [int(K[q[0][0]] == RAM16) for q in G])
write('np', 'i', table('np', NETS))
# the enable of the SDRAM's 32 data pads, and registers with nothing but pads behind them: no register in the pads for it, and its paths are not among those timed here: kept near them
pads = {}
for n, v in g.sinks.items():
    if n in drv and (sum(p == 'OEN' for _, p in v) > 7 or K[drv[n][0]] == FF and all(cells[i][1] == 'OBUF' for i, _ in v)):
        j = drv[n][0]
        for i in [i for i, _ in v] + [j] + [drv[m][0] for m in ins[j].values() if K[j] == LUT and m in drv]:
            pads[i] = 1
write('qf', 'f', [(1 if len(z) <= 3 else 1 + 0.08 * (len(z) - 3) ** 0.8) * (12 if all(i in pads for i in z) else 1) for z in NETS])
for name, v in (
    ('gy', gy), ('gx', gx), ('k', K), ('cg', cg), ('cd', cd),
    ('cy', [p[0] for p in pos]), ('cx', [p[1] for p in pos]),
):  # fmt: skip
    write(name, 'i', v)
open(OUT + '/names', 'w').write('\n'.join(N.full_name(c) for c in cells) + '\n')
open(OUT + '/kinds', 'w').write('\n'.join(c[1] for c in cells) + '\n')
open(OUT + '/casc', 'w').close()  # block RAMs or multipliers in a cascade: none here
print('nets', len(NETS), 'control sets', len(sets))

# ---- timing graph: connections in the order of the nets that feed them
nodes, level, launches, ends = graph(g)
num = {n: k for k, n in enumerate(nodes)}
source = {}
for n in nodes:
    if n not in launches:
        for a, _, pn in g.arcs[n]:
            if a in num:
                source[drv[n][0], pn] = num[a]
for n, i, pn, _, _ in ends:
    source[i, pn] = num[n]
con = sorted(source, key=lambda k: source[k])
con_no = {k: j for j, k in enumerate(con)}
at_level = [0] * (max(level.values()) + 2)
for n in nodes:
    at_level[level[n] + 1] += 1
at_net = [0] * (len(nodes) + 1)
for k in con:
    at_net[source[k] + 1] += 1
for q in (at_level, at_net):
    for k in range(1, len(q)):
        q[k] += q[k - 1]
delay_rows = [(v,) * 16 for v in (0.555, 0.545, 0.458, 0.371)]  # LUT inputs A, B, C, D
row_no = {}


def row(v):
    if v not in row_no:
        row_no[v] = len(delay_rows)
        delay_rows.append((v,) * 16)
    return row_no[v]


a0, ac, ak, starts, tac, tad, is_lut = [0], [], [], [], [], [], []
for n in nodes:
    i = drv[n][0]
    lut = cells[i][1][:3] == 'LUT' and n not in launches
    is_lut.append(int(lut))
    if n in launches:
        t, _, c = launches[n]
        ac.append(-1 - len(starts))
        ak.append(row(t))
        starts.append((i, 0, int(c == 'ser')))
        tac.append(-1 - int(c == 'ser'))
        tad.append(t)
    else:
        for a, t, pn in g.arcs[n]:
            if a in num:
                ac.append(con_no[i, pn])
                ak.append(-1 if lut else row(t))
                tac.append(con_no[i, pn])
                tad.append(-1.0 if lut else t)
    a0.append(len(ac))
leaving = [[] for _ in con]
for m in range(len(nodes)):
    for j in range(a0[m], a0[m + 1]):
        if ac[j] >= 0:
            leaving[ac[j]].append((m, ak[j]))
o0 = [0]
for q in leaving:
    o0.append(o0[-1] + len(q))
fix = [fixed(g, nodes[source[k]], *k) for k in con]
add = [extra(g, nodes[source[k]], *k) for k in con]
zero = [0] * len(con)
driver = [drv[n][0] for n in nodes]
from_net = [source[k] for k in con]
to_cell = [k[0] for k in con]
end_con = [con_no[i, pn] for _, i, pn, _, _ in ends]
end_ser = [int(q[4] == 'ser') for q in ends]
engine = {
    'lv': at_level, 'nc': driver, 'c0': at_net, 'csrc': from_net, 'ccell': to_cell,
    'a0': a0, 'ac': ac, 'ak': ak,
    'lcell': [q[0] for q in starts], 'lsh': [0] * len(starts), 'lclk': [q[2] for q in starts],
    'o0': o0, 'on': [m for q in leaving for m, _ in q], 'ok': [k for q in leaving for _, k in q],
    'ckind': zero, 'cbit': zero, 'clet': zero,
    'ec': end_con, 'ecell': [q[1] for q in ends], 'esh': [0] * len(ends), 'eclk': end_ser,
    'ed': [0] * len(ends), 'es': [ticks(q[3]) for q in ends for _ in range(2)],
    'rows': [ticks(v) for r in delay_rows for v in r], 'ct': [0] * (2 * 111 * 188),
    'nlut': is_lut,
}  # fmt: skip
for k, v in engine.items():
    write('eng/' + k, 'i', v)
dt = array.array('f', open(delays, 'rb').read())
placer = {
    'xtf': [-UNIT if f is None else ticks(f) for f in fix], 'xta': [ticks(v) for v in add],
    'xtl': zero, 'xix': list(range(len(con))), 'xps': [0] * len(cells),
    'xdt': [ticks(v) for v in dt],
    'tdrv': driver, 'ta0': a0, 'tac': tac, 'cs': from_net, 'ci': to_cell,
    'ec': end_con, 'ed': end_ser,
}  # fmt: skip
for k, v in placer.items():
    write(k, 'i', v)
write('dt', 'f', dt)
write('tad', 'f', tad)
write('cf', 'f', [-1.0 if f is None else f for f in fix])
write('ca', 'f', add)
write('es', 'f', [q[3] for q in ends])
pickle.dump((G, START, CS), open(OUT + '/groups.pickle', 'wb'))
print(
    'timing: nets', len(nodes), 'levels', len(at_level) - 1, 'connections', len(con),
    'by distance', sum(f is None for f in fix), 'end points', len(ends),
)  # fmt: skip