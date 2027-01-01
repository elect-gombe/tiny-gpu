"""build.py TOOLS RUN OUT : a placed and routed build of the 138K (RUN: net.vg, x.cst, prj/impl/pnr) as one file for the page.

TOOLS: the folder of export.py and sta.py. OUT gets design.bin (a JSON head, then plain arrays), names.txt, nets.txt and x.cst.
Everything below comes from the netlist, from the places that were asked for and from Gowin's own reports of that build.
"""
import collections, json, os, re, struct, subprocess, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reader import netlist, table

TOOLS, RUN, OUT = sys.argv[1:4]
VG, CST, PNR = RUN + '/net.vg', RUN + '/x.cst', RUN + '/prj/impl/pnr/'
ROUTED = os.path.exists(PNR + 'net_tr_content.html')  # without it: start places of our own, and nothing measured
W, H = 184, 111
LEFT = int(os.environ.get('LEFT', 14))  # the columns before this one are kept for the DDR3 controller, whose pins are on the left edge
LUT, FF, ALU, RAM, BSRAM, DSP, MUX, FIXED = range(8)
os.makedirs(OUT, exist_ok=True)
tmp = tempfile.mkdtemp()
for e in ('.names', '.pl'):
    open(tmp + '/none' + e, 'w').close()
cells, nets, OUTP = netlist(TOOLS, VG)
N = len(cells)
typ = [c[1] for c in cells]
name = [(c[2] + '/' + c[3]).replace('\\', '').strip('/') for c in cells]
index = {n: i for i, n in enumerate(name)}


def kind_of(t):
    for k, p in ((LUT, 'LUT'), (FF, 'DFF'), (ALU, 'ALU'), (RAM, 'RAM16'), (MUX, 'MUX2'), (DSP, 'MULT')):
        if t.startswith(p):
            return k
    return BSRAM if t[:3] in ('DPB', 'SDP', 'SP') else FIXED


kind = [kind_of(t) for t in typ]
pin, drv = collections.defaultdict(dict), {}
for n, ps in nets.items():
    for i, p in ps:
        pin[i].setdefault(p.rstrip('~'), n + '~' if p[-1] == '~' else n)
        if p in OUTP:
            drv[n] = i

# ---- groups (carry chains, wide multiplexers), by the tools' own export.py
r = subprocess.run([sys.executable, TOOLS + '/export.py', VG, tmp + '/nl', PNR + 'net.db' if ROUTED else tmp + '/none'], stdout=subprocess.PIPE, text=True)
print(r.stdout.strip())
assert r.returncode == 0
grp, casc = [], []
for l in open(tmp + '/nl'):
    if l[0] == 'g':
        grp.append(list(map(int, l.split()[2:]))[::2])
    elif l[0] == 'h':
        casc.append(list(map(int, l.split()[2:])))

# ---- places: what x.cst asks for; what follows a chain's head by the rule of the tile; hard blocks from their site names
X, Y, S, site = [-1] * N, [-1] * N, [255] * N, {}
from_cst = 0
ds = re.compile(r'(BSRAM|DSP)_R(\d+)\[(\d+)\](?:\[([AB])\])?$')
src = open(TOOLS + '/emit.py').read()
E = {'re': re}
exec(src[src.index('def bram('):src.index('R = int(')], E)
exec(src[src.index('def site('):src.index('for i, ((tn')], E)
sites = {}
for y, k0 in ((10, 0), (28, 2), (46, 1), (64, 1), (82, 2), (100, 0)):   # the shorter rows have none at their ends (340 in all)
    for k in range(k0, 60 - k0):
        s = None
        try:
            s = E['site'](y, k)
        except Exception:
            pass
        if s:
            sites[s] = (y, 3 * k + 2)
for l in open(CST):
    m = re.match(r'INS_LOC "([^"]+)" (\S+);', l)
    if not m or m[1] not in index:
        continue
    i, w = index[m[1]], m[2]
    q = re.match(r'R(\d+)C(\d+)(?:\[(\d)\]\[([AB])\])?$', w)
    if q:
        Y[i], X[i] = int(q[1]), int(q[2])
        S[i] = 2 * int(q[3]) + (q[4] == 'B') if q[3] else 0
        from_cst += 1
        continue
    q = ds.match(w)
    if q:
        if q[1] == 'BSRAM':
            Y[i], X[i] = sites[w]
        else:
            y, k = int(q[2]), int(q[3])
            k += 2 * (y == 55 and k > 28)
            Y[i], X[i] = y, 3 * k + 2
        site[i] = w
        from_cst += 1
