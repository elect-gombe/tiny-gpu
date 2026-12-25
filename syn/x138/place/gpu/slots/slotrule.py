# slotrule.py DESIGN.pickle : the rules of the slots, checked from the finished placement alone (no
# use of the mover's own tables)
import sys, pickle, collections, re

D = pickle.load(open(sys.argv[1], 'rb'))
cells, pos, nets = D['cells'], D['pos'], D['nets']


def T(i):
    return cells[i][1]


e = collections.Counter()
pin = collections.defaultdict(dict)
drv = {}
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
for n, ps in nets.items():
    for i, p in ps:
        pin[i][p] = n
        if p in OUT or re.sub(r'\d+$', '', p) in OUT:
            drv[n] = (i, p)
at = collections.defaultdict(list)
tile = collections.defaultdict(list)


def logic(i):
    return T(i)[:3] in ('LUT', 'ALU', 'DFF', 'MUX', 'RAM')


for i, p in enumerate(pos):
    if p and logic(i):
        at[p].append(i)
        tile[p[:2]].append(i)


def g(s):
    return 0 if s < 2 else 1 if s < 4 else 2


ram = {pos[i][:2] for i in range(len(cells)) if T(i)[:5] == 'RAM16' and pos[i]}


def key(i):
    return (T(i),) + tuple(sorted((p, n) for p, n in pin[i].items() if p not in ('D', 'Q')))


sets = collections.defaultdict(set)
for q, cs in at.items():
    k = collections.Counter(T(i)[:3] for i in cs)
    e['two in a slot'] += k['LUT'] + k['ALU'] > 1 or k['DFF'] > 1 or k['MUX'] > 1
    e['row of blocks or edge'] += q[0] % 9 == 1
    e['slot over 7'] += q[2] > 7
    for i in cs:
        if T(i)[:3] == 'DFF':
            sets[q[0], q[1], g(q[2])].add(key(i))
            d = drv.get(pin[i].get('D'))
            o = [j for j in cs if j != i and T(j)[:3] in ('LUT', 'ALU')]
            e['register past a foreign cell'] += bool(o) and (d is None or d[0] not in cs)
            e['register in slot 6 or 7 beside RAM'] += q[:2] in ram and q[2] > 5
for q in ram:
    for i in tile[q]:
        e['LUT in a slot of a RAM'] += T(i)[:3] in ('LUT', 'ALU') and pos[i][2] < 6
e['groups with two control sets'] = sum(len(v) > 1 for v in sets.values())
used = {q for q, cs in at.items() if any(T(i)[:3] in ('LUT', 'ALU') for i in cs)}
for n, (i, p) in drv.items():
    if p != 'COUT':
        continue
    y, x, s = pos[i]
    nx = (y, x + (s + 1) // 6, (s + 1) % 6)
    r = [j for j, z in nets[n] if z == 'CIN']
    e['chain torn'] += any(pos[j] != nx for j in r)
    e['slot behind a chain taken'] += (
        (not r or len(nets[n]) > 2) and nx in used and not any(pos[j] == nx for j in r)
    )
print(
    'cells',
    len(cells),
    'without a place',
    sum(p is None for p in pos),
    '| broken rules (all to be 0):',
    dict(e),
)
