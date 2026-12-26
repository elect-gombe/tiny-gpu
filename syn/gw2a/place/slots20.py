"""slots20.py NETLIST.vg DIR PLACEMENT OUT.pl OUT.cst BOARD.cst: a slot for every cell, and the
constraints that pin the whole placement for Gowin. DIR: the output of export20.py.

Rules of a tile, learnt from Gowin's own placements and from what it refused (README.md): eight
LUT slots, registers in slots 0..5, one control set a pair of slots, carry chains from slot 1 on,
and a register fed from another tile never in the slot of a MUX2. A tile that does not work out
gives away the group with the most room in time to the nearest tile that takes it. Then the groups
on late paths are moved to better places (lib/refine20.py), for REFINE seconds (60; 0: not at all).
"""

import array
import collections
import os
import pickle
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
from graph20 import N, Timing, bram_columns, is_clb, load  # noqa: E402
from refine20 import refine  # noqa: E402

netlist, DIR, placement, out_pl, out_cst, board = sys.argv[1:7]
LUT, FF, ALU, RAM16, BSRAM, MULT36, MUX2, FIXED, DSP = 0, 1, 2, 3, 4, 6, 7, 8, 9


def read(name, kind='i'):
    return array.array(kind, open(DIR + '/' + name, 'rb').read())


g = load(netlist)
cells, ins, out, nets = g.cells, g.ins, g.out, g.nets
G, START, CS = pickle.load(open(DIR + '/groups.pickle', 'rb'))
K = read('k')
REFINE = float(os.environ.get('REFINE') or 60)
P = [tuple(map(int, l.split()[1:3])) for l in open(placement)]
slack = Timing(g, P, read('dt', 'f')).cell_slacks()
print('worst slack before', round(min(slack), 3))


# ---- pieces: what a group takes in one tile
class Piece:
    """luts: slots taken; regs: (slot, control set); cells: cell -> slot; first: the places its
    slot 0 may have"""

    def __init__(self, luts, regs, cells_, first):
        self.luts, self.regs, self.cells, self.first = luts, regs, cells_, first
        # the select input of a MUX2 is also the way in of a register fed from elsewhere
        own = {n for i in cells_ for n in out[i].values()}
        self.select = [s for i, s in cells_.items() if K[i] == MUX2]
        self.outside = [
            s for i, s in cells_.items() if K[i] == FF and ins[i].get('D') not in own
        ]


