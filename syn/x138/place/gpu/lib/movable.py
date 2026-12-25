"""What the router may move: the slots, the units, and the rules of slotcst.py about them.

Units: a LUT alone, a register alone in its slot, a LUT with its register. Registers of a group
(slots 0-1, 2-3, 4-7) share clock, enable, reset; none beside a small RAM; the slot before and
behind a carry chain stays empty."""

import collections

import numpy as np

from chip import C, H, group_of
from design import cells, inpins, nets, outw, pos, typ
from setup_model import drvr, isout, pin


def write_movable(path, net_lines, bys, nn, no, ixn):
    """net_lines: the lines of the .net file; bys: source wire -> net; nn: number of nets;
    no: (row, column, name) -> number of the real wire; ixn: name -> its number in a tile"""

    def isl(i):
        return typ(i)[:3] == 'LUT'

    def isf(i):
        return typ(i)[:3] == 'DFF'

    at_ = collections.defaultdict(list)
    ram_ = set()
    for i, p in enumerate(pos):
        if p and typ(i)[:3] in ('LUT', 'ALU', 'DFF', 'MUX', 'RAM'):
            at_[p].append(i)
        if p and typ(i)[:5] == 'RAM16':
            ram_.add(p[:2])
    ctl = np.full(len(cells), -1)
    ids_ = {}
    for i in range(len(cells)):
        if isf(i):
            ctl[i] = ids_.setdefault(
                (typ(i),) + tuple(sorted((p, n) for p, n in pin[i].items() if p not in ('D', 'Q'))),
                len(ids_),
            )
    # net name -> number at the router
    idx_ = {}
    took_ = set()
    # a carry leaves on the F of the slot behind it: that wire may be the sum of the next one
    for n, (a, pa) in sorted(drvr.items(), key=lambda z: z[1][1] == 'COUT'):
        if pos[a] is None:
            continue
        k = next((bys[q] for q in (no(z) for z in outw(a, pa) if z[2] in ixn) if q in bys), None)
        if k is not None and k not in took_:
            idx_[n] = k
            took_.add(k)
        elif k is not None:
            assert pa == 'COUT', n
    tomux = {
        drvr[n][0]
        for i in range(len(cells))
        if typ(i)[:4] == 'MUX2'
        for p, n in pin[i].items()
        if p in ('I0', 'I1') and n in drvr
    }

    # all its nets are at the router's
    def good(i):
        return all(n in idx_ or not isout(p) and p == 'CLK' for p, n in pin[i].items())

    unit = []
    cu = np.full(len(cells), -1)
    why = collections.Counter()

    def okt(y, x):
        return 3 <= y <= 108 and y % 9 != 1 and 3 <= x <= 180

    for q, cs in at_.items():
        l = [i for i in cs if isl(i)]
        f = [i for i in cs if isf(i)]
        r = None
        if len(cs) == 1 and l:
            r = (l[0], -1) if l[0] not in tomux and good(l[0]) else None
        elif len(cs) == 1 and f:
            r = (-1, f[0]) if q[:2] not in ram_ and good(f[0]) else None
        elif len(cs) == 2 and l and f and drvr.get(pin[f[0]].get('D'), (-1,))[0] == l[0]:
            d = pin[f[0]]['D']
            alone_ = len(nets[d]) == 2
            r = (
                (l[0], f[0])
                if l[0] not in tomux
                and q[:2] not in ram_
                and all(
                    n in idx_ or n == d and alone_ or p == 'CLK'
                    for i in (l[0], f[0])
                    for p, n in pin[i].items()
                )
                else None
            )
        if r is None or not okt(*q[:2]):
            why['stay ' + '+'.join(sorted(typ(i)[:3] for i in cs))] += len(cs)
            continue
        for i in r:
            if i >= 0:
                cu[i] = len(unit)
        unit.append(r)
    slot = np.full((H * C, 8), -1)

    def sid(y, x):
        return (y - 1) * C + x - 1

    for q, cs in at_.items():
        for i in cs:
            slot[sid(*q[:2]), min(q[2], 7)] = cu[i] if cu[i] >= 0 else -2
    for q in ram_:
        slot[sid(*q), :6] = -2
    for i, p in enumerate(pos):
        if p and typ(i) == 'ALU':
            for y, x, z in (
                (p[0], p[1] + (p[2] + 1) // 6, (p[2] + 1) % 6),
                (p[0], p[1] - (p[2] == 0), (p[2] - 1) % 6),
            ):
                if 1 <= x <= C and slot[sid(y, x), z] == -1:
                    slot[sid(y, x), z] = -2
        # the slots of the whole tree
        if p and typ(i)[:4] == 'MUX2':
            n = {'5': 2, '6': 4, '7': 8, '8': 8}[typ(i)[-1]]
            b = min(p[2], 7) // n * n
            for y, x in [(p[0], p[1])] + (
                [(p[0], p[1] + 1)] if n == 8 and typ(i)[-1] == '8' else []
            ):
                for z in range(b, b + n):
                    if slot[sid(y, x), z] == -1:
                        slot[sid(y, x), z] = -2
    tile = np.zeros(H * C, 'i4')  # 1: a LUT may go there, 2: a register too
    for y in range(1, H + 1):
        for x in range(1, C + 1):
            if okt(y, x):
                tile[sid(y, x)] = 1 if (y, x) in ram_ else 3
    gfix = np.full((H * C, 3), -1)
    for i, p in enumerate(pos):
        if p and isf(i) and cu[i] < 0:
            gfix[sid(*p[:2]), group_of(p[2])] = ctl[i]
    KD = {'CE': 2, 'SET': 3, 'RESET': 3}
    mp = [[] for _ in range(nn)]
    fx = [[] for _ in range(nn)]
    odd_ = collections.Counter()
    lines = [l.split() for l in net_lines if l.strip()]
    same_ = [0, 0]
    for n, k in idx_.items():
        need_ = set()
        tu = [tuple(int(a) for a in t.split('|')) for t in lines[k][2:]]
        gen = set()
        for i, p in nets[n]:
            if isout(p):
                continue
            if cu[i] >= 0:
                if p == 'CLK' or p == 'D' and unit[cu[i]][0] >= 0:
                    continue
                kd = 0 if isl(i) else 1 if p == 'D' else KD[p]
                mp[k].append((i, kd))
                r, c, s = pos[i][0] - 1, pos[i][1] - 1, pos[i][2]
                gen.add(
                    tuple(
                        no((r, c, w))
                        for w in (
                            [q + str(s) for q in 'ABCD']
                            if kd == 0
                            else (
                                [q + str(s) for q in 'ABCD'] + [f'SEL{s}']
                                if kd == 1
                                else [('CE%d' if kd == 2 else 'LSR%d') % group_of(s)]
                            )
                        )
                    )
                )
            else:
                cand = inpins(i, p)
                if typ(i) == 'ALU' and p == 'CIN' and pos[i]:
                    r, c, s = pos[i][0] - 1, pos[i][1] - 1, pos[i][2]
                    q = (r, c, s - 1) if s else (r, c - 1, 5)
                    cand = [(r, c, f'D{s}'), (q[0], q[1], f'B{q[2]}'), (q[0], q[1], f'D{q[2]}')]
                need_ |= {no(q) for q in cand if q[2] in ixn}
        for t in tu:
            if need_ & set(t) or t not in gen:
                fx[k].append(t)
                odd_['kept as it is, by nobody asked'] += not (need_ & set(t))
            same_[0] += t in gen
        same_[1] += len(gen)
        odd_['wanted by a unit, not in the nets'] += len(gen - set(tu))

    def F1(a):
        return np.asarray(a).astype('i4').ravel()

    def ragged(v):
        o = np.cumsum([0] + [len(q) for q in v])
        return F1(o), F1([z for q in v for z in q])

    a, b = ragged([[z for q in v for z in q] for v in mp])
    c_, d_ = ragged([[z for t in v for z in (len(t),) + t] for v in fx])

    def wi(w):
        return ixn[w]

    names_ = (
        [wi(q + str(s)) for q in 'ABCD' for s in range(8)]
        + [wi(f'SEL{s}') for s in range(8)]
        + [wi(f'CE{s}') for s in range(3)]
        + [wi(f'LSR{s}') for s in range(3)]
        + [wi(f'F{s}') for s in range(8)]
        + [wi(f'Q{s}') for s in range(8)]
    )
    on_ = np.full((len(cells), 1), -1)
    for n, k in idx_.items():
        on_[drvr[n][0], 0] = k if cu[drvr[n][0]] >= 0 else -1
    with open(path, 'wb') as f:
        for v in (
            [len(unit), len(cells), nn, len(b), len(d_)],
            unit,
            cu,
            ctl,
            on_,
            slot,
            tile,
            gfix,
            a,
            b,
            c_,
            d_,
            names_,
        ):
            f.write(F1(v).tobytes())
    print(
        'units that can move',
        len(unit),
        '(LUT',
        sum(q[1] < 0 for q in unit),
        'register',
        sum(q[0] < 0 for q in unit),
        'both',
        sum(min(q) >= 0 for q in unit),
        ')',
        dict(why),
        '| free slots',
        int((slot[tile > 0] == -1).sum()),
        '| sinks of units',
        same_,
        dict(odd_),
    )
