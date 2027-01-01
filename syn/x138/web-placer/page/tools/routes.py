"""routes.py DESIGN BITSTREAM OUT NAME : the wires that Gowin's router really used, for the page.

DESIGN: a folder made by build.py (design.bin: the nets and the places of that very build). BITSTREAM: its net.fs.
The bits of every tile say which source each wire of the tile listens to (the public chip database of Apicula). From every load's pins the way
is followed back to the output it comes from; if that is an output of the net's driver, the way belongs to the net. Nothing is guessed: a load
whose way does not lead back to its driver is counted as not found. Only nets of our own netlist are looked at, so nothing of the encrypted
DDR3 controller is among the nets. What the controller takes of the chip is told apart from that, without names, contents or which pin a wire
ends at: the tiles where it has cells (Gowin's own table of places), and the lines of its wires, so that one sees where it is crowded.
"""
import array, collections, json, os, re, struct, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE + '/../../real138k/tools')
from chipdb_probe import DEFAULT_DB, load
from extract_real_wiring import load_bitstream, make_wire_global, FRAME_PAD_BITS, FRAME_DATA_BITS
t0 = time.time()
DESIGN, FS, OUT, NAME = sys.argv[1:5]
raw = open(DESIGN + '/design.bin', 'rb').read()
n = struct.unpack('<I', raw[4:8])[0]
head = json.loads(raw[8:8 + n])
arr = lambda k: np.frombuffer(raw, {'u1': np.uint8, 'i4': np.int32, 'f4': np.float32}[head['arrays'][k][0]], head['arrays'][k][2], 8 + n + head['arrays'][k][1])
X, Y, S, kind, np0, npin, driven = (arr(k).tolist() for k in ('x', 'y', 's', 'kind', 'np0', 'npin', 'driven'))
types = [head['types'][t] for t in arr('typ').tolist()]
N, M, W, H = head['N'], len(np0) - 1, head['W'], head['H']
LUT, FF, ALU, RAM, BSRAM, DSP, MUX, FIXED = range(8)
db = load(DEFAULT_DB)
grid, tiles = db['grid'], db['tiles']
gh, gw = len(grid), len(grid[0])
bits = np.array([np.frombuffer(l.encode(), np.uint8)[FRAME_PAD_BITS:FRAME_PAD_BITS + FRAME_DATA_BITS][::-1] == 49 for l in load_bitstream(__import__('pathlib').Path(FS))])
ys, xs = np.cumsum([0] + [tiles[grid[r][0]]['height'] for r in range(gh)]), np.cumsum([0] + [tiles[grid[0][c]]['width'] for c in range(gw)])
print('read', round(time.time() - t0), 's', bits.shape)

# ---- one name for one wire, wherever it is seen from
wg, nw, alias = make_wire_global(gh, gw), {}, {}
for name, d in db['nodes'].items():
    for r, c, w in d[1]:
        nw[r, c, w] = name
for r in range(gh):
    for c in range(gw):
        for i in (1, 2):
            v, h = (r + 1, c + 1, 'SN%d0' % i), (r + 1, c + 1, 'EW%d0' % i)
            v, h = 'R%dC%d_%s' % v, 'R%dC%d_%s' % h
            alias[wg(r, c + 1, 'N1%d1' % i)] = v
            alias[wg(r + 2, c + 1, 'S1%d1' % i)] = v
            alias[wg(r + 1, c, 'W1%d1' % i)] = h
            alias[wg(r + 1, c + 2, 'E1%d1' % i)] = h
memo = {}


def node(r, c, w):
    k = (r, c, w)
    v = memo.get(k)
    if v is None:
        v = nw.get(k) or wg(r + 1, c + 1, w)
        v = memo[k] = alias.get(v, v)
    return v


# ---- what every wire listens to
kinds = collections.defaultdict(list)
for r in range(gh):
    for c in range(gw):
        kinds[grid[r][c]].append((r, c))
