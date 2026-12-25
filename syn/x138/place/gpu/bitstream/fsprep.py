# fsprep.py FILE.fs LETTERS.pickle GRAPH.bin.names NETS OUT : Gowin's file as the cell settings, our
# router for the signals.
# splits Gowin's switches into those of our nets (go) and the rest (stay: clocks, pads, PLL,
# constants); OUT.block = wires our router must leave alone, OUT.net = nets with fixed adder inputs,
# OUT.pickle = for the writer
import sys, os, pickle, collections, re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from chip import C, H, W, Wires, db
from switches import glob, read_switches, source

FN, LF, GN, NF, OUT = sys.argv[1:6]
drv = read_switches(FN).drv
nm = open(GN).read().split()
ix = {n: i for i, n in enumerate(nm[:W])}
wires = Wires(nm)
g, name = wires.g, wires.name
NL = [l.split() for l in open(NF).read().split('\n')[1:] if l]
src = {glob(*name(int(f[0]))): k for k, f in enumerate(NL)}
print('nets', len(NL), 'sources', len(src))
sinks = {}
for k, f in enumerate(NL):
    for t in f[2:]:
        for n in t.split('|'):
            sinks[glob(*name(int(n)))] = k
rootm = {}


def root(g0):
    st = []
    cur = g0
    while cur not in rootm:
        st.append(cur)
        if cur not in drv or len(st) > 500:
            rootm[cur] = cur
            break
        cur = source(drv, cur)
        if cur in ('VCC', 'VSS'):
            rootm[cur] = cur
    r = rootm[cur]
    for z in st:
        rootm[z] = r
    return r


up = {}
kids = collections.Counter()
for d in drv:
    u = source(drv, d)
    up[d] = u
    kids[u] += 1
K = collections.Counter()
left = collections.defaultdict(list)
keep = set()
go = set()
for d in drv:
    r = root(d)
    K['ours' if r in src else 'constant' if r in ('VCC', 'VSS') else 'other'] += 1
    if r in src:
        go.add(d)
at = collections.defaultdict(list)
L = pickle.load(open(LF, 'rb'))
cells, pos, pin, drvr = L['cells'], L['pos'], L['pin'], L['drvr']
for i, z in enumerate(pos):
    if z:
        at[z[0] - 1, z[1] - 1].append(i)


# ends of Gowin's trees that our list of sinks does not know
def isp(w):
    return re.match(r'([ABCD]\d|CE\d|CLK\d|LSR\d|SEL\d)$', w)


kind = {}
for (a, b), v in at.items():
    for i in v:
        kind.setdefault((a, b), []).append((cells[i][1], pos[i][2]))
need = collections.Counter()
hold = set()
seen = set()
bysw = {(x[0], x[1], x[3]): x[2] for x in drv.values()}


# all of the way from pin d back to its source must stay
def keepway(d, why):
    cur = d
    k = 0
    need[why] += 1
    while cur in drv and k < 500:
        a, b, s, dd = drv[cur]
        if cur in hold:
            break
        hold.add(cur)
        cur = up[cur]
        k += 1


padn = {('DFFSE', (78, 147, 0)): 0}
byn = collections.defaultdict(list)
for i, ps in pin.items():
    for p, n in ps.items():
        byn[n].append((i, p))
padsrc = set()
for n, (i, o) in drvr.items():
    if cells[i][1] in ('IBUF', 'PLL'):
        for j, p in byn[n]:
            if cells[j][1][:3] == 'DFF' and not p.startswith('CLK') and (j, p) != (i, o):
                y, x, s = pos[j]
                y -= 1
                x -= 1
                c = (
                    [f'LSR{0 if s < 2 else 1 if s < 4 else 2}']
                    if p in ('SET', 'RESET')
                    else [q + str(s) for q in 'ABCD'] + [f'SEL{s}']
                )
                for w in c:
                    z = root(glob(y, x, w))
                    u = z not in src and z not in ('VCC', 'VSS') and glob(y, x, w) in drv
                    m = u and re.match(r'R(\d+)C(\d+)_(F|Q|OF)(\d)$', z)
                    lg = m and any(
                        (c0[:3] in ('LUT', 'ALU', 'DFF', 'MUX', 'RAM'))
                        for c0, _ in kind.get((int(m[1]) - 1, int(m[2]) - 1), ())
                    )
                    if u and not lg and z.split('_')[1] != w:
                        padsrc.add(z)
                        print('kept: ', n, '->', cells[j][1], pos[j], p, 'on', w, 'from', z)
                        keepway(glob(y, x, w), 'from a pad or the PLL')
