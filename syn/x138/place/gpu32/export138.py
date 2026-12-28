"""export138.py TOOLS NETLIST.vg NL PL OUTDIR: a circuit of the 138K as the arrays of the GPU placer.

TOOLS: the folder of export.py and sta.py (the CPU placer's); NL: what export.py wrote of this very
netlist (NL.names beside it); PL: places to start from. SHR (environment): columns 3 .. SHR-1 are
shared with the DDR3 controller. The delays are those of sta.py, a wire's by its distance.
"""

import array
import collections
import os
import re
import subprocess
import sys

TOOLS, VG, NL, PL, OUT = sys.argv[1:6]
SHR = int(os.environ.get('SHR', 3))
UNIT = 1 << 20  # the timing engine counts in 2^-20 ns
LUT, MATE, ALU, RAM16, BSRAM, DSP, DSP2, MUX2, FIXED, SMALL, FF = range(11)
os.makedirs(OUT + '/eng', exist_ok=True)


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


# ---- the netlist, by the reader of export.py
src = open(os.path.join(TOOLS, 'export.py')).read()
argv, sys.argv, g = sys.argv, ['export.py', VG, '-', ''], {}
exec(src[: src.index('\npos=[None]*len(cells)')], g)
sys.argv = argv
cells, nets, OUTP = g['cells'], g['nets'], g['OUTP']
N = len(cells)
name = [(c[2] + '/' + c[3]).replace('\\', '').strip('/') for c in cells]
assert name == [q.split(' ', 1)[1] for q in open(NL + '.names').read().split('\n') if q]
kind = [c[1] for c in cells]
P = [tuple(map(int, q.split())) for q in open(PL)]
assert len(P) == N
K = [SMALL if kind[i] == 'MULT12X12' else P[i][0] for i in range(N)]
pin, drv = collections.defaultdict(dict), {}
for n, ps in nets.items():
    for i, p in ps:
        pin[i].setdefault(p.rstrip('~'), n)
        if p in OUTP:
            drv[n] = i

