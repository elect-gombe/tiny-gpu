# gnet.py OUT DESIGN.pickle NETLIST.vg TR.pickle [ROUTE NAMES] : the circuit for the simulator.
# every input pin twice: its source by the synthesized netlist, and the source found by following OUR wires back from the pin (or by the fixed neighbour links); with slow and fast delays
import sys, os, re, collections; import fsreg
DMP, GLT_ = sys.argv.pop(), sys.argv.pop(); OUT_ = sys.argv[1]; here = os.path.dirname(os.path.abspath(__file__)); sys.argv = ['sta.py'] + sys.argv[2:]; os.environ['HOLD'] = '1'; os.environ.pop('CRITOUT', None)
VG = sys.argv[2]; exec(open(here + '/sta.py').read())
# constants and inverted pins, from the netlist reader itself
s_ = open(here + '/export.py').read().split("print('cells',len(cells)")[0]; old = """                for x in bits(net):
                    r=res(x)
                    if r: nets[r].append((i,pn))"""; assert s_.count(old) == 1
s_ = s_.replace(old, """                bb=bits(net)
                for k,x in enumerate(bb):
                    r=res(x); q=pn+(str(len(bb)-1-k) if len(bb)>1 else '')
                    if r: nets[r].append((i,q))
                    elif x.strip() in ('VCC','GND'): KON[i,q]=int(x.strip()=='VCC')""").replace("cells=[]; nets=", "KON={}; nw=None; cells=[]; nets=")
s_ = s_[:s_.index("pos=[None]*len(cells); prev=")]; sys.argv = ['x', VG, '-', '-']; E = {}; exec(s_, E); nw = E['nw']; KON = {(nw[i] if nw else i, p): v for (i, p), v in E['KON'].items() if nw is None or i in nw}; INVP = E['INVP']; assert len(E['cells']) == len(cells)
par_full = {}
for m in re.finditer(r'^module\s+(\S+)\s*\((.*?)^endmodule', open(VG).read(), re.S | re.M):
    d = collections.defaultdict(dict)
    for q in re.finditer(r'defparam\s+(\\?\S+)\s*\.(\w+)\s*=\s*([^;]+);', m[2]): d[q[1]][q[2]] = q[3].strip('" \n')
    par_full[m[1]] = d
PF = {}
def walk2(m, path):
    for ty, n in mods[m][1]:
        if ty in mods: walk2(ty, path + '/' + n)
        else: PF[path + '/' + n] = par_full[m].get(n, {})
walk2('top_x138', ''); P1 = lambda i: PF.get(cells[i][2] + '/' + cells[i][3]) if 'gowin_add_SDPB_' not in cells[i][3] else PF.get(cells[i][2] + '/' + cells[i][3].replace('gowin_add_SDPB_', ''))
net = {n: k + 1 for k, n in enumerate(n for n in drvr)}; byo = {q: n for n, q in drvr.items()}; root = {}
for (i, p), n in byo.items():
    for q in outw(i, p) if pos[i] else (): root.setdefault(glob0(*q), []).append((i, p))
at = collections.defaultdict(list)
for i, q in enumerate(pos):
    if q: at[tuple(q)].append(i)
def slot(y, x, s, kinds):
    for j in at.get((y, x, s), ()):
        if cells[j][1][:len(kinds)] == kinds or cells[j][1][:3] in kinds.split(','): return j
    return None
