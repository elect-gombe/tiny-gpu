"""The circuit for the simulator (gsim.cpp).

Every input pin twice: its source by the synthesized netlist (side A), and the source found by
following the wires back from the pin, or by the fixed neighbour links (side B); with slow and fast
delays. load() works it out, write() puts it into a file."""

import collections, pickle, re

import analysis
from delays import cls, ln
from design import cells, glob0, inpins, outw, pin_name, pos, typ
from hold_model import arcf, ccf, clkf, holdt, lutf
from netlist import MODULE, full_name, read_netlist, verilog_int
from setup_model import SDF, arcs, cc, clk, clkat, drvr, isout, lut, mods, need, pin, wire

KON = {}  # (cell, pin) -> constant
INVP = set()  # (cell, pin) that are read inverted
PF = {}  # path/name of a cell -> its parameters, block RAM contents too
net = {}  # net -> number in the simulator's file, from 1
byo = {}  # (cell, output) -> net
root = {}  # wire -> the outputs that drive it
at = collections.defaultdict(list)  # (row, column, slot) -> cells
used = collections.defaultdict(list)  # LUT or adder -> (letter, pin) as our wires have them
src = {}  # (cell, pin) -> (source on side A, on side B), each net * 2 + inverted
why = collections.Counter()
ex = {}


def read_parameters(netlist):
    par_full = {}
    for m in MODULE.finditer(open(netlist).read()):
        d = collections.defaultdict(dict)
        for q in re.finditer(r'defparam\s+(\\?\S+)\s*\.(\w+)\s*=\s*([^;]+);', m[2]):
            d[q[1]][q[2]] = q[3].strip('" \n')
        par_full[m[1]] = d

    def walk2(m, path):
        for ty, n in mods[m][1]:
            if ty in mods:
                walk2(ty, path + '/' + n)
            else:
                PF[path + '/' + n] = par_full[m].get(n, {})

    walk2('top_x138', '')


def P1(i):
    """parameters of cell i; the upper half of a wide block RAM has those of the lower one"""
    return PF.get(cells[i][2] + '/' + cells[i][3].replace('gowin_add_SDPB_', ''))


def slot(y, x, s, kinds):
    for j in at.get((y, x, s), ()):
        if cells[j][1][: len(kinds)] == kinds or cells[j][1][:3] in kinds.split(','):
            return j
    return None


def phys(i, p):
    """the output that really reaches pin p, by wires and fixed links only"""
    t = typ(i)
    y, x, s = pos[i]
    if t[:4] == 'MUX2' and p[0] == 'I':
        k = t[-1]
        z = {
            '5': ((0, 0), (0, 1)),
            '6': ((0, 1), (0, -1)),
            '7': ((0, 2), (0, -2)),
            '8': ((1, -4), (0, -4)),
        }[k][int(p[1])]
        j = slot(y, x + z[0], s + z[1], 'LUT' if k == '5' else 'MUX2')
        return (j, 'F' if k == '5' else 'O') if j is not None else None
    if t == 'ALU' and p == 'CIN':
        b = (y, x, s - 1) if s else (y, x - 1, 5)
        j = slot(*b, 'ALU')
        n0 = pin[i][p]
        if j is not None and drvr[n0][1] == 'COUT':
            return j, 'COUT'
    # the neighbour in the DSP row
    if p.startswith(('CASI', 'SIA', 'SIB')):
        want = drvr[pin[i][p]]
        j = want[0]
        dy, dx = pos[j][0] - y, x - pos[j][1]
        why['DSP cascade link, tiles between', (dy, dx)] += 1
        return want if dy == 0 and dx in (1, 2, 3, 4, 5, 6, 9) or dy == 0 else None
    c = inpins(i, p)
    lt = cc.get((i, p), (0, 0, None))[2]
    if lt == '-' or t[:3] == 'DFF' and p == 'D' and not any(wire(glob0(*q))[0] in root for q in c):
        # the cell in the register's own slot
        for j in at[y, x, s]:
            for o in ('F', 'SUM', 'O'):
                if j != i and pin[j].get(o) == pin[i][p]:
                    return j, o
        for j in at[y, x, s - 1] if s else at[y, x - 1, 5]:
            if typ(j) == 'ALU' and pin[j].get('COUT') == pin[i][p]:
                return j, 'COUT'
        for z in range(6):
            for j in at[y, x, z]:
                if typ(j)[:5] == 'RAM16':
                    for o, n in pin[j].items():
                        if o[:2] == 'DO' and int((o + '0')[2]) == s and n == pin[i][p]:
                            return j, o
        return None
    got = {}
    # A..D belong to the other cell of the slot
    if (
        t[:3] == 'DFF'
        and p == 'D'
        and any(cells[j][1][:3] in ('LUT', 'ALU', 'RAM', 'MUX') for j in at[y, x, s])
    ):
        c = [q for q in c if q[2][:3] == 'SEL']
    for q in c:
        r = wire(glob0(*q))[0]
        if r in root and glob0(*q) != r:
            got[q[2]] = root[r]
    if t == 'ALU' and p == 'CIN':
        b = (y - 1, x - 1, s - 1) if s else (y - 1, x - 2, 5)
        r = {wire(glob0(b[0], b[1], z + str(b[2])))[0] for z in 'BD'} | {
            wire(glob0(y - 1, x - 1, f'D{s}'))[0]
        }
        r = [root[z] for z in r if z in root]
        r = [z for z in r if drvr[pin[i][p]] in z]
        return drvr[pin[i][p]] if r else None
    # whichever letter carries it: the tool writes the table to match
    if t[:3] == 'LUT' or t == 'ALU':
        for w, r in got.items():
            if drvr[pin[i][p]] in r:
                used[i].append((w, p))
                return drvr[pin[i][p]]
        return None
    # alone in its slot: the empty LUT passes one of A..D on, the others are idle
    if t[:3] == 'DFF' and p == 'D' and any(drvr[pin[i][p]] in r for r in got.values()):
        return drvr[pin[i][p]]
    for w, r in got.items():
        return drvr[pin[i][p]] if drvr[pin[i][p]] in r else r[0]
    return None


