"""slotcst.py PLACEMENT.pl OUT.cst : a slot for every cell (R5C10[0][A] .. [3][B] = slots 0..7), as
Gowin's own placement uses them (slots.py). FF of a LUT/ALU/mux: its slot. Mux trees: LUT5 slots
2k,2k+1; LUT6 four, LUT7 eight, LUT8 two tiles. RAM16: slots 0-5. Carry: from slot 0, or 1 if the
first CIN comes from outside. Slots 0-1, 2-3, 4-7 each hold registers of one control set. What does
not fit goes to the nearest tile that has room.
"""

import sys, os
from collections import defaultdict, Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from netlist import OUTP, full_name, read_netlist

# cell numbers as in Gowin's placement table, as the GPU placer has them. work16/: place/setup.sh
pl, out = sys.argv[1:3]
GPU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W = GPU + '/work16/'
N = read_netlist(W + 'net.vg')
cells, nets = N.cells, N.nets
pin = defaultdict(dict)
drv = {}
for n, ps in nets.items():
    for i, p in ps:
        pin[i][p] = n
        if p in OUTP:
            drv[n] = (i, p)
P = [tuple(map(int, l.split())) for l in open(pl)]
ctl = list(map(int, open(W + 'ctl').read().split()))
K = [p[0] for p in P]
at = {i: (y, x) for i, (k, y, x) in enumerate(P)}
G = [
    (q[::2], q[1::2])
    for q in (list(map(int, l.split()[2:])) for l in open(W + 'nr') if l[0] == 'g')
]


def gate(i):
    return drv[pin[i]['D']][0]


# items: a tile, and per layout a list of (cell, slot, taken slots)
hard = []
T = defaultdict(list)
fixed = defaultdict(dict)
busy = defaultdict(set)
ing = set()


def tree(i, s):
    """cells of the mux tree at i with their slots, s = first slot; LUT8: the I0 half one tile to
    the right"""
    t = cells[i][1]
    z = {
        'MUX2_LUT5': (0, 0, 1),
        'MUX2_LUT6': (1, 2, 0),
        'MUX2_LUT7': (3, 4, 0),
        'MUX2_LUT8': (7, 0, 0),
    }[t]
    r = [(i, 0, s + z[0])]
    for p, o in (('I0', z[1]), ('I1', z[2])):
        d = drv.get(pin[i].get(p))
        if not d:
            continue
        d = d[0]
        dx = int(t == 'MUX2_LUT8' and p == 'I0')
        r += (
            [(c, x + dx, q) for c, x, q in tree(d, s + o)]
            if cells[d][1][:4] == 'MUX2'
            else [(d, dx, s + o)]
        )
    return r


carry = {}
for l in open(W + 'carry'):
    q = list(map(int, l.split()))
    carry[q[0]] = q[1:]
size = {'MUX2_LUT5': 2, 'MUX2_LUT6': 4, 'MUX2_LUT7': 8, 'MUX2_LUT8': 8}
bad = Counter()


def lay_mux(r, g):
    """per tile offset: list of (cell,slot) with the registers on their muxes / LUTs"""
    sl = {c: (dx, s) for c, dx, s in r}
    for c in g:
        if cells[c][1][:3] == 'DFF':
            sl[c] = sl[gate(c)]
    return sl


for m, dx in G:
    ing |= set(m)
    y, x = at[m[0]]
    x -= dx[0]
    if K[m[0]] == 2:
        al = [c for c in m if K[c] == 2]
        e = int(len(carry[al[0]]) == 2)
        sl = {c: divmod(e + j, 6) for j, c in enumerate(al)}
        for c in m:
            if K[c] != 2:
                sl[c] = sl[gate(c)]
        hard.append(
            (
                y,
                x,
                sl,
                ({(0, 0)} if e else set()) | {v for c, v in sl.items()} | {divmod(e + len(al), 6)},
            )
        )
    elif any(cells[c][1][:4] == 'MUX2' for c in m):
        rt = [c for c in m if cells[c][1][:4] == 'MUX2']
        fed = {drv[pin[c][p]][0] for c in rt for p in ('I0', 'I1') if pin[c].get(p) in drv}
        rt = [c for c in rt if c not in fed]
        assert len(rt) == 1
        rt = rt[0]
        n = size[cells[rt][1]]
        L = [lay_mux(tree(rt, s), m) for s in range(0, 8, n)]
        if set(L[0]) != set(m):
            bad['tree and group differ'] += 1
        ws = {v[0] for v in L[0].values()}
        for a in ws:
            T[y, x + a].append(
                ('mux', n, [{c: s for c, (b, s) in l.items() if b == a} for l in L], len(ws) == 1)
            )
    elif len(m) == 2 and K[m[0]] == 0 and K[m[1]] == 1:
        T[y, x].append(('lutff', 1, [{m[0]: s, m[1]: s} for s in range(8)]))
    else:
        bad['other group', tuple(cells[c][1] for c in m)[:4]] += 1
