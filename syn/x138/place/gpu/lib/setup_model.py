"""Delays of cells, wires and clocks in the slow corner, for set-up. Gowin's delay tables; rounded
figures come from its reports. load() fills the tables that depend on the design."""

import collections, os, pickle, re

from delays import cls, ln, one
from design import cells, fan, glob0, inpins, nets, outw, par, pin_name, pos, typ
from netlist import MODULE, OUTP
from paths import RT

mods = {}  # module -> (parameters of its cells, list of (type, name))
par_of = collections.defaultdict(dict)  # path/name of a cell -> its parameters
pin = collections.defaultdict(dict)  # cell -> pin -> net
drvr = {}  # net -> (cell, pin) that drives it
SDF = {}  # (cell, pin) -> (min, typ, max) of the wire in front, from Gowin's net.sdf (sdfcmp.py)
cc = {}  # (cell, pin) -> what conn gave for it
stat = collections.Counter()  # how the wire delays were found
est = []  # the ones estimated from the distance
lwd = []  # the ones over the long lines


def load(netlist, sdf=None):
    for m in MODULE.finditer(open(netlist).read()):
        b = m[2]
        dp = collections.defaultdict(dict)
        for q in re.finditer(r'defparam\s+(\\?\S+)\s*\.(\w+)\s*=\s*([^;]+);', b):
            if q[2][:8] != 'INIT_RAM':
                dp[q[1]][q[2]] = q[3].strip('" \n')
        mods[m[1]] = (dp, re.findall(r'^\s{2}(\\?[A-Za-z_]\S*)\s+(\\?\S+)\s*\(\s*\n', b, re.M))

    def walk(m, path):
        dp, inst = mods[m]
        for ty, n in inst:
            if ty in mods:
                walk(ty, path + '/' + n)
            elif n in dp:
                par_of[path + '/' + n] = dp[n]

    walk('top_x138', '')
    for c_ in cells:
        if 'gowin_add_SDPB_' in c_[3]:
            par_of[c_[2] + '/' + c_[3]] = par_of.get(
                c_[2] + '/' + c_[3].replace('gowin_add_SDPB_', ''), {}
            )
    for n, ps in nets.items():
        for i, p in ps:
            pin[i][p] = n
            if isout(p):
                drvr[n] = (i, p)
    if sdf:
        SDF.update(pickle.load(open(sdf, 'rb')))


# kinds of wire that the delay tables hold; the long lines are not among them: a rough figure
TABLED = ('X0', 'X1', 'X2', 'X8', 'F', 'Q', 'OF')
LONG = 0.55
LW = 1.71  # one step on the long vertical lines: only a rough figure, Gowin uses them, we do not
memo = {}


# (root wire, rise, fall) up to the start of wire g
def wire(g):
    st = []
    cur = g
    while cur not in memo:
        if cur not in par:
            memo[cur] = (cur, 0.0, 0.0)
            break
        st.append(cur)
        cur = par[cur][0]
        if len(st) > 400:
            memo[cur] = (None, 0.0, 0.0)
            break
    while st:
        w = st.pop()
        p, a, b = par[w]
        r, x, y = memo[p]
        if cls(ln(p)) in TABLED:
            n = max(fan.get(p, 1), 1)
            x += 0.9 * one(p, a, b, n, 2)
            y += 0.9 * one(p, a, b, n, 3)
        else:
            x += LONG
            y += LONG
        memo[w] = (r, x, y)
    return memo[g]


def lut(q, hi):
    z = LUTT[q][hi]
    return 0.9 * z[2], 0.9 * z[3]


LUTT = {
    'A': ((0.5263, 0.39, 0.5787, 0.4287), (0.4975, 0.4213, 0.5475, 0.4637)),
    'B': ((0.5162, 0.38, 0.5675, 0.4175), (0.5212, 0.4325, 0.5737, 0.4763)),
    'C': ((0.4612, 0.3275, 0.5075, 0.36), (0.415, 0.3825, 0.4563, 0.4213)),
    'D': ((0.2625, 0.235, 0.2888, 0.2588), (0.265, 0.29, 0.2912, 0.3187)),
}
# the adder: which physical input (P, Q, R) a pin takes depends on the mode; the sum differs in slot
# 0 and in even slots (from Gowin's delay file, all 5,266 adders)
AL = dict(
    P=(0.7037, 0.568, 0.503, 0.54),
    Q=(0.5607, 0.4736, 0.4905, 0.2722),
    R=(0.7056, 0.5614, 0.5051, 0.5355),
    R0=(0.4932, 0.4932, 0.5051, 0.5355),
    C1=(0.267, 0.271, 0.045, 0.045),
    C0=(0.2196, 0.2196, 0.045, 0.045),
)
ALF = dict(
    P=(0.2286, 0.2232, 0.1575, 0.2232),
    Q=(0.234, 0.2619, 0.2142, 0.1755),
    R=(0.234, 0.2295, 0.1629, 0.2313),
    R0=(0.243, 0.243, 0.1629, 0.2313),
    C1=(0.1143, 0.1143, 0.018, 0.018),
    C0=(0.0945, 0.0945, 0.018, 0.018),
)


