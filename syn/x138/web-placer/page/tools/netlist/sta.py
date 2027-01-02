"""sta.py NETLIST.vg NL PL [ARCS [GAIN]]: how fast can a placement be? Every wire is taken to need 0.3 ns + 0.053 ns a tile (what Gowin's router
gave the critical nets of the routed 8 thread build), cells what its reports say. Prints the slack at 50 MHz (clk_rf 100) by pairs of units.
ARCS: "w i j weight" for every wire from i to j on a path that is late or nearly so, for anneal.cpp (WT=); GAIN: the greatest weight.
TG=FILE (environment): writes the timing graph for anneal.cpp, that then looks after the late paths by itself."""
import collections, os, re, sys
SWAP = int(os.environ.get('SWAP', 0))         # rf_2x with SWAP: half a cycle between the clocks both ways
here = os.path.dirname(os.path.abspath(__file__)); src = open(os.path.join(here, 'export.py')).read()
VG, NL, PL = sys.argv[1:4]; arcs = sys.argv[4] if len(sys.argv) > 4 else None; gain = float(sys.argv[5]) if len(sys.argv) > 5 else 6
sys.argv = ['export.py', VG, '-', '']; g = {'CELLMOD': []}; src = re.sub(r'cells\.append\(', 'CELLMOD.append(M_); cells.append(', re.sub(r'(?m)^def go\(m,path,pmap\):', 'def go(m,path,pmap,M_=None):\n    M_ = m', src))   # (CELLMOD: the module that every cell stands in)
exec(src[:src.index('\npos=[None]*len(cells)')], g); cells, nets, OUTP = g['cells'], g['nets'], g['OUTP']
pl = [tuple(map(int, l.split()))[1:] for l in open(PL)]; N = len(cells); assert len(pl) == N
kind = [c[1] for c in cells]; name = [(c[2] + '/' + c[3]).replace('\\', '').strip('/') for c in cells]
par = collections.defaultdict(dict)                         # registers inside the multipliers and block RAMs: by instance name
for b in re.finditer(r'(?ms)^module\s+(\S+)\s*\(.*?^endmodule', open(VG).read()):   # by module and instance: f110's multipliers are all called m, and one of them has registers
    for m in re.finditer(r'defparam\s+(\\\S+\s+|[^.\s\\]+)\.(\w+)=([^;]+);', b[0]):
        if m[2][-4:] == '_CLK' or m[2][:9] == 'READ_MODE': par[b[1], m[1].replace('\\', '').strip()].setdefault(m[2], set()).add(m[3].strip('"'))
pin = collections.defaultdict(list); drv = {}
for n, ps in nets.items():
    for i, p in ps:
        pin[i].append((p, n))
        if p in OUTP: drv[n] = i
for n, ps in nets.items():                                  # (the reader gives the CPU's pins no direction: a net that nothing else drives is driven by the CPU)
    if n not in drv:
        for i, p in ps:
            if kind[i] == 'AE350_SOC': drv[n] = i
clk2 = set()
for n, ps in nets.items():
    if 'clk2x' in n or n == '/clk_x1i': clk2 |= {i for i, p in ps if p.startswith('CLK')}
# (a block RAM written on clk_rf and read on clk_gpu counts as clk_gpu's: what it is written with comes from registers on clk_rf, so half a cycle is asked for there anyway)
for n, ps in nets.items():
    if 'clk2x' not in n and n != '/clk_x1i': clk2 -= {i for i, p in ps if p == 'CLKB'}
# double-pumped memories. eqb (written on clk_rf from registers on clk_gpu, read on clk_gpu): what goes into its write port and its registers has half a cycle;
# its own registers count as clk_gpu's, so that this is asked for once. cmb (both ports on clk_rf): the read address has the whole cycle, but not from rbq.
EQ = {i for i in range(N) if '/eqb.m/' in name[i]}; EQF = {i for i in EQ if i in clk2 and kind[i][:3] == 'DFF'}; EQB = {i for i in EQ if kind[i][:3] == 'SDP'}; clk2 -= EQF
_t = [n for i in EQB for p, n in pin[i] if p.rstrip('~').split('[')[0] in ('DI', 'ADA', 'CEA')]; _s = set()      # what reaches the write port, through LUTs too
while _t:
    _n = _t.pop(); _d = drv.get(_n)
    if _d is None or _d in _s: continue
    _s.add(_d)
    if kind[_d][:3] == 'LUT' or kind[_d][:4] == 'MUX2': _t += [n for p, n in pin[_d] if p not in OUTP]
clk2 -= {i for i in _s if kind[i][:3] == 'DFF'}
CMB = {i for i in clk2 if '/cmb[' in name[i] and kind[i][:3] == 'SDP'}; RBQ = {i for i in clk2 if '/cmb[' in name[i] and '.rbq' in name[i]}
def more(i, p):
    q = p.rstrip('~').split('[')[0]
    if i in EQF: return 10.0
    if i in EQB: return 10.0 if q in ('DI', 'ADA', 'CEA') else 0.0
    if CMB and RBQ: return -10.0 if i in CMB and q == 'ADB' or i in RBQ else 0.0
    return 0.0