for i, (k, y, x) in enumerate(P):
    if i in ing:
        continue
    if k == 3:
        hard.append((y, x, {i: (0, 0)}, {(0, s) for s in range(6)}))
    elif k == 2:
        e = int(len(carry[i]) == 2)
        hard.append((y, x, {i: (0, e)}, {(0, s) for s in range(e + 2)}))
    elif k in (0, 1, 10):
        T[y, x].append(('lut' if k == 0 else 'ff', 1, [{i: s} for s in range(8)]))
    elif k == 7:
        bad['mux alone'] += 1


# chains and RAMs first; one whose slots (with the empty one behind it) are not free goes to the
# nearest free tiles
def okt(y, x):
    return 3 <= y <= 108 and y % 9 != 1 and 3 <= x <= 180


def lay(y, x, sl, need):
    for c, (a, s) in sl.items():
        fixed[y, x + a][c] = s
    for a, s in need:
        busy[y, x + a].add(s)


late = []
hm = []
for h in sorted(hard, key=lambda h: -len(h[3])):
    if any(s in busy[h[0], h[1] + a] for a, s in h[3]):
        late.append(h)
    else:
        lay(*h)
for y, x, sl, need in late:
    ts = {a for a, s in need}

    def free(v, u):
        return all(
            okt(v, u + a)
            and not busy.get((v, u + a))
            and not any(q[0] == 'mux' and q[1] == 8 for q in T.get((v, u + a), ()))
            for a in ts
        )

    d, v, u = min(
        (abs(v - y) * 1.4 + abs(u - x), v, u)
        for v in range(3, 109)
        for u in range(3, 181)
        if free(v, u)
    )
    lay(v, u, sl, need)
    hm.append((len(sl), round(d, 1)))
print('chains or RAMs without room, moved (cells, tiles)', hm)
ram = {t for t, f in fixed.items() if any(K[c] == 3 for c in f)}