def alud(i, o, t):
    """delays into output o of an adder, from table t (AL or ALF)"""
    md = params(i).get('ALU_MODE', '0').split("'h")[-1].split("'d")[-1]
    q = {'0': 'PQR', '1': 'RQP', '2': 'RPQ', '3': 'RPQ'}.get(md, 'RPR')
    sl = pos[i][2] if pos[i] else 1
    k = 2 if o == 'COUT' else 0
    d = {
        p: t['R0' if z == 'R' and sl == 0 else z][k : k + 2] for p, z in zip(('I0', 'I1', 'I3'), q)
    }
    d['CIN'] = t['C1' if sl % 2 else 'C0'][k : k + 2]
    return d


def isout(p):
    return p in OUTS or re.sub(r'\d+$', '', p) in OUTS


OUTS = OUTP | {'SOA', 'SOB'}
PLLT = 4.103
CR, CC_ = pickle.load(open(RT + 'clkrule.pickle', 'rb'))


# delay of the clock tree up to pin p of cell i: rows repeat every 18, columns every 4 with an
# offset per region; the second clock runs two columns shifted
def clkrule(n, i, p, c):
    r, x, _ = pos[i]
    x += typ(i) in ('DPB', 'SDPB', 'SDPX9B') and p in ('CLKB', 'clkB')
    col = CC_[n]
    if c == 'rf':
        return 0.9 * (
            CR[n][r % 18] + col[0 if x < 38 else 1 if x < 92 else 2 if x < 147 else 3, (x + 2) % 4]
        )
    return 0.9 * (
        CR[n][r % 18]
        + (
            col[x]
            if x in (90, 91, 92)
            else col[0 if x < 38 else 1 if x < 92 else 2 if x < 146 else 3, x % 4]
        )
    )


def cksdf(i, p):
    """Gowin's own clock delay to this pin, when its sdf is there"""
    return next(
        (
            SDF[i, q]
            for q in (
                {'clkA': 'CLKA', 'clkB': 'CLKB', 'clk': 'CLK'}.get(p, p),
                'CLK',
                'CLK0',
                'CLKA',
                'CLKB',
            )
            if (i, q) in SDF
        ),
        None,
    )


def clkat(i, p='CLK', c='gpu'):
    """when the clock edge reaches the cell"""
    v = cksdf(i, p)
    return PLLT + (v[2] if v else clkrule('slow', i, p, c))


def clk(i, p='CLK'):
    """the clock at a clock pin of cell i: 'gpu', 'rf' or None"""
    for q in (p, 'CLK', 'CLK0', 'CLKA', 'CLKB'):
        n = pin[i].get(q)
        if n and n in drvr and cells[drvr[n][0]][1] == 'PLL':
            return 'rf' if drvr[n][1] == 'CLKOUT1' else 'gpu'
    return None


