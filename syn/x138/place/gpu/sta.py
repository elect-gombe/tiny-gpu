# sta.py DESIGN.pickle NETLIST.vg TR.pickle [ROUTE NAMES] : setup timing of the whole chip with Gowin's delay tables.
# without ROUTE: Gowin's own routing (in the pickle), and the result is held against its report; with ROUTE: rroute's result on the same placement
import sys, os, re, collections, pickle, time
t00 = time.time(); here = os.path.dirname(os.path.abspath(__file__)); A = sys.argv[1:]
s_ = open(here + '/tm10.py').read(); sys.argv = ['x', A[0], A[2]]; exec(s_[s_.index('import sys, os'):s_.index("\nif __name__")])
nets = D['nets']; H = db.rows; W = int(os.environ.get('W', 0)) or 141
if len(A) > 3:                                # our own routing
    N = open(A[4]).read().split(); par = {}; fan = collections.Counter(); par0 = 0
    nn_ = {}
    def nn(k):
        if k not in nn_: t = k // W; nn_[k] = glob0(t // C, t % C, N[k % W])
        return nn_[k]
    for l in open(A[3]):
        for e in l.split()[2:]: x, y = map(int, e.split('>')); t = y // W; g = nn(y); par[g] = (nn(x), t // C, t % C); fan[nn(x)] += 1
    print('our routing: wires', len(par))
par_of = collections.defaultdict(dict)        # parameters of the big blocks
txt = open(A[1]).read(); mods = {}
for m in re.finditer(r'^module\s+(\S+)\s*\((.*?)^endmodule', txt, re.S | re.M):
    b = m[2]; dp = collections.defaultdict(dict)
    for q in re.finditer(r'defparam\s+(\\?\S+)\s*\.(\w+)\s*=\s*([^;]+);', b):
        if q[2][:8] != 'INIT_RAM': dp[q[1]][q[2]] = q[3].strip('" \n')
    mods[m[1]] = (dp, re.findall(r'^\s{2}(\\?[A-Za-z_]\S*)\s+(\\?\S+)\s*\(\s*\n', b, re.M))
def walk(m, path):
    dp, inst = mods[m]
    for ty, n in inst:
        if ty in mods: walk(ty, path + '/' + n)
        elif n in dp: par_of[path + '/' + n] = dp[n]
walk('top_x138', '')
for c_ in cells:
    if 'gowin_add_SDPB_' in c_[3]: par_of[c_[2] + '/' + c_[3]] = par_of.get(c_[2] + '/' + c_[3].replace('gowin_add_SDPB_', ''), {})
sys.setrecursionlimit(10000); memo = {}
def wire(g):                                  # (root wire, rise, fall) up to the start of wire g
    st = []; cur = g
    while cur not in memo:
        if cur not in par: memo[cur] = (cur, 0., 0.); break
        st.append(cur); cur = par[cur][0]
        if len(st) > 400: memo[cur] = (None, 0., 0.); break
    while st:
        w = st.pop(); p, a, b = par[w]; r, x, y = memo[p]
        if p not in par or cls(ln(p)) in ('X0', 'X1', 'X2', 'X8', 'F', 'Q', 'OF'): n = fan.get(p, 1)
        if cls(ln(p)) in ('X0', 'X1', 'X2', 'X8', 'F', 'Q', 'OF'): x += .9 * one(p, a, b, max(n, 1), 2); y += .9 * one(p, a, b, max(n, 1), 3)
        else: x += LONG; y += LONG; longs.add(w) if cls(ln(p)) not in ('F', 'Q') else 0
        memo[w] = (r, x, y)
    return memo[g]
LW = 1.71; lwd = []; name_ = lambda i, p: (cells[i][2] + '/' + cells[i][3]).replace('\\', '').strip('/') + '/' + p; LONG = .55; longs = set()                     # one step on the long vertical lines: only a rough figure, Gowin uses them, we do not
def lut(q, hi): z = LUTT[q][hi]; return .9 * z[2], .9 * z[3]
LUTT = {'A': ((.5263, .39, .5787, .4287), (.4975, .4213, .5475, .4637)), 'B': ((.5162, .38, .5675, .4175), (.5212, .4325, .5737, .4763)), 'C': ((.4612, .3275, .5075, .36), (.415, .3825, .4563, .4213)), 'D': ((.2625, .235, .2888, .2588), (.265, .29, .2912, .3187))}
SUM = {'I0': (.7037, .568), 'I1': (.56, .474), 'I3': (.56, .474), 'CIN': (.267, .271)}; COUT = {'I0': (.503, .54), 'I1': (.49, .272), 'I3': (.49, .272), 'CIN': (.045, .045)}
# the adder: which physical input (P, Q, R) a pin takes depends on the mode; the sum differs in slot 0 and in even slots (from Gowin's delay file, all 5,266 adders)
AL = dict(P=(.7037, .568, .503, .54), Q=(.5607, .4736, .4905, .2722), R=(.7056, .5614, .5051, .5355), R0=(.4932, .4932, .5051, .5355), C1=(.267, .271, .045, .045), C0=(.2196, .2196, .045, .045))
ALF = dict(P=(.2286, .2232, .1575, .2232), Q=(.234, .2619, .2142, .1755), R=(.234, .2295, .1629, .2313), R0=(.243, .243, .1629, .2313), C1=(.1143, .1143, .018, .018), C0=(.0945, .0945, .018, .018))
def alud(i, o, t):
    md = par_of.get(cells[i][2] + '/' + cells[i][3], {}).get('ALU_MODE', '0').split("'h")[-1].split("'d")[-1]; q = {'0': 'PQR', '1': 'RQP', '2': 'RPQ', '3': 'RPQ'}.get(md, 'RPR'); sl = pos[i][2] if pos[i] else 1; k = 2 if o == 'COUT' else 0
    d = {p: t['R0' if z == 'R' and sl == 0 else z][k:k + 2] for p, z in zip(('I0', 'I1', 'I3'), q)}; d['CIN'] = t['C1' if sl % 2 else 'C0'][k:k + 2]; return d