up, pips, unread, by_switch = {}, 0, 0, set()                     # wire -> (tile row, column, its name there, name of its source there)
for t, where in kinds.items():
    p = tiles[t].get('pips') or {}
    if not p:
        continue
    r, c = np.array(where).T
    for dst, src in p.items():
        u = sorted({tuple(b) for q in src.values() for b in q})
        code = np.zeros(len(where), np.int64)
        for k, (dr, dc) in enumerate(u):
            code |= bits[xs[c] + dc, ys[r] + dr].astype(np.int64) << k
        look = {sum(1 << u.index(tuple(b)) for b in q): s for s, q in src.items()}
        for (a, b), v in zip(where, code.tolist()):
            s = look.get(v)
            if s is None:
                unread += v != 0
            elif s not in ('', 'VCC', 'VSS'):
                up[node(a, b, dst)] = (a, b, dst, s)
                if v:
                    by_switch.add((a, b, dst))
                pips += 1
print('switches read', pips, 'not understood', int(unread), round(time.time() - t0), 's')

# The long branches (LB) are not in the database. Their rule, read off a finished build and checked on every build here: column x taps the long
# wire of its column for LB m when x % 4 is 3 - m % 4, and reaches the columns x - 1 .. x + 2; the long wire is driven in one of the block rows
# (or at the very edge), LTn0 for the nine rows below it, LT(n + 2)0 for the row itself and the eight above.
HARD, lone = range(10, 101, 9), 0
for q in list(up.values()):
    if q[3][:2] == 'LB' and q[3][2].isdigit():
        m, c, r = int(q[3][2]), q[1] + 1, q[0] + 1
        v, o = node(q[0], q[1], q[3]), m // 4
        if v in up:
            continue
        x = next((x for x in range(c - 2, c + 2) if x % 4 == 3 - m % 4), None)
        tap = node(r - 1, x - 1, 'LBO%d' % o) if x and x <= gw else None
        if tap not in up:
            lone += 1
            continue
        up[v] = (r - 1, x - 1, q[3], 'LBO%d' % o)
        a, b, _, w = up[tap]
        t = node(a, b, w)
        if t not in up:
            f = [(R, d) for R in HARD for d, lo, hi in (('LT%d0' % o, 1, 9), ('LT%d0' % (o + 2), -8, 0)) if lo <= r - R <= hi and node(R - 1, x - 1, d) in up]
            f += [(R, d) for R, d, lo, hi in ((1, ('LT02', 'LT13')[o], 0, 9), (gh, ('LT02', 'LT13')[o], -8, 0)) if lo <= r - R <= hi and node(R - 1, x - 1, d) in up]
            if len(f) == 1:
                up[t] = (f[0][0] - 1, x - 1, w, f[0][1])
            else:
                lone += 1
print('long branches without one clear source', lone)
root = {}


def source(w):
    way = []
    while w not in root:
        way.append(w)
        q = up.get(w)
        if q is None:
            root[w] = w
            break
        nxt = node(q[0], q[1], q[3])
        if len(way) > 400 or nxt in way:
            root[w] = None
            break
        w = nxt
    for v in way:
        root[v] = root[w]
    return root[w]


# ---- the pins of a tile, and the outputs of a cell
PIN = re.compile(r'(?:[A-D][0-7]|DI[0-7]|CLK[0-3]|LSR[0-3]|CE[0-3]|SEL[0-7])$')
into = {}


def pins_of(i):                              # a load's pins are among those of its tile; a hard block has three tiles
    r, c = Y[i] - 1, X[i] - 1
    out = collections.defaultdict(list)
    for b in range(c, c + (6 if types[i] == 'MULT27X36' else 3 if kind[i] in (BSRAM, DSP) else 1)):
        if (r, b) not in into:
            q = into[r, b] = []
            if 0 <= r < gh and 0 <= b < gw:
                t = tiles[grid[r][b]]
                more = {w for bel in t.get('bels', {}).values() for v in (bel.get('portmap') or {}).values() for w in (v if isinstance(v, list) else [v]) if isinstance(w, str)} if kind[i] in (BSRAM, DSP) else ()
                for w in {*(t.get('pips') or ()), *more}:
                    if PIN.match(w) or w in more:
                        s = source(node(r, b, w))
                        if s and s != node(r, b, w):
                            q.append((s, w))
        for s, w in into[r, b]:
            out[s].append((r, b, w))
    return out


OUTPIN = re.compile(r'(DO|DOUT|CASO|SO|Q)')