def load(args, sdf=None):
    """args as of sta.py: DESIGN.pickle NETLIST.vg TR.pickle [ROUTE NAMES]"""
    analysis.run(args, hold=True, sdf=sdf)
    # constants and inverted pins, from the netlist reader itself
    N = read_netlist(args[1], number_pins=True)
    assert len(N.cells) == len(cells)
    KON.update(N.KON)
    INVP.update(N.INVP)
    read_parameters(args[1])
    for n, q in drvr.items():
        net[n] = len(net) + 1
        byo[q] = n
    for (i, p), n in byo.items():
        for q in outw(i, p) if pos[i] else ():
            root.setdefault(glob0(*q), []).append((i, p))
    for i, q in enumerate(pos):
        if q:
            at[tuple(q)].append(i)
    link_pins()


def link_pins():
    """fills src: where every input pin gets its signal from, on both sides"""
    for i, ps in pin.items():
        for p, n in ps.items():
            if isout(p) or n not in drvr or typ(i) in ('OBUF', 'PLL', 'IBUF'):
                continue
            a = net[n] * 2 + ((i, p) in INVP)
            b = a
            if not p.startswith('CLK') and typ(drvr[n][0]) not in ('IBUF', 'PLL'):
                g = phys(i, p)
                lb = (
                    SDF
                    and g != drvr[n]
                    and any(
                        (lambda r: r and (cls(ln(r))[:2] == 'LB' or ln(r)[:5] == 'SPINE'))(
                            wire(glob0(*q))[0]
                        )
                        for q in inpins(i, p)
                    )
                )
                if lb and (i, p) not in SDF:
                    why['over a long line, not in the sdf: rough delay'] += 1
                elif (g is None or lb) and SDF and (i, p) in SDF:
                    why['over a long line, link and delay from the sdf'] += 1
                elif g is None and SDF:
                    why[
                        'way not found, link taken from the netlist: '
                        + typ(i)
                        + '.'
                        + re.sub(r'\d+$', '#', p)
                    ] += 1
                elif g is None:
                    why['NOT REACHED ' + typ(i) + '.' + re.sub(r'\d+$', '#', p)] += 1
                    ex.setdefault(typ(i) + p, (pin_name(i, p), pos[i], drvr[n], typ(drvr[n][0])))
                    b = 0
                elif g != drvr[n]:
                    why['WRONG SOURCE ' + typ(i) + '.' + re.sub(r'\d+$', '#', p)] += 1
                    ex.setdefault(
                        ('wrong', pin_name(i, p)),
                        (
                            pos[i],
                            drvr[n],
                            typ(drvr[n][0]),
                            pos[drvr[n][0]],
                            g,
                            typ(g[0]),
                            pos[g[0]],
                            [(cells[j][1], cells[j][3]) for j in at[tuple(pos[i])]],
                            [
                                (q[2], wire(glob0(*q))[0] in root and root[wire(glob0(*q))[0]][:1])
                                for q in inpins(i, p)
                            ],
                        ),
                    )
                    b = net[byo[g]] * 2 + ((i, p) in INVP)
                else:
                    why['pins that match'] += 1
            src[i, p] = (a, b)
    bad = sum(len({w for w, _ in v}) != len({p for _, p in v}) for v in used.values())
    print(
        'SIM pins:',
        dict(why),
        '| LUTs with two pins on one input',
        bad,
        '| examples',
        list(ex.items())[:4],
    )


