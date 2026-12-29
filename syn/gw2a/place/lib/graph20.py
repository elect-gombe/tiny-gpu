"""The circuit for the GW2AR-18 with Gowin's cells and its timing graph; used by the programs of
the folder above. Delays: speed grade C8/I7, as Gowin's timing reports give them.

load(NETLIST) gives
  cells, ins, out, nets, KON, INVP   ins[i][pin], out[i][pin] = net; see netlist.py of x138
  drv, sinks                         net -> (cell, pin), net -> list of (cell, pin)
  launch, arcs, endp, order          start of the paths, cell delays, ends, nets in order
  first                              net of a LUT, adder or MUX2 -> the register in the same slot
"""

import collections
import os
import re
import sys
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import netlist as N  # noqa: E402

PERIOD = 15.873  # clk_gpu, 63 MHz; clk_ser is twice as fast
LUT_RANKED = [0.371, 0.458, 0.545, 0.555]  # LUT inputs, the latest signal on the fastest input
GAP = 9  # every ninth row (y % 9 == 1) has no logic

N.KINDS.update(
    DFF=50,
    DFFE=56,
    DFFP=58,
    DFFR=62,
    DFFS=66,
    INV=0,
    MULT18X18=43,
    MULTADDALU18X18=42,
    MULT36X36=41,
    PADD18=47,
    IOBUF=120,
    OSER10=155,
    TLVDS_OBUF=122,
    CLKDIV=101,
    rPLL=197,
)
N.split_wide_rams = lambda mods: None  # this family's table keeps 32-bit block RAMs whole

OUTP = N.OUTP | set('DOUT CLKOUT SO SBO SOA SOB CASO CLKOUTP CLKOUTD SUM COUT'.split())
LUT_PIN = {'I0': 0.517, 'I1': 0.555, 'I2': 0.453, 'I3': 0.371}
CARRY_PIN = {'I0': 0.549, 'I1': 0.57, 'I3': 0.371}
CONTROL = ('CLK', 'CE', 'SET', 'RESET', 'PRESET', 'CLEAR')
BRAM = ('DPB', 'SDPB', 'SDPX9B')
PORT_B = set('DOB DIB ADB CEB OCEB WREB RESETB BLKSELB'.split())


def is_clb(y, x):
    """a tile with LUTs and registers"""
    return 2 <= y <= 54 and y % GAP != 1 and 2 <= x <= 55


def bram_columns(y):
    """columns of the block RAMs of a row, in the order of their numbers"""
    return [
        x
        for x in range(2, 54, 3)
        if ((not 26 <= x <= 29 and x <= 47) if y == 28 else 5 <= x <= 50)
    ]


def parameters(path):
    """instance name -> its parameters (a name repeats only between copies of a module)"""
    par = collections.defaultdict(dict)
    for m in N.MODULE.finditer(open(path).read()):
        for n, k, v in re.findall(
            r'defparam\s+(\\\S+ |\w+)\s*\.(\w+)\s*=\s*([^;]+);', m[2]
        ):
            par[n.strip()][k] = v.strip()
    return par


def top_of(path):
    mods = N.parse(path)
    top = [m for m in mods if not any(ty == m for q in mods.values() for ty, _, _ in q[1])]
    return ([m for m in top if 'fpga' in m] or top)[0]


def load(path):
    q = N.read_netlist(path, top=top_of(path), number_pins=True, as_gowin=True)
    g = SimpleNamespace(cells=q.cells, nets=q.nets, KON=q.KON, INVP=q.INVP)
    g.ins, g.out = collections.defaultdict(dict), collections.defaultdict(dict)
    for n, ps in g.nets.items():
        for i, pn in ps:
            ty = g.cells[i][1][:3]
            name = pn if ty in ('ALU', 'LUT', 'MUX') else N.base(pn)
            is_out = name in OUTP or (ty == 'LUT' and pn == 'F')
            (g.out if is_out else g.ins)[i][pn] = n
    g.drv = {n: (i, pn) for i, d in g.out.items() for pn, n in d.items()}
    g.sinks = {n: [q for q in ps if q != g.drv.get(n)] for n, ps in g.nets.items()}
    cell_delays(g, parameters(path))
    g.order = in_order(g.arcs)
    g.first = {}
    for n, ps in g.sinks.items():
        if n in g.drv and g.cells[g.drv[n][0]][1][:3] in ('LUT', 'ALU', 'MUX'):
            r = [i for i, pn in ps if g.cells[i][1][:3] == 'DFF' and pn == 'D']
            if r:
                g.first[n] = r[0]
    free_unequal_pairs(g)
    print(
        'cells', len(g.cells), 'nets', len(g.nets), 'end points', len(g.endp)
    )
    return g


