"""Every connection that needs the general wires, as nodes of the router's graph."""

import collections, pickle, re, struct
from types import SimpleNamespace

from chip import C, db, group_of
from netlist import OUTP, base, read_netlist, read_places
from paths import GPU


def export_nets(vg, pdb, top, gph, out):
    """writes OUT.net, a line per net: source node, then per sink a list of nodes any one of which
    will do ("|" = or); several entries when a pin sits on more wires. OUT.net.who = the names of
    these nets.
    """
    N = read_netlist(vg, top, number_pins=True)
    cells, nets, mods = N.cells, N.nets, N.mods
    pos = read_places(pdb, cells)
    names = open(gph + '.names').read().split()
    W = struct.unpack('<8i', open(gph, 'rb').read(32))[2]
    ix = {n: i for i, n in enumerate(names[:W])}
    learn = {}
    for f in ('t2', 't3'):
        cnt, l = pickle.load(open(f'{GPU}/gw/{f}/prj/impl/pnr/prj.learn', 'rb'))
        for k, v in l.items():
            if not v:
                continue
            m = max(v.values())
            w = [q for q, n in v.items() if n == m] if k[2] == 'in' else [max(v, key=v.get)]
            if m >= 2 or cnt[k] < 3:
                learn.setdefault(k, []).append((m / cnt[k], cnt[k], w))
    learn = {k: max(v)[2] for k, v in learn.items()}
    learn.update(
        {
            ('MULTALU27X18', 'C45', 'in'): [(1, 'SEL3')],
            ('MULTALU27X18', 'C46', 'in'): [(1, 'SEL7')],
            ('MULTALU27X18', 'C47', 'in'): [(0, 'SEL7')],
        }
    )
    AMODE = {}  # ALU_MODE of every adder

    def amode(m, path):
        d = dict(re.findall(r'defparam\s+(\\?\S+)\s*\.ALU_MODE\s*=\s*(\d+)\s*;', BODY[m]))
        for ty, nm, con in mods[m][1]:
            if ty in mods:
                amode(ty, path + '/' + nm)
            elif ty == 'ALU':
                AMODE[path + '/' + nm] = d.get(nm, '0')

    BODY = {
        m[1]: m[2]
        for m in re.finditer(r'^module\s+(\S+)\s*\((.*?)^endmodule', open(vg).read(), re.S | re.M)
    }
    amode(top, '')
    print('adder modes', dict(collections.Counter(AMODE.values())))
    # names of block pins that are another tile's ordinary wire
    via = {}
    for nd in db.nodes.values():
        if nd[0][:3] in ('DSP', 'BSR', 'TIL'):
            a = [(r, c, w) for r, c, w in nd[1]]
            plain = [q for q in a if re.match(r'([ABCDFQ]\d|OF\d|CE\d|LSR\d|CLK\d|SEL\d)$', q[2])]
            for q in a:
                if plain and q not in plain:
                    via[q] = plain[0]
    BL = {'DPB', 'SDPB', 'SDPX9B', 'MULTALU27X18', 'MULT27X36', 'MULT12X12'}
    miss = collections.Counter()
    agree = collections.Counter()

    def block(i, pn, dr):
        tn = cells[i][1]
        r, c, s = pos[i][0] - 1, pos[i][1] - 1, pos[i][2]
        pn2 = pn if (tn, pn, dr) in learn else re.sub(r'^(CE|RESET|CLK)$', r'\g<1>0', pn)
        if (tn, pn2, dr) not in learn and (tn, pn + '0', dr) in learn:
            pn2 = pn + '0'
        p = None
        if tn[:4] == 'MULT' and tn != 'MULT27X36':
            t = db[r, c].bels.get(
                'MULTALU27X1800' if tn == 'MULTALU27X18' else f'MULT12X120{s & 1}'
            )
            w = t and t.portmap.get(pn2)
            if isinstance(w, str):
                p = (r, c, w)
                p = via.get(p, p)
        k = learn.get((tn, pn2, dr)) if tn != 'MULT12X12' else None
        if k and p:
            agree[tn, (p[1] - c, p[2]) in k] += 1
        if k:
            return [(r, c + d, w) for d, w in k]
        return [p] if p else None

    # list of alternatives per wire needed: [[(r,c,w),..],..]; None = not known, [] = needs no
    # general wire
    def pins(i, pn, isout):
        tn = cells[i][1]
        p = pos[i]
        if p is None:
            return None
        if tn[:5] == 'RAM16' and pn in ('DO', 'DI', 'RAD', 'WAD'):
            pn += '0'
        r, c, s = p[0] - 1, p[1] - 1, p[2]
        if tn in BL:
            k = block(i, pn, 'out' if isout else 'in')
            return [[q] for q in k] if k else None
        if isout:
            return (
                [[(r, c, f'F{s}')]]
                if tn[:3] == 'LUT' or tn == 'ALU' and pn == 'SUM'
                else (
                    [[(r, c, f'Q{s}')]]
                    if tn[:3] == 'DFF'
                    else (
                        [[(r, c, f'OF{s}')]]
                        if tn[:4] == 'MUX2'
                        else (
                            [[(r, c, 'F' + pn[2:])]]
                            if tn[:5] == 'RAM16'
                            else []
                            if pn == 'COUT'
                            else None
                        )
                    )
                )
            )
        if tn[:3] == 'LUT':
            return [[(r, c, q + str(s)) for q in 'ABCD']]
        # seen in Gowin's own routing: I0 on B, I1 on D; alone, either
        if tn == 'ALU':
            if pn not in ('I0', 'I1', 'I3'):
                return []
            md = AMODE[cells[i][2] + '/' + cells[i][3]]
            if md != '0':
                w = {
                    '1': dict(I0='A', I1='D'),
                    '2': dict(I0='A', I1='B', I3='D'),
                    '3': dict(I0='A', I1='B'),
                }[md][pn]
                return [[(r, c, w + str(s))]]
            assert pn != 'I3', 'I3 of an adder in mode 0'
            return (
                [[(r, c, ('B' if pn == 'I0' else 'D') + str(s))]]
                if two[i] > 1 or i in cinl and i in only0
                else [[(r, c, 'B' + str(s)), (r, c, 'D' + str(s))]]
            )
        if tn[:3] == 'DFF':
            return (
                [[(r, c, f'CE{group_of(s)}')]]
                if pn == 'CE'
                else (
                    [[(r, c, f'LSR{group_of(s)}')]]
                    if pn in ('RESET', 'SET')
                    else 'D'
                    if pn == 'D'
                    else []
                )
            )
        if tn[:4] == 'MUX2':
            return [[(r, c, f'SEL{s}')]] if pn == 'S0' else []
        if tn[:5] == 'RAM16':
            if pn == 'CLK':
                return []
            if pn == 'WRE':
                return [[(r, c, 'LSR2')]]
            # RAM16S4: one address for reading and writing
            k, b = pn[:-1], int(pn[-1])
            return (
                [[(r, c, 'ABCD'[b] + '5')]]
                if k == 'DI'
                else (
                    [[(r, c, 'ABCD'[b] + '4')]]
                    if k == 'WAD'
                    else [[(r, c, 'ABCD'[b] + str(z))] for z in range(5 if k == 'AD' else 4)]
                )
            )
        return None

    def isout(pn):
        return pn in OUTP or base(pn) in OUTP

    def nid(q):
        return (q[0] * C + q[1]) * W + ix[q[2]]

    i0s = {i for n, ps in nets.items() for i, p in ps if p == 'I0'}
    only0 = i0s - {i for n, ps in nets.items() for i, p in ps if p in ('I1', 'I3')}
    cinl = {
        i
        for n, ps in nets.items()
        if not any(p == 'COUT' for _, p in ps)
        for i, p in ps
        if p == 'CIN'
    }
    at = collections.defaultdict(list)
    for i, p in enumerate(pos):
        if p:
            at[p].append(i)
    two = collections.Counter(
        i for n, ps in nets.items() for i, p in ps if cells[i][1] == 'ALU' and p in ('I0', 'I1')
    )
    shut = []
    odd = collections.Counter()
    L = []
    ns = 0
    who = []
    wide = []
    for n, ps in nets.items():
        d = [(i, p) for i, p in ps if isout(p)]
        if len(d) != 1 or len(ps) < 2:
            if len(ps) > 1:
                odd[
                    len(d),
                    tuple(sorted({cells[i][1] + '.' + re.sub(r'\d+$', '#', p) for i, p in ps}))[:4],
                ] += 1
            continue
        di, dp = d[0]
        if cells[di][1] in ('IBUF', 'PLL'):
            miss['net from a pad or PLL (clock, reset, SPI)'] += 1
            continue
        o = pins(di, dp, True)
        # a carry that leaves comes out of F of the slot after the last ALU
        if dp == 'COUT' and pos[di] and any(p != 'CIN' for i, p in ps if (i, p) != d[0]):
            r0, c0, s0 = pos[di][0] - 1, pos[di][1] - 1, pos[di][2]
            o = [[(r0, c0, f'F{s0 + 1}') if s0 < 5 else (r0, c0 + 1, 'F0')]]
            miss['(routed) carry out to logic'] += 1
        if o is None:
            miss['unknown output ' + cells[di][1] + ' ' + re.sub(r'\d+$', '#', dp)] += 1
            continue
        if o == []:
            continue
        want = {}
        for i, p in ps:
            if (i, p) == d[0]:
                continue
            if cells[i][1] in BL and p.startswith('CLK') or cells[i][1] == 'OBUF':
                miss['clock pin or pad not counted'] += 1
                continue
            k = pins(i, p, False)
            # a carry from logic enters on B and D of the slot before the first ALU
            if p == 'CIN' and cells[i][1] == 'ALU' and dp != 'COUT' and pos[i]:
                # seen in Gowin's routing: an ALU with I0 and CIN only takes CIN on D
                r0, c0, s0 = pos[i][0] - 1, pos[i][1] - 1, pos[i][2]
                q = (r0, c0, s0 - 1) if s0 else (r0, c0 - 1, 5)
                lone = i in only0 and AMODE[cells[i][2] + '/' + cells[i][3]] == '0'
                k = (
                    [[(r0, c0, f'D{s0}')]]
                    if lone
                    else [[(q[0], q[1], z + str(q[2]))] for z in 'BD']
                )
                miss[
                    '(routed) carry in on its own D pin' if lone else '(routed) carry in from logic'
                ] += 1
                if not lone and at[q[0] + 1, q[1] + 1, q[2]]:
                    miss['CARRY IN: the slot before is taken'] += 1
            if k is None:
                miss['unknown input ' + cells[i][1] + ' ' + re.sub(r'\d+$', '#', p)] += 1
                continue
            if k == 'D':
                if dp == 'COUT' and (pos[i][0] - 1, pos[i][1] - 1, f'F{pos[i][2]}') == o[0][0]:
                    continue
                mine = [
                    j
                    for j in at[pos[i]]
                    if j != i and cells[j][1][:3] in ('LUT', 'ALU', 'MUX', 'RAM')
                ]
                # a carry reaches the general wires one slot further on: also for the register
                # beside its own adder
                if di in mine and dp != 'COUT':
                    continue
                if (
                    cells[di][1][:5] == 'RAM16'
                    and pos[di][:2] == pos[i][:2]
                    and int((dp + '0')[2]) == pos[i][2]
                ):
                    continue
                # a register can also be fed from SEL (seen in Gowin's routing)
                mux = any(cells[j][1][:3] == 'MUX' for j in at[pos[i]])
                r0, c0, s0 = pos[i][0] - 1, pos[i][1] - 1, pos[i][2]
                ram = (
                    any(
                        cells[j][1][:3] == 'RAM'
                        for z in range(6)
                        for j in at[(pos[i][0], pos[i][1], z)]
                    )
                    and s0 < 6
                )
                if mine and mux:
                    miss['register shut off'] += 1
                    shut.append((n, pos[di], pos[i]))
                    continue
                if mine:
                    miss['(routed) register fed past another cell'] += 1
                k = [
                    ([] if mine or ram else [(r0, c0, q + str(s0)) for q in 'ABCD'])
                    + ([] if mux else [(r0, c0, f'SEL{s0}')])
                ]
            for a in k:
                t = tuple(nid(q) for q in a)
                want[t] = want.get(t, 0) + 1
        if want:
            L.append((nid(o[0][0]), sorted(want)))
            who.append(n)
            ns += len(want)
            wide.append(len(want))
    with open(out, 'w') as f:
        f.write(f'{len(L)}\n')
        for s, t in L:
            f.write(f'{s} {len(t)} ' + ' '.join('|'.join(map(str, a)) for a in t) + '\n')
    open(out + '.who', 'w').write('\n'.join(who) + '\n')
    wide.sort()
    print(
        'cells',
        len(cells),
        'placed',
        sum(p is not None for p in pos),
        '| nets to route',
        len(L),
        'sinks',
        ns,
        'largest fan-outs',
        wide[-6:],
    )
    print('left out:', dict(miss))
    print('learnt pins against the database:', dict(agree))
    print('without one driver', odd.most_common(6))
    print('shut', shut[:5])
    s2 = collections.Counter(s for s, _ in L)
    print(
        'sources used by two nets',
        sum(v > 1 for v in s2.values()),
        [(names[s % W], s // W // C + 1, s // W % C + 1) for s, v in s2.items() if v > 1][:8],
    )
    one = collections.Counter(t[0] for _, tt in L for t in tt if len(t) == 1)
    print(
        'single pins wanted by two nets',
        sum(v > 1 for v in one.values()),
        [(names[s % W], s // W // C + 1, s // W % C + 1) for s, v in one.items() if v > 1][:12],
    )
    return SimpleNamespace(
        cells=cells,
        nets=nets,
        pos=pos,
        learn=learn,
        names=names,
        W=W,
        L=L,
        block=block,
        isout=isout,
    )
