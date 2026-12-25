# fsreg.py : what the register bits of a half cell (two slots) must be, by what sits there. Learnt
# from Gowin's files (fsidle.py), and held against every half cell of the Gowin file each time it is
# used
import collections

NAMES = ('reset0', 'reset1', 'off', 'resetinv', 'enableinv')


# one bit each
def rbits(db, ty, k):
    tb = db.shortval[ty][f'CLS{k}']
    return [sorted(tb[z, 0]) for z in (19, 20, -6, 14, 8)]


# the slot belongs to an adder or lets a carry out
def mbits(db, ty, k):
    tb = db.shortval[ty][f'CLS{k}']
    return [sorted(tb[z, 0]) if (z, 0) in tb else None for z in (25, 26)]


def value(i, ps, pin, KON, INVP):
    for p in ps:
        if p in pin[i]:
            return ('net', pin[i][p], int((i, p) in INVP))
        if (i, p) in KON:
            return ('constant', KON[i, p], 0)
    # no such pin: always on, never reset
    return ('constant', int('CE' in ps), 0)


class Rule:
    def __init__(s, cells, pos, pin, KON, INVP):
        s.cells, s.pos, s.pin, s.KON, s.INVP = cells, pos, pin, KON, INVP
        s.at = collections.defaultdict(list)
        s.ram = set()
        for i, z in enumerate(pos):
            if z and cells[i][1][:3] in ('LUT', 'ALU', 'DFF', 'MUX', 'RAM'):
                s.at[z[0] - 1, z[1] - 1, z[2]].append(i)
                if cells[i][1][:3] == 'RAM':
                    s.ram.add((z[0] - 1, z[1] - 1))

    def ff(s, r, c, q):
        return next((i for i in s.at.get((r, c, q), ()) if s.cells[i][1][:3] == 'DFF'), None)

    def half(s, r, c, k, mode):
        """the five bits, or None where Gowin's setting must be taken over (the write side of a
        small memory)"""
        F = [s.ff(r, c, 2 * k + h) for h in (0, 1)]
        ram = (r, c) in s.ram
        L = [i for i in F if i is not None]
        if not L:
            if ram:
                return None if k == 2 else (0, 0, 1, 0, 0)
            o = any(s.at.get((r, c, 2 * k + h)) for h in (0, 1)) or any(mode)
            return (1, 1, 1, 0, 0) if o else (0, 0, 0, 0, 0)
        ctl = {
            (
                value(i, ('CE',), s.pin, s.KON, s.INVP),
                value(i, ('SET', 'RESET'), s.pin, s.KON, s.INVP),
            )
            for i in L
        }
        assert len(ctl) == 1, ('two kinds of control in one half', r + 1, c + 1, k, ctl)
        ce, sr = next(iter(ctl))
        z = [int(s.cells[i][1][3] == 'R') if i is not None else int(not ram) for i in F]
        return (
            z[0],
            z[1],
            0,
            int(sr == ('constant', 0, 0) or sr[2]),
            int(ce == ('constant', 0, 0) or ce[2]),
        )

    def group(s, r, c, g):
        return [
            i for q in ((0, 1), (2, 3), (4, 5, 6, 7))[g] for i in [s.ff(r, c, q)] if i is not None
        ]


def changes(cells, a, b):
    """slots whose cells differ between two placements (tile from 0)"""
    A, B = (collections.defaultdict(set) for _ in 'ab')
    for P, X in ((a, A), (b, B)):
        for i, z in enumerate(P):
            if z and cells[i][1][:3] in ('LUT', 'ALU', 'DFF', 'MUX', 'RAM'):
                X[z[0] - 1, z[1] - 1, z[2]].add(i)
    # which table input an adder pin sits on, by adder mode and table. Every adder of Gowin's own
    # files d3i and e8d agrees (fsalu.py; 13,017 and 10,060 inputs); C is the carry
    return {q for q in set(A) | set(B) if A.get(q) != B.get(q)}


ALU_ = {
    (0, 0x30CC): dict(I0='B', I1='D'),
    (0, 0xF000): dict(I0='D', I1='D'),
    (0, 0x00FF): dict(I0='D'),
    (1, 0xA05A): dict(I0='A', I1='D'),
    (1, 0x505A): dict(I0='A'),
    (1, 0xF00F): dict(I1='D'),
    (1, 0x00F0): dict(I1='D'),
    (2, 0x906A): dict(I0='A', I1='B', I3='D'),
    (2, 0x609A): dict(I0='A', I1='B', I3='D'),
    (2, 0x30C0): dict(I1='B', I3='D'),
    (2, 0xF000): dict(I3='D'),
    (3, 0x909F): dict(I0='A', I1='B'),
}


def adder(PFi, table):
    """pin -> letter, None for a table never seen with this mode"""
    return ALU_.get((int(PFi.get('ALU_MODE', '0').split("'d")[-1]), table))


# How the chip reads an adder's table (index A + 2B + 4C + 8D): the half sum is entry A + 2B + 4 +
# 8D, the carry that starts here (used where the half sum is 0) is entry A + 2B
# add/subtract: a table that adds at D = 0 holds the inversion of the pin itself
def adderinv(PFi, table):
    return int(int(PFi.get('ALU_MODE', '0').split("'d")[-1]) == 2 and table != 0x609A)


def adderok(PFi, table, src):
    """does the table give the adder of the netlist? src: pin -> ('net', name, inverted) or
    ('constant', v, 0) for I0, I1, I3"""
    md = int(PFi.get('ALU_MODE', '0').split("'d")[-1])
    m = adder(PFi, table)
    if m is None:
        return False
    nets = sorted({v[1] for v in src.values() if v[0] == 'net'}, key=str)
    for z in range(1 << len(nets)):
        val = {n: z >> k & 1 for k, n in enumerate(nets)}
        q = {p: val[v[1]] ^ v[2] if v[0] == 'net' else v[1] for p, v in src.items()}
        a, b, d = q['I0'], q['I1'], q['I3']
        L = {}
        for p, v in src.items():
            if v[0] == 'net' and (p != 'I3' or md == 2):
                if p not in m or L.get(m[p], val[v[1]]) != val[v[1]]:
                    return False
                L[m[p]] = val[v[1]]
        S = (a ^ b, a ^ b ^ 1, a ^ b if d else a ^ b ^ 1, a ^ b ^ 1)[md]
        K = 1 if md == 3 else a
        # an input without a net of ours must not matter
        for w in range(8):
            A, B, D = (L.get(l, w >> k & 1) for k, l in enumerate('ABD'))
            s = table >> (A + 2 * B + 4 + 8 * D) & 1
            if s != S or not s and (table >> (A + 2 * B) & 1) != K:
                return False
    return True