def conn_wires(n, i, p):
    """net delay (rise, fall) from the driver of n to pin p of cell i, extra delay in the pin's own
    slot, and the pin letter"""
    a, pa = drvr[n]
    ta, tb = typ(a), typ(i)
    if (
        tb == 'ALU'
        and p == 'CIN'
        and pa == 'COUT'
        or tb[:4] == 'MUX2'
        and p[0] == 'I'
        or p.startswith(('CASI', 'SI'))
    ):
        return 0.0, 0.0, '-'
    if pos[a] is None or pos[i] is None:
        stat['no place'] += 1
        return 1.0, 1.0, '?'
    if tb[:3] == 'DFF' and p == 'D' and pos[a] == pos[i] and ta[:3] != 'DFF' and pa != 'COUT':
        return 0.0, 0.0, '-'
    if (
        tb[:3] == 'DFF'
        and p == 'D'
        and ta == 'ALU'
        and pa == 'COUT'
        and tuple(outw(a, pa)[0]) == (pos[i][0] - 1, pos[i][1] - 1, f'F{pos[i][2]}')
    ):
        return 0.219, 0.219, '-'
    if (
        ta[:5] == 'RAM16'
        and tb[:3] == 'DFF'
        and p == 'D'
        and pos[a][:2] == pos[i][:2]
        and int((pa + '0')[2]) == pos[i][2]
    ):
        return 0.0, 0.0, '-'
    ow = {glob0(*q) for q in outw(a, pa)}
    cand = inpins(i, p)
    add = 0.219 if pa == 'COUT' else 0.0
    if tb == 'ALU' and p == 'CIN':
        r, c, s = pos[i][0] - 1, pos[i][1] - 1, pos[i][2]
        q = (r, c, s - 1) if s else (r, c - 1, 5)
        cand = [(r, c, f'D{s}'), (q[0], q[1], f'B{q[2]}')]
        add += 0.49
    best = None
    for q in cand:
        root, x, y = wire(glob0(*q))
        if root in ow and (best is None or x < best[0]):
            best = (x + add, y + add, q[2])
    if best:
        stat['traced'] += 1
        return best
    for q in cand:
        root, x, y = wire(glob0(*q))
        if root and cls(ln(root))[:2] == 'LB':
            stat['over the long lines (rough)'] += 1
            lwd.append((pin_name(a, pa), pin_name(i, p), x))
            return LW + x, LW + y, q[2]
    d = abs(pos[a][0] - pos[i][0]) + abs(pos[a][1] - pos[i][1])
    stat['not traced: estimated from the distance'] += 1
    est.append((ta + '.' + re.sub(r'\d+$', '#', pa) + '>' + tb + '.' + re.sub(r'\d+$', '#', p)))
    v = 0.25 + 0.0385 * d
    return v, v, cand[0][2] if cand else '?'


def conn(n, i, p):
    """with SDF=file (sdfcmp.py): Gowin's own value of this connection, without the empty LUT in
    front of a register that it counts in"""
    v = conn_wires(n, i, p)
    s = SDF.get((i, p))
    if s is None:
        return v
    # Gowin writes 0 for some ALU inputs whose wire is real
    if s[2] == 0 and v[2] != '-':
        stat['zero in the sdf: our own wire value'] += 1
        return v
    y = s[2] - (
        max(lut(v[2][0], pos[i][2] > 5))
        if typ(i)[:3] == 'DFF' and p == 'D' and v[2][0] in 'ABCD' and s[2] > 0
        else 0.0
    )
    y = max(0.0, y)
    stat['taken from the sdf'] += 1
    return y, max(0.0, y - max(0.0, v[0] - v[1])), v[2]


def params(i):
    """the parameters of a big block or an adder"""
    return par_of.get(cells[i][2] + '/' + cells[i][3], {})


def regd(i, port):
    q = params(i)
    return q.get(port + '_CLK', 'BYPASS') != 'BYPASS'


SOA = pickle.load(open(RT + 'soa.pickle', 'rb'))
KEYP = ('AREG_CLK', 'BREG_CLK', 'OREG_CLK', 'PREG_CLK', 'CASI_SEL', 'A_SEL', 'C_SEL')


def block_delays(path):
    """delays of the DSP blocks from Gowin's sdf files: (type, values of the parameters KEYP) ->
    slow arcs {output: {input: delay}}, set-up times {pin: time}, fast arcs, hold times"""
    BLK = {}
    for (ty, params), (arcs_, setup, *fast) in pickle.load(open(path, 'rb')).items():
        k = (ty, tuple(dict(params).get(x, '').strip('"') for x in KEYP))
        a, s, af, h = BLK.setdefault(
            k, (collections.defaultdict(dict), {}, collections.defaultdict(dict), {})
        )
        # x .9: this Gowin version's .sdf lacks the 0.9 the other one applies
        for (x, y), v in arcs_.items():
            a[y][x] = max(a[y].get(x, 0), 0.9 * v)
        for x, v in setup.items():
            s[x] = max(s.get(x, -9), 0.9 * v)
        if fast:
            for (x, y), v in fast[0].items():
                af[y][x] = min(af[y].get(x, 9), 0.9 * v)
            for x, v in fast[1].items():
                h[x] = max(h.get(x, -9), 0.9 * v)
    return BLK


BLK = block_delays(RT + 'blk2.pickle')
BC = {}
M12 = {}  # (input, output) of the small multiplier, half A -> (fast, slow)
if os.path.exists(RT + 'm12ab.pickle'):
    M12 = pickle.load(open(RT + 'm12ab.pickle', 'rb'))['A']


def blk(i):
    """the entry of BLK for cell i, its arcs as lists"""
    if i not in BC:
        q = params(i)
        k = (typ(i), tuple(q.get(x, '').strip('"') for x in KEYP))
        a, s, a2, s2 = BLK.get(k, ({}, {}, {}, {}))
        if k not in BLK:
            stat['DSP kind not in the table'] += 1
        BC[i] = (
            {y: list(v.items()) for y, v in a.items()},
            s,
            {y: list(v.items()) for y, v in a2.items()},
            s2,
        )
    return BC[i]


