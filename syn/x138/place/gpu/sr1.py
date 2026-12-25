# sr1.py BASE.pickle NEW.pickle : which broken rules of slotrule.py are in both, which only in the
# new placement
import sys, pickle, collections, re

OUT = {
    'F',
    'O',
    'Q',
    'SUM',
    'COUT',
    'DO',
    'DOA',
    'DOB',
    'DOUT',
    'CASO',
    'SO',
    'SOA',
    'SOB',
    'CLKOUT0',
    'CLKOUT1',
    'LOCK',
}


def look(f):
    D = pickle.load(open(f, 'rb'))
    cells, pos, nets = D['cells'], D['pos'], D['nets']

    def T(i):
        return cells[i][1]

    pin = collections.defaultdict(dict)
    drv = {}
    for n, ps in nets.items():
        for i, p in ps:
            pin[i][p] = n
            if p in OUT or re.sub(r'\d+$', '', p) in OUT:
                drv[n] = (i, p)

    def g(s):
        return 0 if s < 2 else 1 if s < 4 else 2

    sets = collections.defaultdict(dict)
    used = {}
    for i, p in enumerate(pos):
        if p and T(i)[:3] == 'DFF':
            sets[p[0], p[1], g(p[2])].setdefault(
                (T(i),) + tuple(sorted((a, n) for a, n in pin[i].items() if a not in ('D', 'Q'))),
                [],
            ).append(i)
        if p and T(i)[:3] in ('LUT', 'ALU'):
            used[p] = i
    A = {k: v for k, v in sets.items() if len(v) > 1}
    B = {}
    for n, (i, p) in drv.items():
        if p != 'COUT':
            continue
        y, x, s = pos[i]
        nx = (y, x + (s + 1) // 6, (s + 1) % 6)
        r = [j for j, z in nets[n] if z == 'CIN']
        if (not r or len(nets[n]) > 2) and nx in used and not any(pos[j] == nx for j in r):
            B[nx] = (T(used[nx]), len(r), len(nets[n]))
    return A, B, T, pos


a, b = look(sys.argv[1]), look(sys.argv[2])
for w, k in ((0, 'groups with two control sets'), (1, 'slot behind a chain taken')):
    print(
        k,
        '| base',
        len(a[w]),
        'new',
        len(b[w]),
        'only in new',
        len(set(b[w]) - set(a[w])),
        'only in base',
        len(set(a[w]) - set(b[w])),
    )
d = collections.Counter()
for k, v in b[0].items():
    ks = list(v)
    x, y = dict(ks[0][1:]), dict(ks[1][1:])
    d[(ks[0][0], ks[1][0]), tuple(sorted(p for p in set(x) | set(y) if x.get(p) != y.get(p)))] += 1
print('what differs between the two sets (types, pins):', d.most_common(6))
print(
    'behind a chain (type there, CIN readers, pins of the net):',
    collections.Counter(b[1].values()).most_common(6),
)
for k in list(set(b[0]) - set(a[0]))[:4]:
    print('new only', k, [(q[0], len(v)) for q, v in b[0][k].items()])