for d, (a, b, s, dd) in drv.items():
    if not isp(dd):
        continue
    r = root(d)
    # constants that come over a wire
    if r not in ('VCC', 'VSS') or s in ('VCC', 'VSS'):
        continue
    td = db[a, b]
    v = kind.get((a, b), [])
    sl = int(dd[-1])
    logic = 'LUT0' in td.bels
    if dd[0] in 'ABCD' and dd[:2] != 'CL' and dd[:2] != 'CE' and logic:
        if any(c[:5] == 'RAM16' for c, _ in v):
            w = 'RAM16'
        # its table is written anew and does not look at this input
        elif any(c[:3] == 'LUT' and z == sl for c, z in v):
            continue
        elif (
            any(c == 'ALU' and abs(z - sl) < 2 for c, z in v)
            or sl in (0, 5)
            and any(c == 'ALU' for bb in (b - 1, b + 1) for c, _ in kind.get((a, bb), []))
        ):
            w = 'ALU'
        elif any(c[:3] == 'DFF' and z == sl for c, z in v):
            w = 'DFF' if d not in sinks else None
        else:
            continue
        if w is None:
            continue
    else:
        w = 'other pin ' + re.sub(r'\d', '#', dd)
    keepway(d, 'constant, ' + w)
# output pads: the ways to their data pins
io = []
for i, c in enumerate(cells):
    if c[1] != 'OBUF':
        continue
    # the pads lie on a ring round the tiles
    y, x, s = pos[i]
    so = [n for p, n in pin[i].items() if n in drvr and drvr[n][0] != i]
    di, do = drvr[so[0]]
    want = f'R{pos[di][0]}C{pos[di][1]}_Q{pos[di][2]}'
    y = min(max(y, 1), H) - 1
    x = min(max(x, 1), C) - 1
    hit = []
    for yy in range(max(0, y - 2), min(H, y + 3)):
        for xx in range(max(0, x - 2), min(C, x + 3)):
            for bn, bl in db[yy, xx].bels.items():
                if (
                    bn[:3] == 'IOB'
                    and isinstance(bl.portmap.get('I'), str)
                    and root(glob(yy, xx, bl.portmap['I'])) == want
                ):
                    hit.append((yy + 1, xx + 1, bn, bl.portmap['I']))
    print('output pad', c[3], pos[i], 'wanted from', want, 'found', hit)
    assert len(hit) >= 1, 'no data pin of a pad hangs on it'
    for yy, xx, bn, w in hit:
        keepway(glob(yy - 1, xx - 1, w), 'to an output pad')
npll = 0
for i, c in enumerate(cells):
    if c[1] == 'PLL':
        print('PLL', pos[i])
blk = collections.Counter()
out = set()
for d in hold:
    a, b, s, dd = drv[d]
    if isp(dd):
        continue
    y = g(a, b, dd)
    if y[0] == 'edge' or y[2] not in ix:
        blk['not in our graph ' + re.sub(r'\d+', '#', dd)] += 1
        continue
    out.add((y[0] * C + y[1]) * W + ix[y[2]])
    blk['kept wires'] += 1
print('switches', dict(K))
print('pins whose way stays', dict(need), dict(blk))
open(OUT + '.block', 'w').write('\n'.join(map(str, sorted(out))) + '\n')
# adders with one input: the letter Gowin chose
lines = open(NF).read().split('\n')
fx = collections.Counter()
alu = {(a, b, z) for (a, b), v in kind.items() for c, z in v if c == 'ALU'}
for k in range(1, len(lines)):
    f = lines[k].split()
    if not f:
        continue
    so = glob(*name(int(f[0])))
    ch = 0
    for j in range(2, len(f)):
        al = f[j].split('|')
        if len(al) < 2:
            continue
        q = [name(int(z)) for z in al]
        if (q[0][0], q[0][1], int(q[0][2][-1])) not in alu or not all(z[2][0] in 'ABCD' for z in q):
            continue
        h = [z for z, w in zip(al, q) if root(glob(*w)) == so]
        fx['adder input, choices Gowin uses %d' % len(h)] += 1
        if h:
            f[j] = h[0]
            ch = 1
        else:
            fx['adder input left open'] += 1
            print('   open adder input', q)
    if ch:
        lines[k] = ' '.join(f)
open(OUT + '.net', 'w').write('\n'.join(lines))
print(dict(fx))
pickle.dump(dict(drv=drv, up=up, src=src, hold=hold, sinks=sinks), open(OUT + '.pre', 'wb'))