why = collections.Counter(); ex = {}
def phys(i, p):
    """the output that really reaches pin p, by wires and fixed links only"""
    t = T_(i); y, x, s = pos[i]
    if t[:4] == 'MUX2' and p[0] == 'I':
        k = t[-1]; z = {'5': ((0, 0), (0, 1)), '6': ((0, 1), (0, -1)), '7': ((0, 2), (0, -2)), '8': ((1, -4), (0, -4))}[k][int(p[1])]; j = slot(y, x + z[0], s + z[1], 'LUT' if k == '5' else 'MUX2'); return (j, 'F' if k == '5' else 'O') if j is not None else None
    if t == 'ALU' and p == 'CIN':
        b = (y, x, s - 1) if s else (y, x - 1, 5); j = slot(*b, 'ALU')
        n0 = pin[i][p]
        if j is not None and drvr[n0][1] == 'COUT': return j, 'COUT'
    if p.startswith(('CASI', 'SIA', 'SIB')):        # the neighbour in the DSP row
        want = drvr[pin[i][p]]; j = want[0]; dy, dx = pos[j][0] - y, x - pos[j][1]; why['DSP cascade link, tiles between', (dy, dx)] += 1; return want if dy == 0 and dx in (1, 2, 3, 4, 5, 6, 9) or dy == 0 else None
    c = inpins(i, p); lt = cc.get((i, p), (0, 0, None))[2]
    if lt == '-' or t[:3] == 'DFF' and p == 'D' and not any(wire(glob0(*q))[0] in root for q in c):
        for j in at[y, x, s]:                       # the cell in the register's own slot
            for o in ('F', 'SUM', 'O'):
                if j != i and pin[j].get(o) == pin[i][p]: return j, o
        for j in at[y, x, s - 1] if s else at[y, x - 1, 5]:
            if T_(j) == 'ALU' and pin[j].get('COUT') == pin[i][p]: return j, 'COUT'
        for z in range(6):
            for j in at[y, x, z]:
                if T_(j)[:5] == 'RAM16':
                    for o, n in pin[j].items():
                        if o[:2] == 'DO' and int((o + '0')[2]) == s and n == pin[i][p]: return j, o
        return None
    got = {}
    if t[:3] == 'DFF' and p == 'D' and any(cells[j][1][:3] in ('LUT', 'ALU', 'RAM', 'MUX') for j in at[y, x, s]): c = [q for q in c if q[2][:3] == 'SEL']   # A..D belong to the other cell of the slot
    for q in c:
        r = wire(glob0(*q))[0]
        if r in root and glob0(*q) != r: got[q[2]] = root[r]
    if t == 'ALU' and p == 'CIN':
        b = (y - 1, x - 1, s - 1) if s else (y - 1, x - 2, 5); r = {wire(glob0(b[0], b[1], z + str(b[2])))[0] for z in 'BD'} | {wire(glob0(y - 1, x - 1, f'D{s}'))[0]}; r = [root[z] for z in r if z in root]; r = [z for z in r if drvr[pin[i][p]] in z]; return drvr[pin[i][p]] if r else None
    if t[:3] == 'LUT' or t == 'ALU':                # whichever letter carries it: the tool writes the table to match
        for w, r in got.items():
            if drvr[pin[i][p]] in r: used[i].append((w, p)); return drvr[pin[i][p]]
        return None
    if t[:3] == 'DFF' and p == 'D' and any(drvr[pin[i][p]] in r for r in got.values()): return drvr[pin[i][p]]     # alone in its slot: the empty LUT passes one of A..D on, the others are idle
    for w, r in got.items(): return drvr[pin[i][p]] if drvr[pin[i][p]] in r else r[0]
    return None