# ---- the simulator's file: cells with pins, delays (ps) and what the kind needs
# side B as fsgnet.py read it from a bitstream; empty = side B from the netlist and our wires
FILE = {}  # (cell, input) -> source on side B; WAD0..3 of a RAM16S4: its write address
TABLES = {}  # LUT -> (its table, the sources of its inputs A..D)
SETS = {}  # register -> 1 if it is set, 0 if it is reset
extra = []  # tables no cell of the netlist owns: (table, number of its output, sources, slot)
ORD = collections.defaultdict(list)  # cell -> its pins in the order of the file
OUTS = collections.defaultdict(list)


def ps(v):
    return int(round(v * 1000))


def number(v):
    return verilog_int(v) if v else 0


def words(v):
    return ' '.join(map(str, v))


def inp(i, p, side_b=None):
    """an input: source on side A and B, slow rise and fall, fast rise and fall. side_b: its name in
    FILE"""
    ORD[i].append(p)
    a, b = src.get((i, p), (KON.get((i, p), 0),) * 2)
    b = FILE.get((i, side_b or p), b)
    x, y, _ = cc.get((i, p), (0.0, 0.0, '-'))
    u, v, _ = ccf.get((i, p), (0.0, 0.0, '-'))
    return words((a, b, ps(x), ps(y), ps(max(u, 0)), ps(max(v, 0))))


def inps(i, pins):
    return ' '.join(inp(i, p) for p in pins)


def outp(i, p):
    OUTS[i].append(p)
    return net.get(byo.get((i, p)), 0)


def outps(i, pins):
    return words(outp(i, p) for p in pins)


def delays_to(i, o, pl):
    """the arcs into output o from the pins pl: "A n", then n times index, slow rise and fall, fast
    rise and fall"""
    f = {p: (x, y) for p, x, y in arcf(i, o)}
    r = []
    for p, x, y in arcs(i, o):
        if p[:3] == 'clk':
            continue
        u, v = f.get(p, (x, y))
        w = cc.get((i, p), (0, 0, 'A'))[2]
        w = w[0] if w and w[0] in 'ABCD' else 'A'
        if x is None:
            x, y = lut(w, pos[i][2] > 5)
            u, v = lutf(w, pos[i][2] > 5)
        r.append(words((pl.index(p), ps(x), ps(y), ps(u), ps(v))))
    return 'A %d %s' % (len(r), ' '.join(r))


def clock_to(i, o):
    """clock to output"""
    a = [q[1:] for q in arcs(i, o) if q[0][:3] == 'clk']
    b = [q[1:] for q in arcf(i, o) if q[0][:3] == 'clk']
    a = a[0] if a else (0.5, 0.5)
    b = b[0] if b else (0.2, 0.2)
    return words((ps(a[0]), ps(a[1]), ps(b[0]), ps(b[1])))


def windows(i, pins):
    """set-up (rise, fall) and hold (rise, fall) of every pin"""
    return ' '.join(window(i, p) for p in pins)


def window(i, p):
    q = need(i, p) or (0.0, 0.0)
    h = holdt(i, p) or (-9.0, -9.0)
    w = cc.get((i, p), (0, 0, '-'))[2] or '-'
    if typ(i)[:3] == 'DFF' and p == 'D':
        d = drvr.get(pin[i].get('D'))
        td = typ(d[0]) if d else ''
        if w[0] in 'ABCD':
            q = tuple(z + max(lut(w[0], pos[i][2] > 5)) for z in q)
            h = tuple(z - min(lutf(w[0], pos[i][2] > 5)) for z in h)
        elif w[:3] == 'SEL':
            q = (0.205, 0.262)
            h = (-0.048, -0.061)
        elif td[:4] == 'MUX2':
            q = (-0.009, -0.011)
    return words((ps(q[0]), ps(q[1]), ps(h[0]), ps(h[1])))


def clock(i, p):
    """which clock (1 = rf), and when it arrives, slow and fast"""
    c = clk(i, p)
    if not c or not pos[i]:
        return '0 7700 3300'
    return words((1 if c == 'rf' else 0, ps(clkat(i, p, c)), ps(clkf(i, p, c))))


def bus(p, n):
    return [p] if n == 1 else [f'{p}{k}' for k in range(n)]