def outputs(i):
    r, c, s, k = Y[i] - 1, X[i] - 1, S[i], kind[i]
    if k == LUT:
        return [node(r, c, 'F%d' % s)]
    if k == ALU:                             # a carry that leaves the chain does so by the next slot of it
        return [node(r, c, 'F%d' % s), node(r, c + (s == 5), 'F%d' % ((s + 1) % 6))]
    if k == FF:
        return [node(r, c, 'Q%d' % s)]
    if k == MUX:
        return [node(r, c, 'OF%d' % s)]
    if k == RAM:
        return [node(r, c, 'F%d' % j) for j in range(4)]
    out = []
    if k in (BSRAM, DSP):
        for q in (c, c + 3) if types[i] == 'MULT27X36' else (c,):        # that one is two blocks wide
            for name, bel in tiles[grid[r][q]].get('bels', {}).items():
                if (name == 'BSRAM') == (k == BSRAM) and bel.get('portmap'):
                    for p, w in bel['portmap'].items():
                        if OUTPIN.match(p):
                            out += [node(r, q, v) for v in (w if isinstance(w, list) else [w])]
    return sorted(set(out))


def slotted(i, w):                           # is this pin of the tile one of that cell's?
    k, s = kind[i], S[i]
    if k in (LUT, ALU):
        return w[0] in 'ABCD' and w[1] == str(s) and len(w) == 2
    if k == FF:
        z = str(min(s // 2, 3))
        return w in ('DI%d' % s, 'A%d' % s, 'B%d' % s, 'C%d' % s, 'D%d' % s) or (w[:-1] in ('CLK', 'LSR', 'CE') and (w[-1] == z or (s > 3 and w[-1] in '23')))
    if k == MUX:
        return w[:3] == 'SEL'
    return True


# ---- which output of a cell with many is which net: the one whose loads it reaches
of = collections.defaultdict(list)
for k in range(M):
    if driven[k]:
        of[npin[np0[k]]].append(k)
start, unsure = [None] * M, 0
for i, ks in of.items():
    if kind[i] == FIXED:
        continue
    o = outputs(i)
    if len(o) == 1 and len(ks) == 1:
        start[ks[0]] = o[0]
        continue
    os_, hit = set(o), collections.Counter()
    for k in ks:
        for j in npin[np0[k] + 1:np0[k + 1]]:
            for s, ws in pins_of(j).items():
                if s in os_ and any(slotted(j, w[2]) for w in ws):
                    hit[s, k] += 1
    reach = collections.Counter()
    for (s, k), v in hit.items():
        reach[s] = max(reach[s], v)
    size = {k: np0[k + 1] - np0[k] - 1 for k in ks}
    used = set()
    q = sorted(hit.items(), key=lambda e: (-e[1] / size[e[0][1]], -e[1], e[0][0]))
    for (s, k), v in q:
        if start[k] is None and s not in used:
            start[k] = s
            used.add(s)

# Nets with many loads can go up into the clock network, whose switches are not read here; from there they come down again at SPCLK. Which of them
# is which net: the one that all its loads agree on.
vote, extra = collections.defaultdict(collections.Counter), collections.defaultdict(list)
for k in range(M):
    if driven[k] and kind[npin[np0[k]]] != FIXED:
        for i in npin[np0[k] + 1:np0[k + 1]]:
            if kind[i] != FIXED:
                q = pins_of(i)
                if start[k] not in q:
                    for s in {s for s, ws in q.items() if 'SPCLK' in s and any(slotted(i, w[2]) for w in ws)}:
                        vote[s][k] += 1
for s, v in vote.items():
    (k, a), b = v.most_common(1)[0], sum(v.values())
    if a >= .8 * b:
        extra[k].append(s)
print('down from the clock network', len(vote), 'of them with a clear net', sum(map(len, extra.values())), 'nets', len(extra))

# ---- where a wire runs in its tile: a lane of its own for each of the 102 tracks a tile has across and up
TR = {}
for d, a in (('V', ('SN', 'N', 'S')), ('H', ('EW', 'E', 'W'))):
    k = 0
    for w in ('10', '20'):
        TR[a[0] + w] = (d, k, 1); k += 1
    for b in a[1:]:
        for w in ('10', '13'):
            TR[b + w] = (d, k, 1); k += 1
    for b in a[1:]:
        for w in range(8):
            TR['%s2%d' % (b, w)] = (d, k, 2); k += 2
    for b in a[1:]:
        for w in range(4):
            TR['%s8%d' % (b, w)] = (d, k, 8); k += 8
TRACKS = k
LONG = re.compile(r'R(\d+)C(\d+)_(SN|EW|[NSEW])(\d\d)$')


def lane(w):
    m = LONG.match(w)
    q = m and TR.get(m[3] + m[4])
    if not q:
        return None
    a = int(m[1] if q[0] == 'V' else m[2])
    return q[0], .03 + .94 * (q[1] + a % q[2] + .5) / TRACKS, q[2]


def pin_at(r, c, w):                         # as the page draws the cells
    u = .22
    m = re.match(r'([A-Z]+)(\d)', w)
    if not m:
        return c + 1.5, r + 1.5
    t, s = m[1], int(m[2])
    ox, oy = c + 1.06, r + 1.06
    if t in ('CLK', 'CE', 'LSR'):
        s = min(2 * s, 7)
        return ox + (s & 1) * .44 + .25 + {'CLK': .03, 'CE': .09, 'LSR': .15}[t], oy + (s >> 1) * u + .17
    x, y = ox + (s & 1) * .44, oy + (s >> 1) * u
    if t in 'ABCD':
        return x + .03, y + .035 + .045 * 'ABCD'.index(t)
    return {'F': (x + .19, y + .08), 'Q': (x + .4, y + .08), 'DI': (x + .25, y + .08), 'OF': (x + .22, y + .13), 'SEL': (x + .18, y + .15)}.get(t, (c + 1.5, r + 1.5))


def draw(tree, s0, seg, use):
    # lines: a wire is one straight line from where it is driven to its last tap; between two of them, or to a pin, a corner in the tile
    line, pt = {}, {}

    def add(x0, y0, x1, y1):
        if abs(x0 - x1) + abs(y0 - y1) > .002:
            seg.extend(int(v * 256 + .5) for v in (x0, y0, x1, y1))

    def shape(v, r, c, w):
        if v in line or v in pt:
            return
        l = lane(v)
        if w[:2] == 'LB' and w[2] != 'O':
            line[v] = ['H', r + 1.012 + .004 * int(w[2]), 99999, -1]
        elif w[:2] == 'LT':
            line[v] = ['V', c + 1.012 + .004 * int(w[2]), 99999, -1]
        elif l:
            line[v] = [l[0], (c if l[0] == 'V' else r) + 1 + l[1], 99999, -1]
        elif re.match(r'(X\d|LBO|GB|GT)', w):
            pt[v] = None                     # inside the tile: it is where its source is
        else:
            pt[v] = pin_at(r, c, w)

    def grow(q, z):
        q[2], q[3] = min(q[2], z), max(q[3], z)

    for v in tree:
        u, r, c, dst, src = tree[v]
        if u not in line and pt.get(u) is None:
            shape(u, r, c, src)
        shape(v, r, c, dst)
        A, B = line.get(u), line.get(v)
        if A is None and pt.get(u) is None:
            pt[u] = (c + 1.5, r + 1.5)
        if A and B:
            if A[0] != B[0]:
                grow(A, B[1]); grow(B, A[1])
            else:
                z = (r if A[0] == 'V' else c) + 1.5 + (A[1] % 1 - .5) * .5
                grow(A, z); grow(B, z)
                add(*((A[1], z, B[1], z) if A[0] == 'V' else (z, A[1], z, B[1])))
        elif A or B:
            L, o = (A, v) if A else (B, u)
            if pt.get(o) is None:            # a short wire in the tile hangs on the long one
                pt[o] = (L[1], r + 1.5) if L[0] == 'V' else (c + 1.5, L[1])
            x, y = pt[o]
            if L[0] == 'V':
                grow(L, y); add(x, y, L[1], y)
            else:
                grow(L, x); add(x, y, x, L[1])
        else:
            if pt.get(v) is None:
                pt[v] = pt[u]
            (x, y), (z, t) = pt[u], pt[v]
            add(x, y, z, y); add(z, y, z, t)
    for v, (d, z, a0, a1) in line.items():
        if a1 >= a0:
            add(*((z, a0, z, a1) if d == 'V' else (a0, z, a1, z)))
            for q in range(int(a0), int(a1) + 1):
                use[d][(q, int(z)) if d == 'V' else (int(z), q)] += 1


# What a wire takes, in ns, by its kind: fitted to the 1,757 wires in Gowin's own timing report of a build of this circuit, whose ways are known (on the
# half left out of the fit: median error 0.04 ns). With the last wire of a LUT goes what the LUT takes from that pin; the timing counts 0.5 for every LUT.
def takes(w):
    if re.match(r'[NSEW][128]\d', w):
        return {'1': .137, '2': .203, '8': .293}[w[1]]
    if re.match(r'[ABCD]\d$', w):
        return -.1
    return .14 if w[:2] in ('SN', 'EW') else .136 if w[0] == 'X' else .5 if w[:2] == 'LT' else .25 if w[:2] == 'LB' else -.2 if w[:2] in ('CE', 'SE') else -.13 if w[:3] == 'LSR' else -.06


LUTPIN = {'A': .52, 'B': .485, 'C': .46, 'D': .33}
seg, n0, state, length, took = [], [0], bytearray(M), array.array('H', bytes(2 * len(npin))), array.array('H', bytes(2 * len(npin)))
use = {'V': collections.Counter(), 'H': collections.Counter()}
count, longest = collections.Counter(), []
for k in range(M):
    s0 = start[k]
    if s0 is None:
        n0.append(len(seg) // 4)
        count['nets without a way' if driven[k] else 'nets without a driver of ours'] += 1
        continue
    a, tree, miss, dist, net = npin[np0[k]], {}, 0, {s: 0 for s in [s0] + extra.get(k, [])}, set(extra.get(k, ()))
    dist_roots, late = list(dist), {s: .1 if '_F' in s else .03 if '_Q' in s else 0 for s in dist}
    for e in range(np0[k] + 1, np0[k + 1]):
        i = npin[e]
        w = [q for s in dist_roots for q in pins_of(i).get(s, ()) if slotted(i, q[2])] if kind[i] != FIXED else []
        if not w:
            same = (X[i], Y[i]) == (X[a], Y[a])
            inner = same or (kind[a], kind[i]) in ((ALU, ALU), (MUX, MUX), (DSP, DSP)) or (kind[i] == MUX and kind[a] == LUT)
            count['inside a tile or a chain' if inner else 'not found'] += 1
            if not inner:
                count['not found: ' + head['kinds'][kind[a]] + ' > ' + head['kinds'][kind[i]]] += 1
            miss += not inner
            continue
        count['found'] += 1
        far = 0
        for r, c, p in w:
            v, way = node(r, c, p), []
            while v not in dist:
                way.append(v)
                q = up[v]
                v = node(q[0], q[1], q[3])
            for v in reversed(way):
                q = up[v]
                u = node(q[0], q[1], q[3])
                step = 0
                pr = up.get(u)
                if pr:
                    step = abs(pr[0] - q[0]) + abs(pr[1] - q[1])
                tree[v] = (u,) + q
                dist[v] = dist[u] + step
                late[v] = late[u] + takes(q[2])
            far = max(far, dist[node(r, c, p)])
        if w and any(source(node(*q)) in net for q in w):
            length[e] = 65535                # by way of the clock network: how far is not known
            count['found, by way of the clock network'] += 1
            continue
        length[e] = min(65534, far + 1)
        took[e] = min(65535, 1 + int(1000 * max(max(0, late[node(*q)]) + (LUTPIN[q[2][0]] if kind[i] == LUT and q[2][0] in LUTPIN else 0) for q in w)))
        longest.append((far - abs(X[i] - X[a]) - abs(Y[i] - Y[a]), far))
    state[k] = 0 if not tree else 2 if miss else 3 if net else 1
    draw(tree, s0, seg, use)
    n0.append(len(seg) // 4)
print(dict(count), round(time.time() - t0), 's')
sinks = count['found'] + count['not found']
more = sorted((x for x, _ in longest), reverse=True)
print('ways found %.2f%% of %d' % (100 * count['found'] / sinks, sinks), 'lines', len(seg) // 4, 'nets', dict(collections.Counter(state)),
      'longer than the direct way by 10 and more:', sum(x >= 10 for x in more), 'at most', more[0])
# ---- the controller's wires: from the pins in use of its own cells' slots, and of the tiles at the left edge where the memory's pins are
ddr = arr('ddr').reshape(H, W, 8)
mine = {s for s in start if s} | {s for v in extra.values() for s in v}
tree, ends, both = {}, 0, 0
for r in range(gh):
    for c in range(gw):
        on = ddr[r + 1, c + 1] if r + 1 < H and c + 1 < W else []
        edge = c < 2
        if not edge and not any(on):
            continue
        for w in tiles[grid[r][c]].get('pips') or ():
            if not PIN.match(w) or (r, c, w) not in by_switch:
                continue
            s = int(w[-1])
            if not edge and not (on[s] if w[0] in 'ABCD' and len(w) == 2 or w[:2] == 'DI' else any(on[2 * s:2 * s + 2] if s < 2 else on[4:]) if w[:-1] in ('CE', 'LSR') else False):
                continue
            v = node(r, c, w)
            o = source(v)
            if not o or 'SPCLK' in o or re.search(r'GT\d|GB\d', o):
                continue
            ends += 1
            both += o in mine
            while v in up and v not in tree:
                q = up[v]
                u = node(q[0], q[1], q[3])
                tree[v] = (u,) + q
                v = u
dseg, duse = [], {'V': collections.Counter(), 'H': collections.Counter()}
order, done = [], set()
for v in tree:                               # the source before what it drives, as in the nets
    way = []
    while v in tree and v not in done:
        way.append(v)
        done.add(v)
        v = tree[v][0]
    order += way[::-1]
draw({v: tree[v] for v in order}, None, dseg, duse)
print('controller: slots', int(ddr.sum()), 'pins', ends, 'of them from our circuit', both, 'lines', len(dseg) // 4)
grid_use = [np.zeros((H, W), np.uint8) for _ in range(2)]
for g, d in zip(grid_use, 'VH'):
    for (r, c), v in use[d].items():
        g[r, c] = min(255, v + duse[d][r, c])
    for (r, c), v in duse[d].items():
        g[r, c] = max(g[r, c], min(255, v))
pos = np.array(Y, np.int32) << 11 | np.array(X, np.int32) << 3 | np.where(np.array(S) < 8, np.array(S), 0)
for i, w in head['site'].items():
    if kind[int(i)] == DSP and w[-1] == ']' and w[-2] in 'AB':
        pos[int(i)] += 1 + (w[-2] == 'B')
out = {'n0': np.array(n0, np.int32), 'seg': np.array(seg, np.uint16), 'pos': pos.astype(np.int32), 'state': np.frombuffer(bytes(state), np.uint8),
       'ddr': np.array(dseg, np.uint16), 'ddrTiles': ddr.sum(2).astype(np.uint8).reshape(-1),
       'length': np.frombuffer(length.tobytes(), np.uint16), 'took': np.frombuffer(took.tobytes(), np.uint16), 'useV': grid_use[0].reshape(-1), 'useH': grid_use[1].reshape(-1)}
h = {'name': NAME, 'nets': M, 'N': N, 'tracks': TRACKS, 'found': count['found'], 'sinks': sinks, 'arrays': {}}
if os.path.exists(DESIGN + '/design.bin'):
    h['gowin'] = {k: head['gowin'][k] for k in ('mhz', 'worst', 'late')}
body, off = [], 0
for k, v in out.items():
    b = v.tobytes()
    h['arrays'][k] = [v.dtype.str[1:], off, len(v)]
    b += b'\0' * (-len(b) % 8)
    body.append(b)
    off += len(b)
j = json.dumps(h, ensure_ascii=False, separators=(',', ':')).encode()
j += b' ' * (-(len(j) + 8) % 8)
os.makedirs(os.path.dirname(OUT) or '.', exist_ok=True)
with open(OUT, 'wb') as f:
    f.write(b'GPR1' + struct.pack('<I', len(j)) + j + b''.join(body))
print('written', os.path.getsize(OUT), 'bytes,', round(time.time() - t0), 's')