used = collections.defaultdict(list); src = {}; ck_ = lambda p: p.startswith('CLK')
for i, ps in pin.items():
    for p, n in ps.items():
        if isout(p) or n not in drvr or T_(i) in ('OBUF', 'PLL', 'IBUF'): continue
        a = net[n] * 2 + ((i, p) in INVP); b = a
        if not ck_(p) and T_(drvr[n][0]) not in ('IBUF', 'PLL'):
            g = phys(i, p)
            lb = SDF_ and g != drvr[n] and any((lambda r: r and (cls(ln(r))[:2] == 'LB' or ln(r)[:5] == 'SPINE'))(wire(glob0(*q))[0]) for q in inpins(i, p))
            if lb and (i, p) not in SDF_: why['over a long line, not in the sdf: rough delay'] += 1
            elif (g is None or lb) and SDF_ and (i, p) in SDF_: why['over a long line, link and delay from the sdf'] += 1
            elif g is None and SDF_: why['way not found, link taken from the netlist: ' + T_(i) + '.' + re.sub(r'\d+$', '#', p)] += 1
            elif g is None: why['NOT REACHED ' + T_(i) + '.' + re.sub(r'\d+$', '#', p)] += 1; ex.setdefault(T_(i) + p, (name_(i, p), pos[i], drvr[n], T_(drvr[n][0]))); b = 0
            elif g != drvr[n]: why['WRONG SOURCE ' + T_(i) + '.' + re.sub(r'\d+$', '#', p)] += 1; ex.setdefault(('wrong', name_(i, p)), (pos[i], drvr[n], T_(drvr[n][0]), pos[drvr[n][0]], g, T_(g[0]), pos[g[0]], [(cells[j][1], cells[j][3]) for j in at[tuple(pos[i])]], [(q[2], wire(glob0(*q))[0] in root and root[wire(glob0(*q))[0]][:1]) for q in inpins(i, p)])); b = net[byo[g]] * 2 + ((i, p) in INVP)
            else: why['pins that match'] += 1
        src[i, p] = (a, b)
bad = sum(len({w for w, _ in v}) != len({p for _, p in v}) for v in used.values()); [print('WRONG', k[1], v) for k, v in ex.items() if k[0] == 'wrong'][:0]; print('SIM pins:', dict(why), '| LUTs with two pins on one input', bad, '| examples', list(ex.items())[:4])
# ---- side B from the bitstream alone: the four inputs of every table, the table itself, the way a register takes its data
DU = pickle.load(open(DMP, 'rb')); TB, PIN_, SD_ = DU['T'], DU['PIN'], DU['SD']; PADW = pickle.load(open(GLT_, 'rb')); FN_ = collections.Counter(); FLO = int(os.environ.get('FLOAT', '0')); whoB = {}
for (i, p), n in byo.items():
    if T_(i) in ('IBUF', 'PLL'):
        if n in PADW: whoB[PADW[n]] = net[n]
        continue
    if pos[i] and T_(i) != 'PLL':
        for q in outw(i, p):
            if p != 'COUT': whoB[glob0(*q)] = net[n]                     # the carry reaches the wiring only through an empty next slot
for (i, p), n in byo.items():
    if p == 'COUT' and pos[i]:                                               # and only where the table of that slot is 0000, which is how the file marks it; a register may sit after a carry that nobody reads
        y, x, s = pos[i]; z = (y - 1, x - 1, s + 1) if s < 5 else (y - 1, x, 0)
        if TB.get(z) == 0: [whoB.setdefault(glob0(*q), net[n]) for q in outw(i, p)]
extra = []; made = {}; TK = {}; dep = lambda v, j: any((v >> a & 1) != (v >> (a ^ 1 << j) & 1) for a in range(16))      # an input the table does not look at is left out: it cannot matter, and idle inputs close loops that are none
for i, q in enumerate(pos):
    if q and T_(i)[:3] in ('LUT', 'ALU', 'RAM', 'MUX'): TK[tuple(q)] = i
def srcB(w):
    """what a wire of the file carries: a net, a constant, or the output of a table no cell of the netlist owns"""
    if w == 'VCC': return 1
    if w == 'VSS': return 0
    if w in whoB: return whoB[w] * 2
    m = re.match(r'R(\d+)C(\d+)_(F|Q|OF)(\d)$', w or '')
    if m and m[3] == 'F' and (int(m[1]) - 1, int(m[2]) - 1, int(m[4])) in TB: return slotB(int(m[1]), int(m[2]), int(m[4]))
    FN_['input on ' + ('the output of an empty register or block' if m else 'nothing known: ' + re.sub(r'\d+', '#', str(w)))] += 1; return FLO
def slotB(y, x, s):
    if (y, x, s) in made: return made[y, x, s]
    v = TB[y - 1, x - 1, s]
    if v in (0, 65535): made[y, x, s] = v & 1; return v & 1
    k = len(net) + 1 + len(extra); made[y, x, s] = k * 2; extra.append(None); z = len(extra) - 1; extra[z] = (v, k, [srcB(PIN_.get((y - 1, x - 1, q + str(s)))) if dep(v, j) else 0 for j, q in enumerate('ABCD')], (y, x, s)); return k * 2