isout = lambda p: p in OUTS or re.sub(r'\d+$', '', p) in OUTS
OUTS = {'F', 'O', 'Q', 'SUM', 'COUT', 'DO', 'DOA', 'DOB', 'DOUT', 'CASO', 'SO', 'SOA', 'SOB', 'CLKOUT0', 'CLKOUT1', 'LOCK'}
pin = collections.defaultdict(dict); drvr = {}
for n, ps in nets.items():
    for i, p in ps:
        pin[i][p] = n
        if isout(p): drvr[n] = (i, p)
# clock of a cell and when it gets there: the net delays in Gowin's report, nearest known place (same clock network assumed)
known = [(pos[nm[a[1][6].rsplit('/', 1)[0]]], a[1][1]) for p in P if 'Setup' in p['sec'] for a in (p['arr'], p['req']) if len(a) > 1 and a[0][2] == 'tCL' and nm.get(a[1][6].rsplit('/', 1)[0]) is not None]
known = [(k[0], k[1], v) for k, v in known if k]; KA = np.array(known); PLLT = 4.103; ck = {}
CR, CC_ = pickle.load(open(os.path.expanduser('~/oss/rt/clkrule.pickle'), 'rb'))
def clkrule(n, i, p, c):                      # delay of the clock tree up to pin p of cell i: rows repeat every 18, columns every 4 with an offset per region; the second clock runs two columns shifted
    r, x, _ = pos[i]; x += T_(i) in ('DPB', 'SDPB', 'SDPX9B') and p in ('CLKB', 'clkB'); col = CC_[n]
    if c == 'rf': return .9 * (CR[n][r % 18] + col[0 if x < 38 else 1 if x < 92 else 2 if x < 147 else 3, (x + 2) % 4])
    return .9 * (CR[n][r % 18] + (col[x] if x in (90, 91, 92) else col[0 if x < 38 else 1 if x < 92 else 2 if x < 146 else 3, x % 4]))
def cksdf(i, p):
    """Gowin's own clock delay to this pin, when its sdf is there"""
    s = globals().get('SDF_')
    return next((s[i, q] for q in ({'clkA': 'CLKA', 'clkB': 'CLKB', 'clk': 'CLK'}.get(p, p), 'CLK', 'CLK0', 'CLKA', 'CLKB') if (i, q) in s), None) if s else None
def clkat(i, p='CLK', c='gpu'): v = cksdf(i, p); return PLLT + (v[2] if v else clkrule('slow', i, p, c))
def clk(i, p='CLK'):
    for q in (p, 'CLK', 'CLK0', 'CLKA', 'CLKB'):
        n = pin[i].get(q)
        if n and n in drvr and cells[drvr[n][0]][1] == 'PLL': return 'rf' if drvr[n][1] == 'CLKOUT1' else 'gpu'
    return None
T_ = lambda i: cells[i][1]; stat = collections.Counter(); est = []
def conn_wires(n, i, p):
    """net delay (rise, fall) from the driver of n to pin p of cell i, extra delay in the pin's own slot, and the pin letter"""
    a, pa = drvr[n]; ta, tb = T_(a), T_(i)
    if tb == 'ALU' and p == 'CIN' and pa == 'COUT' or tb[:4] == 'MUX2' and p[0] == 'I' or p.startswith(('CASI', 'SI')): return 0., 0., '-'
    if pos[a] is None or pos[i] is None: stat['no place'] += 1; return 1., 1., '?'
    if tb[:3] == 'DFF' and p == 'D' and pos[a] == pos[i] and ta[:3] != 'DFF' and pa != 'COUT': return 0., 0., '-'
    if tb[:3] == 'DFF' and p == 'D' and ta == 'ALU' and pa == 'COUT' and tuple(outw(a, pa)[0]) == (pos[i][0] - 1, pos[i][1] - 1, f'F{pos[i][2]}'): return .219, .219, '-'
    if ta[:5] == 'RAM16' and tb[:3] == 'DFF' and p == 'D' and pos[a][:2] == pos[i][:2] and int((pa + '0')[2]) == pos[i][2]: return 0., 0., '-'
    ow = {glob0(*q) for q in outw(a, pa)}; cand = inpins(i, p); add = .219 if pa == 'COUT' else 0.
    if tb == 'ALU' and p == 'CIN':
        r, c, s = pos[i][0] - 1, pos[i][1] - 1, pos[i][2]; q = (r, c, s - 1) if s else (r, c - 1, 5); cand = [(r, c, f'D{s}'), (q[0], q[1], f'B{q[2]}')]; add += .49
    best = None
    for q in cand:
        root, x, y = wire(glob0(*q))
        if root in ow and (best is None or x < best[0]): best = (x + add, y + add, q[2])
    if best: stat['traced'] += 1; return best
    for q in cand:
        root, x, y = wire(glob0(*q))
        if root and cls(ln(root))[:2] == 'LB': stat['over the long lines (rough)'] += 1; lwd.append((name_(a, pa), name_(i, p), x)); return LW + x, LW + y, q[2]
    d = abs(pos[a][0] - pos[i][0]) + abs(pos[a][1] - pos[i][1]); stat['not traced: estimated from the distance'] += 1; est.append((ta + '.' + re.sub(r'\d+$', '#', pa) + '>' + tb + '.' + re.sub(r'\d+$', '#', p))); v = .25 + .0385 * d; return v, v, cand[0][2] if cand else '?'
