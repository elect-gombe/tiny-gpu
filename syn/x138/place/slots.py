"""slots.py NETLIST.vg NL PL [FREE] > constraints: every cell of the annealer's placement gets a slot of its own in a tile (as near as possible), by the
rules of the tile, and with it an exact INS_LOC. Left alone, Gowin scatters the registers that share no slot with a LUT over the chip (10 % of
them 64 tiles and more away, + 60 % of all wiring); with a window only it puts them behind other LUTs, where nothing reaches them.
A tile has slots 0 .. 7 (CLS = slot // 2, A or B): a LUT and a register each; a register gets its input from the LUT of its slot or, if there
is none, through it. Clock, enable and reset are common to slots 0-1, 2-3 and 4-7. Carry chains take slots 0 .. 5 of tiles side by side and the next slot is the way out of the carry; if a net
brings a carry in the first slot is the way in (not if it is the sum of another chain, as Gowin places it); a
LUT RAM 0 .. 5 (and no register can be in its tile but its own), a MUX2_LUT5 an even slot (its LUTs there and one on), LUT6 slot 1 or 5, LUT7 slot 3, LUT8 slot 7 (and half of its tree in
the next column)."""
import collections, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, 'export.py')).read()
VG, NL, PL = sys.argv[1:4]; free = set(open(sys.argv[4]).read().split('\n')) if len(sys.argv) > 4 else set()      # FREE: cells left to Gowin
sys.argv = ['export.py', VG, '-', '']; g = {}
exec(src[:src.index('\npos=[None]*len(cells)')], g); cells, nets, OUTP = g['cells'], g['nets'], g['OUTP']      # (the reader of the netlist)
src = open(os.path.join(here, 'emit.py')).read(); ns = {'re': re}
exec(src[src.index('def bram('):src.index('R = int(')], ns); exec(src[src.index('def site('):src.index('for i, ((tn')], ns); site = ns['site']
kind = [c[1] for c in cells]; name = [(c[2] + '/' + c[3]).replace('\\', '').strip('/') for c in cells]
want = [tuple(map(int, l.split())) for l in open(PL)]
assert len(want) == len(cells) and name == [l.split(' ', 1)[1] for l in open(NL + '.names').read().split('\n') if l], 'not the same netlist'
pin = collections.defaultdict(dict); drv = {}
for n, ps in nets.items():
    for i, p in ps:
        pin[i].setdefault(p.rstrip('~'), n + '~' if p[-1] == '~' else n)
        if p in OUTP: drv[n] = i
ctl = lambda i: (pin[i].get('CLK'), pin[i].get('CE'), pin[i].get('RESET') or pin[i].get('SET') or pin[i].get('CLEAR') or pin[i].get('PRESET'))
grp = []; seen = set()
for l in open(NL):
    if l[0] == 'g':
        m = list(map(int, l.split()[2:])); grp.append(m[::2]); seen |= set(m[::2])