def cell_delays(g, par):
    """launch: net -> (delay, cell); arcs: net -> (from, delay, pin); endp: (net, cell, pin,
    set-up time)"""
    base = N.base
    g.launch, g.arcs, g.endp = {}, collections.defaultdict(list), []
    for i, (_, ty, _, nm) in enumerate(g.cells):
        ins, out, pr = g.ins[i], g.out[i], par.get(nm, {})
        if ty[:3] == 'DFF':
            g.launch.update({n: (0.232, i) for n in out.values()})
            g.endp += [(n, i, pn, 0.035) for pn, n in ins.items() if pn != 'CLK']
        elif ty[:3] == 'LUT':
            for o in out.values():
                g.arcs[o] += [(n, LUT_PIN.get(pn, 0.4), pn) for pn, n in ins.items()]
        elif ty == 'ALU':
            for op, o in out.items():
                for pn, n in ins.items():
                    if pn == 'CIN':
                        t = 0.035 if op == 'COUT' else 0.47
                    else:
                        t = (CARRY_PIN if op == 'COUT' else LUT_PIN).get(pn, 0.5)
                    g.arcs[o].append((n, t, pn))
        elif ty[:4] == 'MUX2':
            for o in out.values():
                g.arcs[o] += [(n, 0.251 if pn == 'S0' else 0.103, pn) for pn, n in ins.items()]
        elif ty[:5] == 'RAM16':
            for o in out.values():
                g.arcs[o] += [
                    (n, 0.517, pn) for pn, n in ins.items() if base(pn) in ('RAD', 'AD')
                ]
            g.endp += [
                (n, i, pn, 0.035) for pn, n in ins.items() if base(pn) not in ('CLK', 'RAD')
            ]
        elif ty in BRAM:
            reg = any(k.startswith('READ_MODE') and v.endswith('1') for k, v in pr.items())
            g.launch.update({o: (0.307 if reg else 2.26, i) for o in out.values()})
            for pn, n in ins.items():
                if base(pn)[:3] != 'CLK':
                    g.endp.append((n, i, pn, 0.087 if base(pn)[:2] in ('CE', 'OC') else 0.035))
        elif ty[:4] == 'MULT' or ty == 'PADD18':
            multiplier(g, i, ins, out, pr, 0.467 if ty == 'PADD18' else 3.76)

    # the constants' address has the whole cycle up to the shared edge (rf_u2x.sv, cmem_2r; band_host.sdc)
    if HALF:
        g.endp = [
            (n, i, pn, su - PERIOD / 2 if 'cmem2x_' in g.cells[i][3] and base(pn) == 'ADB' else su)
            for n, i, pn, su in g.endp
        ]


def multiplier(g, i, ins, out, pr, full):
    def on(*names):
        return any(v.endswith('1') for k, v in pr.items() if k.startswith(names))

    # (MULT36X36 calls its output registers OUT0_REG and OUT1_REG: without them the paths before and behind it were one)
    in_reg, pipe, out_reg = on('AREG', 'A0REG', 'A1REG'), on('PIPE'), on('OUT_REG', 'OUT0_REG', 'OUT1_REG')
    for o in out.values():
        if out_reg or pipe or in_reg:
            g.launch[o] = (0.25 if out_reg else 2.2 if pipe else full, i)
        else:
            for pn, n in ins.items():
                if N.base(pn) not in ('CLK', 'CE', 'RESET'):
                    g.arcs[o].append((n, full, pn))
    for pn, n in ins.items():
        b = N.base(pn)
        if b in ('CE', 'RESET'):
            g.endp.append((n, i, pn, 0.42))
        elif b != 'CLK' and (in_reg or out_reg or pipe):
            # B alone may have its register (MULTADDALU18X18: ports B0 and B1, then the bit)
            two = g.cells[i][1] == 'MULTADDALU18X18'
            b_reg = b[0] == 'B' and on(pn[:2] + 'REG' if two else 'BREG')
            g.endp.append((n, i, pn, 0.25 if in_reg or b_reg else 4.0))