# ---- groups: [cells, their tiles from the first on, tiles of slots that stay empty]
G, NETS, chains, group = [], [], [], {}
for q in open(NL):
    q = q.split()
    if q[0] == 'n' and len(q) > 3:
        NETS.append(list(map(int, q[2:])))
    elif q[0] == 'h':
        chains.append(q[2:])
    elif q[0] == 'g':
        v = list(map(int, q[2:]))
        m, dx, empty = v[::2], v[1::2], []
        core = [i for i in m if K[i] == ALU]
        if core:  # a carry that comes in or goes out takes a slot (slots.py)
            n = pin[core[0]].get('CIN')
            e = int(n is not None and not (n in drv and K[drv[n]] == ALU))
            at = {i: (j + e) // 6 for j, i in enumerate(core)}
            for i in m:
                if i not in at:
                    at[i] = at[drv[pin[i]['D']]]
            dx = [at[i] for i in m]
            empty = [0] * e + [(len(core) + e) // 6]
        for i in m:
            group[i] = len(G)
        G.append((m, dx, empty))
SOFT = (LUT, MATE, ALU, RAM16, MUX2, FF)
for i in range(N):
    if i not in group and K[i] in SOFT:
        G.append(([i], [0], []))
G.sort(key=lambda q: (P[q[0][0]][1] // 6, P[q[0][0]][2] // 8))
for k, q in enumerate(G):
    for i in q[0]:
        group[i] = k


def controls(i):
    p = pin[i]
    clear = p.get('RESET') or p.get('SET') or p.get('CLEAR') or p.get('PRESET')
    return p.get('CLK'), p.get('CE'), clear


sets = {}
CS = [
    sets.setdefault(controls(i), len(sets)) if K[i] in (MATE, FF) else -1 for i in range(N)
]
nets_of = collections.defaultdict(list)
NETS = [z for z in NETS if len({group.get(i, -1 - i) for i in z}) > 1]
for k, z in enumerate(NETS):
    for i in z:
        nets_of[i].append(k)

# quarters of a slot: LUTs, registers (a register of its own also keeps a LUT)
LUTS = {LUT: 4, ALU: 4, RAM16: 24, FF: 4}
REGS = {MATE: 4, FF: 4, RAM16: 32}
cg, cd = [-2 - i for i in range(N)], [0] * N
gy, gx, big, group_nets, load, regs = [], [], [], [], [], []
for k, (m, dx, empty) in enumerate(G):
    w = max(dx + empty)
    t = []
    for o in range(w + 1):
        c = [i for i, d in zip(m, dx) if d == o]
        t.append((sum(LUTS.get(K[i], 0) for i in c) + 4 * empty.count(o), sum(REGS.get(K[i], 0) for i in c)))
        regs.append([CS[i] for i in c if CS[i] >= 0])
    load.append(t)
    wide = w > 0 or t[0][0] > 16 or any(K[i] in (ALU, RAM16, MUX2) for i in m)
    big.append(int(wide))
    y, x = P[m[0]][1], P[m[0]][2] - dx[0]
    y = min(108, max(3, y))
    gy.append(y + (y % 9 == 1))
    gx.append(min(180 - w, max(SHR if wide else 3, x)))
    span = {}
    for i, d in zip(m, dx):
        cg[i], cd[i] = k, d
        for n in nets_of[i]:
            q = span.get(n, (d, d))
            span[n] = (min(q[0], d), max(q[1], d))
    group_nets.append([(n,) + span[n] for n in sorted(span)])
flat = table('gn', group_nets)
for j, c in enumerate('nab'):
    write('gn' + c, 'i', [z[j] for z in flat])
flat = table('gt', load)
write('gtl', 'i', [z[0] for z in flat])
write('gtf', 'i', [z[1] for z in flat])
write('gr', 'i', table('gr', regs) + [0])
write('big', 'i', big)
write('np', 'i', table('np', NETS))
write('qf', 'f', [1 if len(z) <= 3 else 1 + 0.08 * (min(len(z), 200) - 3) ** 0.8 for z in NETS])
for f, v in (
    ('gy', gy), ('gx', gx), ('k', K), ('cg', cg), ('cd', cd),
    ('cy', [p[1] for p in P]), ('cx', [p[2] for p in P]),
):  # fmt: skip
    write(f, 'i', v)
open(OUT + '/names', 'w').write('\n'.join(name) + '\n')
open(OUT + '/casc', 'w').write(''.join(' '.join(q) + '\n' for q in chains))
print('cells', N, 'groups', len(G), 'nets', len(NETS), 'control sets', len(sets),
      'widest', max(max(q[1] + q[2]) for q in G) + 1)  # fmt: skip

# ---- timing: the graph of sta.py, a net for every cell that drives something
graph = OUT + '/graph.txt'
env = dict(os.environ, TG=graph, SHOW='0')
print(subprocess.run([sys.executable, '-B', TOOLS + '/sta.py', VG, NL, PL], env=env, stdout=subprocess.PIPE, text=True).stdout.strip())
arcs, ends, start, fast = {}, {}, {}, set()
for q in open(graph):
    q = q.split()
    a, b, f, t = int(q[1]), int(q[2]), float(q[3]), float(q[4])
    if q[0] == 'a':
        arcs[a, b, f] = max(arcs.get((a, b, f), 0), t)
    elif q[0] == 'e':
        ends[a, b, f] = max(ends.get((a, b, f), -9), t)
    elif q[0] == 'o':
        start[a] = t
    elif q[0] == 'c':
        fast.add(a)
os.remove(graph)
ddr = {i for i, p in nets.get('/clk_x1i', ()) if p.startswith('CLK')}
fan, deg, into = collections.defaultdict(list), collections.Counter(), collections.defaultdict(list)
for (a, b, f), t in arcs.items():
    if b not in start:
        fan[a].append(b)
        deg[b] += 1
        into[b].append((a, f, t))
level = {i: 0 for i in set(start) | {k[0] for k in arcs} | {k[0] for k in ends} if not deg[i]}
order, side = list(level), {}
for i in order:
    side[i] = side.get(i, 0) | ((2 if i in ddr else 1) if i in start else 0)
    for b in fan[i]:
        side[b] = side.get(b, 0) | side[i]
        level[b] = max(level.get(b, 0), level[i] + 1)
        deg[b] -= 1
        if not deg[b]:
            order.append(b)
assert not any(deg.values()), 'a loop'
# what only comes from the other side of the controller's queues is not timed (x.sdc)
crossing = [k for k in ends if side.get(k[0], 0) == (1 if k[1] in ddr else 2)]
mixed = sum(side.get(k[0], 0) == 3 for k in ends)
for k in crossing:
    del ends[k]
nodes = sorted(order, key=lambda i: level[i])
num = {i: k for k, i in enumerate(nodes)}
MORE = {3: 2, 4: 6, 5: 10, 13: 2, 14: 6, 15: 10}  # nets with many ends: so many tenths longer
con = {(a, b, f): 0 for b in into for a, f, _ in into[b]}
con.update({k: 0 for k in ends})
con = sorted(con, key=lambda k: num[k[0]])
con_no = {k: j for j, k in enumerate(con)}
same = [f in (-2, -13, -14, -15) and group.get(a, -1) == group.get(b, -2) for a, b, f in con]
fix = [f if f >= 0 else 0.02 if z else None for (_, _, f), z in zip(con, same)]
more = [0 if f >= 0 or z else MORE.get(int(-f), 0) for (_, _, f), z in zip(con, same)]
# what Gowin's routes of this circuit showed: wires into and out of a multiplier take far longer
WIRE, HARD = int(os.environ.get('WIRE', 0)), int(os.environ.get('HARD', 0))
more = [m if f >= 0 or z else m + (HARD if K[b] in (DSP, DSP2, SMALL) or K[a] in (DSP, DSP2, SMALL) else WIRE)
        for m, (a, b, f), z in zip(more, con, same)]  # fmt: skip
# and half a cycle between clk_gpu and clk_rf leaves no room for a detour
CROSS = int(os.environ.get('CROSS', 0))
to_fast = {k[0] for k in ends if k[1] in fast}
for i in reversed(nodes):
    if i not in start and any(b in to_fast for b in fan[i]):
        to_fast.add(i)
cross = [f < 0 and not z and a in start and ((a in fast) != (b in fast if (a, b, f) in ends else b in to_fast))
         and (a in fast or b in to_fast or b in fast) for (a, b, f), z in zip(con, same)]  # fmt: skip
ONLY = os.environ.get('CROSS_FROM', '')  # a part of the driver's name
cross = [c and ONLY in name[a] for c, (a, _, _) in zip(cross, con)]
more = [m + CROSS * c for m, c in zip(more, cross)]
print('between the clocks', sum(cross), 'longest addition', max(more))
add = [0.0] * len(con)
rows = [(v,) * 16 for v in (0.5, 0.5, 0.5, 0.5)]
row_no = {}


def row(v):
    v = round(v, 3)
    if v not in row_no:
        row_no[v] = len(rows)
        rows.append((v,) * 16)
    return row_no[v]


a0, ac, ak, tac, tad, launch, is_lut = [0], [], [], [], [], [], []
for i in nodes:
    lut = kind[i][:3] == 'LUT'
    is_lut.append(int(lut and i not in start))
    if i in start:
        ac.append(-1 - len(launch))
        ak.append(row(start[i]))
        launch.append((i, int(i in fast)))
        tac.append(-1 - int(i in fast))
        tad.append(start[i])
    for a, f, t in into[i]:
        j = con_no[a, i, f]
        ac.append(j)
        tac.append(j)
        if lut:
            add[j] += max(0.0, t - 0.5)
        ak.append(-1 if lut else row(t))
        tad.append(-1.0 if lut else t)
    a0.append(len(ac))
at_level, at_net = [0] * (max(level.values()) + 2), [0] * (len(nodes) + 1)
for i in nodes:
    at_level[level[i] + 1] += 1
for k in con:
    at_net[num[k[0]] + 1] += 1
for q in (at_level, at_net):
    for k in range(1, len(q)):
        q[k] += q[k - 1]
leaving = [[] for _ in con]
for m in range(len(nodes)):
    for j in range(a0[m], a0[m + 1]):
        if ac[j] >= 0:
            leaving[ac[j]].append((m, ak[j]))
o0 = [0]
for q in leaving:
    o0.append(o0[-1] + len(q))
zero, source = [0] * len(con), [num[k[0]] for k in con]
E = [(con_no[k], k[1], t, int(k[1] in fast)) for k, t in ends.items()]
engine = {
    'lv': at_level, 'nc': nodes, 'c0': at_net, 'csrc': source, 'ccell': [k[1] for k in con],
    'a0': a0, 'ac': ac, 'ak': ak,
    'lcell': [q[0] for q in launch], 'lsh': [0] * len(launch), 'lclk': [q[1] for q in launch],
    'o0': o0, 'on': [m for q in leaving for m, _ in q], 'ok': [k for q in leaving for _, k in q],
    'ckind': zero, 'cbit': zero, 'clet': zero,
    'ec': [q[0] for q in E], 'ecell': [q[1] for q in E], 'esh': [0] * len(E),
    'eclk': [q[3] for q in E], 'ed': [0] * len(E), 'es': [ticks(q[2]) for q in E for _ in (0, 1)],
    'rows': [ticks(v) for r in rows for v in r], 'ct': [0] * (2 * 111 * 188), 'nlut': is_lut,
}  # fmt: skip
for f, v in engine.items():
    write('eng/' + f, 'i', v)
dt = [
    0.1 if y + x == 0 else 0.2 + 0.05 * (y + x) if y + x < 3 else 0.3 + 0.053 * (y + x)
    for y in range(111) for x in range(184)
]  # fmt: skip
placer = {
    'xtf': [-UNIT if f is None else ticks(f) for f in fix], 'xta': [ticks(v) for v in add],
    'xtl': [16 * m for m in more], 'xix': list(range(len(con))), 'xps': [0] * N, 'xdt': [ticks(v) for v in dt],
    'tdrv': nodes, 'ta0': a0, 'tac': tac, 'cs': source, 'ci': [k[1] for k in con],
    'ec': [q[0] for q in E], 'ed': [q[3] for q in E],
}  # fmt: skip
for f, v in placer.items():
    write(f, 'i', v)
write('dt', 'f', dt)
write('tad', 'f', tad)
write('cf', 'f', [-1.0 if f is None else f for f in fix])
write('ca', 'f', add)
write('es', 'f', [q[2] for q in E])
print('timing: nets', len(nodes), 'levels', len(at_level) - 1, 'connections', len(con),
      'by distance', sum(f is None for f in fix), 'end points', len(E),
      'left out', len(crossing), 'from both sides', mixed, "controller's clock", len(ddr))  # fmt: skip