SDF_ = pickle.load(open(os.environ['SDF'], 'rb')) if os.environ.get('SDF') else None
def conn(n, i, p):
    """with SDF=file (sdfcmp.py): Gowin's own value of this connection, without the empty LUT in front of a register that it counts in"""
    v = conn_wires(n, i, p); s = SDF_.get((i, p)) if SDF_ else None
    if s is None: return v
    if s[2] == 0 and v[2] != '-': stat['zero in the sdf: our own wire value'] += 1; return v         # Gowin writes 0 for some ALU inputs whose wire is real
    y = s[2] - (max(lut(v[2][0], pos[i][2] > 5)) if T_(i)[:3] == 'DFF' and p == 'D' and v[2][0] in 'ABCD' and s[2] > 0 else 0.); y = max(0., y); stat['taken from the sdf'] += 1; return y, max(0., y - max(0., v[0] - v[1])), v[2]
def regd(i, port): q = par_of.get(cells[i][2] + '/' + cells[i][3], {}); return q.get(port + '_CLK', 'BYPASS') != 'BYPASS'
SOA = pickle.load(open(os.path.expanduser('~/oss/rt/soa.pickle'), 'rb')); KEYP = ('AREG_CLK', 'BREG_CLK', 'OREG_CLK', 'PREG_CLK', 'CASI_SEL', 'A_SEL', 'C_SEL'); BLK = {}; BC = {}
for (ty_, pa_), (a_, s_u, *mh_) in pickle.load(open(os.path.expanduser('~/oss/rt/blk2.pickle'), 'rb')).items():
    k_ = (ty_, tuple(dict(pa_).get(x, '').strip('"') for x in KEYP)); d_, e_ = BLK.setdefault(k_, (collections.defaultdict(dict), {}, collections.defaultdict(dict), {}))[:2]; m_, h_ = BLK[k_][2:]
    for (x, y), v in a_.items(): d_[y][x] = max(d_[y].get(x, 0), .9 * v)              # this Gowin version's .sdf lacks the 0.9 the other one applies
    for x, v in s_u.items(): e_[x] = max(e_.get(x, -9), .9 * v)
    if mh_:
        for (x, y), v in mh_[0].items(): m_[y][x] = min(m_[y].get(x, 9), .9 * v)
        for x, v in mh_[1].items(): h_[x] = max(h_.get(x, -9), .9 * v)
M12 = pickle.load(open(os.path.expanduser('~/oss/rt/m12ab.pickle'), 'rb'))['A'] if os.path.exists(os.path.expanduser('~/oss/rt/m12ab.pickle')) else {}
def blk(i):
    if i not in BC:
        q = par_of.get(cells[i][2] + '/' + cells[i][3], {}); k = (T_(i), tuple(q.get(x, '').strip('"') for x in KEYP)); a, s, a2, s2 = BLK.get(k, ({}, {}, {}, {}))
        if k not in BLK: stat['DSP kind not in the table'] += 1
        BC[i] = ({y: list(v.items()) for y, v in a.items()}, s, {y: list(v.items()) for y, v in a2.items()}, s2)
    return BC[i]
def arcs(i, o):
    """(input pin, rise, fall) of the cell arcs into output o; or a launch by the clock"""
    t = T_(i); P_ = pin[i]
    if t[:3] == 'DFF': return [('clk', .344, .331)]
    if t[:3] == 'LUT': return [(p, None, None) for p in P_ if p[0] == 'I']
    if t == 'ALU': z = alud(i, o, AL); return [(p, *z[p]) for p in P_ if p in z]
    if t[:4] == 'MUX2': d = .195 if t[-1] == '5' else .091; return [(p, *((.227, .233) if p == 'S0' else (d, d))) for p in P_ if p in ('I0', 'I1', 'S0')]
    if t[:5] == 'RAM16': b = [(p, None, None) for p in P_ if p.startswith(('RAD', 'AD'))]; return b
    if t in ('DPB', 'SDPB', 'SDPX9B'):
        q = par_of.get(cells[i][2] + '/' + cells[i][3], {}); r = q.get('READ_MODE0' if o[:3] == 'DOA' else 'READ_MODE1' if t == 'DPB' else 'READ_MODE', '0')[-1] == '1'
        return [('clkA', .332, .332) if r else ('clkA', 2.004, 2.003)] if o[:3] == 'DOA' else [('clkB', .278, .278) if r else ('clkB', 1.816, 1.816)]
    if t[:4] == 'MULT':
        if o[:3] == 'SOA':
            b = int(o[3:] or 0); q = par_of.get(cells[i][2] + '/' + cells[i][3], {}); x = 'SIA' if q.get('A_SEL', '0')[-1] == '1' else 'A'
            if regd(i, 'AREG'): return [('clk', float(os.environ['SOAC']), float(os.environ['SOAC']))] if os.environ.get('SOAC') else []          # Gowin's report does not count register -> SOA
            v = SOA.get((x, b, 'SOA', b)) or SOA.get(('SIA', b, 'SOA', b), .6); return [(f'{x}{b}', v, v)] if f'{x}{b}' in P_ else []
        a = blk(i)[0].get(o)
        if a is None: stat['DSP output not in the table ' + t + ' ' + re.sub(r'\d+$', '', o)] += 1; return [(p, .4, .4) for p in P_ if re.match(r'(A|SIA)\d*$', p)] if o[:3] == 'SOA' else [('clk', 2.0, 2.0)] if any(regd(i, x + 'REG') for x in 'ABP') else [(p, 3., 3.) for p in P_ if re.match(r'(A|B|C)\d*$', p)]
        if t == 'MULT12X12' and pos[i] and pos[i][2] % 2 == 0: a = [(p, M12.get((p, o), (v, v))[1]) for p, v in a]          # half A of the block is much faster than half B
        return [('clk' if p in ('CLK', 'CLK0') else p, v, v) for p, v in a if p in ('CLK', 'CLK0') or p in P_]
    return []