def in_order(arcs):
    """the nets so that each comes after those it hangs on"""
    order, seen = [], set()
    for n in list(arcs):
        stack = [(n, False)]
        while stack:
            x, done = stack.pop()
            if done:
                order.append(x)
            elif x not in seen:
                seen.add(x)
                stack.append((x, True))
                stack += [(a, False) for a, _, _ in arcs.get(x, ()) if a not in seen]
    return order


def controls(g, i):
    """clock, enable and set/reset of a register: a pair of slots shares them"""
    return tuple((g.ins[i].get(p), (i, p) in g.INVP) for p in CONTROL)


def chains(g):
    """carry chains: list of (cells, the carry leaves the chain)"""
    alu = [i for i, c in enumerate(g.cells) if c[1] == 'ALU']
    carry = {g.out[i]['COUT']: i for i in alu if 'COUT' in g.out[i]}
    nxt = {carry[g.ins[i]['CIN']]: i for i in alu if g.ins[i].get('CIN') in carry}
    inner = set(nxt.values())
    r = []
    for i in alu:
        if i in inner:
            continue
        z = [i]
        while z[-1] in nxt:
            z.append(nxt[z[-1]])
        o = g.out[z[-1]].get('COUT')
        r.append((z, o is not None and any(j != z[-1] for j, _ in g.nets.get(o, ()))))
    return r


def free_unequal_pairs(g):
    """behind a carry chain the upper register of a pair with other controls goes free"""
    cut = 0
    for z, _ in chains(g):
        at = {}
        for q, i in enumerate(z, 1):  # a chain starts at slot 1
            n = g.out[i].get('SUM')
            if n in g.first:
                if q % 2 and q - 1 in at and controls(g, at[q - 1]) != controls(g, g.first[n]):
                    del g.first[n]
                    cut += 1
                else:
                    at[q] = g.first[n]
    print('registers taken off a carry chain', cut)


def domain(g, i, pn):
    """'gpu', 'ser' (the clock twice as fast), 'pix' or None: the clock of a pin"""
    ins, ty = g.ins[i], g.cells[i][1]
    if ty in BRAM:
        q = N.base(pn)
        port_b = q in PORT_B or (ty != 'DPB' and q in ('DO', 'OCE', 'RESET'))
        net = ins.get('CLKB' if port_b else 'CLKA')
    else:
        net = next((ins[p] for p in ('CLK', 'CLKA', 'PCLK') if p in ins), None)
    if not net:
        return None
    while net in g.drv and g.cells[g.drv[net][0]][1] in ('INV', 'LUT1'):
        net = next(iter(g.ins[g.drv[net][0]].values()))
    c = net.split('/')[-1].replace('\\', '')
    return 'ser' if 'ser' in c or 'clk2' in c or '126' in c else 'pix' if 'pix' in c else 'gpu'


def graph(g):
    """nets in levels, their launches, and the end points; only what clk_gpu and clk_ser start"""
    launches = {n: (t, i, domain(g, i, g.drv[n][1])) for n, (t, i) in g.launch.items()}
    launches = {n: v for n, v in launches.items() if v[2] in ('gpu', 'ser')}
    level = {n: 0 for n in launches}
    for o in g.order:
        if o not in launches:
            q = [level[a] for a, _, _ in g.arcs.get(o, ()) if a in level]
            if q:
                level[o] = 1 + max(q)
    ends = [(n, i, pn, su, domain(g, i, pn)) for n, i, pn, su in g.endp if n in level]
    ends = [q for q in ends if q[4] in ('gpu', 'ser')]
    return sorted(level, key=lambda n: level[n]), level, launches, ends


def fixed(g, n, i, pn):
    """delay of a connection that does not hang on the places, else None"""
    ty = g.cells[g.drv[n][0]][1]
    inside = (
        (pn == 'CIN' and ty == 'ALU')
        or (g.cells[i][1][:4] == 'MUX2' and pn != 'S0')
        or (pn == 'D' and g.first.get(n) == i)
    )
    return 0.0 if inside else None