carry_room = []


def before(i):
    """the head of an adder that takes its carry from the sum of another one and uses both its inputs: the carry comes in through the last adder's place of the tile
    before, and Gowin refuses the place if a LUT is there (12 of 12 in a build of ours)"""
    n = (pin[i].get('CIN') or '').rstrip('~')
    return n in drv and kind[drv[n]] == ALU and pin[drv[n]].get('COUT') != n and all(pin[i].get(q) not in (None, 'VCC', 'GND') for q in ('I0', 'I1'))


ngroup = [-1] * N
for k, m in enumerate(grp):
    for i in m:
        ngroup[i] = k
    core = [i for i in m if kind[i] == ALU]
    if not core:
        continue
    n = pin[core[0]].get('CIN')
    e = int(n is not None and not (n.rstrip('~') in drv and kind[drv[n.rstrip('~')]] == ALU))
    y, x = Y[core[0]], X[core[0]]
    assert x >= 0, name[core[0]]
    for j, i in enumerate(core):
        Y[i], X[i], S[i] = y, x + (j + e) // 6, (j + e) % 6
    if e:
        carry_room.append((y, x, 0))
    carry_room.append((y, x + (len(core) + e) // 6, (len(core) + e) % 6))
    if before(core[0]):
        carry_room.append((y, x - 1, 5))
R = table(PNR + 'net.db') if ROUTED else []
have = collections.Counter(r[1:4] for r in R)
seen = {(r[1], r[2]) for r in R}
lost = [i for i in range(N) if X[i] < 0]
where = {'OSER10': None}
for i in lost:
    if typ[i] == 'OSER10':
        Y[i], X[i] = (103, 101, 58, 105)[int(re.search(r'\d', cells[i][3])[0])], 183
    elif typ[i] == 'AE350_SOC':
        Y[i], X[i] = 0, 160
    elif typ[i] == 'IP':
        Y[i], X[i] = 60, 1
    elif kind[i] == FIXED:
        Y[i], X[i] = 0, 0
free_ff = [i for i in lost if kind[i] != FIXED]
print('asked for', from_cst, 'without a place', len(lost), 'of them soft', len(free_ff), collections.Counter(typ[i] for i in free_ff))
# a cell added late has no place of its own in x.cst: the tile by Gowin's table, the slot one of that kind there that nobody else has
taken = {(Y[i], X[i], S[i]) for i in range(N) if kind[i] in (LUT, ALU, RAM) and X[i] >= 0}
tile_of = [tuple(map(int, l.split()[2:4])) for l in open(tmp + '/nl') if l[0] == 'c']
room = collections.defaultdict(list)
for k, y, x, s in R:
    if k in (21, 22, 23, 24) and (y, x, s) not in taken:
        room[k, y, x].append(s)
added = []
for i in free_ff:
    q = room.get((cells[i][0],) + tile_of[i])
    if q:
        (Y[i], X[i]), S[i] = tile_of[i], q.pop(0)
        added.append(i)
print('added late: placed', len(added), 'still without', [name[i] for i in free_ff if X[i] < 0][:5])

# ---- slots
nT = W * H
slot = np.full((nT * 8, 3), -1, np.int32)  # LUT / ALU / RAM ; register ; multiplexer
closed = np.zeros(nT * 8, np.uint8)  # 1 kept for a carry or a LUT RAM; 2 a cell of the controller's; 3 no logic there
pos = lambda y, x, s: (y * W + x) * 8 + s
clash = []


def put(i):
    p = pos(Y[i], X[i], S[i])
    layer = 1 if kind[i] == FF else 2 if kind[i] == MUX else 0
    if slot[p, layer] >= 0:
        clash.append((name[i], name[slot[p, layer]]))
    slot[p, layer] = i


soft = [i for i in range(N) if kind[i] in (LUT, FF, ALU, RAM, MUX) and X[i] >= 0]
for i in soft:
    put(i)
    if kind[i] == RAM:
        for s in range(6):
            closed[pos(Y[i], X[i], s)] = 1
print('two cells in one place', len(clash), clash[:3])
print('adders whose way in is taken by a LUT', [name[slot[pos(y, x, s), 0]] for y, x, s in carry_room if slot[pos(y, x, s), 0] >= 0][:9])
for y, x, s in carry_room:
    closed[pos(y, x, s)] = 1
own = collections.Counter()
for i in soft:
    own[(Y[i], X[i], S[i])] += 1
ddr = np.zeros(nT * 8, np.uint8)
extra = 0
for k, y, x, s in R:
    if k in (21, 22, 23, 24, 54, 60, 64, 68, 106) and y < H and x < W and s < 8 and not own.get((y, x, s)):
        p = pos(y, x, s)
        if not closed[p]:
            closed[p] = 2
            extra += 1
        ddr[p] = 1
print("slots with cells of the controller's or of Gowin's own", extra)
logic = np.zeros((H, W), bool)
for k, y, x, s in R:
    if k in (21, 22, 23, 24, 54, 60, 64, 68, 106, 33) and y < H and x < W:
        logic[y, x] = True
for y in range(H):
    for x in range(W):
        if not (3 <= y <= 108 and y % 9 != 1 and LEFT <= x <= 180):
            for p in range(pos(y, x, 0), pos(y, x, 0) + 8):
                if (slot[p] < 0).all():
                    closed[p] = 3

# clock, enable, clear: one of each for slots 0-1, 2-3, 4-7
zone = lambda s: min(s // 2, 2)
sets, ctl = {}, np.full(N, -1, np.int32)
for i in range(N):
    if kind[i] == FF:
        q = pin[i]
        ctl[i] = sets.setdefault((q.get('CLK'), q.get('CE'), q.get('RESET') or q.get('SET') or q.get('CLEAR') or q.get('PRESET')), len(sets))
# two small multipliers in one DSP site have one clock, enable and reset between them (Gowin refuses the place otherwise)
for i in range(N):
    if typ[i] == 'MULT12X12':
        ctl[i] = sets.setdefault(('DSP',) + tuple(sorted((k, v) for k, v in pin[i].items() if k.startswith(('CLK', 'CE', 'RESET')))), len(sets))
print('control wires of the small multipliers', collections.Counter(int(ctl[i]) for i in range(N) if typ[i] == 'MULT12X12').most_common())
zc, bad = {}, 0
for i in soft:
    if kind[i] == FF and zc.setdefault((Y[i], X[i], zone(S[i])), ctl[i]) != ctl[i]:
        bad += 1
print('control sets', len(sets), 'zones with two of them', bad)
assert bad == 0 and not clash

# what may move: a slot alone (a LUT, a register, both), a whole tile (nothing in it that reaches out of it)
alone = np.zeros(nT * 8, np.uint8)
wide = set()
for m in grp:
    if any(kind[i] in (ALU, MUX) for i in m):
        wide |= set(m)
for p in range(nT * 8):
    a = [i for i in slot[p] if i >= 0]
    alone[p] = (not a or all(kind[i] in (LUT, FF) and i not in wide for i in a)) and closed[p] == 0
ram_tiles = {(Y[i], X[i]) for i in soft if kind[i] == RAM}
for y, x in ram_tiles:
    alone[pos(y, x, 0):pos(y, x, 0) + 8] = 0
whole = np.ones(nT, np.uint8)
link = np.zeros(nT, np.uint8)  # 1: goes on in the tile to the left, 2: to the right
for y in range(H):
    for x in range(W):
        if (closed[pos(y, x, 0):pos(y, x, 0) + 8] >= 2).any():
            whole[y * W + x] = 0
for m in grp:
    t = {(Y[i], X[i]) for i in m if kind[i] != FF or S[i] < 8}
    if any(kind[i] == ALU for i in m):
        core = [i for i in m if kind[i] == ALU]
        n = pin[core[0]].get('CIN')
        e = int(n is not None and not (n.rstrip('~') in drv and kind[drv[n.rstrip('~')]] == ALU))
        t.add((Y[core[0]], X[core[0]] + (len(core) + e) // 6))
        if before(core[0]):
            t.add((Y[core[0]], X[core[0]] - 1))
    if len(t) > 1:                                     # a long chain or a wide multiplexer: its tiles move together, side by side
        ys, xs = {y for y, _ in t}, sorted(x for _, x in t)
        if len(ys) == 1 and xs == list(range(xs[0], xs[0] + len(xs))):
            y = ys.pop()
            for x in xs[1:]:
                link[y * W + x] |= 1
            for x in xs[:-1]:
                link[y * W + x] |= 2
        else:
            for y, x in t:
                whole[y * W + x] = 0
for y, x in ram_tiles:
    whole[y * W + x] = whole[y * W + x] > 0  # (every logic tile of this chip can be a LUT RAM: 17,280 of them, 64 bits each)
print('tiles that move with a neighbour', int((link > 0).sum()), 'and stay all the same', int(((link > 0) & (whole == 0)).sum()))
print('slots that move alone', int((alone[(slot >= 0).any(1)]).sum()), 'empty and open', int((alone & (slot < 0).all(1)).sum()),
      'tiles that move whole', int((whole > 0).sum()), 'of them with cells', len({p // 8 for p in np.nonzero((slot >= 0).any(1))[0] if whole[p // 8]}))

# ---- nets with two cells and more; the driver first
net_name, np0, npin = [], [0], []
big = 0
for n, ps in nets.items():
    s = sorted({i for i, _ in ps})
    if len(s) < 2:
        continue
    if n in drv:
        s.remove(drv[n])
        s.insert(0, drv[n])
    big += len(s) > 64
    net_name.append(n.replace('\\', '').lstrip('/'))
    npin += s
    np0.append(len(npin))
net_no = {n: k for k, n in enumerate(n for n in nets if len({i for i, _ in nets[n]}) >= 2)}
driven = np.array([int(n in drv) for n in net_no], np.uint8)
print('nets', len(net_name), 'ends', len(npin), 'with more than 64 cells', big)

# ---- timing: the graph of sta.py
with open(tmp + '/pl', 'w') as f:
    for i in range(N):
        f.write('0 %d %d\n' % (max(Y[i], 0), max(X[i], 0)))
r = subprocess.run([sys.executable, TOOLS + '/sta.py', VG, tmp + '/nl', tmp + '/pl'], env=dict(os.environ, TG=tmp + '/tg', SHOW='0', SWAP='1'), stdout=subprocess.PIPE, text=True)
print(r.stdout.strip())
arcs, ends, start, fast = {}, {}, {}, set()
for q in open(tmp + '/tg'):
    q = q.split()
    a, b, f, t = int(q[1]), int(q[2]), float(q[3]), float(q[4])
    if q[0] == 'a':
        arcs[a, b, f] = max(arcs.get((a, b, f), 0), t)
    elif q[0] == 'e':
        ends[a, b, f] = max(ends.get((a, b, f), -99), t)
    elif q[0] == 'o':
        start[a] = t
    elif q[0] == 'c':
        fast.add(a)
# clocks that have nothing to do with each other (clk2x belongs to the GPU's), their period, and what the graph gives them already (sta.py counts clk_x1i, the DDR3 side, as half a cycle)
CLOCKS = [('clk_x1i', 2, 8.333 - 6.25), ('clk_pix', 4, 30. - 12.5), ('clk48', 8, 15.625 - 12.5), ('clk_d', 16, 0.)]
dom, extra, ticks = {}, {}, collections.defaultdict(list)
for n, ps in nets.items():
    for i, p in ps:
        if p.startswith('CLK'):
            ticks[i].append(n)
for i in range(N):
    m, e = 0, []
    for v in ticks[i]:
        if v not in ('GND', 'VCC'):
            b, t = next(((b, t) for c, b, t in CLOCKS if str(v).rstrip('~').rsplit('/', 1)[-1] == c), (1, 0.))
            m |= b
            e.append(t)
    dom[i], extra[i] = m or 1, min(e) if e else 0.
print('clocks: cells', sorted(collections.Counter(dom[i] for i in range(N) if ticks[i]).items()))
fan, deg = collections.defaultdict(list), collections.Counter()
arcs = {k: t for k, t in arcs.items() if k[1] not in start}
for a, b, f in arcs:
    fan[a].append(b)
    deg[b] += 1
nodes = set(start) | {k[0] for k in arcs} | {k[1] for k in arcs} | {k[0] for k in ends}
level = {i: 0 for i in nodes if not deg[i]}
order, side = list(level), {}
for i in order:
    side[i] = side.get(i, 0) | (dom[i] if i in start else 0)
    for b in fan[i]:
        side[b] = side.get(b, 0) | side[i]
        level[b] = max(level.get(b, 0), level[i] + 1)
        deg[b] -= 1
        if not deg[b]:
            order.append(b)
assert not any(deg.values()), 'a loop'
cross = [k for k in ends if side.get(k[0], 0) and not side[k[0]] & dom[k[1]]]
for k in cross:
    del ends[k]
for k in ends:
    ends[k] -= extra[k[1]]
order.sort(key=lambda i: level[i])
print('timing: cells', len(order), 'levels', max(level.values()) + 1, 'arcs', len(arcs), 'ends', len(ends), 'left out (between clocks that are not related)', len(cross))
# connections: arcs into a cell in the order of the cells, then the ends. Way: -2 the distance; -3 the distance, .02 in the tile; else that many ns
at = {i: k for k, i in enumerate(order)}
C = [(a, b, f, t, 0) for (a, b, f), t in arcs.items()]
C.sort(key=lambda c: at[c[1]])
C += [(a, b, f, t, 1) for (a, b, f), t in ends.items()]
SLOW = {-1: 1, -3: 1.2, -4: 1.6, -5: 2, -2: 1, -13: 1.2, -14: 1.6, -15: 2}
net_by = {}
for n, ps in nets.items():
    if n in drv and n in net_no:
        for i, _ in ps:
            net_by.setdefault((drv[n], i), net_no[n])
narc = len(arcs)

# ---- what Gowin measured on this build: every wire that its reports name
T = open(PNR + 'net_tr_content.html', errors='replace').read() if ROUTED else ''
paths = []
for m in re.finditer(r'Path Summary:(.*?)Data Arrival Path:(.*?)Data Required Path:', re.sub(r'\s+', ' ', re.sub(r'<[^>]*>', ' ', T).replace('&nbsp;', ' '))):
    h, b = m[1], m[2]
    g = lambda p: (re.search(p, h) or [None, None])[1]
    st = re.findall(r'(-?\d+\.\d+) (-?\d+\.\d+) t(NET|INS|C2Q|CL) \w\w (\d+) (\S+) (\S+)', b)
    hop = []
    for p, q in zip(st, st[1:]):
        if q[2] == 'NET' and p[2] in ('INS', 'C2Q'):
            u, v = index.get(p[5].rsplit('/', 1)[0]), index.get(q[5].rsplit('/', 1)[0])
            hop.append((u, v, float(q[1])))
    paths.append((float(g(r'Slack (-?[\d.]+)')), g(r'From (\S+)'), g(r'To (\S+)'), g(r'Launch Clk (\w+)'), g(r'Latch Clk (\w+)'), hop))
meas = {}
for p in paths:
    for u, v, t in p[5]:
        if u is not None and v is not None:
            meas[u, v] = max(meas.get((u, v), 0), t)


def model(a, b, f):
    if f >= 0:
        return f
    d = abs(X[a] - X[b]) + abs(Y[a] - Y[b])
    if d == 0:
        return .02 if f in (-2, -13, -14, -15) else .1
    return .2 + .05 * d if d < 3 else (.3 + .053 * d) * SLOW[f]


more = np.zeros(len(C), np.float32)
cmp_ = []
for j, (a, b, f, t, e) in enumerate(C):
    if (a, b) in meas and f < 0:
        w = model(a, b, f)
        more[j] = meas[a, b] - w
        cmp_.append((w, meas[a, b]))
cmp_ = np.array(cmp_)
if ROUTED:
    print('Gowin: paths', len(paths), 'worst', min(p[0] for p in paths), 'wires measured', len(meas), 'met in the graph', len(cmp_),
          'model %.2f ns, measured %.2f ns, correlation %.3f' % (cmp_[:, 0].mean(), cmp_[:, 1].mean(), np.corrcoef(cmp_.T)[0, 1]))

# ---- parts of the circuit, for colours
PART = [('整数・制御（演算コア）', r'core_instance/(?!fpu|frf)'), ('FPU 加算', r'fp_exec_instance/lane\[\d+\]\.u'), ('FPU 乗算', r'fp_exec_instance/lane\[\d+\]\.fm'),
        ('FPU 共通・逆数', r'fp_exec_instance'), ('レジスタファイル', r'frf'), ('ラスタ・テクスチャ', r'raster_instance'), ('データキャッシュ・共有メモリ', r'^sys/dmem'),
        ('CPU・画面・その他', r'')]
HUES = None
if any(n.startswith('sys/core[1].') for n in name):  # two cores: one family of colours each
    PART = [('コア%d %s' % (k, t), r'^sys/core\[%d\].*(?:%s)' % (k, p)) for k in (0, 1) for t, p in (('FPU', 'fp_exec_instance'), ('ラスタ・キャッシュ', 'raster_instance|dmem'), ('整数・制御・レジスタ', ''))] + [('共有（メモリ窓口・画面・CPU）', r'')]
    HUES = ['#7cc4ff', '#1f5fbf', '#3a8dff', '#ffc27a', '#c2410c', '#f58220', '#9aa5a1']
elif not ROUTED and any('lane[31]' in n for n in name):  # one core: its two halves of lanes
    half = r'(?:lane|xic|ilane|alu|alu_hi|mb32|a32\.as32|s2_r[std](?:_hi)?|s3_val(?:_hi)?|sg_[af]|shlsu\.(?:q_addr|s2_a|q_wd|mu_out)(?:_hi)?)\[(?:%s)\]'
    PART = [('レーン0〜15 FPU', 'fp_exec_instance.*' + half % r'\d|1[0-5]'), ('レーン0〜15 整数', 'core_instance.*' + half % r'\d|1[0-5]'), ('レーン16〜31 FPU', 'fp_exec_instance.*' + half % r'1[6-9]|2\d|3[01]'),
            ('レーン16〜31 整数', 'core_instance.*' + half % r'1[6-9]|2\d|3[01]'), ('ラスタ・キャッシュ', 'raster_instance|dmem'), ('両方に共通の制御', 'core_instance'), ('メモリ窓口・画面・CPU', '')]
    HUES = ['#7cc4ff', '#3a8dff', '#ffc27a', '#f58220', '#8b6fe8', '#3fbf8f', '#9aa5a1']
part = np.array([next(k for k, (_, p) in enumerate(PART) if re.search(p, n)) for n in name], np.uint8)
lane = [int(m[1]) if (m := re.search(r'(?:lane|ilane|xic)\[(\d+)\]', n)) else 255 for n in name]
print([(PART[k][0], int((part == k).sum())) for k in range(len(PART))])

# ---- hard blocks: sites that can change places (same column class: pairs with pairs, singles with singles)
hs = collections.defaultdict(list)
tied = {i for q in casc for i in q}
for i, w in site.items():
    hs[re.sub(r'\[[AB]\]$', '', w)].append(i)
tile_hw = np.zeros(nT, np.uint8)
out = {
    'x': np.array(X).astype(np.uint8), 'y': np.array(Y).astype(np.uint8), 's': np.array(S, np.uint8), 'kind': np.array(kind, np.uint8), 'ctl': ctl, 'part': part,
    'lane': np.array(lane, np.uint8), 'group': np.array(ngroup, np.int32), 'typ': None,
    'slot': slot.reshape(-1), 'closed': closed, 'ddr': ddr, 'alone': alone, 'whole': whole, 'link': link,
    'np0': np.array(np0, np.int32), 'npin': np.array(npin, np.int32), 'driven': driven,
    'order': np.array(order, np.int32), 'level': np.array([level[i] for i in order], np.uint8),
    'launch': np.array([start.get(i, -99.) for i in range(N)], np.float32), 'fast': np.array([int(i in fast) for i in range(N)], np.uint8),
    'ca': np.array([c[0] for c in C], np.int32), 'cb': np.array([c[1] for c in C], np.int32),
    'cfix': np.array([c[2] if c[2] >= 0 else (-3. if c[2] in (-2, -13, -14, -15) else -2.) for c in C], np.float32),
    'cslow': np.array([SLOW.get(c[2], 1) for c in C], np.float32), 'ct': np.array([c[3] for c in C], np.float32), 'cmore': more,
    'cnet': np.array([net_by.get((c[0], c[1]), -1) for c in C], np.int32),
}
# a register that takes its input from the sum of a carry cell can sit in that cell's place (its own keeps a LUT busy just to let the signal through)
mate = np.full(N, -1, np.int32)
for i in range(N):
    n = pin[i].get('D') if kind[i] == FF and X[i] >= 0 else None
    if n in drv and kind[drv[n]] == ALU and pin[drv[n]].get('SUM') == n:
        mate[i] = drv[n]
out['mate'] = mate
print('registers behind the sum of a carry cell', int((mate >= 0).sum()), 'in its place', sum(m >= 0 and (Y[i], X[i], S[i]) == (Y[m], X[m], S[m]) for i, m in enumerate(mate)))
# block RAMs and multipliers of the chip that nobody uses, neither this circuit nor the controller, by Gowin's own table
taken = {(y, x) for k, y, x, s in R if k not in (21, 22, 23, 24, 54, 60, 64, 68, 106, 33, 34, 35, 36)} | {(Y[i], X[i]) for i in site}
free = [[w, y, x] for w, (y, x) in sites.items() if (y, x) not in taken and x >= LEFT]
for y in (19, 37, 55, 73, 91):
    for k in range(58 if y == 55 else 60):
        x = 3 * (k + 2 * (y == 55 and k > 28)) + 2
        if (y, x) not in taken and x >= LEFT:
            free.append(['DSP_R%d[%d]' % (y, k), y, x])
print('free block RAMs', sum(w[0] == 'B' for w, _, _ in free), 'multipliers', sum(w[0] == 'D' for w, _, _ in free))
types = sorted(set(typ))
out['typ'] = np.array([types.index(t) for t in typ], np.uint8)
head = {'name': os.environ.get('NAME', os.path.basename(RUN.rstrip('/'))), 'N': N, 'W': W, 'H': H, 'nets': len(net_name), 'arcs': narc, 'period': 19.2, 'types': types, 'parts': [p[0] for p in PART], 'hues': HUES,
        'kinds': ['LUT', 'FF', 'ALU', 'LUT RAM', 'BSRAM', 'DSP', 'MUX', '固定'],
        'site': {str(i): w for i, w in site.items()}, 'tied': sorted(tied), 'free': free,
        'gowin': {'ends': [[p[5][0][0] if p[5][0][0] is not None else -1, p[5][-1][1], p[0]] for p in paths if p[5] and p[5][-1][1] is not None and p[3] == p[4] == 'clk_gpu'], 'mhz': 1000 / (19.2 - min(p[0] for p in paths if p[3] == p[4] == 'clk_gpu')) if ROUTED else None,
                  'worst': min(p[0] for p in paths) if ROUTED else None, 'late': sum(p[0] < 0 for p in paths),
                  'paths': [[p[0], p[1], p[2], p[3], p[4], [u if u is not None else -1 for u, _, _ in p[5]] + ([p[5][-1][1] if p[5][-1][1] is not None else -1] if p[5] else [])] for p in sorted(paths, key=lambda p: p[0])[:200]]},
        'arrays': {}}
body, off = [], 0
for k, v in out.items():
    b = v.tobytes()
    head['arrays'][k] = [v.dtype.str[1:], off, len(v)]
    b += b'\0' * (-len(b) % 8)
    body.append(b)
    off += len(b)
h = json.dumps(head, ensure_ascii=False, separators=(',', ':')).encode()
h += b' ' * (-(len(h) + 8) % 8)
with open(OUT + '/design.bin', 'wb') as f:
    f.write(b'GPL1' + struct.pack('<I', len(h)) + h + b''.join(body))
open(OUT + '/names.txt', 'w', encoding='utf8', newline='\n').write('\n'.join(name))
open(OUT + '/nets.txt', 'w', encoding='utf8', newline='\n').write('\n'.join(net_name))
open(OUT + '/x.cst', 'w', newline='').write(open(CST, newline='').read())
print('written', {f: os.path.getsize(OUT + '/' + f) for f in os.listdir(OUT)})
