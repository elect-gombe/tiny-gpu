# fscheck.py OUR.dump GOWIN.dump GOWIN.let NETS GRAPH.names [OUR.let OUR_NETS] (NETS.who beside it;
# the last two when cells moved away from Gowin's placement) : does every logic table give the
# netlist's function for ALL values on its four inputs, whichever wires they hang on?
# and does every other pin (adders, small and large memories, DSP, PLL, clock, enable, reset, SEL)
# hang on the same source as in Gowin's file?
# The output wires of blocks come from the pin tables; every one of them is held against what all
# its sinks in GOWIN's file have in common. Exit code 1 when anything is wrong.
import sys, pickle, collections, itertools, re
import fsreg

O, G, L = (pickle.load(open(f, 'rb')) for f in sys.argv[1:4])
cells, pos, pin, drvr, KON, INVP, PF = (
    L[k] for k in ('cells', 'pos', 'pin', 'drvr', 'KON', 'INVP', 'PF')
)
FAULT = collections.Counter()


def ih(v):
    return (
        int(v.split("'h")[-1], 16)
        if "'h" in v
        else int(v.split("'b")[-1], 2)
        if "'b" in v
        else int(v)
    )


at = collections.defaultdict(list)
kind = collections.defaultdict(list)
for i, z in enumerate(pos):
    if z:
        at[tuple(z)].append(i)
        kind[z[0] - 1, z[1] - 1].append((cells[i][1], z[2]))
LINE = re.compile(r'R\d+C\d+_(LB|SPINE|LT|GB|GT|LWSPINE|CBRIDGE|PCLK)')
CELL = re.compile(r'R(\d+)C(\d+)_(F|Q|OF)(\d)$')


def outw(i, o):
    if not pos[i]:
        return None
    y, x, s = pos[i]
    t = cells[i][1]
    if t[:3] == 'LUT' or o == 'SUM':
        return f'R{y}C{x}_F{s}'
    if t[:3] == 'DFF':
        return f'R{y}C{x}_Q{s}'
    if t[:4] == 'MUX2':
        return f'R{y}C{x}_OF{s}'
    if t[:5] == 'RAM16':
        return f'R{y}C{x}_F{(o + "0")[2]}'
    if o == 'COUT':
        return f'R{y}C{x}_F{s + 1}' if s < 5 else f'R{y}C{x + 1}_F0'
    return None


SRC = {n: outw(i, o) for n, (i, o) in drvr.items()}
known = {w for w in SRC.values() if w}
nm_ = open(sys.argv[5]).read().split()


def wires(NF):
    """net -> the wire it starts on, from a .net file and its .who"""
    r = {}
    for n, l in zip(open(NF + '.who').read().split('\n'), open(NF).read().split('\n')[1:]):
        if l:
            k = int(l.split()[0])
            r[n] = f'R{k // 141 // 182 + 1}C{k // 141 % 182 + 1}_{nm_[k % 141]}'
    return r


NW = wires(sys.argv[4])


def lutpins(i):
    k = int(cells[i][1][3])
    con = {}
    ns = []
    for z in range(k):
        if (i, f'I{z}') in KON:
            con[z] = KON[i, f'I{z}']
        else:
            ns.append((z, pin[i].get(f'I{z}')))
    return con, ns


# outputs of blocks and pads: what all their sinks in Gowin's file have in common
# the output of an empty cell in a logic tile: Gowin hangs unused inputs there, it is never a block
# or a pad
C = {}


def silent(w):
    return (lambda m: m is not None and (int(m[1]) - 1, int(m[2]) - 1, 0) in G['T'])(CELL.match(w))


def narrow(n, c):
    C[n] = C[n] & c if n in C else set(c)