base = lambda p: re.sub(r'\d+$', '', p.split('[')[0]) if p[:2] in ('DO', 'DI', 'AD') else p.split('[')[0]
def mreg(i, what):
    v = par.get((g['CELLMOD'][i], cells[i][3].replace('\\', '').strip()), {}).get(what, {'BYPASS'}); return 'BYPASS' not in v
# launch delay (a clocked output) or None; and for an input: (delay to the output or None, set-up)
def out(i):
    k = kind[i]
    if k[:3] == 'DFF': return 10.344 if i in RBQ else .344
    if k[:3] in ('DPB', 'SDP', 'DPX', 'pRO', 'SP'): return 2.0
    if k == 'AE350_SOC': return 1.6                         # the chip's CPU: its bus pins (Gowin's reports: 1.26 to 1.62)
    if k[:4] == 'MULT': return .6 if mreg(i, 'OREG_CLK') else 1.8 if mreg(i, 'PREG_CLK') else 3.2 if mreg(i, 'AREG_CLK') and mreg(i, 'BREG_CLK') else None
    return None
def inp(i, p):
    k = kind[i]
    if k[:3] == 'LUT': return .50, None
    if k == 'ALU': return (.045 if p == 'CIN' else .5), None
    if k[:4] == 'MUX2': return .15, None
    if k[:5] == 'RAM16': return (.5, None) if p[:3] in ('RAD', 'AD[') or p == 'AD' else (None, .1)
    if k[:3] == 'DFF': return None, 0.05
    if k == 'MULTADDALU12X12' and p[:2] in ('A0', 'A1', 'B0', 'B1') and mreg(i, p[:2] + 'REG_CLK'): return None, .6          # (its registers go by other names; .608 in Gowin's report)
    if k[:4] == 'MULT':
        r = {'A': 'AREG_CLK', 'B': 'BREG_CLK', 'S': 'AREG_CLK', 'D': 'DREG_CLK', 'C': 'C_IREG_CLK'}.get(p[0])
        if r and mreg(i, r) or p[:2] in ('CE', 'RE', 'CL'): return None, .1
        if mreg(i, 'PREG_CLK') and p[0] != 'C': return None, 1.5
        if mreg(i, 'OREG_CLK'): return None, 2.8 if p[0] != 'C' else 1.0
        return (3.4 if p[0] == 'C' else 3.1), None      # measured through the whole of it: 2.4 to 3.6
    if k == 'AE350_SOC': return None, 1.4
    return None, .07                                        # block RAM and all else
# (nets with many ends are slower than their length says: SLOW, by the critical nets of the routed fp14, 1.0 1.2 1.6 2.4 times. (2.4 has those on the long lines in it: 2)
SLOW = (1, 1.2, 1.6, 2)
def wire(a, b, m=1):
    d = abs(pl[a][0] - pl[b][0]) + abs(pl[a][1] - pl[b][1]); return .1 if d == 0 else .2 + .05 * d if d < 3 else (.3 + .053 * d) * m
CTL = {'CLK', 'CLKA', 'CLKB'}
# LONG: names of nets, that Gowin takes to its lines for clocks and controls (report, "Global Clock Signals"): 4 to 6 ns wherever they go
long_ = set(open(os.environ['LONG']).read().split()) if os.environ.get('LONG') else set(); far = False
TG = open(os.environ["TG"], "w") if os.environ.get("TG") else None
fan = [[] for _ in range(N)]; fin = [[] for _ in range(N)]; end = []
for n, ps in nets.items():
    d = drv.get(n); far = n.replace('\\', '').strip('/') in long_
    if d is None or kind[d] == 'PLL' or kind[d] == 'IBUF': continue
    many = sum(len(ps) - 1 >= f for f in (10, 50, 200)); cut = kind[d] == 'ALU' and any(p not in ('CIN', 'COUT') for _, p in ps)      # cut: a carry that leaves its chain (export.py)
    for i, p in ps:
        q = p.split('[')[0]                         # (~: through an inverter, a LUT more)
        if i == d and (p in OUTP or kind[i] == 'AE350_SOC') or q in CTL or q in OUTP: continue
        t, su = inp(i, p.rstrip('~')); su = su if su is None else su + more(i, p); w = .3 * (p[-1] == '~') + (0.0 if q in ('CIN', 'SIA', 'CASI') and kind[d] == kind[i] and not cut or kind[i][:4] == 'MUX2' and q[0] == 'I' else .02 if q == 'D' and kind[i][:3] == 'DFF' and pl[d] == pl[i] and kind[d][:3] != 'DFF' else 4.5 if far else wire(d, i, SLOW[many]))
        if TG:                                      # the same for anneal.cpp: wire delay fixed, or by the distance (-1, -3 .. -5: many ends; -2: none in the same slot, -13 .. -15: that with many ends) + what an inverter adds
            fix = 0.0 if q in ('CIN', 'SIA', 'CASI') and kind[d] == kind[i] and not cut or kind[i][:4] == 'MUX2' and q[0] == 'I' else (-2, -13, -14, -15)[many] if q == 'D' and kind[i][:3] == 'DFF' and kind[d][:3] != 'DFF' else 4.5 if far else (-1, -3, -4, -5)[many]
            ex = .3 * (p[-1] == '~'); TG.write('%s %d %d %.1f %.3f\n' % ('a' if t is not None else 'e', d, i, fix, ex + (t if t is not None else su)))
        if t is None: end.append((d, i, w, su, p))
        else: fan[d].append((i, w, t)); fin[i].append((d, w, t))