def chain_pieces(m):
    chain = [i for i in m if K[i] == ALU]
    at0 = START[chain[0]]
    register = {}
    for f in m:
        if K[f] == FF:
            j = next(j for j in chain if ins[f]['D'] in out[j].values())
            register[j] = f
    carry = out[chain[-1]].get('COUT')
    leaves = carry is not None and any(j != chain[-1] for j, _ in nets.get(carry, ()))
    total = len(chain) + at0 + int(leaves)
    total += total % 2
    r = []
    for o in range((total + 5) // 6):
        c, regs = {}, []
        for z in range(6 * o, min(6 * o + 6, total)):
            if 0 <= z - at0 < len(chain):
                c[chain[z - at0]] = z - 6 * o
        for i, s in list(c.items()):
            if i in register:
                c[register[i]] = s
                regs.append((s, CS[register[i]]))
        r.append(Piece(tuple(range(min(6, total - 6 * o))), tuple(regs), c, (0,)))
    return r


def ram_piece(m):
    f = [i for i in m if K[i] == FF]
    c = {m[0]: 0}
    c.update({i: s for s, i in enumerate(f)})
    closed = ((4, -7), (5, -7))  # registers 4 and 5 of such a tile stay empty
    return Piece(tuple(range(6)), tuple((s, CS[i]) for s, i in enumerate(f)) + closed, c, (0,))


def tree_piece(m):
    by = {n: i for i in m for n in out[i].values()}
    inner = {by[n] for j in m if K[j] == MUX2 for n in ins[j].values() if n in by}
    root = next(i for i in m if K[i] == MUX2 and i not in inner)
    c = {}

    def put(i, s):
        t = cells[i][1]
        if t == 'MUX2_LUT5':
            c[i] = s
            for d, p in enumerate(('I0', 'I1')):
                if ins[i].get(p) in by:
                    c[by[ins[i][p]]] = s + d
        elif t in ('MUX2_LUT6', 'MUX2_LUT7'):
            half = 2 if t == 'MUX2_LUT6' else 4
            c[i] = s + half - 1
            for d, p in ((half, 'I0'), (0, 'I1')):
                if ins[i].get(p) in by:
                    put(by[ins[i][p]], s + d)
        else:
            sys.exit('no rule for ' + t)

    put(root, 0)
    regs = []
    for i in m:
        if K[i] == FF:
            c[i] = c[by[ins[i]['D']]]
            regs.append((c[i], CS[i]))
    assert len(c) == len(m)
    size = {'MUX2_LUT5': 2, 'MUX2_LUT6': 4, 'MUX2_LUT7': 8}[cells[root][1]]
    return Piece(tuple(range(size)), tuple(regs), c, tuple(range(8 - size, -1, -size)))


def single_piece(m):
    luts = [i for i in m if K[i] == LUT]
    regs = tuple((0, CS[i]) for i in m if K[i] == FF)
    assert len(luts) <= 1 and len(regs) <= 1
    if regs:
        first = (0, 1, 2, 3, 4, 5) if luts else (1, 3, 5, 0, 2, 4)
    else:
        first = (7, 6, 5, 4, 3, 2, 1, 0)
    return Piece((0,) if luts else (), regs, {i: 0 for i in m}, first)


def pieces(m):
    if K[m[0]] == ALU:
        return chain_pieces(m)
    if K[m[0]] == RAM16:
        return [ram_piece(m)]
    if any(K[i] == MUX2 for i in m):
        return [tree_piece(m)]
    return [single_piece(m)]


PIECES = [pieces(m) for m, _, _ in G]


LIMIT = [20000]  # states looked at for one tile


def search(L):
    L = sorted(L, key=lambda p: (len(p.first) > 1, -len(p.luts), -len(p.regs), p.regs))
    if sum(len(p.luts) for p in L) > 8 or sum(len(p.regs) for p in L) > 6:
        return None
    where, tries, dead = [], [0], set()  # dead: states known to lead nowhere (the same pieces in another order)

    def go(k, luts, regs, sets, select, outside):
        if k == len(L):
            return True
        if (k, luts, regs, sets, select, outside) in dead:
            return False
        tries[0] += 1
        if tries[0] > LIMIT[0]:
            return False
        p, seen = L[k], set()
        for b in p.first:
            l = luts
            for z in p.luts:
                if b + z > 7 or l >> (b + z) & 1:
                    break
                l |= 1 << (b + z)
            else:
                f, q = regs, list(sets)
                for z, c in p.regs:
                    s = b + z
                    if s > 5 or f >> s & 1 or q[s >> 1] not in (None, c):
                        break
                    f |= 1 << s
                    q[s >> 1] = c
                else:
                    e, o = select, outside
                    for z in p.select:
                        e |= 1 << (b + z)
                    for z in p.outside:
                        o |= 1 << (b + z)
                    state = (l, f, tuple(q), e, o)
                    if e & o or state in seen:
                        continue
                    seen.add(state)
                    where.append(b)
                    if go(k + 1, *state):
                        return True
                    where.pop()
        dead.add((k, luts, regs, sets, select, outside))
        return False

    return dict(zip(map(id, L), where)) if go(0, 0, 0, (None,) * 3, 0, 0) else None


known = {}


def solve(L):
    """id of a piece -> its first slot, or None; the same tile always gives the same answer"""
    k = frozenset(map(id, L))
    if k not in known:
        known[k] = search(L)
    return known[k]


gy = [P[m[0]][0] for m, _, _ in G]
gx = [P[m[0]][1] - dx[0] for m, dx, _ in G]
tile = collections.defaultdict(set)  # (row, column) -> (group, which of its pieces)
for k, q in enumerate(PIECES):
    for o in range(len(q)):
        tile[gy[k], gx[k] + o].add((k, o))
group_slack = [min(slack[i] for i in m) for m, _, _ in G]


def works(L):
    return solve([PIECES[k][o] for k, o in L]) is not None


def small(k):
    """a group that may be moved by itself: no chain, no LUT RAM"""
    return len(PIECES[k]) == 1 and K[G[k][0][0]] not in (ALU, RAM16)


def urgency(z):
    return small(z[0]), group_slack[z[0]]


todo = [t for t in tile if not works(tile[t])]
print('tiles that do not work out', len(todo), 'of', len(tile))
home = []
for t in todo:  # chains and LUT RAMs stay, then as many of the others as fit, the urgent first
    keep = []
    for z in sorted(tile[t], key=urgency):
        (keep if works(keep + [z]) else home).append(z)
    tile[t] = set(keep)
print(
    'groups to move', len(home),
    dict(collections.Counter('single' if small(k) else 'chain or RAM' for k, _ in home)),
)  # fmt: skip
home.sort(key=urgency)
wide = []
for k in {k for k, _ in home if not small(k)}:  # these move as a whole
    for o in range(len(PIECES[k])):
        tile[gy[k], gx[k] + o].discard((k, o))
    wide.append(k)
RING = sorted(
    ((dy, dx) for dy in range(-20, 21) for dx in range(-20, 21)),
    key=lambda z: abs(z[0]) * 1.2 + abs(z[1]),
)
far = collections.Counter()


def make_room(k, y, x):
    """the single groups that have to go for group k at (y, x), or None"""
    w = len(PIECES[k])
    if not is_clb(y, x) or not is_clb(y, x + w - 1):
        return None
    if K[G[k][0][0]] == RAM16 and y % 9 not in (5, 6):
        return None
    leave = []
    for o in range(w):
        z = [(k, o)]
        for v in sorted(tile[y, x + o], key=urgency):
            if works(z + [v]):
                z.append(v)
            elif small(v[0]):
                leave.append(((y, x + o), v))
            else:
                return None
    return leave


def place_wide(k):
    best = None
    for dy, dx in RING:
        leave = make_room(k, gy[k] + dy, gx[k] + dx)
        if leave is None:
            continue
        way = abs(dy) * 1.2 + abs(dx)
        if best is None or way + 0.4 * len(leave) < best[0]:
            best = (way + 0.4 * len(leave), gy[k] + dy, gx[k] + dx, leave)
        if way > best[0]:
            break
    _, y, x, leave = best
    for t, v in leave:
        tile[t].discard(v)
        home.append(v)
    far['chain or RAM', abs(y - gy[k]) + abs(x - gx[k])] += 1
    gy[k], gx[k] = y, x
    for o in range(len(PIECES[k])):
        tile[y, x + o].add((k, o))


home = [z for z in home if small(z[0])]
for k in sorted(wide, key=group_slack.__getitem__) if REFINE else wide:
    place_wide(k)
home.sort(key=lambda z: group_slack[z[0]])
for z in home:
    k = z[0]
    for dy, dx in RING:
        t = (gy[k] + dy, gx[k] + dx)
        if is_clb(*t) and works(list(tile[t]) + [z]):
            break
    else:
        sys.exit('no room for ' + N.full_name(cells[G[k][0][0]]))
    far['single', abs(dy) + abs(dx)] += 1
    tile[t].add(z)
    gy[k], gx[k] = t
print('moved, by tiles', sorted(far.items()))
if REFINE:
    for k in range(len(G)):  # where the cells are now
        for o, p in enumerate(PIECES[k]):
            for i in p.cells:
                P[i] = (gy[k], gx[k] + o)
    LIMIT[0] = 300
    refine(
        g, P, read('dt', 'f'), [m for m, _, _ in G], small, tile, gy, gx, works, is_clb, REFINE,
    )  # fmt: skip

slot, Q = {}, list(P)
for t, v in tile.items():
    r = solve([PIECES[k][o] for k, o in v])
    assert r is not None, t
    for k, o in v:
        p = PIECES[k][o]
        for i, s in p.cells.items():
            slot[i] = s + r[id(p)]
            Q[i] = t
assert len(slot) == sum(len(m) for m, _, _ in G)
two = collections.Counter(
    (Q[i], s, 'mux' if K[i] == MUX2 else 'register' if K[i] == FF else 'lut')
    for i, s in slot.items()
)
assert max(two.values()) == 1, 'two cells in one slot'
with open(out_pl, 'w') as f:
    f.writelines('%d %d %d\n' % ((K[i],) + tuple(Q[i])) for i in range(len(K)))

# ---- constraints: blocks, first cells of the chains (the rest follows), LUT RAMs, the others
inside = {i for m, _, _ in G if K[m[0]] == ALU for i in [j for j in m if K[j] == ALU][1:]}
lines = []
for i, (y, x) in enumerate(Q):
    k = K[i]
    if k == BSRAM:
        order, where = 0, 'BSRAM_R%d[%d]' % (y, bram_columns(y).index(x))
    elif k in (MULT36, DSP):
        half = '' if k == MULT36 else '[%s]' % 'AB'[(x - 5) % 9 // 3]
        order, where = 0, 'DSP_R%d[%d]%s' % (y, (x - 5) // 9, half)
    elif i in slot and i not in inside:
        s = slot[i]
        order = {ALU: 1, RAM16: 2, MUX2: 3}.get(k, 4)
        where = 'R%dC%d' % (y, x) + ('' if k == RAM16 else '[%d][%s]' % (s // 2, 'AB'[s % 2]))
    else:
        continue
    lines.append((order, 'INS_LOC "%s" %s;' % (N.full_name(cells[i]), where)))
lines.sort(key=lambda q: q[0])
with open(out_cst, 'w') as f:
    f.write(open(board).read() + '\n' + '\n'.join(q[1] for q in lines) + '\n')
print(len(lines), 'constraints')