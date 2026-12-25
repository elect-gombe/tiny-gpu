# fsmoved.py BASE.pickle MOVED : which cells moved, and how
import sys, pickle, collections

D = pickle.load(open(sys.argv[1], 'rb'))
cells, pos = D['cells'], [tuple(p) if p else None for p in D['pos']]
new = list(pos)
K = collections.Counter()
for l in open(sys.argv[2]):
    i, y, x, s = map(int, l.split())
    new[i] = (y, x, s)
mv = [i for i in range(len(cells)) if new[i] != pos[i]]


def T(i):
    return cells[i][1]


occ0 = collections.defaultdict(list)
occ1 = collections.defaultdict(list)
for i in range(len(cells)):
    if pos[i] and T(i)[:3] in ('LUT', 'DFF', 'ALU', 'MUX', 'RAM'):
        occ0[pos[i]].append(i)
        occ1[new[i]].append(i)
for i in mv:
    K[T(i)] += 1


def g(p):
    return p[:2] + (min(p[2] // 2, 2),)


gr0 = collections.defaultdict(set)
gr1 = collections.defaultdict(set)
for i in range(len(cells)):
    if pos[i] and T(i)[:3] == 'DFF':
        gr0[g(pos[i])].add(i)
for i in range(len(cells)):
    if new[i] and T(i)[:3] == 'DFF':
        gr1[g(new[i])].add(i)


def h(p):
    return p[:2] + (p[2] // 2,)


h0 = {h(pos[i]) for i in range(len(cells)) if pos[i] and T(i)[:3] == 'DFF'}
h1 = {h(new[i]) for i in range(len(cells)) if new[i] and T(i)[:3] == 'DFF'}


def kd(occ, p):
    return '+'.join(sorted(T(i)[:3] for i in occ.get(p, ()))) or 'nothing'


print('may move', sum(1 for _ in open(sys.argv[2])), 'moved', len(mv), dict(K))
print(
    'register groups emptied',
    len(set(gr0) - set(gr1)),
    'new',
    len(set(gr1) - set(gr0)),
    '| half cells (two slots) with registers: new',
    len(h1 - h0),
    'emptied',
    len(h0 - h1),
)
print(
    'old places',
    collections.Counter(
        (kd(occ0, pos[i]), '->', kd(occ1, pos[i])) for i in {pos[i]: i for i in mv}.values()
    ).most_common(12),
)
print(
    'new places',
    collections.Counter(
        (kd(occ0, new[i]), '->', kd(occ1, new[i])) for i in {new[i]: i for i in mv}.values()
    ).most_common(12),
)