# arrival, longest first, for paths launched by clk_gpu and by clk_rf apart; late: by how much a path through here is over its time
INF = 1e9; deg = [len(f) for f in fin]; order = [i for i in range(N) if deg[i] == 0]; k = 0
while k < len(order):
    for j, _, _ in fan[order[k]]:
        deg[j] -= 1
        if deg[j] == 0: order.append(j)
    k += 1
if TG:
    for i in range(N):
        if out(i) is not None: TG.write('o %d %d %.1f %.3f\n' % (i, i in clk2, 0, out(i)))
    for i in sorted(clk2): TG.write('c %d 0 0 0\n' % i)
    TG.close()
arr = [[-INF, -INF] for _ in range(N)]; fr = [[None, None] for _ in range(N)]
for i in order:
    o = out(i)
    if o is not None: arr[i][i in clk2] = o; continue
    for d, w, t in fin[i]:
        for c in (0, 1):
            v = arr[d][c] + w + t
            if v > arr[i][c]: arr[i][c] = v; fr[i][c] = d
req = [[INF, INF] for _ in range(N)]; ends = []
for d, i, w, su, p in end:
    for c in (0, 1):
        T = 10.0 if (c or i in clk2 if SWAP else c and i in clk2) else 20.0
        if arr[d][c] > -INF / 2: ends.append((T - su - w - arr[d][c], d, i, c, w, p)); req[d][c] = min(req[d][c], T - su - w)
for i in reversed(order):
    for j, w, t in fan[i]:
        if out(j) is None:
            for c in (0, 1): req[i][c] = min(req[i][c], req[j][c] - w - t)
ends.sort(key=lambda e: e[0]); bad = {}
for e in ends:
    if e[0] < 0: bad.setdefault((e[2], e[5]), e[0])
sl = lambda c: next((e[0] for e in ends if e[3] == c and (c == 0 or SWAP or e[2] in clk2)), 0)
print('loops %d; worst slack clk_gpu %.2f (%.1f MHz), clk_rf %.2f; late ends %d, in all %.0f ns' % (N - len(order), sl(0), 1000 / (20 - sl(0)), sl(1), len(bad), sum(bad.values())))
sh = lambda i: re.sub(r'\d+', '#', re.sub(r'core\[0\]\.sys/|gpu_instance/|cores\[0\]\.(wide|rast)\.|_s\d*$', '', name[i]))
seen = collections.OrderedDict()
for e in ends:
    if e[0] >= float(os.environ.get('SLK', 0)): break
    a = e[1]; hops = [e[2]]
    while a is not None: hops.append(a); a = fr[a][e[3]]
    seen.setdefault((sh(hops[-1]), sh(e[2])), []).append((e[0], hops))
for q, v in list(seen.items())[:int(os.environ.get('SHOW', 12))]: print('%7.2f x%-5d %s > %s, %d cells' % (v[0][0], len(v), q[0][-48:], q[1][-52:], len(v[0][1])))
for q, v in list(seen.items())[:int(os.environ.get('DET', 0))]:                # DET=n: the worst path of the first n groups, cell by cell: arrival, where, name
    c = next(e[3] for e in ends if e[2] == v[0][1][0]); print('--', q[0], '>', q[1])
    for h in reversed(v[0][1]): print('   %7.2f %-14s %s' % (arr[h][c] if arr[h][c] > -INF / 2 else 0, str(pl[h]), name[h][-70:]))
if arcs:
    near = float(os.environ.get('NEAR', 3)); W = {}
    def add(a, b, s, w):
        if s < near and w > .1 and w != 4.5: W[a, b] = max(W.get((a, b), 0), min(1, (near - s) / 12))
    for i in range(N):
        for j, w, t in fan[i]:
            if out(j) is None or True: add(i, j, min(req[j][c] - t - w - arr[i][c] for c in (0, 1)) if arr[i][0] > -INF / 2 or arr[i][1] > -INF / 2 else INF, w)
    for s, d, i, c, w, p in ends: add(d, i, s, w)
    if os.path.exists(arcs):                                # (what was late before goes on pulling for some rounds, or the paths take turns)
        for l in open(arcs):
            q = l.split(); k = int(q[1]), int(q[2]); v = .7 * float(q[3]) / gain
            if v > .02: W[k] = W.get(k, 0) + v
    with open(arcs, 'w') as f:
        for (a, b), s in W.items(): f.write('w %d %d %.3f\n' % (a, b, gain * s))
    print('wires on late or nearly late paths', len(W))