def need(i, p):
    """setup time (rise, fall) of an endpoint pin, or None"""
    t = T_(i); k = re.sub(r'\d+$', '', p)
    if t[:3] == 'DFF': return {'D': (.057, .052), 'CE': (.28, .287), 'RESET': (.335, .4275), 'SET': (.335, .4275)}.get(p)
    if t[:5] == 'RAM16': return (0., 0.) if k in ('WRE', 'DI', 'WAD') or t == 'RAM16S4' and k == 'AD' else None
    if t in ('DPB', 'SDPB', 'SDPX9B'): v = {'ADA': -.071, 'DIA': -.071, 'DI': -.071, 'ADB': -.065, 'DIB': -.065, 'CEA': .075, 'CEB': .082, 'WREA': .009, 'WREB': .005, 'OCE': .044, 'OCEA': .037, 'OCEB': .044, 'RESETA': .072, 'RESETB': .0945, 'RESET': .0945, 'BLKSEL': .075, 'BLKSELA': .075, 'BLKSELB': .075}.get(k); return None if v is None else (v, v)
    if t[:4] == 'MULT':
        v = blk(i)[1].get(p); return None if v is None else (v, v)
    return None
ARR = {}; FROM = {}; CK = {}
def launch(i, which):
    c = clk(i, {'clkA': 'CLKA', 'clkB': 'CLKB'}.get(which, 'CLK')); return c, (clkat(i, which, c) if c and pos[i] else None)
cc = {}
def order():                                  # nets in the order in which they can be worked out
    dep = {}; rev = collections.defaultdict(list); q = []
    for n, (i, o) in drvr.items():
        b = [pin[i][p] for p, *_ in arcs(i, o) if p[:3] != 'clk' and pin[i][p] in drvr]; dep[n] = len(b); [rev[m].append(n) for m in b]
        if not b: q.append(n)
    k = 0
    while k < len(q):
        for m in rev[q[k]]:
            dep[m] -= 1
            if not dep[m]: q.append(m)
        k += 1
    left = [n for n in dep if dep[n] > 0]; print('nets', len(dep), 'in a loop', len(left)); return q
NEG = -1e9
def reach(n, i, p):                            # arrival (per launching clock) at an input pin
    if (i, p) not in cc: cc[i, p] = conn(n, i, p)
    x, y, w = cc[i, p]; return {c: (v[0] + x, v[1] + y) for c, v in ARR.get(n, {}).items()}, w
for n in order():
    i, o = drvr[n]; res = {}; fr = {}
    for p, x, y in arcs(i, o):
        if p[:3] == 'clk':
            c, at = launch(i, p)
            if c: res[c] = (max(res.get(c, (NEG, NEG))[0], at + x), max(res.get(c, (NEG, NEG))[1], at + y)); fr[c] = None if fr.get(c) is None else fr[c]
            continue
        a, w = reach(pin[i][p], i, p) if pin[i][p] in drvr else ({}, '-')
        if x is None: q = w[0] if w and w[0] in 'ABCD' else 'A'; hi = pos[i] is not None and pos[i][2] > 5; x, y = lut(q, hi)
        for c, (u, v) in a.items():
            m = max(u, v); old = res.get(c, (NEG, NEG)); new = (max(old[0], m + x), max(old[1], m + y))
            if max(new) > max(old): fr[c] = p
            res[c] = new
    if res: ARR[n] = res; FROM[n] = fr
ends = []
for i, ps in pin.items():
    for p, n in ps.items():
        q = None if isout(p) or n not in drvr else need(i, p)
        if q is None: continue
        ckp = 'CLKA' if re.match(r'(ADA|DIA|CEA|WREA|OCEA|RESETA|BLKSELA|DI)\d*$', p) and 'CLKA' in ps else 'CLKB' if 'CLKB' in ps else 'CLK'; c2 = clk(i, ckp)
        if not c2 or pos[i] is None: continue
        a, w = reach(n, i, p); at = clkat(i, ckp, c2); s = q
        if T_(i)[:3] == 'DFF' and p == 'D':
            d = drvr[n][0]
            if w[0] in 'ABCD': k = lut(w[0], pos[i][2] > 5); s = (q[0] + max(k), q[1] + max(k))
            elif w[:3] == 'SEL': s = (.205, .262)
            elif T_(d)[:4] == 'MUX2': s = (-.009, -.011)
        for c, (u, v) in a.items():
            rel = 10. if c == c2 == 'rf' else 20. if c == c2 else 19.965; ends.append((rel + at - max(u + s[0], v + s[1]), c, c2, i, p, n))
