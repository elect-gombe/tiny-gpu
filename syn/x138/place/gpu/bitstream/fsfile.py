# fsfile.py OUR.fs GOWIN.fs GOWIN.let [OUR.let] : the file itself. Header, commands, frame check
# sums, memory contents; every switch group holds one valid switch; and no bit differs from Gowin's
# file outside
# (1) the switches of the general wiring, (2) the tables of slots with a LUT or a lone register, (3)
# the SEL bit of a register, (4) with OUR.let, a placement in which cells moved: tables, SEL bits
# and register bits where other cells sit than in Gowin's. Exit code 1 when anything is wrong.
import sys, os, re, pickle, collections

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import numpy as np
import fsreg
from chip import C, H, db
from fsrw import Fs, PAD

# slots and half cells with other cells than in Gowin's placement
OF, GF, LF = sys.argv[1:4]
O, G = Fs(OF), Fs(GF)
L = pickle.load(open(LF, 'rb'))
cells, pos = L['cells'], L['pos']
bad = collections.Counter()
L2 = pickle.load(open(sys.argv[4], 'rb')) if len(sys.argv) > 4 else L
CH = fsreg.changes(cells, pos, L2['pos'])
CHH = {(r, c, s // 2) for r, c, s in CH}
pos = L2['pos']


def say(what, n, more=''):
    print('   ', 'ok   ' if not n else 'WRONG', what, n or '', more)
    bad[what] += n


for T, X in (('Gowin', G), ('ours', O)):
    t = np.packbits(X.M[:, -64:-48], axis=1)
    have = t[:, 0].astype(int) + t[:, 1].astype(int) * 256
    n = int((np.array(X.crc()) != have).sum())
    w = int((X.M[:, :PAD] != G.M[:, :PAD]).sum() + (X.M[:, -48:] != G.M[:, -48:]).sum())
    if T == 'ours':
        say('frame check sums that disagree', n, f'of {X.n}')
        say('padding or frame tail changed', w)
    elif n:
        print('GOWIN frame check sums disagree', n)
say('number of frames or their length', int(O.M.shape != G.M.shape))
a, b = O.lines, G.lines
say('number of lines', int(len(a) != len(b)))
d = [
    (k, x[:60], y[:60])
    for k, (x, y) in enumerate(zip(a, b))
    if x != y and not O.first <= k < O.first + O.n
]
u = [
    z
    for z in d
    if not (
        z[1].startswith(('//CheckSum:', '//UserCode:'))
        or len(a[z[0]]) == 64
        and a[z[0]][:8] == '00001010'
    )
]
say('lines outside the frames that changed (header, memory contents, commands)', len(u), u[:2])
print('        changed on purpose', [z[1:] for z in d if z not in u][:3])
cs = '%04X' % O.old
say(
    'check sum line, user code and the word before the end disagree',
    int(
        not all(
            cs in q.upper() or (set(q) <= set('01') and int(q[8:], 2) == O.old)
            for _, q, _ in [(k, a[k], 0) for k, *_ in d if (k, a[k][:60], b[k][:60]) not in u]
        )
    ),
)
o, g = O.grid(), G.grid()
Y = np.cumsum([0] + [db[r, 0].height for r in range(H)])
X = [np.cumsum([0] + [db[r, c].width for c in range(C)]) for r in range(H)]
say('the four lines after the last tile', int((o[Y[-1] :] != g[Y[-1] :]).sum()))
# the clock tree (GT, GBO, SPINE) and the long lines' branches must stay as Gowin set them
MAY = re.compile(r'([NSEW][128]\d\d|SN\d\d|EW\d\d|X\d+|[ABCD]\d|CE\d|LSR\d|SEL\d|CLK\d|LT\d+)$')
P = collections.defaultdict(list)
for r in range(H):
    for c in range(C):
        P[db[r, c].ttyp].append((r, c))
kind = collections.defaultdict(set)
for i, z in enumerate(pos):
    if z:
        kind[z[0] - 1, z[1] - 1, z[2]].add(cells[i][1][:3])
N = collections.Counter()
ex = collections.defaultdict(list)
share = 0
for ty, v in P.items():
    t = db[v[0]]
    A = np.stack([o[Y[r] : Y[r] + t.height, X[r][c] : X[r][c] + t.width] for r, c in v])
    B = np.stack([g[Y[r] : Y[r] + t.height, X[r][c] : X[r][c] + t.width] for r, c in v])
    D = A != B
    ok = np.zeros_like(D)
    cnt = collections.Counter()
    for q, sw in ((0, t.pips), (1, t.clock_pips)):
        for d, s in sw.items():
            al = t.alonenode.get(d, []) if not q else []
            u = sorted(set().union(*s.values()) | set().union(*[z for _, z in al], set()))
            if not u:
                continue
            cnt.update(u)
            yy, xx = [y for y, _ in u], [x for _, x in u]
            if not q and MAY.match(d):
                ok[:, yy, xx] = True
            pat = {}
            for w, z in s.items():
                on = z | set().union(*[k for ss, k in al if w not in ss], set())
                pat[bytes(np.packbits(np.array([k in on for k in u], np.uint8)))] = w
            for M, tag in ((A, 'ours'), (B, 'Gowin')):
                z = np.packbits(M[:, yy, xx], axis=1)
                for i in np.nonzero(z.any(axis=1))[0]:
                    N[tag, 'switch groups set'] += 1
                    if bytes(z[i]) not in pat:
                        # a combination the chip data does not know, taken over unchanged
                        if tag == 'ours' and (A[i, yy, xx] == B[i, yy, xx]).all():
                            N['ours', 'odd in the same way'] += 1
                            continue
                        N[tag, 'no single valid switch'] += 1
                        ex[tag].append((v[i][0] + 1, v[i][1] + 1, d))
    share += sum(n > 1 for n in cnt.values())
    lut = {f: be.flags for f, be in t.bels.items() if f[:3] == 'LUT'}
    sd = {}
    for k in range(4):
        for h in (0, 1):
            q = db.shortval.get(ty, {}).get(f'CLS{k}', {}).get((15 + 2 * h, 0))
            if q:
                sd[2 * k + h] = list(q)
    for i, (r, c) in enumerate(v):
        if not D[i].any():
            continue
        for s in range(8):
            kd = kind.get((r, c, s), ())
            if 'LUT' in kd or kd == {'DFF'}:
                for bs in lut.get(f'LUT{s}', {}).values():
                    for y, x in bs:
                        ok[i, y, x] = True
            if (r, c, s) in CH:
                for bs in lut.get(f'LUT{s}', {}).values():
                    for y, x in bs:
                        ok[i, y, x] = True
            if 'DFF' in kd or (r, c, s) in CH:
                for y, x in sd.get(s, []):
                    ok[i, y, x] = True
        for k in range(4):
            if (r, c, k) in CHH:
                for b in fsreg.rbits(db, ty, k):
                    for y, x in b:
                        ok[i, y, x] = True
    w = D & ~ok
    for i in np.nonzero(w.any(axis=(1, 2)))[0]:
        N['ours', 'bits'] += int(w[i].sum())
        ex['bits'].append(
            (
                v[i][0] + 1,
                v[i][1] + 1,
                'type',
                ty,
                [tuple(map(int, z)) for z in np.argwhere(w[i])[:4]],
                sorted(k for s in range(8) for k in kind.get((*v[i], s), ())),
            )
        )
print(
    '    switch groups set: Gowin',
    N['Gowin', 'switch groups set'],
    'ours',
    N['ours', 'switch groups set'],
    "| not one valid switch in Gowin's",
    N['Gowin', 'no single valid switch'],
    ex['Gowin'][:6],
    'taken over unchanged in ours',
    N['ours', 'odd in the same way'],
    '| bits shared by two groups',
    share,
)
say('switch groups without one valid switch', N['ours', 'no single valid switch'], ex['ours'][:3])
say(
    'bits changed outside the wiring, the tables and the SEL bits',
    N['ours', 'bits'],
    ex['bits'][:4],
)
print('    bits that differ from Gowin in all', int((o != g).sum()))
n = sum(bad.values())
print('FILE FAULTS', {k: v for k, v in bad.items() if v} or 0)
sys.exit(1 if n else 0)
