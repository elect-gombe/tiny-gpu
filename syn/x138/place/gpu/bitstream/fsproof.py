# fsproof.py build PROOF.pickle RUN.. : which switches lie on a connection of GOWIN's own that (a)
# joins the right driver and the right input by Gowin's netlist and placement, (b) and has the delay
# Gowin's net.sdf states?
# fsproof.py check PROOF.pickle GRAPH.names NETS ROUTE VOC.pickle : the switches of OUR route
# without that proof
import sys, os, contextlib, pickle, collections, re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from chip import C, H, Wires, db, switch_bits
from paths import GPU, RT
from switches import read_switches, source

mode, PRF, *arg = sys.argv[1:]


def run(R):
    with open(os.devnull, 'w') as f, contextlib.redirect_stdout(f):
        drv = read_switches(f'{GPU}/gw/{R}/prj/impl/pnr/net.fs').drv
    D = pickle.load(open(RT + f'g_{R}.pickle', 'rb'))
    cells, pos, nets, learn = (D[k] for k in ('cells', 'pos', 'nets', 'learn'))
    good = {}
    if os.path.exists(RT + f'sdfcmp_{R}.pickle'):
        for a in pickle.load(open(RT + f'sdfcmp_{R}.pickle', 'rb'))['traced']:
            o = -0.26 if a[6][:3] == 'DFF' and a[7] == 'D' else 0
            if abs(a[0] - a[2] - o) < 0.0125 or abs(a[0] - a[2]) < 0.0025:
                good[a[9], a[5], a[8]] = 1

    def outw(i, o):
        if not pos[i]:
            return None
        y, x, s = pos[i]
        t = cells[i][1]
        if t[:3] == 'LUT' or o == 'SUM':
            return f'R{y}C{x}_F{s}'
        if t[:3] == 'DFF':
            return f'R{y}C{x}_Q{s}'
        if t[:4] == 'MUX2':
            return f'R{y}C{x}_OF{s}'
        if t[:5] == 'RAM16':
            return f'R{y}C{x}_F{(o + "0")[2]}'
        if o == 'COUT':
            return None
        for d, w in learn.get((t, o, 'out'), [])[:1]:
            return f'R{y}C{x + d}_{w}'
        return None

    def isout(t, p):
        return (
            (t[:3] == 'LUT' and p == 'F')
            or (t[:3] == 'DFF' and p == 'Q')
            or (t[:4] == 'MUX2' and p == 'O')
            or p in ('SUM', 'COUT')
            or p[:2] == 'DO'
            and t not in ('OBUF',)
            or (t, p, 'out') in learn
        )

    who = {}
    at = collections.defaultdict(set)
    K = collections.Counter()
    for n, v in nets.items():
        dr = [(i, p) for i, p in v if isout(cells[i][1], p)]
        if len(dr) != 1:
            K['net without one known driver'] += 1
            continue
        w = outw(*dr[0])
        if not w:
            continue
        who[w] = (n, dr[0])
        for i, p in v:
            if (i, p) != dr[0] and pos[i]:
                at[pos[i][0], pos[i][1]].add((n, i, pos[i][2], cells[i][1]))
    A = collections.Counter()
    B = collections.Counter()
    PINW = re.compile(r'([ABCD]\d|SEL\d|CE\d|LSR\d|CLK\d)$')
    for d, (a, b, s, dd) in list(drv.items()):
        if not PINW.match(dd):
            continue
        path = []
        x = d
        k = 0
        while x in drv and k < 400:
            a1, b1, s1, d1 = drv[x]
            path.append((db[a1, b1].ttyp, d1, s1))
            x = source(drv, x)
            k += 1
        h = who.get(x)
        if not h:
            K['pin: source is no output in use'] += 1
            continue
        sl = int(dd[-1])
        block = [
            (n, i, z, t)
            for c in (b + 1, b, b - 1, b - 2, b - 3)
            for n, i, z, t in at.get((a + 1, c), ())
            if n == h[0]
            and (
                t[:3] not in ('LUT', 'DFF', 'MUX', 'ALU')
                or c == b + 1
                and (dd[:2] in ('CE', 'LS') and min(z // 2, 2) == sl or z == sl)
            )
        ]
        if not block:
            K['pin: no input of this net here'] += 1
            continue
        K['connection proved'] += 1
        A.update(path)
        if any((h[1][0], h[1][1], i) in good for _, i, _, _ in block):
            K['  and its delay is the one in net.sdf'] += 1
            B.update(path)
    return R, A, B, K


if mode == 'build':
    from multiprocessing import Pool

    TA = collections.Counter()
    TB = collections.Counter()
    NA = collections.Counter()
    with Pool(2, maxtasksperchild=1) as p:
        for R, A, B, K in p.imap_unordered(run, arg):
            TA += A
            TB += B
            NA.update(A.keys())
            print(R, {k: v for k, v in K.items()}, 'kinds of switch', len(A), len(B), flush=True)
    pickle.dump((TA, TB, NA), open(PRF, 'wb'))
    print('kinds of switch proved by a connection', len(TA), 'by its delay as well', len(TB))
    sys.exit()
GN, NF, RF, VOC = arg
TA, TB, NA = pickle.load(open(PRF, 'rb'))
nm = open(GN).read().split()
wires = Wires(nm)
name, local, W = wires.name, wires.local, wires.W
O = collections.Counter()
where = {}
ids = {}
near = {}
for l in open(RF):
    for e in l.split()[2:]:
        x, y = map(int, e.split('>'))
        r, c, w = name(y)
        z = [k for k in local(r, c).get(name(x), ()) if k in db[r, c].pips.get(w, {})][0]
        t = db[r, c].ttyp
        O[t, w, z] += 1
        where.setdefault((t, w, z), (r + 1, c + 1))
        ids[t, w, z] = (nm[x % W], nm[y % W])


def bits(t, w, z):
    return frozenset(switch_bits(first[t], w, z))


first = {}
for r in range(H):
    for c in range(C):
        first.setdefault(db[r, c].ttyp, db[r, c])
same = collections.defaultdict(int)
for (t, w, z), n in TA.items():
    if w in first[t].pips and z in first[t].pips[w]:
        same[w, z, bits(t, w, z)] += n
K = collections.Counter()
U = collections.Counter()
ex = collections.defaultdict(list)
for k, n in O.items():
    k2 = (k[1], k[2]) + ((bits(*k),))
    q = (
        '1 on a proved Gowin connection with the sdf delay'
        if k in TB
        else (
            '2 on a proved Gowin connection'
            if k in TA
            else (
                '3 same names and same bits proved in another tile type'
                if same.get(k2)
                else '4 NO PROOF'
            )
        )
    )
    if not bits(*k):
        q += ' (default, no bits)'
    K[q] += 1
    U[q] += n
    ex[q].append((n, k, where[k], ids[k]))
print('kinds of switch in our route', len(O), 'switches', sum(O.values()))
for q in sorted(K):
    print('  ', q, 'kinds', K[q], 'used', U[q])
    ex[q].sort(reverse=True)
for q in ex:
    if q[0] in '34':
        print(q)
        for v in ex[q][:25]:
            print('     ', v)
pickle.dump(
    {q: v for q, v in ex.items() if q[0] in '34'}, open(PRF + '.' + os.path.basename(RF), 'wb')
)
T_ = os.path.basename(RF).rsplit('.', 1)[0]
open(GPU + f'/fs_unproved_{T_}.txt', 'w').write(
    '# tile type, from, to (names of the graph), uses, one place (row, column), class: switches of'
    ' this route that no connection of Gowin proves in this very tile type\n'
    + ''.join(
        '%d %s %s %d %d,%d %s\n' % (k[0], i[0], i[1], n, w[0], w[1], q[0])
        for q, v in sorted(ex.items())
        if q[0] in '34'
        for n, k, w, i in v
    )
)
rare = collections.Counter(min(NA.get(k, 0), 5) for k in O)
print('kinds by number of Gowin runs that prove them (5 = 5 or more)', sorted(rare.items()))