if os.environ.get('DBG'):
    i = next(k for k, c in enumerate(cells) if (c[2] + '/' + c[3]).endswith('wc[7].e[1].v_0_s')); print('DSP', pos[i], [(p, ARR.get(pin[i][p]), cc.get((i, p))) for p in ('C2', 'C5', 'SIA3', 'SIA0')], arcs(i, 'DOUT21')[:9], ARR.get(pin[i]['DOUT21']), drvr.get(pin[i]['DOUT21']))
    j = drvr[pin[i]['C2']]; print(cells[j[0]], j, clk(j[0]), pin[j[0]], arcs(*j))
ends.sort(key=lambda e: e[0]); name = lambda i, p: (cells[i][2] + '/' + cells[i][3]).replace('\\', '').strip('/') + '/' + p
print('connections', dict(stat), '| estimated:', collections.Counter(est).most_common(5)); print('endpoints', len(ends), '%.0f s' % (time.time() - t00))
for a, b, per in (('gpu', 'gpu', 20.), ('rf', 'rf', 10.), ('gpu', 'rf', 20.), ('rf', 'gpu', 20.)):
    v = [e for e in ends if e[1] == a and e[2] == b]
    if v: print('%s to %s: endpoints %d, worst slack %.3f ns -> %.3f MHz, below zero %d, below 1 ns %d' % (a, b, len(v), v[0][0], 1000 / (per - v[0][0]), sum(e[0] < 0 for e in v), sum(e[0] < 1 for e in v)))
def trace(e):
    sl, c, c2, i, p, n = e; out = []
    while n:
        x, y, w = cc[i, p]; d, o = drvr[n]; out.append((T_(d) + '.' + o, pos[d], 'net %.3f' % max(x, y), 'to ' + T_(i) + '.' + p, pos[i], round(max(ARR[n][c]), 3))); f = FROM[n].get(c)
        if not f: out.append(('from', name(d, o))); break
        i, p, n = d, f, pin[d][f]
    return out[::-1]
for c, c2 in (('gpu', 'gpu'), ('rf', 'rf')):
    seen = set()
    for e in ends:
        if e[1] == c and e[2] == c2:
            q = trace(e); k = (q[0][1].split('[')[0][:70], re.sub(r'\d+', '#', name(e[3], e[4])))
            if k in seen: continue
            seen.add(k); print('%.3f %s -> %s | logic %d, nets %.2f' % (e[0], q[0][1], name(e[3], e[4]), len(q) - 2, sum(float(z[2][4:]) for z in q[1:])))
            if len(seen) == 1: [print('    ', z) for z in q[1:]]
            if len(seen) > 5: break
if os.environ.get('CRITOUT'):                 # slack of every connection, turned into 0..1 for the router
    REQ = {}; con = {}; ends_ = collections.defaultdict(lambda: 1e9)
    for sl, c, c2, i, p, n in ends: ends_[i, p, c] = min(ends_[i, p, c], sl)
    byin = collections.defaultdict(list)
    for n, (i, o) in drvr.items():
        for p, x, y in arcs(i, o):
            if p[:3] != 'clk': byin[i, p].append((n, x, y))
    sinks = collections.defaultdict(list); [sinks[n].append((i, p)) for i, ps in pin.items() for p, n in ps.items() if n in drvr and not isout(p)]
    for n in reversed(order()):
        for c, arr in ARR.get(n, {}).items():
            best = 1e9; am = max(arr)
            for i, p in sinks[n]:
                if (i, p) not in cc: continue
                nx, ny, w = cc[i, p]; s1 = ends_.get((i, p, c), 1e9)       # slack through this pin
                for m, x, y in byin.get((i, p), ()):
                    if (m, c) not in REQ: continue
                    if x is None: x, y = lut(w[0] if w and w[0] in 'ABCD' else 'A', pos[i][2] > 5 if pos[i] else False)
                    s1 = min(s1, REQ[m, c] - am - max(nx, ny) - max(x, y))
                if s1 < 1e8: con[n, i, p] = min(con.get((n, i, p), 1e9), s1); best = min(best, s1)
            if best < 1e8: REQ[n, c] = am + best
    Ni = {w: k for k, w in enumerate(open(os.environ['NAMES']).read().split()[:W])}; k = 0; lo = min(0., min(con.values())); top_ = float(os.environ.get('TOPSLACK', 6))
    with open(os.environ['CRITOUT'], 'w') as f:
        for (n, i, p), s1 in con.items():
            if s1 > top_ - .3: continue
            a, pa = drvr[n]; o = outw(a, pa); q = inpins(i, p)
            if not o or not q or pos[a] is None: continue
            w = cc[i, p][2]; q = [z for z in q if z[2] == w] or q[:1]; v = ((top_ - s1) / (top_ - lo)) ** 1.5 * .95; k += 1
            f.write('%d %d %.3f\n' % ((o[0][0] * C + o[0][1]) * W + Ni[o[0][2]], (q[0][0] * C + q[0][1]) * W + Ni[q[0][2]], v))
    if os.environ.get('FBOUT'): pickle.dump({(i, p): (max(cc[i, p][:2]), s1) for (n, i, p), s1 in con.items()}, open(os.environ['FBOUT'], 'wb'))
    v = sorted(con.values()); print('connections with a slack', len(v), 'urgencies written', k, 'below zero', sum(z < 0 for z in v), 'below 1', sum(z < 1 for z in v))
