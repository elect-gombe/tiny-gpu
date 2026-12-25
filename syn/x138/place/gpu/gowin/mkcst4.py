# mkcst4.py NAME MOVED OUT (Ubuntu): w3d/NAME.cst with the slots of MOVED -> w3d/OUT.cst,
# .cst.slots; and OUT.add.cst: the MULT12X12 and the upper halves of the 32-bit RAMs
import sys, re, os, struct, collections

S = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/'
W3 = os.path.expanduser('~/place16t/w3/')
N, MV, OUT = sys.argv[1:4]
nm = [l.split(' ', 1)[1] for l in open(W3 + 'data/nr.names').read().split('\n') if l]
ix = {n: i for i, n in enumerate(nm)}
sl = {int(q[0]): tuple(map(int, q[1:])) for q in (l.split() for l in open(MV))}
s0 = {
    int(q[0]): tuple(map(int, q[1:])) for q in (l.split() for l in open(S + 'w3d/%s.cst.slots' % N))
}
assert set(sl) <= set(s0), (len(sl), len(s0))
sl = {**s0, **sl}
out = []
c = collections.Counter()
for l in open(S + 'w3d/%s.cst' % N):
    m = re.match(r'INS_LOC "([^"]+)" R(\d+)C(\d+)(\[\d\]\[[AB]\])?;', l)
    if m:
        i = ix[m[1]]
        y, x, s = s0[i]

        def f(y, x, s):
            return 'R%dC%d%s' % (y, x, '[%d][%s]' % (s // 2, 'AB'[s % 2]) if m[4] else '')

        old = l[l.rindex('"') + 2 :].strip()
        assert old == f(y, x, s) + ';', (l, f(y, x, s))
        new = f(*sl[i])
        c['slot cells'] += 1
        c['changed'] += new + ';' != old
        l = 'INS_LOC "%s" %s;\n' % (m[1], new)
    out.append(l)
open(S + 'w3d/%s.cst' % OUT, 'w').writelines(out)
open(S + 'w3d/%s.cst.slots' % OUT, 'w').write(
    ''.join('%d %d %d %d\n' % ((i,) + sl[i]) for i in sorted(sl))
)
print(dict(c), 'cells whose slot changed', sum(sl[i] != s0[i] for i in sl))


# hard blocks: position in the placement file against the number in the constraint, for DSPs and
# block RAMs
def hardmap(n):
    P = [tuple(map(int, l.split())) for l in open(S + 'w3d/%s.cst.pl' % n)]
    d = {}
    for l in open(S + 'w3d/%s.cst' % n):
        m = re.match(r'INS_LOC "([^"]+)" (DSP|BSRAM)_R(\d+)\[(\d+)\](\[[AB]\])?;', l)
        if m and m[1] in ix:
            k, y, x = P[ix[m[1]]]
            assert y == int(m[3])
            d[m[2], y, x] = int(m[4])
    return P, d


P, d = hardmap(N)
D = {}
for n in [N, 'd3', 'b0', 'b1', 'gsta_all_104', 'gsta_all_103']:
    if os.path.exists(S + 'w3d/%s.cst' % n):
        for (t, y, x), v in hardmap(n)[1].items():
            D.setdefault((t, y, x), set()).add(v)
print('sites known', len(D), 'with two numbers', sum(len(v) > 1 for v in D.values()))
db = open(S + 'w3d/%s.db' % N, 'rb').read()
add = []
for i, (k, y, x) in enumerate(P):
    if k == 9:
        t, yy, xx, ss = struct.unpack_from('<HHHH', db, 24 + 20 * i)
        print(nm[i][-9:], 'table', (yy, xx, ss), 'number', D.get(('DSP', yy, xx)))
        add.append((nm[i], yy, xx, ss))
for n in ('d3', N):
    q = [l.strip() for l in open(S + 'w3d/%s.cst' % n) if 'gowin_add_SDPB' in l]
    print(n, 'upper halves', len(q), q[:2])
a = sorted(l.strip() for l in open(S + 'm12r_d3.cst') if 'gowin_add' in l)
b = sorted(l.strip() for l in open(S + 'w3d/d3.cst') if 'gowin_add' in l)
print(
    'd3: extra file against its .cst: only there',
    len(set(a) - set(b)),
    'same',
    len(set(a) & set(b)),
    sorted(set(a) - set(b))[:2],
)
for n, y in (('DSP', 19), ('DSP', 37), ('DSP', 55)):
    print(n, y, sorted((x, min(v)) for (t, yy, x), v in D.items() if t == n and yy == y)[:60:7])