def write_lut(i, t, q, two_tables):
    k = int(t[3])
    ini = number(q.get('INIT', "2'h1" if t == 'LUT1' else '0'))
    if i not in TABLES:
        pl = [f'I{z}' for z in range(k)]
        head = f'L {k} {ini} {ini}' if two_tables else f'L {k} {ini}'
        return f'{head} {outp(i, "F")} {inps(i, pl)} {delays_to(i, "F", pl)}\n'
    # all four inputs, in the order A..D: side A by the netlist, side B as the file has them
    table, sources = TABLES[i]
    z = []
    a = []
    by_letter = {}
    for h in range(k):
        p = (i, f'I{h}')
        if p in cc and cc[p][2]:
            by_letter[cc[p][2][0]] = (cc[p], ccf.get(p, (0, 0)))
    for h, letter in enumerate('ABCD'):
        p = (i, f'I{h}')
        sa = src.get(p, (KON.get(p, 0),))[0] if h < k else 0
        d, u = by_letter.get(letter, ((0, 0), (0, 0)))
        z.append(words((sa, sources[h], ps(d[0]), ps(d[1]), ps(max(u[0], 0)), ps(max(u[1], 0)))))
        hi = pos[i][2] > 5
        a.append(words((h, *(ps(v) for v in lut(letter, hi) + lutf(letter, hi)))))
    return f'L 4 {ini} {table} {outp(i, "F")} {" ".join(z)} A 4 {" ".join(a)}\n'


def write_adder(i, t, q, two_tables):
    pl = ['I0', 'I1', 'I3', 'CIN']
    a, b = delays_to(i, 'SUM', pl), delays_to(i, 'COUT', pl)
    mode = int(q.get('ALU_MODE', '0'))
    return f'A {mode} {outps(i, ["SUM", "COUT"])} {inps(i, pl)} {a} {b}\n'


def write_mux(i, t, q, two_tables):
    pl = ['I0', 'I1', 'S0']
    return f'M {outp(i, "O")} {inps(i, pl)} {delays_to(i, "O", pl)}\n'


def write_register(i, t, q, two_tables):
    pl = ['D', 'CE', 'RESET' if t == 'DFFRE' else 'SET']
    sets = int(t == 'DFFSE')
    # bit 0: side A, bit 1: side B
    if two_tables:
        sets += 2 * SETS.get(i, sets)
    head = f'F {sets} {outp(i, "Q")} {clock(i, "CLK")} {clock_to(i, "Q")}'
    return f'{head} {inps(i, pl)} {windows(i, pl)}\n'


def write_small_ram(i, t, q, two_tables):
    w = int(t[-1])
    one_address = t == 'RAM16S4'
    ra = bus('AD' if one_address else 'RAD', 4)
    wa = bus('AD' if one_address else 'WAD', 4)
    do = bus('DO', w)
    rest = ['WRE'] + bus('DI', w)
    r = [f'R {w} {outps(i, do)} {clock(i, "CLK")} {inps(i, ra)}']
    r += [inp(i, p, f'WAD{k}') for k, p in enumerate(wa)]
    r += [inps(i, rest), windows(i, wa + rest)]
    r += [delays_to(i, o, ra) for o in do]
    return ' '.join(r) + '\n'


def write_block_ram(i, t, q, two_tables):
    """port A, port B: width, output register, block select, pins"""
    dp = t == 'DPB'
    nb = 18 if t == 'SDPX9B' else 16
    widths = [int(q.get('BIT_WIDTH_0', 16)), int(q.get('BIT_WIDTH_1', 16))]
    # xx, yy, zz: pins this kind does not have, on 0, on 1 and on 0
    KON[i, 'yy'] = 1
    A = [f'ADA{k}' for k in range(14)] + [f'BLKSELA{k}' for k in range(3)]
    A += ['CEA', 'OCEA', 'RESETA', 'WREA'] if dp else ['CEA', 'xx', 'xx', 'yy']
    A += [('DIA' if dp else 'DI') + str(k) for k in range(nb)]
    B = [f'ADB{k}' for k in range(14)] + [f'BLKSELB{k}' for k in range(3)]
    B += ['CEB', 'OCEB', 'RESETB', 'WREB'] if dp else ['CEB', 'OCE', 'RESET', 'xx']
    B += [('DIB' if dp else 'zz') + str(k) for k in range(nb)]
    r = ['B %d %d' % (nb, int(widths[0] == 32) + 2 * int(widths[1] == 32))]
    for k, pl, o, mode in (
        (0, A, 'DOA' if dp else 'none', 'READ_MODE0'),
        (1, B, 'DOB' if dp else 'DO', 'READ_MODE1' if dp else 'READ_MODE'),
    ):
        os_ = [o + str(z) for z in range(nb)]
        first = next((z for z in os_ if (i, z) in byo), None)
        ck = 'CLK' + 'AB'[k]
        r.append(words((min(widths[k], nb), number(q.get(mode, '0')))))
        r.append(f'{number(q.get(f"BLK_SEL_{k}", "0"))} {clock(i, ck)}')
        r.append(clock_to(i, first) if first else '500 500 200 200')
        r += [outps(i, os_), inps(i, pl), windows(i, pl)]
    ini = [(int(z[9:], 16), verilog_int(v)) for z, v in q.items() if z[:9] == 'INIT_RAM_']
    return ' '.join(r) + f' I {len(ini)} ' + ' '.join('%d %064x' % z for z in ini) + '\n'