LB4 = {}; DB = {}; KB = {}; CB = {}; AB = {}               # KB, CB: set or reset kind, enable and set/reset of a register as the file has them
for i, c in enumerate(cells):
    if not pos[i]: continue
    y, x, s = pos[i]; t = c[1]
    if t[:3] == 'LUT':
        LB4[i] = (TB[y - 1, x - 1, s], [srcB(PIN_[y - 1, x - 1, q + str(s)]) if dep(TB[y - 1, x - 1, s], j) else 0 for j, q in enumerate('ABCD')])
    elif t[:3] == 'DFF':
        rb = DU['RB'][y - 1, x - 1, s // 2]; g_ = min(s // 2, 2); KB[i] = 1 - rb[s % 2]; ln_ = lambda w: srcB(PIN_[y - 1, x - 1, f'{w}{g_}']); CB[i] = (ln_('CE') ^ rb[4], ln_('LSR') ^ rb[3])
        if rb[2] or (y - 1, x - 1, f'CLK{g_}') not in DU['SETP']: CB[i] = (0, 0); FN_['REGISTER THAT NEVER LOADS (no clock switch or switched off)'] += 1
        if any((y - 1, x - 1, s, q) in SD_ for q in (15, 17)): DB[i] = srcB(PIN_[y - 1, x - 1, f'SEL{s}']); FN_['register over SEL'] += 1
        elif (y, x, s) not in TK and TB[y - 1, x - 1, s] == 0 and f'R{y}C{x}_F{s}' in whoB: DB[i] = whoB[f'R{y}C{x}_F{s}'] * 2; FN_['register behind a small memory or a carry'] += 1      # the slot's output belongs to a cell that sits in another slot
        elif (y, x, s) not in TK: DB[i] = slotB(y, x, s); FN_['register through its empty table'] += 1
        else: FN_['register behind the cell of its slot'] += 1
    elif t == 'ALU':                                                     # the input the adder's table reads for each pin, whatever hangs there
        m = fsreg.adder(P1(i) or {}, TB[y - 1, x - 1, s]); 
        if m is None: FN_['ADDER WITH A TABLE NOT KNOWN FOR ITS MODE'] += 1
        for p, q in (m or {}).items():
            if pin[i].get(p) in drvr: AB[i, p] = srcB(PIN_[y - 1, x - 1, q + str(s)]) ^ (p == 'I3' and fsreg.adderinv(P1(i) or {}, TB[y - 1, x - 1, s]))
    elif t == 'RAM16S4':
        for z in range(4): DB[i, z] = srcB(PIN_[y - 1, x - 1, 'ABCD'[z] + '4'])
print('FROM THE FILE:', dict(FN_), '| tables no cell of the netlist owns', len(extra)); net_n = len(net) + 1 + len(extra)
# ---- write: cells with pins, delays (ps) and what the kind needs
ps_ = lambda v: int(round(v * 1000)); out = open(OUT_, 'w'); out.write('%d %d\n' % (len(cells) + len(extra), net_n)); cnt = collections.Counter()
ORD = collections.defaultdict(list); OUTS = collections.defaultdict(list)
def inp(i, p, sq=None):
    ORD[i].append(p)
    a, b = src.get((i, p), (KON.get((i, p), 0),) * 2)
    if T_(i)[:3] == 'DFF' and p == 'D' and i in DB: b = DB[i]
    if T_(i)[:3] == 'DFF' and p in ('CE', 'SET', 'RESET') and i in CB: b = CB[i][p != 'CE']
    if (i, p) in AB: b = AB[i, p]
    if sq is not None: b = DB[i, sq]
    x, y, w = cc.get((i, p), (0., 0., '-')); u, v, _ = ccf.get((i, p), (0., 0., '-')); return '%d %d %d %d %d %d' % (a, b, ps_(x), ps_(y), ps_(max(u, 0)), ps_(max(v, 0)))
def outp(i, p): OUTS[i].append(p); return net.get(byo_.get((i, p)), 0)
byo_ = byo; ih = lambda v: int(v.split("'h")[-1], 16) if "'h" in v else int(v.split("'b")[-1], 2) if "'b" in v else int(v)
def ar(i, o, pl):                                  # arcs of output o from pin list pl: "index slow_r slow_f fast_r fast_f"
    f = {p: (x, y) for p, x, y in arcf(i, o)}; r = []
    for p, x, y in arcs(i, o):
        if p[:3] == 'clk': continue
        u, v = f.get(p, (x, y)); w = cc.get((i, p), (0, 0, 'A'))[2]; w = w[0] if w and w[0] in 'ABCD' else 'A'
        if x is None: x, y = lut(w, pos[i][2] > 5); u, v = lutf(w, pos[i][2] > 5)
        r.append('%d %d %d %d %d' % (pl.index(p), ps_(x), ps_(y), ps_(u), ps_(v)))
    return r
def ckl(i, o):                                     # clock to output
    a = [q for q in arcs(i, o) if q[0][:3] == 'clk']; b = [q for q in arcf(i, o) if q[0][:3] == 'clk']; a = a[0][1:] if a else (.5, .5); b = b[0][1:] if b else (.2, .2); return '%d %d %d %d' % (ps_(a[0]), ps_(a[1]), ps_(b[0]), ps_(b[1]))
def su(i, p):
    q = need(i, p) or (0., 0.); h = holdt(i, p) or (-9., -9.); w = cc.get((i, p), (0, 0, '-'))[2] or '-'
    if T_(i)[:3] == 'DFF' and p == 'D':
        d = drvr.get(pin[i].get('D')); td = T_(d[0]) if d else ''
        if w[0] in 'ABCD': q = tuple(z + max(lut(w[0], pos[i][2] > 5)) for z in q); h = tuple(z - min(lutf(w[0], pos[i][2] > 5)) for z in h)
        elif w[:3] == 'SEL': q = (.205, .262); h = (-.048, -.061)
        elif td[:4] == 'MUX2': q = (-.009, -.011)
    return '%d %d %d %d' % (ps_(q[0]), ps_(q[1]), ps_(h[0]), ps_(h[1]))
def cka(i, p):
    c = clk(i, p); return '%d %d %d' % ((1 if c == 'rf' else 0), ps_(clkat(i, p, c)), ps_(clkf(i, p, c))) if c and pos[i] else '0 7700 3300'
RD = lambda v: ih(v) if v else 0
for i, c in enumerate(cells):
    t = c[1]; q = P1(i) or {}; W_ = out.write; cnt[t] += 1
    if t[:3] == 'LUT':
        k = int(t[3]); ini = RD(q.get('INIT', "2'h1" if t == 'LUT1' else '0'))
        if i not in LB4: pl = [f'I{z}' for z in range(k)]; a = ar(i, 'F', pl); W_('L %d %d %d %d %s A %d %s\n' % (k, ini, ini, outp(i, 'F'), ' '.join(inp(i, p) for p in pl), len(a), ' '.join(a))); continue
        z = []; a = []; fd = {cc[i, f'I{h}'][2][0]: (cc[i, f'I{h}'], ccf.get((i, f'I{h}'), (0, 0))) for h in range(k) if (i, f'I{h}') in cc and cc[i, f'I{h}'][2]}
        for h in range(4):
            sa = src.get((i, f'I{h}'), (KON.get((i, f'I{h}'), 0),))[0] if h < k else 0; d, u = fd.get('ABCD'[h], ((0, 0), (0, 0))); z.append('%d %d %d %d %d %d' % (sa, LB4[i][1][h], ps_(d[0]), ps_(d[1]), ps_(max(u[0], 0)), ps_(max(u[1], 0)))); a.append('%d %d %d %d %d' % ((h,) + tuple(ps_(e_) for e_ in lut('ABCD'[h], pos[i][2] > 5) + lutf('ABCD'[h], pos[i][2] > 5))))
        W_('L 4 %d %d %d %s A 4 %s\n' % (ini, LB4[i][0], outp(i, 'F'), ' '.join(z), ' '.join(a)))
    elif t == 'ALU':
        pl = ['I0', 'I1', 'I3', 'CIN']; a, b = ar(i, 'SUM', pl), ar(i, 'COUT', pl); W_('A %d %d %d %s A %d %s A %d %s\n' % (int(q.get('ALU_MODE', '0')), outp(i, 'SUM'), outp(i, 'COUT'), ' '.join(inp(i, p) for p in pl), len(a), ' '.join(a), len(b), ' '.join(b)))
    elif t[:4] == 'MUX2': pl = ['I0', 'I1', 'S0']; a = ar(i, 'O', pl); W_('M %d %s A %d %s\n' % (outp(i, 'O'), ' '.join(inp(i, p) for p in pl), len(a), ' '.join(a)))
    elif t[:3] == 'DFF': r = 'RESET' if t == 'DFFRE' else 'SET'; W_('F %d %d %s %s %s %s\n' % (int(t == 'DFFSE') + 2 * KB.get(i, int(t == 'DFFSE')), outp(i, 'Q'), cka(i, 'CLK'), ckl(i, 'Q'), ' '.join(inp(i, p) for p in ('D', 'CE', r)), ' '.join(su(i, p) for p in ('D', 'CE', r))))
    elif t[:5] == 'RAM16':
        w = int(t[-1]); z = lambda p, n: [p] if n == 1 else [f'{p}{k}' for k in range(n)]; ra = z('AD' if t == 'RAM16S4' else 'RAD', 4); wa = z('AD' if t == 'RAM16S4' else 'WAD', 4); pl = ra + wa + ['WRE'] + z('DI', w)
        W_('R %d %s %s %s %s' % (w, ' '.join(str(outp(i, o)) for o in z('DO', w)), cka(i, 'CLK'), ' '.join(inp(i, p, h - 4 if t == 'RAM16S4' and 4 <= h < 8 else None) for h, p in enumerate(pl)), ' '.join(su(i, p) for p in pl[4:])))
        for o in z('DO', w): a = ar(i, o, ra); W_(' A %d %s' % (len(a), ' '.join(a)))
        W_('\n')
    elif t in ('DPB', 'SDPB', 'SDPX9B'):            # port A, port B: width, output register, block select, pins
        dp = t == 'DPB'; w0, w1 = int(q.get('BIT_WIDTH_0', 16)), int(q.get('BIT_WIDTH_1', 16)); w0 = min(w0, 18 if t == 'SDPX9B' else 16); w1 = min(w1, 18 if t == 'SDPX9B' else 16); nb = 18 if t == 'SDPX9B' else 16
        A_ = [f'ADA{k}' for k in range(14)] + [f'BLKSELA{k}' for k in range(3)] + ['CEA', 'OCEA' if dp else 'xx', 'RESETA' if dp else 'xx', 'WREA' if dp else 'yy'] + [('DIA' if dp else 'DI') + str(k) for k in range(nb)]; B_ = [f'ADB{k}' for k in range(14)] + [f'BLKSELB{k}' for k in range(3)] + ['CEB', 'OCEB' if dp else 'OCE', 'RESETB' if dp else 'RESET', 'WREB' if dp else 'xx'] + [('DIB' if dp else 'zz') + str(k) for k in range(nb)]
        KON[i, 'yy'] = 1; shift = {14: 0}
        rd = [RD(q.get('READ_MODE0', '0')), RD(q.get('READ_MODE1' if dp else 'READ_MODE', '0'))]; bs = [RD(q.get('BLK_SEL_0', '0')), RD(q.get('BLK_SEL_1', '0'))]; bw32 = int(int(q.get('BIT_WIDTH_0', 16)) == 32) + 2 * int(int(q.get('BIT_WIDTH_1', 16)) == 32)
        W_('B %d %d ' % (nb, bw32))
        for w, r, b, pl, o, k in ((w0, rd[0], bs[0], A_, 'DOA' if dp else 'none', 'CLKA'), (w1, rd[1], bs[1], B_, 'DOB' if dp else 'DO', 'CLKB')):
            os_ = [o + str(z) for z in range(nb)]; W_('%d %d %d %s %s %s %s %s ' % (w, r, b, cka(i, k), ckl(i, next((z for z in os_ if (i, z) in byo), os_[0])) if any((i, z) in byo for z in os_) else '500 500 200 200', ' '.join(str(outp(i, z)) for z in os_), ' '.join(inp(i, p) for p in pl), ' '.join(su(i, p) for p in pl)))
        ini = [(int(z[9:], 16), ih(v)) for z, v in q.items() if z[:9] == 'INIT_RAM_']; W_('I %d %s\n' % (len(ini), ' '.join('%d %064x' % z for z in ini)))
    elif t[:4] == 'MULT':
        kd = {'MULTALU27X18': 0, 'MULT27X36': 1, 'MULT12X12': 2}[t]; na, nbb, no = ((27, 18, 48), (27, 36, 63), (12, 12, 24))[kd]; reg = lambda x: int(q.get(x + '_CLK', 'BYPASS') != 'BYPASS'); mu = [f'A{k}' for k in range(na)] + [f'B{k}' for k in range(nbb)]
        if kd == 0: mu += [f'C{k}' for k in range(48)] + [f'SIA{k}' for k in range(27)] + [f'CASI{k}' for k in range(48)]
        mu += ['CE0', 'RESET0']; al = {'CE0': 'CE', 'RESET0': 'RESET'}
        for z in al:
            if (i, z) not in src and (i, al[z]) in src: src[i, z] = src[i, al[z]]; cc[i, z] = cc.get((i, al[z]), (0, 0, '-')); ccf[i, z] = ccf.get((i, al[z]), (0, 0, '-'))
        os_ = [f'DOUT{k}' for k in range(no)] + ([f'CASO{k}' for k in range(48)] + [f'SOA{k}' for k in range(27)] if kd == 0 else [])
        W_('X %d %d %d %d %d %d %d %d %d %s %d %s ' % (kd, reg('AREG'), reg('BREG'), reg('PREG'), reg('OREG'), RD(q.get('A_SEL', '0')), RD(q.get('C_SEL', '1')) if kd == 0 else 0, RD(q.get('CASI_SEL', '0')), RD(q.get('ADD_SUB_0', '0')), cka(i, 'CLK'), len(os_), ' '.join(str(outp(i, o)) for o in os_)))
        W_('%d %s %s' % (len(mu), ' '.join(inp(i, p) for p in mu), ' '.join(su(i, p) for p in mu)))
        for o in os_:
            a = ar(i, o, mu) if (i, o) in byo else []; W_(' K %s A %d %s' % (ckl(i, o) if (i, o) in byo else '500 500 200 200', len(a), ' '.join(a)))
        W_('\n')
    elif t == 'IBUF': W_('I %d\n' % outp(i, 'O'))
    elif t == 'PLL': W_('P %d\n' % outp(i, 'LOCK'))
    else: W_('O\n')
for v, k, z, w in extra: out.write('L 4 0 %d %d %s A 4 0 0 0 0 0 1 0 0 0 0 2 0 0 0 0 3 0 0 0 0\n' % (v, k, ' '.join('0 %d 0 0 0 0' % q for q in z)))
out.close(); open(OUT_ + '.names', 'w').write('\n'.join((c[2] + '/' + c[3]).replace('\\', '').strip('/') + ' ' + c[1] for c in cells) + '\n' + ''.join('table_of_slot_R%dC%d_%d LUT4\n' % w for _, _, _, w in extra)); print('SIM written', dict(cnt)); import pickle; pickle.dump((dict(ORD), dict(OUTS), KON, cells), open(OUT_ + '.ord', 'wb'))