for r in range(2):
    for i, c in enumerate(cells):
        if not pos[i] or c[1][:3] not in ('LUT', 'DFF'):
            continue
        y, x, s = pos[i]
        cand = {
            G['PIN'][y - 1, x - 1, q]
            for q in [z + str(s) for z in 'ABCD'] + ([f'SEL{s}'] if c[1][:3] == 'DFF' else [])
            if (y - 1, x - 1, q) not in G['DF']
        }
        cand = {
            w
            for w in cand
            if w not in known and w not in ('VCC', 'VSS') and not LINE.match(w) and not silent(w)
        }
        m = (
            {n for _, n in lutpins(i)[1] if SRC.get(n, 0) is None}
            if c[1][:3] == 'LUT'
            else {n for n in (pin[i].get('D'),) if SRC.get(n, 0) is None}
        )
        if c[1][:3] == 'DFF' and any(
            cells[j][1][:3] in ('LUT', 'ALU', 'RAM', 'MUX') for j in at[y, x, s] if j != i
        ):
            continue
        for n in m:
            narrow(n, cand - {next(iter(C[k])) for k in m if k != n and len(C.get(k, ())) == 1})
# one wire belongs to one net
for r in range(40):
    one = {next(iter(v)): n for n, v in C.items() if len(v) == 1}
    ch = 0
    for n, v in C.items():
        if len(v) > 1:
            w = {q for q in v if one.get(q, n) == n}
            if w != v:
                C[n] = w
                ch = 1
    if not ch:
        break
BS = {n: next(iter(v)) for n, v in C.items() if len(v) == 1}
print(
    'outputs of blocks and pads feeding logic',
    len(C),
    'wire known for sure',
    len(BS),
    'several possible',
    sum(len(v) > 1 for v in C.values()),
    'none',
    sum(not v for v in C.values()),
    'a wire twice',
    len(BS) - len(set(BS.values())),
)
k1 = [n for n in C if n in NW]
no = [(n, NW[n], sorted(C[n])[:4]) for n in k1 if C[n] and NW[n] not in C[n]]
un = [n for n in C if n not in NW and SRC.get(n, 0) is None]
print(
    '   of them in the pin tables',
    len(k1),
    "| wire agrees with Gowin's file",
    sum(NW[n] in C[n] for n in k1),
    'nothing to compare (long line)',
    sum(not C[n] for n in k1),
    'DISAGREES',
    len(no),
    no[:3],
    '| cell outputs in the net list that differ from the rule',
    sum(1 for n, w in NW.items() if SRC.get(n) and SRC[n] != w),
    '| not in the tables',
    len(un),
    un[:6],
)
FAULT['block outputs'] += len(no)
for n, w in NW.items():
    if SRC.get(n, 0) is None:
        SRC[n] = w
        known.add(w)
BS = {n: w for n, w in BS.items() if n in un}
C = {n: v for n, v in C.items() if n in un}
# the PLL's lock reaches only set/reset pins: its wire is the one Gowin leads there
for i, c in enumerate(cells):
    for p in ('SET', 'RESET'):
        n = pin[i].get(p) if c[1][:3] == 'DFF' and pos[i] else None
        if n in drvr and cells[drvr[n][0]][1] == 'PLL':
            w = G['PIN'][pos[i][0] - 1, pos[i][1] - 1, f'LSR{min(pos[i][2] // 2, 2)}']
            un = set(un) | {n}
            if CELL.match(w) and w not in known and BS.get(n, w) == w:
                BS[n] = w
            else:
                C.setdefault(n, {w})
                BS.pop(n, None)
print('   pads and PLL: the wire', {n: BS.get(n, ('NOT KNOWN', sorted(C.get(n, ())))) for n in un})
pickle.dump({n: BS[n] for n in un if n in BS}, open(sys.argv[3] + '.pads', 'wb'))
FAULT['pad wire not known'] += sum(n not in BS for n in un)


def bywire():
    m = collections.defaultdict(set)
    for q in (SRC, BS):
        for n, w in q.items():
            if w:
                m[w].add(n)
    return m