def arcs(i, o):
    """(input pin, rise, fall) of the cell arcs into output o; or a launch by the clock"""
    t = typ(i)
    P_ = pin[i]
    if t[:3] == 'DFF':
        return [('clk', 0.344, 0.331)]
    if t[:3] == 'LUT':
        return [(p, None, None) for p in P_ if p[0] == 'I']
    if t == 'ALU':
        z = alud(i, o, AL)
        return [(p, *z[p]) for p in P_ if p in z]
    if t[:4] == 'MUX2':
        d = 0.195 if t[-1] == '5' else 0.091
        return [
            (p, *((0.227, 0.233) if p == 'S0' else (d, d))) for p in P_ if p in ('I0', 'I1', 'S0')
        ]
    if t[:5] == 'RAM16':
        return [(p, None, None) for p in P_ if p.startswith(('RAD', 'AD'))]
    if t in ('DPB', 'SDPB', 'SDPX9B'):
        q = params(i)
        r = (
            q.get(
                'READ_MODE0' if o[:3] == 'DOA' else 'READ_MODE1' if t == 'DPB' else 'READ_MODE', '0'
            )[-1]
            == '1'
        )
        return (
            [('clkA', 0.332, 0.332) if r else ('clkA', 2.004, 2.003)]
            if o[:3] == 'DOA'
            else [('clkB', 0.278, 0.278) if r else ('clkB', 1.816, 1.816)]
        )
    if t[:4] == 'MULT':
        if o[:3] == 'SOA':
            b = int(o[3:] or 0)
            q = params(i)
            x = 'SIA' if q.get('A_SEL', '0')[-1] == '1' else 'A'
            # Gowin's report does not count register -> SOA
            if regd(i, 'AREG'):
                return (
                    [('clk', float(os.environ['SOAC']), float(os.environ['SOAC']))]
                    if os.environ.get('SOAC')
                    else []
                )
            v = SOA.get((x, b, 'SOA', b)) or SOA.get(('SIA', b, 'SOA', b), 0.6)
            return [(f'{x}{b}', v, v)] if f'{x}{b}' in P_ else []
        a = blk(i)[0].get(o)
        if a is None:
            stat['DSP output not in the table ' + t + ' ' + re.sub(r'\d+$', '', o)] += 1
            return (
                [(p, 0.4, 0.4) for p in P_ if re.match(r'(A|SIA)\d*$', p)]
                if o[:3] == 'SOA'
                else (
                    [('clk', 2.0, 2.0)]
                    if any(regd(i, x + 'REG') for x in 'ABP')
                    else [(p, 3.0, 3.0) for p in P_ if re.match(r'(A|B|C)\d*$', p)]
                )
            )
        # half A of the block is much faster than half B
        if t == 'MULT12X12' and pos[i] and pos[i][2] % 2 == 0:
            a = [(p, M12.get((p, o), (v, v))[1]) for p, v in a]
        return [
            ('clk' if p in ('CLK', 'CLK0') else p, v, v)
            for p, v in a
            if p in ('CLK', 'CLK0') or p in P_
        ]
    return []


def need(i, p):
    """setup time (rise, fall) of an endpoint pin, or None"""
    t = typ(i)
    k = re.sub(r'\d+$', '', p)
    if t[:3] == 'DFF':
        return {
            'D': (0.057, 0.052),
            'CE': (0.28, 0.287),
            'RESET': (0.335, 0.4275),
            'SET': (0.335, 0.4275),
        }.get(p)
    if t[:5] == 'RAM16':
        return (0.0, 0.0) if k in ('WRE', 'DI', 'WAD') or t == 'RAM16S4' and k == 'AD' else None
    if t in ('DPB', 'SDPB', 'SDPX9B'):
        v = {
            'ADA': -0.071,
            'DIA': -0.071,
            'DI': -0.071,
            'ADB': -0.065,
            'DIB': -0.065,
            'CEA': 0.075,
            'CEB': 0.082,
            'WREA': 0.009,
            'WREB': 0.005,
            'OCE': 0.044,
            'OCEA': 0.037,
            'OCEB': 0.044,
            'RESETA': 0.072,
            'RESETB': 0.0945,
            'RESET': 0.0945,
            'BLKSEL': 0.075,
            'BLKSELA': 0.075,
            'BLKSELB': 0.075,
        }.get(k)
        return None if v is None else (v, v)
    if t[:4] == 'MULT':
        v = blk(i)[1].get(p)
        return None if v is None else (v, v)
    return None