def grp(s):
    return min(s // 2, 2)


def solve(t, items):
    use = set(busy[t])
    cs = {}
    res = dict(fixed[t])
    for c, s in fixed[t].items():
        if ctl[c] >= 0:
            if cs.setdefault(grp(s), ctl[c]) != ctl[c]:
                return None
    if len(use) + sum(q[1] for q in items) > 8:
        return None
    # registers by control set first, plain LUTs last
    it = sorted(items, key=lambda q: (-q[1], q[0] == 'lut', max(ctl[c] for c in q[2][0])))

    def go(j, use, cs):
        if j == len(it):
            return True
        if it[j][0] == 'lut':
            fr = [s for s in range(8) if s not in use]
            for q, s in zip(it[j:], fr):
                res.update({c: s for c in q[2][0]})
            return len(fr) >= len(it) - j
        tried = set()
        for l in it[j][2]:
            s = set(l.values())
            if it[j][0] == 'mux':
                b = min(s) // it[j][1] * it[j][1]
                s = set(range(b, b + it[j][1]))
            if s & use:
                continue
            c2 = dict(cs)
            ok = True
            for c, q in l.items():
                if ctl[c] >= 0:
                    if t in ram and q > 5:
                        ok = False
                    if c2.setdefault(grp(q), ctl[c]) != ctl[c]:
                        ok = False
            if not ok:
                continue
            if it[j][1] == 1:
                k = (grp(min(s)),)
                if k in tried:
                    continue
                tried.add(k)
            res.update(l)
            if go(j + 1, use | s, c2):
                return True
        return False

    return res if go(0, use, cs) else None


sol = {}
fail = []
for t in set(T) | set(fixed):
    r = solve(t, T[t])
    if r is None:
        fail.append(t)
    else:
        sol[t] = r
print('tiles', len(sol), 'that do not fit as they are', len(fail), dict(bad))
moved = 0
far = 0
for t in fail:
    items = T[t]
    pend = []
    while (r := solve(t, items)) is None:
        c = [q for q in items if q[0] != 'mux'] or [q for q in items if q[0] == 'mux' and q[3]]
        if not c:
            print('CANNOT', t, [q[:2] for q in items], busy[t])
            sys.exit(1)
        # drop the one that makes it fit, else the last
        q = next((q for q in c if solve(t, [z for z in items if z is not q]) is not None), c[-1])
        items = [z for z in items if z is not q]
        pend.append(q)
    T[t] = items
    sol[t] = r
    for q in pend:
        for d in range(1, 60):
            hit = None
            for a in range(-d, d + 1):
                for b in {d - abs(a), abs(a) - d}:
                    u = (t[0] + a, t[1] + b)
                    if okt(*u) and u not in fail and (r := solve(u, T[u] + [q])) is not None:
                        hit = u
                        break
                if hit:
                    break
            if hit:
                break
        T[hit] = T[hit] + [q]
        sol[hit] = r
        moved += 1
        far = max(far, d)
print('items moved to a near tile', moved, 'farthest', far)
S = {}
for t, r in sol.items():
    for c, s in r.items():
        assert c not in S
        S[c] = (t[0], t[1], s)
need = [i for i, k in enumerate(K) if k in (0, 1, 2, 3, 7, 10)]
print('cells with a slot', len(S), 'of', len(need))
# checks, from the result alone
e = Counter()
by = defaultdict(list)
for c, q in S.items():
    by[q].append(c)
for q, cs in by.items():
    n = Counter(cells[c][1][:3] for c in cs)
    e['two in a slot'] += n['LUT'] + n['ALU'] > 1 or n['DFF'] > 1 or n['MUX'] > 1
    for c in cs:
        if K[c] in (1, 10):
            o = [d for d in cs if d != c and cells[d][1][:3] in ('LUT', 'ALU', 'RAM')]
            g = drv.get(pin[c].get('D'))
            e['register shut'] += bool(o) and (g is None or g[0] not in cs)
cg = defaultdict(set)
for c, (y, x, s) in S.items():
    if ctl[c] >= 0:
        cg[y, x, grp(s)].add(ctl[c])
e['control sets mixed'] = sum(len(v) > 1 for v in cg.values())
e['register beside RAM'] = sum(S[c][:2] in ram and S[c][2] > 5 and ctl[c] >= 0 for c in S)
# the empty slot behind (and in front of) every chain, from the result
tk = {q for q, cs in by.items() if any(cells[c][1][:3] in ('LUT', 'ALU') for c in cs)}
for m, _ in G:
    al = [c for c in m if K[c] == 2]
    if not al:
        continue
    y, x, s = S[al[0]]
    e['chain not in a row'] += any(
        S[c] != (y, x + (s + j) // 6, (s + j) % 6) for j, c in enumerate(al)
    )
    z = s + len(al)
    e['slot behind a chain taken'] += (y, x + z // 6, z % 6) in tk
    e['slot in front taken'] += s == 1 and (y, x, 0) in tk
print('checks (all to be 0)', dict(e))
wrong = sum(e.values()) + len(need) - len(S)
q = [(k,) + (S[i][:2] if i in S else (y, x)) for i, (k, y, x) in enumerate(P)]
open(out + '.pl', 'w').write(''.join('%d %d %d\n' % z for z in q))
open(out + '.slots', 'w').write(''.join('%d %d %d %d\n' % ((i,) + S[i]) for i in sorted(S)))
nm = [(c[1], full_name(c)) for c in cells]


def bram(r, k):
    """the k-th block RAM site (column 3 k + 2) of a row, named as in Gowin's reports: single,
    pair A, pair B. k = 28 .. 31 are two pairs, which rows 28 and 82 do not have; row 100 has one
    more in front than row 46"""
    gap = r in (28, 82)
    ahead = int(r == 100)
    if 28 <= k <= 31:
        assert not gap, (r, k)
        return 'BSRAM_R%d[%d][%s]' % (r, 18 + ahead + (k - 28) // 2, 'AB'[k % 2])
    n, m = divmod(k if k < 28 else k - 32, 3)
    i = 2 * n - 1 + (m != 0) if k < 28 else 20 - 2 * gap + 2 * n + (m != 0)
    return 'BSRAM_R%d[%d]%s' % (r, i + ahead, ['', '[A]', '[B]'][m])


hard = []
for i, (k, y, x) in enumerate(q):
    s = (x - 2) // 3
    if k == 4:
        hard.append('INS_LOC "%s" %s;' % (nm[i][1], bram(y, s)))
    elif k in (5, 6):
        hard.append('INS_LOC "%s" DSP_R%d[%d];' % (nm[i][1], y, s - 2 * (y == 55 and x > 88)))
body = {c for m, _ in G if K[m[0]] == 2 for c in m[1:] if K[c] == 2}
rk = {2: 0, 3: 1, 7: 2, 0: 3, 1: 4, 10: 4}
loc = [
    'INS_LOC "%s" R%dC%d%s;'
    % (nm[i][1], *S[i][:2], '' if K[i] == 3 else '[%d][%s]' % (S[i][2] // 2, 'AB'[S[i][2] % 2]))
    for i in sorted((i for i in S if i not in body), key=lambda i: rk[K[i]])
]
open(out, 'w').write(
    open(GPU + '/../../x138.cst').read().rstrip()
    + '\n'
    + '\n'.join(hard + loc)
    + '\n'
)
print('lines: hard blocks', len(hard), 'slots', len(loc))
sys.exit(wrong > 0)