# which nets a wire carries in Gowin's placement; the clock of every register group there
netG = bywire()
posG = pos
MVC = set()
CH = set()
clkG = {}
for i, z in enumerate(pos):
    if z and cells[i][1][:3] == 'DFF':
        clkG.setdefault((z[0] - 1, z[1] - 1, min(z[2] // 2, 2)), set()).add(pin[i].get('CLK'))


def ourplace():
    """from here on: our placement"""
    global pos, at, kind, SRC, known, MVC, CH
    L2 = pickle.load(open(sys.argv[6], 'rb'))
    assert [c[1:] for c in L2['cells']] == [c[1:] for c in cells]
    pos = L2['pos']
    MVC = {i for i in range(len(cells)) if tuple(pos[i] or ()) != tuple(posG[i] or ())}
    CH = fsreg.changes(cells, posG, pos)
    at = collections.defaultdict(list)
    kind = collections.defaultdict(list)
    for i, z in enumerate(pos):
        if z:
            at[tuple(z)].append(i)
            kind[z[0] - 1, z[1] - 1].append((cells[i][1], z[2]))
    SRC = {n: outw(i, o) for n, (i, o) in drvr.items()}
    N2 = wires(sys.argv[7])
    no = sum(1 for n, w in N2.items() if SRC.get(n) and SRC[n] != w)
    for n, w in N2.items():
        if SRC.get(n, 0) is None:
            SRC[n] = w
    known = {w for w in SRC.values() if w}
    print(
        '== cells that moved',
        len(MVC),
        dict(collections.Counter(cells[i][1] for i in MVC)),
        '| slots with other cells',
        len(CH),
        '| cell outputs in our net list that differ from the rule',
        no,
    )
    FAULT['net list'] += no


def good(t, ini, ns, con, nets, on, i):
    free = [j for j in range(4) if not any(j in v for v in on.values())]
    for vals in itertools.product((0, 1), repeat=len(nets)):
        v = dict(zip(nets, vals))
        x = sum((v[n] ^ ((i, f'I{z}') in INVP)) << z for z, n in ns) + sum(
            b << z for z, b in con.items()
        )
        want = ini >> x & 1
        a0 = sum(v[n] << j for n in nets for j in set(on[n]))
        for f in itertools.product((0, 1), repeat=len(free)):
            if (t >> (a0 | sum(b << j for b, j in zip(f, free))) & 1) != want:
                return False
    return True


passes = {sum((a >> j & 1) << a for a in range(16)): j for j in range(4)}
# sources of nets that Gowin sends over a long line
LNN = collections.Counter()


def check(D, tag, mine):
    PIN, T, SD = D['PIN'], D['T'], D['SD']
    ours = set()
    KM = collections.Counter()
    R_ = fsreg.Rule(cells, pos, pin, KON, INVP)
    K = collections.Counter()
    ex = collections.defaultdict(list)

    def viali(n):
        LNN[SRC.get(n) or BS.get(n)] += not mine

    def bad(k, e):
        K['WRONG: ' + k] += 1
        ex[k].append(e)
        FAULT[tag] += 1

    def places(n, W):
        w = SRC.get(n) or BS.get(n)
        return (
            [j for j, q in enumerate(W) if q == w]
            if w
            else [j for j, q in enumerate(W) if q in C.get(n, ())]
        )

    for i, c in enumerate(cells):
        if not pos[i]:
            continue
        y, x, s = pos[i]
        ty = c[1][:3]
        K0 = K.copy() if i in MVC else None
        if ty == 'LUT':
            ours.add((y - 1, x - 1, s))
            con, ns = lutpins(i)
            ini = ih(PF[i].get('INIT', "2'h1" if c[1] == 'LUT1' else '0'))
            W = [PIN[y - 1, x - 1, q + str(s)] for q in 'ABCD']
            nets = sorted({n for _, n in ns}, key=str)
            on = {n: places(n, W) for n in nets}
            miss = [n for n in nets if not on[n]]
            t = T[y - 1, x - 1, s]
            e = (i, c[1], c[3][:30], pos[i], '%04x' % t, PF[i].get('INIT'), W, miss[:2])
            if miss:
                ln = [j for j, w in enumerate(W) if LINE.match(w)]
                ok = len(ln) >= len(miss) and any(
                    good(t, ini, ns, con, nets, dict(on, **{n: [j] for n, j in zip(miss, a)}), i)
                    for a in itertools.permutations(ln, len(miss))
                )
                if ok and not mine:
                    K['table right, an input over a long line'] += 1
                    for n in miss:
                        viali(n)
                else:
                    bad('table input hangs on the wrong source', e)
            elif good(t, ini, ns, con, nets, on, i):
                K['table right, every input followed'] += 1
                K['   of these a net on two inputs at once'] += any(len(v) > 1 for v in on.values())
            else:
                bad('table gives another function', e)
        elif ty == 'DFF':
            if not any(cells[j][1][:3] in ('LUT', 'ALU', 'RAM', 'MUX') for j in at[y, x, s]):
                ours.add((y - 1, x - 1, s))
            n = pin[i].get('D')
            cd = [q for q in ((15, 16) if s % 2 == 0 else (17, 18)) if (y - 1, x - 1, s, q) in SD]
            t = T[y - 1, x - 1, s]
            W = [PIN[y - 1, x - 1, q + str(s)] for q in 'ABCD']
            oth = [cells[j][1] for j in at[y, x, s] if j != i]
            taken = any(o[:3] in ('LUT', 'ALU', 'RAM', 'MUX') for o in oth)
            e = (
                i,
                c[1],
                c[3][:30],
                pos[i],
                '%04x' % t,
                W,
                PIN[y - 1, x - 1, f'SEL{s}'],
                n,
                SRC.get(n) or BS.get(n),
                oth,
                cd,
            )
            if any(q in (16, 18) for q in cd):
                bad('register with the SEL value Gowin never sets', e)
            if cd:
                w = PIN[y - 1, x - 1, f'SEL{s}']
                con = n is None or n not in drvr
                if con:
                    if w == ('VCC' if KON.get((i, 'D')) else 'VSS'):
                        K['register over SEL, constant: right'] += 1
                    else:
                        bad('register over SEL, constant', e)
                elif w == (SRC.get(n) or BS.get(n)) or w in C.get(n, ()):
                    K['register over SEL: right'] += 1
                elif LINE.match(w) and not mine:
                    K['register over SEL from a long line'] += 1
                    viali(n)
                else:
                    bad('register over SEL: source', e)
            elif taken:
                d = drvr.get(n)
                if d and (
                    d[0] in at[y, x, s]
                    or SRC.get(n) == f'R{y}C{x}_F{s}'
                    or SRC.get(n) == f'R{y}C{x}_OF{s}'
                ):
                    K['register behind the cell of its slot: right'] += 1
                else:
                    bad('register behind a cell that is not its source', e)
            elif n is None or n not in drvr:
                v = KON.get((i, 'D'))
                vals = {
                    t >> a & 1
                    for a in range(16)
                    if all(
                        (a >> j & 1) == {'VCC': 1, 'VSS': 0}.get(W[j], a >> j & 1) for j in range(4)
                    )
                }
                if vals == {v}:
                    K['register with a constant: right'] += 1
                else:
                    bad('register with a constant', e + (v,))
            else:
                on = places(n, W)
                inv = (i, 'D') in INVP

                def f(on):
                    return all(
                        (t >> a & 1) == ((a >> on[0] & 1) ^ inv)
                        for a in range(16)
                        if len({a >> j & 1 for j in on}) == 1
                    )

                if on:
                    if f(on):
                        K['register alone: right'] += 1
                    else:
                        bad('register alone: its empty table does not pass the input', e)
                # its table must be as in Gowin's file, see below
                elif SRC.get(n) == f'R{y}C{x}_F{s}':
                    K['register behind a memory output or a carry in its slot: right'] += 1
                    ours.discard((y - 1, x - 1, s))
                elif cells[drvr[n][0]][1][:5] == 'RAM16' and pos[drvr[n][0]][:2] == pos[i][:2]:
                    K['register behind the small memory: right'] += 1
                    ours.discard((y - 1, x - 1, s))
                elif not mine and any(LINE.match(w) and f([j]) for j, w in enumerate(W)):
                    K['register alone, over a long line'] += 1
                    viali(n)
                else:
                    bad('register alone: source', e)
        # enable, reset, select, small memories and adders by the netlist itself (tables of slots
        # without logic of ours: after this loop)
        g = 0 if s < 2 else 1 if s < 4 else 2
        Z = []
        if ty == 'DFF':
            Z = [
                (p, [f'{"CE" if p == "CE" else "LSR"}{g}'])
                for p in ('CE', 'SET', 'RESET')
                if p in pin[i]
            ]
        elif c[1][:4] == 'MUX2':
            Z = [('S0', [f'SEL{s}'])]
        elif c[1][:5] == 'RAM16':
            for p in pin[i]:
                q, b = (p[:-1], int(p[-1])) if p[-1].isdigit() else (p, 0)
                # a data bit nobody reads needs no address
                if q in ('RAD', 'AD'):
                    Z.append(
                        (
                            p,
                            [
                                'ABCD'[b] + str(z)
                                for z in range(5 if q == 'AD' else 4)
                                if z == 4 or ('DO' + str(z) in pin[i] or z == 0 and 'DO' in pin[i])
                            ],
                        )
                    )
                elif q == 'WAD':
                    Z.append((p, ['ABCD'[b] + '4']))
                elif q == 'DI':
                    Z.append((p, ['ABCD'[b] + '5']))
                elif q == 'WRE':
                    Z.append((p, ['LSR2']))
        elif ty == 'ALU':
            # the one input the table reads for this pin
            m = fsreg.adder(PF[i], T[y - 1, x - 1, s])
            if m is None:
                bad(
                    'adder with a table not known for its mode',
                    (i, c[3][:30], pos[i], PF[i].get('ALU_MODE'), '%04x' % T[y - 1, x - 1, s]),
                )
                m = {}
            af = {
                p: (
                    ('net', pin[i][p], int((i, p) in INVP))
                    if pin[i].get(p) in drvr
                    else ('constant', KON.get((i, p), 0), 0)
                )
                for p in ('I0', 'I1', 'I3')
            }
            ci = pin[i].get('CIN')
            if (
                m
                and T[y - 1, x - 1, s] == 0x30CC
                and af['I1'] == ('constant', 0, 0)
                and ci in drvr
                and drvr[ci][1] != 'COUT'
            ):
                af['I1'] = ('net', ci, int((i, 'CIN') in INVP))
                Z.append(('CIN', [f'D{s}']))
                K['adder that starts a chain, carry from logic as its second number on D'] += 1
            if not m:
                pass
            elif fsreg.adderok(PF[i], T[y - 1, x - 1, s], af):
                K['adder: its table gives the sum and carry of the netlist'] += 1
            else:
                bad(
                    'adder: its table gives another function',
                    (
                        i,
                        c[3][:30],
                        pos[i],
                        PF[i].get('ALU_MODE'),
                        '%04x' % T[y - 1, x - 1, s],
                        [
                            (p, pin[i].get(p), (i, p) in INVP, KON.get((i, p)))
                            for p in ('I0', 'I1', 'I3')
                        ],
                    ),
                )
            for p in ('I0', 'I1', 'I3'):
                if m and p in pin[i] and pin[i][p] in drvr:
                    if p in m:
                        Z.append((p, [m.get(p, 'A') + str(s)]))
                    else:
                        bad(
                            'adder input its table does not look at',
                            (i, c[3][:30], pos[i], p, '%04x' % T[y - 1, x - 1, s]),
                        )
        for p, ws in Z:
            n = pin[i][p]
            w0 = SRC.get(n) or BS.get(n)
            R = [PIN.get((y - 1, x - 1, w)) for w in ws]
            k = f'{"RAM16" if ty == "RAM" else ty}.{re.sub(chr(92) + "d", "#", p)}'
            if n not in drvr:
                continue
            hit = all(r == w0 or w0 is None and r in C.get(n, ()) for r in R)
            if hit:
                K[k + ': right'] += 1
            elif w0 is None and all(
                r is not None and len(set(R)) == 1 and not LINE.match(r) and r not in known
                for r in R
            ):
                K[k + ': from a block or pad, wire not known from Gowin'] += 1
            elif not mine and any(r and LINE.match(r) for r in R):
                K[k + ': over a long line'] += 1
                viali(n)
            else:
                bad(k, (i, c[1], c[3][:30], pos[i], ws, R, 'should be', w0, n))
        # kind of register, inversions, constants, clock: from the netlist alone
        if ty == 'DFF':
            rb = D['RB'][y - 1, x - 1, s // 2]
            e = (i, c[1], c[3][:30], pos[i], rb)
            if rb[s % 2] == int(c[1][3] == 'R') and not rb[2]:
                K['set or reset kind of the register: right'] += 1
            else:
                bad('set or reset kind of the register, or its half cell switched off', e)
            for w, ps, iv in (('CE', ('CE',), rb[4]), ('LSR', ('SET', 'RESET'), rb[3])):
                v = fsreg.value(i, ps, pin, KON, INVP)
                u = PIN[y - 1, x - 1, f'{w}{g}']
                if v[0] == 'net':
                    if v[2] == iv:
                        K[w + ' of a register, inverted as the netlist says'] += 1
                    else:
                        bad(w + ' of a register, inversion', e + (v, u))
                elif u in ('VCC', 'VSS') and (u == 'VCC') ^ iv == v[1]:
                    K[w + ' of a register, constant: right'] += 1
                else:
                    bad(w + ' of a register, constant', e + (v, u))
            q = (y - 1, x - 1, f'CLK{g}')
            if (
                D['SW'].get(q) == G['SW'].get(q)
                and q in D['SETP']
                and clkG.get((y - 1, x - 1, g)) == {pin[i].get('CLK')}
            ):
                K["clock of a register: the line that carries this clock in Gowin's file"] += 1
            else:
                bad(
                    'clock of a register',
                    e
                    + (
                        D['SW'].get(q),
                        G['SW'].get(q),
                        clkG.get((y - 1, x - 1, g)),
                        pin[i].get('CLK'),
                    ),
                )
        if K0 is not None:
            KM.update({k: v - K0[k] for k, v in K.items() if v > K0[k]})

    def pat(q, r, c, k):
        return (q['RB'][r, c, k], q['MB'][r, c, k], (r, c) in R_.ram, k == 3, k)

    seen = {pat(G, *q) for q in G['RB']}
    # and in no combination that Gowin does not use in this very design (same half cell of the tile)
    for q in D['RB']:
        if pat(D, *q) not in seen:
            bad("register bits in a combination not in Gowin's file", (q, pat(D, *q)))
    # every half cell, also the idle ones, and every idle pin
    for (r, c, k), v in D['RB'].items():
        w = R_.half(r, c, k, D['MB'][r, c, k])
        if D['MB'][r, c, k] != G['MB'][r, c, k]:
            bad('adder bits of a half cell', (r + 1, c + 1, k, D['MB'][r, c, k], G['MB'][r, c, k]))
        elif v == (G['RB'][r, c, k] if w is None else w):
            K['register bits of a half cell: as they must be for what sits there'] += 1
        else:
            bad(
                'register bits of a half cell',
                (
                    r + 1,
                    c + 1,
                    k,
                    dict(zip(fsreg.NAMES, v)),
                    'must be',
                    w and dict(zip(fsreg.NAMES, w)),
                    kind.get((r, c)),
                ),
            )
    for r, c, s in {k[:2] + (q,) for k in T for q in range(1) if k[2] == 0}:
        for g in range(3):
            if (r, c) in R_.ram or R_.group(r, c, g):
                continue
            z = [d for d in (f'CLK{g}', f'CE{g}', f'LSR{g}') if (r, c, d) in D['SETP']]
            K['idle register group: no switch set'] += not z
            if z:
                bad('switch set at an idle register group', (r + 1, c + 1, g, z))
        for s in range(8):
            v = {cells[i][1][:3] for i in at.get((r + 1, c + 1, s), ())}
            if (
                'MUX' in v
                or (r, c) in R_.ram
                or (r, c, f'SEL{s}') not in D['SETP']
                or any((r, c, s, q) in SD for q in (15, 16, 17, 18))
            ):
                K['SEL of a slot'] += 1
            else:
                bad('SEL switched though nothing uses it', (r + 1, c + 1, s, PIN[r, c, f'SEL{s}']))
            if any((r, c, s, q) in SD for q in (15, 16, 17, 18)) and 'DFF' not in v:
                bad('data-from-SEL bit without a register', (r + 1, c + 1, s))
    for r, c, s in CH:
        if at.get((r + 1, c + 1, s)):
            continue
        z = [d + str(s) for d in 'ABCD' if (r, c, d + str(s)) in D['SETP']]
        KM['old slots that are empty now'] += 1
        KM['   of these with nothing left at the inputs'] += not z
        if z:
            bad('setting left at an old place', (r + 1, c + 1, s, z))
    if MVC:
        print('== of these the', len(MVC), 'moved cells')
        for k, v in sorted(KM.items()):
            print('   ', v, k)
    # adders, small memories, carries that leave the chain, slots with nothing
    for k in T:
        if k in ours:
            continue
        if k in CH and not at.get((k[0] + 1, k[1] + 1, k[2])):
            if T[k] == 0xFFFF:
                K['table of a slot that is empty now: cleared'] += 1
            else:
                bad('table left at an old place', (k[0] + 1, k[1] + 1, k[2], '%04x' % T[k]))
        elif T[k] == G['T'][k]:
            K["table of a slot without logic of ours, as in Gowin's file"] += 1
        else:
            bad(
                "table of an adder, a small memory or an empty slot differs from Gowin's",
                (k[0] + 1, k[1] + 1, k[2], '%04x' % T[k], '%04x' % G['T'][k]),
            )
    print('==', tag)
    for k, v in sorted(K.items()):
        print('   ', v, k)
    for k, v in ex.items():
        print('    example', k, len(v), v[:3])


check(G, "Gowin's file", False)
if len(sys.argv) > 7:
    ourplace()
if sys.argv[1] != sys.argv[2]:
    check(O, 'our file', True)
netO = bywire()
live = set()


# the same source: the same wire, or another one that carries the same net after a move
def same(w, u):
    a, b = netG.get(w, set()), netO.get(u, set())
    # the output of an empty slot then, of a cell now
    if w == u and not a and b:
        live.add(w)
    return bool(a & b) if a and b else w == u and not a


# ---- pins that are not inputs of a rewritten table
C_ = max(c for r, c, d in G['PIN']) + 1
K = collections.Counter()
ex = collections.defaultdict(list)
grp = collections.defaultdict(lambda: collections.defaultdict(list))
own = O['PIN'] is not G['PIN']
for (r, c, d), w in G['PIN'].items():
    v = kind.get((r, c), [])
    s = int(d[-1])
    logic = (r, c, 0) in G['T']
    u = O['PIN'].get((r, c, d), 'no bits in this tile')
    k = re.sub(r'\d', '#', d)
    let = d[0] in 'ABCD' and len(d) == 2
    if logic and not v:
        continue
    if (
        let
        and logic
        and not any(q[:5] == 'RAM16' for q, _ in v)
        and not any(q == 'ALU' and abs(z - s) < 2 for q, z in v)
        and not (
            s in (0, 5) and any(q == 'ALU' for b in (c - 1, c + 1) for q, _ in kind.get((r, b), []))
        )
    ):
        continue
    if d[:3] == 'SEL' and logic and not any(q[:4] == 'MUX2' and z == s for q, z in v):
        continue
    if (
        d[:3] in ('LSR', 'CE0', 'CE1', 'CE2')
        and logic
        and not any((q[:3] == 'DFF' and min(z // 2, 2) == s) or (q[:5] == 'RAM16') for q, z in v)
    ):
        continue
    t = 'logic tile' if logic else 'block or edge tile'
    if (
        d[:3] == 'CLK'
        and logic
        and (r, c, s) in clkG
        and not any(q[:3] == 'DFF' and min(z // 2, 2) == s or q[:5] == 'RAM16' for q, z in v)
    ):
        K[t, k, 'its registers all moved away: idle group (checked above)'] += 1
        continue
    tab = (
        logic
        and let
        and any(z == s and x[:3] in ('LUT', 'DFF') for x, z in v)
        and not any(z == s and x == 'ALU' for x, z in v)
    )
    if (
        logic
        and (let or d[:3] == 'SEL')
        and (r, c, s) in CH
        and not at.get((r + 1, c + 1, s))
        and (r, c, d) not in O['SETP']
    ):
        K[t, k, 'old place of a cell, empty now, nothing set (checked above)'] += 1
        continue
    if LINE.match(w) and not d.startswith('CLK') and not tab:
        grp[w][u].append((r + 1, c + 1, d))
    if same(w, u):
        K[t, k, 'same source' if w == u else 'same net, its cell has moved'] += 1
    elif LINE.match(w) and tab:
        K[t, k, 'Gowin over a long line, input of a table (checked above)'] += 1
    elif LINE.match(w):
        K[
            t,
            k,
            'Gowin over a long line, ours from '
            + (
                'a cell'
                if CELL.match(u)
                else (
                    'the same clock line, another name for it'
                    if d[:3] == 'CLK' and u.split('_')[-1] == w.split('_')[1] and 'SPINE' in w
                    else 'WRONG ' + re.sub(r'\d+', '#', u)
                )
            ),
        ] += 1
    else:
        q = 'DIFFERENT'
        ent = (r, c, d) in G['ENT'] or d[:3] == 'CLK' and c + 1 in (1, 91, 92, C_) and not v
        if ent and LNN.get(w):
            q = 'way into a long line, not used in ours'
        elif any(z == s and x[:3] == 'LUT' for x, z in v):
            q = 'other wire, but an input of a table (checked above)'
        elif (
            logic
            and let
            and any(q0[:3] == 'DFF' and z == s for q0, z in v)
            and not any(q0 == 'ALU' and z == s for q0, z in v)
        ):
            q = 'other wire, but the empty table of a register (checked above)'
        elif (r, c, d) in G['DF'] and (r, c, d) in O['DF']:
            q = 'on its default in both files: not used'
        elif (r, c, d) in G['DF']:
            q = "on its default in Gowin's file, CONNECTED in ours"
        else:
            m = CELL.match(w)
            if (
                m
                and w not in known
                and not any(
                    k0[0][:3] in ('DPB', 'SDP', 'MUL')
                    for k0 in [(x,) for x, _ in kind.get((int(m[1]) - 1, int(m[2]) - 1), [])]
                )
                and m[1] == str(r + 1)
                and m[2] == str(c + 1)
            ):
                q = 'Gowin left it on its default, a silent cell of the same tile'
        K[t, k, q] += 1
        ex[t, k, q].append((r + 1, c + 1, d, 'Gowin', w, 'ours', u, v[:4]))
        if q == 'DIFFERENT':
            FAULT['other pins'] += 1
print("== other pins, our file against Gowin's")
for k, v in sorted(K.items(), key=str):
    print('   ', v, k)
for k, z in ex.items():
    if 'DIFFERENT' in k[2] or 'CONNECTED' in k[2]:
        print('    example', k, z[:3])
W1 = [
    (r, c, d, G['PIN'][r, c, d], O['PIN'].get((r, c, d)))
    for (r, c, d) in G['PIN']
    if d[:3] == 'CLK'
    and LINE.match(G['PIN'][r, c, d])
    and O['PIN'].get((r, c, d)) != G['PIN'][r, c, d]
]
print(
    '    clock pins with another line',
    len(W1),
    W1[:3],
    collections.Counter((a[3].split('_')[1], str(a[4]).split('_')[-1]) for a in W1).most_common(8),
)
pickle.dump({k: z for k, z in ex.items()}, open(sys.argv[1] + '.other', 'wb'))
FAULT['other pins'] += sum(v for k, v in K.items() if 'WRONG' in k[2])
if own:
    m = {w: {u: z for u, z in g.items() if u != 'no bits in this tile'} for w, g in grp.items()}
    nw = {
        w: g
        for w, g in m.items()
        if len([u for u in g if CELL.match(u) and (u in known or u in set(BS.values()))]) > 1
    }
    print(
        "== long lines in Gowin's file",
        len(m),
        'pins on them',
        sum(len(z) for g in m.values() for z in g.values()),
        '| lines whose pins all have one source in ours',
        sum(len(g) == 1 for g in m.values()),
        '| more than one',
        len([1 for g in m.values() if len(g) > 1]),
    )
    mm = [(w, {u: (len(z), z[:2]) for u, z in g.items()}) for w, g in m.items() if len(g) > 1]
    print('    example', mm[:4])
print('FAULTS FOUND', dict(FAULT) or 0)
sys.exit(1 if sum(FAULT.values()) else 0)
