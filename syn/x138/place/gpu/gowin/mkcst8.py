# mkcst8.py DESIGN.pickle OUT.cst (Ubuntu-24.04): constraint file for Gowin straight from a
# placement worked out with tm8.py (cells, pos). The rules are learnt from
# 16-thread files that Gowin accepted, and tried on one of them first: it must come out line for
# line the same
import sys, re, os, pickle, collections

H = os.path.expanduser('~/oss/rt/')
L = re.compile(r'INS_LOC "([^"]+)" ([^;]+);')


def norm(n):
    return n.replace('\\', '').strip('/')


def load(p):
    z = pickle.load(open(p, 'rb'))
    return [(norm(c[2] + '/' + c[3]), c[1]) for c in z['cells']], z['pos']


def lines(f):
    return dict(L.findall(open(f).read()))


site = {}
form = collections.defaultdict(collections.Counter)
clash = 0
for n in ('u22w', 'h91w', 'h93w', 'g93w'):
    if not (os.path.exists(H + n + '.pickle') and os.path.exists(f'w3d/{n}.cst')):
        continue
    C, P = load(H + n + '.pickle')
    q = lines(f'w3d/{n}.cst')
    for ex in (f'm12r_{n[:3]}.cst',):
        if os.path.exists(ex):
            q.update(lines(ex))
    k = 0
    for (nm, t), p in zip(C, P):
        l = q.get(nm)
        form[t]['no line' if l is None else re.sub(r'\d+', '#', l)] += 1
        if l and p and l[0] != 'R':
            key = (t if t == 'MULT12X12' else l[:3], tuple(p))
            clash += site.setdefault(key, l) != l
    print(n, 'cells', len(C), 'lines', len(q))
for t in form:
    print('  ', t, dict(form[t]))
print('sites learnt', len(site), 'with two names', clash)
num = {}
for (t, p), l in site.items():
    m = re.match(r'(DSP|BSRAM)_R(\d+)\[(\d+)\]', l)
    num[m[1], int(m[2]), p[1]] = int(m[3])
ys = sorted({y for k, y, x in num if k == 'BSRAM'})
fit = {}
for y in ys:
    q = sorted((x, v) for (k, yy, x), v in num.items() if k == 'BSRAM' and yy == y)
    fit[y] = q
    print(
        '  row',
        y,
        'column minus 3 x number',
        sorted(collections.Counter(x - 3 * v for x, v in q).items()),
        'first',
        q[:1],
        'last',
        q[-1:],
    )
form['RAM16SDP2']['R#C#'] = 1
# block memories: number and half hang on the column alone; rows 46 and 64 are alike, 100 is one
# ahead, 28 and 82 lack two numbers in the middle
suf = collections.defaultdict(set)
col = {}
for (t, p), l in site.items():
    if l.startswith('BSRAM'):
        suf[p[1]].add(l[l.index(']') + 1 :])
for y, o in ((46, 0), (64, 0), (100, 1)):
    for x, v in fit[y]:
        assert col.setdefault(x, v - o) == v - o, (y, x, v)
for x, v, h in ((173, 37, '[A]'), (176, 37, '[B]'), (179, 38, '')):
    assert col.setdefault(x, v) == v
    suf[x].add(h)
assert all(len(q) == 1 for q in suf.values()), suf


def bs(y, x):
    if x not in col:
        return '?'
    # the last column of these two rows has no partner
    v = col[x] + (y == 100) - 2 * (y in (28, 82) and x > 90)
    assert num.get(('BSRAM', y, x), v) == v, (y, x, v)
    return 'BSRAM_R%d[%d]%s' % (y, v, '' if y in (28, 82) and x == 173 else min(suf[x]))


def line(t, p):
    y, x, s = p
    f = [k for k in form[t] if k != 'no line']
    if not f:
        return None
    if f[0][0] == 'R':
        return 'R%dC%d' % (y, x) + ('[%d][%s]' % (s // 2, 'AB'[s % 2]) if '[' in f[0] else '')
    k = 'DSP' if f[0].startswith('DSP') else 'BSRAM'
    n = num.get((k, y, x))
    if k == 'BSRAM':
        return bs(y, x)
    if k == 'DSP':
        g = (x - 2) // 3 - 2 * (y == 55 and x > 88)
        assert n in (None, g), (p, n, g)
        n = g
    if n is None:
        return '?'
    return '%s_R%d[%d]' % (k, y, n) + (
        '[%s]' % 'AB'[s % 2]
        if any(re.search(r'\[A\]|\[B\]', q) for q in f) and (t == 'MULT12X12' or half(t, p))
        else ''
    )


def half(t, p):
    return p[2] != 65535


def heads(pk):
    z = pickle.load(open(pk, 'rb'))
    t = [c[1] for c in z['cells']]
    f = set()
    for n, ps in z['nets'].items():
        if any(t[i] == 'ALU' and q == 'COUT' for i, q in ps):
            f |= {i for i, q in ps if t[i] == 'ALU' and q == 'CIN'}
    return f


def make(pk):
    C, P = load(pk)
    fed = heads(pk)
    out = {}
    bad = collections.Counter()
    for i, ((nm, t), p) in enumerate(zip(C, P)):
        if i in fed:
            bad['inside a chain', t] += 1
            continue
        if not p or t == 'LUT1':
            bad['left out', t] += 1
            continue
        l = line(t, p)
        if l is None:
            bad['no rule', t] += 1
        elif l == '?':
            bad['site not known', t, tuple(p)] += 1
        else:
            out[nm] = l
    return out, bad


a, b = make(H + 'u22w.pickle')
q = lines('w3d/u22w.cst')
q.update(lines('m12r_u22.cst'))
T = dict(load(H + 'u22w.pickle')[0])
d = [n for n in set(a) | set(q) if a.get(n) != q.get(n) and T.get(n) != 'LUT1']
print(
    'TRIAL on the 16-thread file: lines',
    len(a),
    'of',
    len(q),
    'that differ',
    len(d),
    [(n[-40:], T.get(n), a.get(n), q.get(n)) for n in d[:6]],
)
a, b = make(sys.argv[1])
print('this design: lines', len(a), 'two in one place', len(a) - len(set(a.values())), dict(b))
open(sys.argv[2], 'w').write(
    'IO_LOC "clk" V22;\nIO_PORT "clk" IO_TYPE=LVCMOS33;\n'
    + ''.join('INS_LOC "%s" %s;\n' % z for z in a.items())
)