def write_multiplier(i, t, q, two_tables):
    kd = {'MULTALU27X18': 0, 'MULT27X36': 1, 'MULT12X12': 2}[t]
    na, nbb, no = ((27, 18, 48), (27, 36, 63), (12, 12, 24))[kd]
    mu = [f'A{k}' for k in range(na)] + [f'B{k}' for k in range(nbb)]
    os_ = [f'DOUT{k}' for k in range(no)]
    if kd == 0:
        mu += [f'C{k}' for k in range(48)]
        mu += [f'SIA{k}' for k in range(27)] + [f'CASI{k}' for k in range(48)]
        os_ += [f'CASO{k}' for k in range(48)] + [f'SOA{k}' for k in range(27)]
    mu += ['CE0', 'RESET0']
    # either name may be in the netlist
    for z, short in (('CE0', 'CE'), ('RESET0', 'RESET')):
        if (i, z) not in src and (i, short) in src:
            src[i, z] = src[i, short]
            cc[i, z] = cc.get((i, short), (0, 0, '-'))
            ccf[i, z] = ccf.get((i, short), (0, 0, '-'))
    registers = [
        int(q.get(x + '_CLK', 'BYPASS') != 'BYPASS') for x in ('AREG', 'BREG', 'PREG', 'OREG')
    ]
    selects = [
        number(q.get('A_SEL', '0')),
        number(q.get('C_SEL', '1')) if kd == 0 else 0,
        number(q.get('CASI_SEL', '0')),
        number(q.get('ADD_SUB_0', '0')),
    ]
    r = ['X', words([kd] + registers + selects), clock(i, 'CLK'), f'{len(os_)} {outps(i, os_)}']
    r += [f'{len(mu)} {inps(i, mu)}', windows(i, mu)]
    for o in os_:
        there = (i, o) in byo
        r.append('K ' + (clock_to(i, o) if there else '500 500 200 200'))
        r.append(delays_to(i, o, mu) if there else 'A 0 ')
    return ' '.join(r) + '\n'


WRITERS = {
    'LUT': write_lut,
    'ALU': write_adder,
    'MUX': write_mux,
    'DFF': write_register,
    'RAM': write_small_ram,
    'DPB': write_block_ram,
    'SDP': write_block_ram,
    'MUL': write_multiplier,
    'IBU': lambda i, *_: f'I {outp(i, "O")}\n',
    'PLL': lambda i, *_: f'P {outp(i, "LOCK")}\n',
}


def write(path, two_tables=False):
    """PATH, PATH.names and PATH.ord. two_tables: every LUT with a table for side A and one for side
    B, every register with a set/reset value for each: for a side B read from a bitstream"""
    with open(path, 'w') as f:
        f.write('%d %d\n' % (len(cells) + len(extra), len(net) + 1 + len(extra)))
        for i, c in enumerate(cells):
            w = WRITERS.get(c[1][:3])
            f.write(w(i, c[1], P1(i) or {}, two_tables) if w else 'O\n')
        for v, k, z, _ in extra:
            pins = ' '.join('0 %d 0 0 0 0' % q for q in z)
            f.write(f'L 4 0 {v} {k} {pins} A 4 0 0 0 0 0 1 0 0 0 0 2 0 0 0 0 3 0 0 0 0\n')
    with open(path + '.names', 'w') as f:
        for c in cells:
            f.write(full_name(c) + ' ' + c[1] + '\n')
        for _, _, _, slot_ in extra:
            f.write('table_of_slot_R%dC%d_%d LUT4\n' % slot_)
    print('SIM written', dict(collections.Counter(c[1] for c in cells)))
    with open(path + '.ord', 'wb') as f:
        pickle.dump((dict(ORD), dict(OUTS), KON, cells), f)