byend = {(name(e[3], e[4]), e[1]): e[0] for e in reversed(ends)}
if len(A) <= 3:
    # element by element against the paths of the report
    eN = collections.defaultdict(list); eC = collections.defaultdict(list); idx_ = {(c[2] + '/' + c[3]).replace('\\', '').strip('/'): i for i, c in enumerate(cells)}; fx = lambda q: re.sub(r'\[(\d+)\]$', r'\1', q)
    for p in P:
        if 'Setup' not in p['sec']: continue
        q = p['arr']
        for k in range(1, len(q)):
            x, y = fx(q[k - 1][6]).rsplit('/', 1), fx(q[k][6]).rsplit('/', 1); i, j = idx_.get(x[0]), idx_.get(y[0])
            if i is None or j is None: continue
            if q[k][2] == 'tNET' and (j, y[1]) in cc:
                u, v, w = cc[j, y[1]]; a, pa = drvr[pin[j][y[1]]]; how = 'direct' if w == '-' else 'traced' if any(wire(glob0(*g))[0] in {glob0(*h) for h in outw(a, pa)} for g in inpins(j, y[1])) else 'not traced'
                eN[how, T_(a) + '.' + re.sub(r'\d+$', '#', pa) + '>' + T_(j) + '.' + re.sub(r'\d+$', '#', y[1])].append((round(min(abs(u - q[k][1]), abs(v - q[k][1])), 4), q[k][1], x, y))
            elif i == j and q[k][2] in ('tINS', 'tC2Q'):
                z = [m for m in arcs(i, y[1]) if m[0] == x[1] or m[0][:3] == 'clk' and x[1][:3] == 'CLK']
                if z:
                    u, v = z[0][1:]
                    if u is None: w = cc.get((i, x[1]), (0, 0, 'A'))[2]; u, v = lut(w[0] if w[0] in 'ABCD' else 'A', pos[i][2] > 5)
                    eC[T_(i), re.sub(r'\d+$', '#', x[1]), re.sub(r'\d+$', '#', y[1])].append((round(min(abs(u - q[k][1]), abs(v - q[k][1])), 4), q[k][1], round(u, 4), round(v, 4), x[0][-40:], pos[i]))
    for nme, g in (('nets', eN), ('cells', eC)):
        v = sorted(g.items(), key=lambda e: -max(z[0] for z in e[1])); print('report,', nme, ': elements', sum(len(z) for z in g.values()), 'within 2 ps %.3f' % (sum(q[0] < .0025 for z in g.values() for q in z) / max(1, sum(len(z) for z in g.values()))))
        for k, z in v[:9]: print('   ', *k, 'n', len(z), 'off by more than 2 ps', sum(q[0] >= .0025 for q in z), 'worst', max(z)[:6])
    z = []
    for p in P:
        if 'Setup' in p['sec']:
            k = re.sub(r'\[(\d+)\]$', r'\1', p['arr'][-1][6]); c = {'clk_gpu': 'gpu', 'clk_rf': 'rf'}[p['Launch']]
            if (k, c) in byend: z.append((byend[k, c] - p['slack'], p['slack'], k))
            else: stat['report endpoint not found'] += 1
    lk = {(q[k-1][6], q[k][6]): q[k][1] for p in P if 'Setup' in p['sec'] for q in (p['arr'],) for k in range(1, len(q)) if q[k][2] == 'tNET'}; print('long lines: Gowin minus our part after them', sorted(round(lk[a, b] - x, 3) for a, b, x in lwd if (a, b) in lk))
    v = np.array([a for a, *_ in z]); print('against the report: endpoints', len(z), 'our slack minus Gowin\'s: mean %.3f rms %.3f worst %.3f' % (v.mean(), np.sqrt((v ** 2).mean()), v[np.argmax(abs(v))]), 'within 20 ps %.2f' % (abs(v) < .02).mean(), dict(stat)); [print('   ', *q) for q in sorted(z, key=lambda e: -abs(e[0]))[:8]]
    rep = {re.sub(r'\[(\d+)\]$', r'\1', p['arr'][-1][6]) for p in P if 'Setup' in p['sec']}; mx = max(p['slack'] for p in P if p['sec'].startswith('3.3.1.1')); print('gpu endpoints we put below the report\'s 100th (%.3f) that the report does not list:' % mx, sum(e[1] == e[2] == 'gpu' and e[0] < mx - .03 and name(e[3], e[4]) not in rep for e in ends))