grp += [[i] for i, w in enumerate(want) if i not in seen and w[0] in (0, 1, 2, 3, 7, 10)]
zone = lambda s: min(s // 2, 2)
class Tile:
    __slots__ = 'lut', 'ff', 'ctl'
    def __init__(s): s.lut = 0; s.ff = 0; s.ctl = [None] * 3
tiles = collections.defaultdict(Tile)
LEFT = int(os.environ.get('LEFT', 3)); SHR = int(os.environ.get('SHR', 0));      # (columns LEFT .. SHR-1: only slots 4-7, the others are the DDR3 controller's)
ok = lambda y, x: 3 <= y <= 108 and y % 9 != 1 and LEFT <= x <= 180
def shapes(m):
    """the ways a group can lie in tiles: lists of (cell, column, slot, takes a LUT, takes a register)"""
    k = kind[m[0]]; ff = [i for i in m if kind[i][:3] == 'DFF']; core = [i for i in m if kind[i][:3] != 'DFF']
    at = {}; res = []
    if not core: return [[(ff[0], 0, s, 1, 1)] for s in range(7, -1, -1)]            # a register alone keeps the LUT of its slot free
    if kind[core[0]][:3] == 'ALU': n = pin[core[0]].get('CIN'); e = n is not None and not (n in drv and kind[drv[n]] == 'ALU'); ways = [{c: ((j + e) // 6, (j + e) % 6) for j, c in enumerate(core)}]
    elif kind[core[0]][:3] == 'RAM': ways = [{core[0]: (0, 0)}]
    elif kind[core[0]][:4] == 'MUX2':
        def tree(i, x, s, at):
            at[i] = (x, s); t = kind[i]
            if t[:4] != 'MUX2': return
            for p in ('I0', 'I1'):
                d = drv.get(pin[i].get(p))
                if d is None or d not in inm: continue
                if t == 'MUX2_LUT8': tree(d, x + (p == 'I0'), 3, at)
                elif t == 'MUX2_LUT7': tree(d, x, 5 if p == 'I0' else 1, at)
                elif t == 'MUX2_LUT6': tree(d, x, s + (1 if p == 'I0' else -1), at)
                else: tree(d, x, s + (p == 'I1'), at)
        inm = set(core); ways = []
        for s in {'5': (0, 2, 4, 6), '6': (1, 5), '7': (3,), '8': (7,)}[kind[core[0]][8]]:
            at = {}; tree(core[0], 0, s, at); assert len(at) == len(core), kind[core[0]]; ways.append(at)
    else: ways = [{core[0]: (0, s)} for s in range(8)]
    for at in ways:
        w = []
        for c, (x, s) in at.items():
            if kind[c][:3] == 'RAM': w += [(c if z == 0 else None, 0, z, 1, 0) for z in range(6)]
            else: w.append((c, x, s, 0 if kind[c][:4] == 'MUX2' else 1, 0))
        if kind[core[0]] == 'ALU': w += [(None, (len(core) + e) // 6, (len(core) + e) % 6, 1, 0)] + [(None, 0, 0, 1, 0)] * e
        for f in ff: x, s = at[drv[pin[f]['D']]]; w.append((f, x, s, 0, 1))
        res.append(w)
    return res
def fits(w, y, x):
    new = {}
    for c, dx, s, l, f in w:
        if not ok(y, x + dx) or x + dx < SHR and (s < 4 or c is not None and kind[c][:4] == 'MUX2'): return False        # (a multiplexer's slot cannot be closed to the controller, see below)
        t = tiles.get((y, x + dx))
        if t is None: t = Z
        if l and t.lut >> s & 1 or f and t.ff >> s & 1: return False
        if f:
            z = (dx, zone(s)); q = ctl(c); h = t.ctl[z[1]] or new.get(z)
            if h is not None and h != q: return False
            new[z] = q
    return True
Z = Tile(); put = {}; far = collections.Counter(); out = []
ring = sorted(((abs(a) * 1.4 + abs(b), a, b) for a in range(-40, 41) for b in range(-60, 61)))
def size(m):
    k = kind[m[0]]
    if k == 'ALU': return (0, -len(m))
    if k[:4] == 'MUX2': return ({'8': 1, '7': 2, '6': 4, '5': 5}[k[8]], 0)
    if k[:3] == 'RAM': return (3, 0)
    return (6, 0) if len(m) > 1 else (7, 0) if k[:3] == 'DFF' else (8, 0)
todo = sorted(grp, key=lambda m: size(m)); k = 0
while k < len(todo):
    m = todo[k]; k += 1; _, y, x = want[m[0]]; sh = shapes(m)
    if any(f and c is not None for w in sh[:1] for c, _, _, _, f in w) and len(m) > 1:         # registers of one group that do not go together leave it
        z = {}; bad = {c for c, dx, s, l, f in sh[0] if f and z.setdefault((dx, zone(s)), ctl(c)) != ctl(c)}
        if bad: todo += [[c] for c in bad]; m = [c for c in m if c not in bad]; sh = shapes(m)
    for d, a, b in ring:
        w = None
        if ok(y + a, x + b):
            # a slot beside registers with the same control signals first, then an empty tile half
            c = [w for w in sh if fits(w, y + a, x + b)]
            if c:
                t = tiles[y + a, x + b]
                w = min(c, key=lambda w: sum(0 if t.ctl[zone(s)] == ctl(i) else 2 if t.ctl[zone(s)] else 1 for i, dx, s, l, f in w if f) if any(q[4] for q in w) else sum(t.ctl[zone(q[2])] is None for q in w))
        if w: break
    else: out.append(m); continue
    far[int(d)] += 1
    for c, dx, s, l, f in w:
        t = tiles[y + a, x + b + dx]
        if l: t.lut |= 1 << s
        if f: t.ff |= 1 << s; t.ctl[zone(s)] = ctl(c)
        if c is not None: put[c] = (y + a, x + b + dx, s)
        if c is not None and kind[c][:3] == 'RAM': t.ff = 255
if SHR:
    # Slots 6 and 7 of a tile that is asked for as a whole (a chain's head, a LUT RAM) cannot be closed (Gowin's reader crashes, see below), and what is open takes the controller's
    # cells: 430 of its registers and 180 of its LUTs went there, up to 165 columns from the rest, and its clock came down to 28 MHz. So a LUT of ours from nearby goes in.
    whole = {put[m[0]][:2] for m in grp if m[0] in put and kind[m[0]][:3] in ('ALU', 'RAM')}; lone = collections.defaultdict(list); fill = collections.Counter()
    for m in grp:
        if len(m) == 1 and m[0] in put and kind[m[0]][:3] == 'LUT' and put[m[0]][:2] not in whole and put[m[0]][1] >= SHR: lone[put[m[0]][:2]].append(m[0])
    for y, x in sorted(whole):
        for s in (6, 7):
            t = tiles[y, x]
            if x < SHR or (t.lut | (0 if t.ff == 255 else t.ff)) >> s & 1: continue
            for d, a, b in ring:
                c = lone.get((y + a, x + b))
                if c:
                    i = c.pop(); o = put[i]; tiles[o[:2]].lut &= ~(1 << o[2]); t.lut |= 1 << s; put[i] = (y, x, s); fill[int(d)] += 1
                    break
            else: fill['left open'] += 1
    sys.stderr.write("slots beside chains and RAMs filled, by distance: %s\n" % sorted(fill.items(), key=str)[:14])
sys.stderr.write('placed %d, no room for %d groups; groups by distance %s\n' % (len(put), len(out), sorted(far.items())[:12]))
# multipliers wired to one another directly (SOA > SIA, CASO > CASI): the next one has to be the next site to the right
nxt = {}; cas = {n: i for n, ps in nets.items() for i, p in ps if p in ('SOA', 'CASO')}
for i in range(len(cells)):
    if kind[i][:4] == 'MULT':
        for p in ('SIA', 'CASI'):
            d = cas.get(pin[i].get(p))
            if d is not None: nxt[d] = i
for a in [a for a in nxt if a not in nxt.values()]:
    c = [a]
    while c[-1] in nxt: c.append(nxt[c[-1]])
    w = sorted(want[i][1:] for i in c)
    if w != [want[i][1:] for i in c] and all(q[0] == w[0][0] and q[1] - w[0][1] == 3 * j for j, q in enumerate(w)) and all(want[i][0] == 5 for i in c):
        for i, q in zip(c, w): want[i] = (5,) + q
    sys.stderr.write('multipliers in a row: %s\n' % ' '.join('%d.%d' % want[i][1:] for i in c))
real = [put[i][:2] if i in put else want[i][1:] for i in range(len(cells))]; ask = [w[1:] for w in want]
def wire(p):
    t = 0
    for ps in nets.values():
        if 2 <= len(ps) <= 1500: a = [p[i][0] for i, _ in ps]; b = [p[i][1] for i, _ in ps]; t += max(a) - min(a) + max(b) - min(b)
    return t
sys.stderr.write('wiring %d, was %d\n' % (wire(real), wire(ask)))
half = collections.Counter()
for i, (k, y, x) in enumerate(want):
    if kind[i] == 'MULT12X12': half[y, x] += 1; assert half[y, x] < 3
    if k == 4: print('INS_LOC "%s" %s;' % (name[i], site(y, (x - 2) // 3)))
    elif k in (5, 6): print('INS_LOC "%s" DSP_R%d[%d]%s;' % (name[i], y, (x - 2) // 3 - 2 * (y == 55 and x > 88), ('', '[A]', '[B]')[half[y, x] if kind[i] == 'MULT12X12' else 0]))
for m in grp:
    if any(name[i] in free for i in m): free |= {name[i] for i in m}
heads = {m[0] for m in grp if kind[m[0]] == 'ALU'}
for i, (y, x, s) in sorted(put.items(), key=lambda q: kind[q[0]][:3] not in ('ALU', 'RAM')):
    if name[i] in free: continue
    if kind[i][:3] == 'RAM' or i in heads: print('INS_LOC "%s" R%dC%d;' % (name[i], y, x))
    elif kind[i] != 'ALU': print('INS_LOC "%s" R%dC%d[%d][%s];' % (name[i], y, x, s // 2, 'AB'[s % 2]))
if SHR:
    # What the GPU leaves empty is closed to the controller, so that its cells take the left columns (and slots 0-3 of LEFT .. SHR-1); and everywhere the registers behind the
    # GPU's own LUTs are closed (-REG): Gowin put 3,851 of the controller's there, where nothing reaches them, and such a build never routes.  Where a register of the GPU is in the
    # same part of the tile its clock keeps the controller's out by itself.
    # A GROUP with GRP_LOC did the same on paper, but with one Gowin's router fails (DesRoute failed) even for the controller alone and the whole chip as its area.
    # Gowin's reader crashes when a pair or a tile with a cell of ours in it is closed, even with -REG: slot by slot it goes (20 to 30 ms a line).  In the tile that a
    # chain's head is asked for only registers are closed.
    # Two more it does not take: a slot asked for by two cells (LUT and multiplexer) crashes it when closed, and without the multiplexer's own place 5,790 LUTs of such trees
    # went elsewhere; and with -REG on a LUT RAM's tile the RAM is not placed as asked.  These stay open.
    n = collections.Counter(); chain = {put[i][:2] for i in heads if i in put and name[i] not in free}; ram = {put[i][:2] for i in put if kind[i][:3] == 'RAM' and name[i] not in free}
    own_ff = collections.defaultdict(list)
    for i in put:
        if kind[i][:3] == 'DFF': own_ff[put[i][:2]].append(i)
    mux = {put[i] for i in put if kind[i][:4] == 'MUX2'}
    inverted = {put[i] for i in put if kind[i][:3] == 'DFF' and pin[i].get('D', '').endswith('~')}      # (their slot's LUT is the inverter)
    lone = {put[i] for i in put if kind[i][:3] == 'DFF' and name[i] not in free} - {put[i] for i in put if kind[i][:3] != 'DFF'} - inverted
    def shut(w, k): n[k] += 1; print('LOC_RESERVE %s;' % w)
    for w in ('R2C[%d:182]' % SHR, 'R109C[%d:180]' % SHR, 'R[3:108]C181'): shut(w, 'edges')      # (the rim, that the GPU has no use for: 1,800 of the controller's registers went there; row 110 has the pins and must stay open)
    for y in range(3, 109):
        x = LEFT
        while y % 9 != 1 and x <= 180:
            t = tiles.get((y, x)); used = 0 if t is None else t.lut | t.ff; at = 'R%dC%d' % (y, x)
            if not used:
                e = x
                while e < 180 and ((y, e + 1) not in tiles or not (tiles[y, e + 1].lut | tiles[y, e + 1].ff)): e += 1
                if x >= SHR: shut('R%dC%s' % (y, x if e == x else '[%d:%d]' % (x, e)), 'tiles')
                x = e + 1; continue
            if (y, x) in ram:
                x += 1; continue
            for k in range(4):
                a = [used >> 2 * k + j & 1 for j in (0, 1)]; f = t.ff & (3 << 2 * k if k < 2 else 0xf0)
                if x >= SHR and (y, x) not in chain:
                    if a == [0, 0]: shut(at + '[%d]' % k, 'slots'); continue
                    if a != [1, 1]: shut(at + '[%d][%s]' % (k, 'AB'[a[0]]), 'slots')
                if x >= SHR and (y, x) not in chain:       # the LUT beside a register of ours that has none: the controller's went there (921 slots, clk_ddr 37 MHz)
                    for j in (0, 1):
                        if (y, x, 2 * k + j) in lone: shut(at + '[%d][%s]-LUT' % (k, 'AB'[j]), 'luts beside registers')
                if not f:
                    for j in (0, 1):
                        if a[j] and (y, x, 2 * k + j) in mux: n['multiplexers, left open' + (' in the shared columns' if x < SHR else '')] += 1
                        elif a[j]: shut(at + '[%d][%s]-REG' % (k, 'AB'[j]), 'registers')
            x += 1
    sys.stderr.write('closed to the controller: %s\n' % dict(n))