# HALF=1: a circuit that reads the register files at the edge between (rf_u2x.sv): half a clk_gpu from one clock to the other, both ways
HALF = os.environ.get('HALF', '0') == '1'
# what a wire takes more than its distance says, by the kind of pin (ns): means of a routed placement against the table
PIN_OUT = {'MULT': 0.2, 'RAM1': 0.6}
PIN_IN = {
    ('MULT', 'A'): 0.45, ('MULT', 'B'): 0.45, ('MUX2', 'S'): 1.0, ('ALU', 'I'): 0.35, ('DPB', 'ADA'): 0.15, ('DPB', 'ADB'): 0.3,
    ('RAM1', 'RAD'): 0.3, ('RAM1', 'WAD'): 0.35, ('RAM1', 'WRE'): 0.4,
}  # fmt: skip


def extra(g, n, i, pn):
    """a carry that leaves or enters a chain through the logic goes through one more adder"""
    leaves = 0.47 if g.drv[n][1] == 'COUT' else 0.0
    return (
        leaves
        + (0.47 if pn == 'CIN' and g.cells[i][1] == 'ALU' else 0.0)
        + PIN_OUT.get(g.cells[g.drv[n][0]][1][:4], 0.0)
        + PIN_IN.get((g.cells[i][1][:4], re.sub(r'\d.*|\[.*', '', pn)), 0.0)
        + (0.5 if g.cells[i][1] == 'MULT36X36' else 0.0)  # 72 wires into one site: many go a long way round
    )


class Timing:
    """arrival, required time and slack for a placement P (row, column of every cell); dt: wire
    delay by distance (rows * 184 + columns)"""

    def __init__(self, g, P, dt):
        self.g, self.P, self.dt = g, P, dt
        self.nodes, level, launches, self.ends = graph(g)
        self.at = {'gpu': {}, 'ser': {}}
        self.come = {}  # (clock, net) -> the net and pin its latest signal comes through
        self.use = {}
        for n in self.nodes:
            if n in launches:
                t, _, c = launches[n]
                self.at[c][n] = t
                continue
            i = g.drv[n][0]
            v = []
            for a, t, pn in g.arcs[n]:
                if a in level:
                    w = self.wire(a, i, pn)
                    v.append((max(q.get(a, -1e9) for q in self.at.values()) + w, pn, a, t, w))
            if g.cells[i][1][:3] == 'LUT':
                v.sort(key=lambda q: -q[0])
                v = [q[:3] + (LUT_RANKED[r],) + q[4:] for r, q in enumerate(v)]
            self.use[n] = [(a, w + t) for _, _, a, t, w in v]
            for c, A in self.at.items():
                z = [(A[a] + w + t, a, pn) for _, pn, a, t, w in v if a in A]
                if z:
                    self.come[c, n] = m = max(z)
                    A[n] = m[0]

    def wire(self, n, i, pn):
        f = fixed(self.g, n, i, pn)
        if f is not None:
            return f
        a, b = self.P[self.g.drv[n][0]], self.P[i]
        return self.dt[abs(a[0] - b[0]) * 184 + abs(a[1] - b[1])] + extra(self.g, n, i, pn)

    def end_slacks(self):
        """(slack, launch clock, latch clock, net, cell, pin) of every end point"""
        for n, i, pn, su, e in self.ends:
            for c, A in self.at.items():
                if n in A:
                    t = PERIOD / 2 if c == e == 'ser' or HALF and 'ser' in (c, e) else PERIOD
                    yield t - su - A[n] - self.wire(n, i, pn), c, e, n, i, pn

    def cell_slacks(self):
        slack = [99.0] * len(self.g.cells)
        need = {'gpu': {}, 'ser': {}}
        for s, c, _, n, i, _ in self.end_slacks():
            need[c][n] = min(need[c].get(n, 99), s + self.at[c][n])
            slack[i] = min(slack[i], s)
        for n in reversed(self.nodes):
            for c, R in need.items():
                if n in R and n in self.at[c]:
                    i = self.g.drv[n][0]
                    slack[i] = min(slack[i], R[n] - self.at[c][n])
                    for a, w in self.use.get(n, ()):
                        if a in self.at[c]:
                            R[a] = min(R.get(a, 99), R[n] - w)
        return slack