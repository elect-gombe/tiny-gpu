"""A placed and routed design: cells, places, nets, and the wire every pin sits on.

read_design fills the tables below; everything that works on a design reads them from here."""

import collections, pickle, re

from chip import C, W, db, group_of
from netlist import full_name

from apycula import chipdb

cells = []  # (kind number, type, path of the module, name)
pos = []  # (row, column, slot) of every cell, from 1; None = no place
nets = {}  # name -> list of (cell, pin)
nm = {}  # name of a cell in Gowin's reports -> cell
par = {}  # wire -> (the wire it hangs on, row, column of the switch)
fan = {}  # wire -> number of wires that hang on it
# (cell type, pin, 'in' or 'out') -> wires of a pin of the big blocks, seen in Gowin's files
learn = {}
FIX = {}  # (cell, pin) -> wires, where that rule does not hold
report = []  # the paths of Gowin's timing report (tm9.py)


def read_design(design, tr, route=None, names=None, W=W):
    """design: pickle of tm8.py, tr: pickle of tm9.py. With route (and the names of the graph's
    wires) the wires come from that routing, else from the design itself: Gowin's own."""
    D = pickle.load(open(design, 'rb'))
    report.extend(pickle.load(open(tr, 'rb')))
    cells.extend(D['cells'])
    pos.extend(D['pos'])
    nets.update(D['nets'])
    learn.update(D['learn'])
    FIX.update(D.get('fix', {}))
    nm.update({full_name(c): i for i, c in enumerate(cells)})
    if not route:
        par.update(D['par'])
        fan.update(D['fan'])
        return
    N = open(names).read().split()
    known = {}

    def node(k):
        if k not in known:
            t = k // W
            known[k] = glob0(t // C, t % C, N[k % W])
        return known[k]

    taps = collections.Counter()
    for l in open(route):
        for e in l.split()[2:]:
            x, y = map(int, e.split('>'))
            t = y // W
            par[node(y)] = (node(x), t // C, t % C)
            taps[node(x)] += 1
    fan.update(taps)
    print('our routing: wires', len(par))


def typ(i):
    """type of cell i"""
    return cells[i][1]


def pin_name(i, p):
    return full_name(cells[i]) + '/' + p


def glob0(r, c, w):
    return chipdb.wire2global(r + 1, c + 1, db, w)


def split(node):
    """a pin of Gowin's report -> (cell, pin)"""
    a, b = node.rsplit('/', 1)
    m = re.match(r'(\w+)(?:\[(\d+)\])?$', b)
    return nm.get(a), m[1] + (m[2] or '')


def inpins(i, p):
    """the wires that pin p of cell i can be fed from: (row, column, name), from 0"""
    if (i, p) in FIX:
        return FIX[i, p] or []
    t = cells[i][1]
    r, c, s = pos[i]
    r -= 1
    c -= 1
    if t[:3] in ('LUT', 'ALU'):
        return [(r, c, q + str(s)) for q in 'ABCD']
    if t[:3] == 'DFF':
        return (
            [(r, c, f'CE{group_of(s)}')]
            if p == 'CE'
            else (
                [(r, c, f'LSR{group_of(s)}')]
                if p in ('SET', 'RESET')
                else [(r, c, q + str(s)) for q in 'ABCD'] + [(r, c, f'SEL{s}')]
            )
        )
    if t[:4] == 'MUX2':
        return [(r, c, f'SEL{s}')]
    if t[:5] == 'RAM16':
        if p == 'WRE':
            return [(r, c, 'LSR2')]
        k, b = (p[:-1], int(p[-1])) if p[-1].isdigit() else (p, 0)
        return (
            [(r, c, 'ABCD'[b] + '5')]
            if k == 'DI'
            else (
                [(r, c, 'ABCD'[b] + '4')]
                if k == 'WAD'
                else [(r, c, 'ABCD'[b] + str(z)) for z in range(4)]
            )
        )
    for q in (p, p + '0'):
        k = learn.get((t, q, 'in'))
        if k:
            return [(r, c + d, w) for d, w in k]
    return []


def outw(i, p):
    """the wires that output p of cell i drives"""
    if (i, p) in FIX:
        return FIX[i, p] or []
    t = cells[i][1]
    r, c, s = pos[i]
    r -= 1
    c -= 1
    if t[:3] == 'LUT' or t == 'ALU' and p == 'SUM':
        return [(r, c, f'F{s}')]
    if p == 'COUT':
        return [(r, c, f'F{s + 1}') if s < 5 else (r, c + 1, 'F0')]
    if t[:3] == 'DFF':
        return [(r, c, f'Q{s}')]
    if t[:4] == 'MUX2':
        return [(r, c, f'OF{s}')]
    if t[:5] == 'RAM16':
        return [(r, c, 'F' + (p[2:] or '0'))]
    for q in (p, p + '0'):
        k = learn.get((t, q, 'out'))
        if k:
            return [(r, c + d, w) for d, w in k]
    return []
