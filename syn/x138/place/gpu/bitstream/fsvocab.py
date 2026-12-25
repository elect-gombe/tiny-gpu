# fsvocab.py build VOC.pickle GOWIN.fs.. ; fsvocab.py check VOC.pickle OUR.fs : every setting in OUR
# file that no Gowin file shows. Works on the raw bits, tile type by tile type.
import sys, os, re, collections, pickle

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import numpy as np
from multiprocessing import Pool
from chip import C, H, all_switch_bits, db
from fsrw import Fs

Y = np.cumsum([0] + [db[r, 0].height for r in range(H)])
X = [np.cumsum([0] + [db[r, c].width for c in range(C)]) for r in range(H)]
P = collections.defaultdict(list)
for r in range(H):
    for c in range(C):
        P[db[r, c].ttyp].append((r, c))
G = {}
for ty, v in P.items():
    t = db[v[0]]
    g = {}
    used = set()
    lut = {b for n, be in t.bels.items() if n[:3] == 'LUT' for f in be.flags.values() for b in f}
    for kind, q in (('switch', t.pips), ('clock switch', t.clock_pips)):
        for d, s in q.items():
            u = all_switch_bits(t, d) if kind == 'switch' else set().union(*s.values())
            if u:
                g[kind, d] = sorted(u)
                used |= u
    for k in range(4):
        # the bits 'register takes its data from SEL' stand by themselves
        w = {
            b for h in (15, 17) for b in db.shortval.get(ty, {}).get(f'CLS{k}', {}).get((h, 0), ())
        }
        for h in (15, 17):
            z = sorted(db.shortval.get(ty, {}).get(f'CLS{k}', {}).get((h, 0), ()))
            if z:
                g['SEL bit', 2 * k + (h - 15) // 2] = z
                used |= set(z)
        u = {b for f in db.shortval.get(ty, {}).get(f'CLS{k}', {}).values() for b in f} - lut - used
        if u:
            g['cell half', k] = sorted(u)
            used |= u
    rest = {(y, x) for y in range(t.height) for x in range(t.width)} - lut - used
    if rest:
        g['the rest', 0] = sorted(rest)
    G[ty] = g


def cls(s):
    return re.sub(r'\d+', '#', s) if s else s


def look(fn):
    try:
        B = Fs(fn).grid()
    # a file cut short (disk was full)
    except AssertionError:
        return fn, None, None, None
    if B.shape != (Y[-1] + 4, X[0][-1]):
        return fn, None, None, None
    B = B
    V = {}
    big = collections.Counter()
    sd = collections.Counter()
    for ty, v in P.items():
        t = db[v[0]]
        A = np.stack([B[Y[r] : Y[r] + t.height, X[r][c] : X[r][c] + t.width] for r, c in v])
        pat = {}
        for k, u in G[ty].items():
            z = A[:, [y for y, _ in u], [x for _, x in u]]
            w = [bytes(q) for q in np.packbits(z, axis=1)]
            pat[k] = w
            cn = collections.Counter(w)
            for p, n in cn.items():
                V[(ty,) + k + (p,)] = (n, v[w.index(p)])

        # the wire a switch group selects, by its bits
        def src(k, i):
            key = (ty, k)
            if k not in G[ty]:
                return None
            if key not in dec:
                d = k[1]
                idx = {b: n for n, b in enumerate(G[ty][k])}
                m = {}
                for s, b in t.pips[d].items():
                    on = b | set().union(
                        *[z for ss, z in t.alonenode.get(d, []) if s not in ss], set()
                    )
                    a = np.zeros(len(idx), np.uint8)
                    a[[idx[z] for z in on]] = 1
                    m.setdefault(bytes(np.packbits(a)), s)
                dec[key] = m
            return dec[key].get(pat[k][i], '?')

        dec = {}
        if 'LUT0' not in t.bels:
            continue
        fl = [[t.bels[f'LUT{s}'].flags[f] for f in range(16)] for s in range(8)]
        tb = np.zeros((len(v), 8), int)
        for s in range(8):
            for f in range(16):
                tb[:, s] |= (
                    1 - np.all(np.stack([A[:, y, x] for y, x in fl[s][f]]), axis=0).astype(int)
                ) << f
        for i in range(len(v)):
            for k in range(4):
                if ('cell half', k) not in pat or not any(pat['cell half', k][i]):
                    continue
                a = tuple(cls(src(('switch', f'{w}{min(k, 2)}'), i)) for w in ('CLK', 'CE', 'LSR'))
                a = tuple('wire' if z and re.match(r'[NSEWX]#$|F#$|Q#$', z) else z for z in a)
                big['cell half with its clock, enable, reset', k, pat['cell half', k][i], a] += 1
                for h in (0, 1):
                    b = db.shortval[ty][f'CLS{k}'].get((15 + 2 * h, 0))
                    if b and all(A[i][y, x] for y, x in b):
                        sd[
                            'register from SEL: slot, table of the slot',
                            2 * k + h,
                            'constant' if tb[i, 2 * k + h] in (0, 65535) else 'other',
                            cls(src(('switch', f'SEL{2 * k + h}'), i)),
                        ] += 1
    return fn, V, big, sd


if __name__ == '__main__':
    if sys.argv[1] == 'build':
        U = collections.Counter()
        W_ = collections.Counter()
        ub = collections.Counter()
        us = collections.Counter()
        bad = []
        nf = 0
        with Pool(3) as p:
            for fn, V, b, sd in p.imap_unordered(look, sys.argv[3:]):
                if V is None:
                    bad.append(fn)
                    continue
                nf += 1
                for k, (n, _) in V.items():
                    U[k] += n
                    W_[k] += 1
                ub += b
                us += sd
        pickle.dump((U, W_, ub, us, nf), open(sys.argv[2], 'wb'))
        print('files', nf, 'not usable', bad, 'settings', len(U))
        sys.exit()
    U, W_, ub, us, nf = pickle.load(open(sys.argv[2], 'rb'))
    _, O, ob, osd = look(sys.argv[3])
    print('Gowin files', nf, 'settings seen there', len(U), '| in ours', len(O))
    T = collections.Counter()
    ex = collections.defaultdict(list)
    # the same bits of the same group in some other tile type
    anyt = {k[1:] + tuple(map(tuple, [G[k[0]][k[1], k[2]]])) for k in U}
    for k, (n, at) in O.items():
        if k in U:
            T[k[1], 'seen'] += 1
            continue
        o = k[1:] + tuple(map(tuple, [G[k[0]][k[1], k[2]]])) in anyt
        w = (k[1], 'NOT SEEN in this tile type, but in another' if o else 'NEVER SEEN')
        T[w] += 1
        T[w + ('places',)] += n
        nm = '?'
        if k[1] == 'switch':
            t = db[at]
            d = k[2]
            idx = {b: i for i, b in enumerate(G[k[0]][k[1], d])}
            for s, b in t.pips[d].items():
                on = b | set().union(*[z for ss, z in t.alonenode.get(d, []) if s not in ss], set())
                a = np.zeros(len(idx), np.uint8)
                a[[idx[z] for z in on]] = 1
                if bytes(np.packbits(a)) == k[3]:
                    nm = s
        ex[w].append((n, 'type', k[0], k[2], '<-', nm, 'at', (at[0] + 1, at[1] + 1)))
    for k, v in sorted(T.items(), key=str):
        print('  ', k, v)
    for k, v in ex.items():
        v.sort(key=lambda e: -e[0])
        print(k)
        for z in v[:14]:
            print('     ', z)
    nb = {k: n for k, n in ob.items() if k not in ub}
    print(
        'halves of cells with clock/enable/reset kinds:',
        len(ob),
        'kinds in ours, not in Gowin',
        len(nb),
        'at',
        sum(nb.values()),
        'places',
    )
    for k, n in sorted(nb.items(), key=lambda e: -e[1])[:12]:
        print(
            '     ',
            n,
            k[1],
            k[2].hex(),
            k[3],
            'Gowin with these cell bits:',
            [q[3] for q in ub if q[1:3] == k[1:3]][:4],
        )
    print('registers fed over SEL, ours', {str(k[1:]): v for k, v in sorted(osd.items(), key=str)})
    print('                      Gowin', {str(k[1:]): v for k, v in sorted(us.items(), key=str)})