# ---- hold: the same connections with the fast corner, shortest way first
if os.environ.get('HOLD', '1') == '1':
    FA = pickle.load(open(os.path.expanduser('~/oss/rt/fast.pickle'), 'rb')); XWF = dict(FA['xwire'])
    for k in list(XWF):
        if ('_VBUF_' in k or '_HBUF_' in k) and not k.endswith('DERATE'): XWF[k] = tuple(a + b for a, b in zip(FA['xwire'][k], FA['xwire'][k[:2]]))
    G = dict(globals()); G['XW'], G['XF'] = XWF, FA['xfanout']; body = src[src.index('def ratio'):src.index("if __name__ == '__main__':")]; b2 = body.replace('k = 1.1 ', 'k = 1.0 ').replace("ratio(base, n, e) * n - cut", "ratio(base, n, e) * n - min(cut, XW['X8'][e])"); assert b2.count('min(cut') == 1 and 'k = 1.0 ' in b2; exec(b2, G); onef = G['one']; mf = {}
    def wiref(g):
        st = []; cur = g
        while cur not in mf:
            if cur not in par or len(st) > 400: mf[cur] = (cur, 0., 0.); break
            st.append(cur); cur = par[cur][0]
        while st:
            w = st.pop(); p, a, b = par[w]; r, x, y = mf[p]; ok = cls(ln(p)) in ('X0', 'X1', 'X2', 'X8', 'F', 'Q', 'OF'); n = max(fan.get(p, 1), 1)
            mf[w] = (r, x + (.9 * onef(p, a, b, n, 0) if ok else .2), y + (.9 * onef(p, a, b, n, 1) if ok else .2))
        return mf[g]
    LF = {q: tuple(.9 * z for z in FA['lut'][q.lower() + '_f']) for q in 'ABCD'}; LFH = {'A': (.243, .243), 'B': (.234, .234), 'C': (.178, .178), 'D': (.133, .133)}
    lutf = lambda q, hi: (LFH if hi else LF)[q]
    SUMF = {'I0': (.2286, .2232), 'I1': (.234, .2295), 'I3': (.234, .2295), 'CIN': (.0945, .0945)}; COUTF = {'I0': (.1575, .2232), 'I1': (.2142, .1755), 'I3': (.1629, .2313), 'CIN': (.018, .018)}; ccf = {}
    def connf(n, i, p):
        """fast (rise, fall, pin letter) of a connection, by the way the slow pass found"""
        x, y, w = cc[i, p]; a, pa = drvr[n]
        if w == '-': return (x * .43, y * .43, w)
        if SDF_ and (i, p) in SDF_ and SDF_[i, p][2] > 0:
            s = SDF_.get((i, p)); lf_ = min(lutf(w[0], pos[i][2] > 5)) if T_(i)[:3] == 'DFF' and p == 'D' and w[0] in 'ABCD' and s[2] > 0 else 0.; return max(0., s[0] - lf_), max(0., s[0] - lf_), w
        ow = {glob0(*q) for q in outw(a, pa)}; add = .0945 if pa == 'COUT' else 0.
        for q in inpins(i, p):
            if q[2] != w: continue
            root, u, v = wiref(glob0(*q))
            if root in ow: return u + add, v + add, w
        return x * .4, y * .4, w                    # not traced: a share of the slow estimate
    def clkf(i, p='CLK', c='gpu'): v = cksdf(i, p); return 2.080 + (v[0] if v else clkrule('fast', i, p, c))
    def arcf(i, o):
        t = T_(i); P_ = pin[i]
        if t[:3] == 'DFF': return [('clk', .1296, .1269)]
        if t[:3] == 'LUT': return [(p, None, None) for p in P_ if p[0] == 'I']
        if t == 'ALU': z = alud(i, o, ALF); return [(p, *z[p]) for p in P_ if p in z]
        if t[:4] == 'MUX2': d = .083 if t[-1] == '5' else .027; return [(p, *((.091, .0955) if p == 'S0' else (d, d))) for p in P_ if p in ('I0', 'I1', 'S0')]
        if t[:5] == 'RAM16': return [(p, None, None) for p in P_ if p.startswith(('RAD', 'AD'))]
        if t in ('DPB', 'SDPB', 'SDPX9B'):
            q = par_of.get(cells[i][2] + '/' + cells[i][3], {}); r = q.get('READ_MODE0' if o[:3] == 'DOA' else 'READ_MODE1' if t == 'DPB' else 'READ_MODE', '0')[-1] == '1'
            return [('clkA', *((.1017, .0981) if r else (.5184, .5373)))] if o[:3] == 'DOA' else [('clkB', *((.0864, .081) if r else (.4779, .4932)))]
        if t[:4] == 'MULT':
            if o[:3] == 'SOA': return [(p, .27, .27) for p, x, y in arcs(i, o)]
            if t == 'MULT12X12' and pos[i] and pos[i][2] % 2 == 0: return [(p, *(M12.get((p, o), (v, v))[0],) * 2) for p, v in blk(i)[2].get(o, ()) if p in P_]
            return [('clk' if p in ('CLK', 'CLK0') else p, v, v) for p, v in blk(i)[2].get(o, ()) if p in ('CLK', 'CLK0') or p in P_]
        return []
    def holdt(i, p):
        t = T_(i); k = re.sub(r'\d+$', '', p)
        if t[:3] == 'DFF': return {'D': (.0117, .0225), 'CE': (-.0621, -.0558), 'RESET': (-.0846, -.099), 'SET': (-.0846, -.099)}.get(p)
        if t[:5] == 'RAM16': return (.045, .045) if k in ('WRE', 'DI', 'WAD') or t == 'RAM16S4' and k == 'AD' else None
        if t in ('DPB', 'SDPB', 'SDPX9B'): v = {'ADA': .0333, 'DIA': .0333, 'DI': .0333, 'ADB': .0315, 'DIB': .0315, 'CEA': -.0135, 'CEB': -.0153, 'WREA': .009, 'WREB': .009, 'OCE': -.0027, 'OCEA': 0., 'OCEB': -.0027, 'RESETA': -.0099, 'RESETB': -.0153, 'RESET': -.0153, 'BLKSEL': -.0135, 'BLKSELA': -.0135, 'BLKSELB': -.0135}.get(k); return None if v is None else (v, v)
        if t[:4] == 'MULT': v = blk(i)[3].get(p); return None if v is None else (v, v)
    AF = {}; FF = {}
    def reachf(n, i, p):
        if (i, p) not in cc: cc[i, p] = conn(n, i, p)
        if (i, p) not in ccf: ccf[i, p] = connf(n, i, p)
        x, y, w = ccf[i, p]; return {c: (v[0] + x, v[1] + y) for c, v in AF.get(n, {}).items()}, w
    for n in order():
        i, o = drvr[n]; res = {}; fr = {}
        for p, x, y in arcf(i, o):
            if p[:3] == 'clk':
                c = clk(i, {'clkA': 'CLKA', 'clkB': 'CLKB'}.get(p, 'CLK'))
                if c and pos[i]: at = clkf(i, p, c); res[c] = (at + x, at + y); fr[c] = None
                continue
            a, w = reachf(pin[i][p], i, p) if pin[i][p] in drvr else ({}, '-')
            if x is None: x, y = lutf(w[0] if w and w[0] in 'ABCD' else 'D', pos[i] is not None and pos[i][2] > 5)
            for c, (u, v) in a.items():
                m = min(u, v); old = res.get(c, (1e9, 1e9)); new = (min(old[0], m + x), min(old[1], m + y))
                if min(new) < min(old): fr[c] = p
                res[c] = new
        if res: AF[n] = res; FF[n] = fr
    he = []
    for i, ps in pin.items():
        for p, n in ps.items():
            q = None if isout(p) or n not in drvr else holdt(i, p)
            if q is None or pos[i] is None: continue
            ckp = 'CLKA' if re.match(r'(ADA|DIA|CEA|WREA|OCEA|RESETA|BLKSELA|DI)\d*$', p) and 'CLKA' in ps else 'CLKB' if 'CLKB' in ps else 'CLK'; c2 = clk(i, ckp)
            if not c2: continue
            a, w = reachf(n, i, p); at = clkf(i, ckp, c2); s = q
            if T_(i)[:3] == 'DFF' and p == 'D':
                d = drvr[n][0]
                if w[0] in 'ABCD': k = lutf(w[0], pos[i][2] > 5); s = (q[0] - min(k), q[1] - min(k))
                elif w[:3] == 'SEL': s = (-.048, -.061)
                elif T_(d)[:4] == 'MUX2': s = (.0117, .0225)
            for c, (u, v) in a.items(): he.append((min(u - s[0], v - s[1]) - at - (0. if c == c2 else .035), c, c2, i, p, n))
    he.sort(key=lambda e: e[0])
    for a, b in (('gpu', 'gpu'), ('rf', 'rf'), ('gpu', 'rf'), ('rf', 'gpu')):
        v = [e for e in he if e[1] == a and e[2] == b]
        if v: print('hold %s to %s: endpoints %d, worst slack %.3f ns, below zero %d | %s -> %s' % (a, b, len(v), v[0][0], sum(e[0] < 0 for e in v), name(*drvr[v[0][5]]), name(v[0][3], v[0][4])))
    if len(A) <= 3:
        hb = {}
        for e in reversed(he): hb[name(e[3], e[4]), e[1]] = e
        z = []
        for p in P:
            if p['arr'][0][1] < 3:
                k = (re.sub(r'\[(\d+)\]$', r'\1', p['arr'][-1][6]), {'clk_gpu': 'gpu', 'clk_rf': 'rf'}[p['Launch']])
                if k in hb: z.append((hb[k][0] - p['slack'], p['slack'], k[0]))
        v = np.array([q[0] for q in z]); print('hold against the report: endpoints %d, ours minus Gowin\'s: mean %.4f rms %.4f worst %.4f' % (len(v), v.mean(), np.sqrt((v ** 2).mean()), v[np.argmax(abs(v))])); [print('   ', *q) for q in sorted(z, key=lambda e: -abs(e[0]))[:5]]
        rep = {k for _, _, k in z}; top = max(p['slack'] for p in P if 'Hold' in p['sec']); w = [e for e in he if e[1] == e[2] == 'gpu' and e[0] < top - .002 and name(e[3], e[4]) not in rep]; print('hold endpoints we put below the report\'s last (%.3f) that it does not list: %d' % (top, len(w))); [print('   ', round(e[0], 4), name(e[3], e[4]), T_(drvr[e[5]][0]), drvr[e[5]][1], ccf[e[3], e[4]]) for e in w[:8]]
    # clocks: pulse width, registers without a clock, unregistered crossings
    late = {}; early = {}
    for i in range(len(cells)):
        c = clk(i) if pin.get(i) and any(q.startswith('CLK') for q in pin[i]) and T_(i) != 'PLL' and pos[i] else None
        if c: s1 = clkat(i, 'CLK', c); s2 = 2.080 + .613 + .2744 * (s1 - PLLT); per = 10. if c == 'rf' else 20.; w = per / 2 + s2 - s1 - .9; late.setdefault(c, []).append((w, i))
    for c, v in late.items(): v.sort(); print('clock %s: clocked cells %d, smallest pulse-width slack %.3f ns (needs 0.900) at %s' % (c, len(v), v[0][0], name(v[0][1], '')))
    for c, v in late.items():                 # Gowin's report only lists block RAMs here
        q = [z for z in v if T_(z[1]) in ('DPB', 'SDPB', 'SDPX9B')]
        if q: print('clock %s: block RAMs only: smallest pulse-width slack %.3f ns at %s' % (c, q[0][0], name(q[0][1], '')))
    no = [i for i in pin if T_(i)[:3] == 'DFF' and not clk(i)] + [i for i in pin if T_(i) in ('DPB', 'SDPB', 'SDPX9B') and not clk(i, 'CLKA')]; cr = collections.Counter((e[1], e[2]) for e in ends if e[1] != e[2]); asy = [i for i in pin if T_(i)[:3] == 'DFF' and any(q in pin[i] for q in ('CLEAR', 'PRESET'))]
    print('clocked cells without a known clock: %d, clock crossings checked: %s, registers with asynchronous reset (recovery/removal): %d, %.0f s' % (len(no), dict(cr), len(asy), time.time() - t00))