# fssafe.py GOWIN.let MOVED.pickle : does every moved register sit in a group whose clock, enable
# and reset switches exist in Gowin's file? every group of registers with one clock, one enable, one
# reset?
import sys, pickle, collections

L = pickle.load(open(sys.argv[1], 'rb'))
D = pickle.load(open(sys.argv[2], 'rb'))
cells, pos, pin, KON, INVP, drvr = (L[k] for k in ('cells', 'pos', 'pin', 'KON', 'INVP', 'drvr'))
new = [tuple(p) if p else None for p in D['pos']]
pos = [tuple(p) if p else None for p in pos]
assert [c[1:] for c in cells] == [c[1:] for c in D['cells']]


def g(p):
    return p[:2] + (min(p[2] // 2, 2),)


def val(i, ps):
    return next(
        (
            (pin[i][p], (i, p) in INVP) if p in pin[i] else ('constant', KON[i, p])
            for p in ps
            if p in pin[i] or (i, p) in KON
        ),
        ('no pin', 0),
    )


def key(i):
    return (val(i, ('CLK',)), val(i, ('CE',)), val(i, ('SET', 'RESET')))


K = collections.Counter()
ex = []
F = [i for i, c in enumerate(cells) if c[1][:3] == 'DFF' and pos[i]]
G0 = collections.defaultdict(set)
G1 = collections.defaultdict(set)
T0 = collections.defaultdict(set)
for i in F:
    G0[g(pos[i])].add(key(i))
    G1[g(new[i])].add(key(i))
    T0[g(pos[i])].add(cells[i][1])
print(
    'groups with more than one clock, enable or reset: Gowin',
    sum(len(v) > 1 for v in G0.values()),
    'moved design',
    sum(len(v) > 1 for v in G1.values()),
)
for i in F:
    if new[i] == pos[i]:
        continue
    q = g(new[i])
    k = (
        'group new'
        if q not in G0
        else 'group had the same clock, enable and reset'
        if key(i) in G0[q]
        else 'GROUP HAD OTHERS'
    )
    K[
        k,
        (
            'same kind of register there'
            if cells[i][1] in T0[q]
            else 'only the other kind (set/reset) there'
        ),
    ] += 1
    d = drvr.get(pin[i].get('D'))
    K['fed by', cells[d[0]][1] if d else f'constant {KON.get((i, "D"))}'] += 1
    K['half', new[i][2] // 2] += 1
    if k != 'group had the same clock, enable and reset':
        ex.append((i, cells[i], pos[i], new[i]))
print('moved registers', {str(k): v for k, v in K.items()}, ex[:3])
sys.exit(
    1
    if any(k[0] == 'GROUP HAD OTHERS' or k[0] == 'group new' for k in K)
    or any(len(v) > 1 for v in G1.values())
    else 0
)
