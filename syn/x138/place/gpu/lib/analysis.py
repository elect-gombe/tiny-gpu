"""Static timing of the whole chip: arrival times, slack of every end point, set-up and hold.
sta.py prints it; gnet.py, fsgnet.py and letters.py take the wires and delays found on the way."""

import collections, os, pickle, re, time

t00 = time.time()

import numpy as np

import setup_model
from chip import C
from design import cells, glob0, inpins, nm, outw, pin_name, pos, read_design, report, typ
from hold_model import arcf, ccf, clkf, connf, holdt, lutf
from setup_model import (
    PLLT,
    arcs,
    cc,
    clk,
    clkat,
    conn,
    drvr,
    est,
    isout,
    lut,
    lwd,
    need,
    pin,
    stat,
    wire,
)

W = int(os.environ.get('W', 0)) or 141  # wires per tile in the router's graph
NEG = -1e9
ARR = {}  # net -> clock that launches -> (rise, fall) arrival
FROM = {}  # net -> clock -> the pin the latest signal came in by (None = the cell launches it)


def launch(i, which):
    c = clk(i, {'clkA': 'CLKA', 'clkB': 'CLKB'}.get(which, 'CLK'))
    return c, (clkat(i, which, c) if c and pos[i] else None)


# nets in the order in which they can be worked out
def order():
    dep = {}
    rev = collections.defaultdict(list)
    q = []
    for n, (i, o) in drvr.items():
        b = [pin[i][p] for p, *_ in arcs(i, o) if p[:3] != 'clk' and pin[i][p] in drvr]
        dep[n] = len(b)
        for m in b:
            rev[m].append(n)
        if not b:
            q.append(n)
    k = 0
    while k < len(q):
        for m in rev[q[k]]:
            dep[m] -= 1
            if not dep[m]:
                q.append(m)
        k += 1
    left = [n for n in dep if dep[n] > 0]
    print('nets', len(dep), 'in a loop', len(left))
    return q


# arrival (per launching clock) at an input pin
def reach(n, i, p):
    if (i, p) not in cc:
        cc[i, p] = conn(n, i, p)
    x, y, w = cc[i, p]
    return {c: (v[0] + x, v[1] + y) for c, v in ARR.get(n, {}).items()}, w


def arrivals():
    """fills ARR and FROM, net by net"""
    for n in order():
        i, o = drvr[n]
        res = {}
        fr = {}
        for p, x, y in arcs(i, o):
            if p[:3] == 'clk':
                c, at = launch(i, p)
                if c:
                    res[c] = (
                        max(res.get(c, (NEG, NEG))[0], at + x),
                        max(res.get(c, (NEG, NEG))[1], at + y),
                    )
                    fr.setdefault(c, None)
                continue
            a, w = reach(pin[i][p], i, p) if pin[i][p] in drvr else ({}, '-')
            if x is None:
                q = w[0] if w and w[0] in 'ABCD' else 'A'
                hi = pos[i] is not None and pos[i][2] > 5
                x, y = lut(q, hi)
            for c, (u, v) in a.items():
                m = max(u, v)
                old = res.get(c, (NEG, NEG))
                new = (max(old[0], m + x), max(old[1], m + y))
                if max(new) > max(old):
                    fr[c] = p
                res[c] = new
        if res:
            ARR[n] = res
            FROM[n] = fr


def clock_pin(p, ps):
    """the clock pin that data pin p belongs to, of the pins ps of a cell"""
    if re.match(r'(ADA|DIA|CEA|WREA|OCEA|RESETA|BLKSELA|DI)\d*$', p) and 'CLKA' in ps:
        return 'CLKA'
    return 'CLKB' if 'CLKB' in ps else 'CLK'


def endpoints():
    """(slack, launching clock, latching clock, cell, pin, net) of every end point, worst first"""
    ends = []
    for i, ps in pin.items():
        for p, n in ps.items():
            q = None if isout(p) or n not in drvr else need(i, p)
            if q is None:
                continue
            ckp = clock_pin(p, ps)
            c2 = clk(i, ckp)
            if not c2 or pos[i] is None:
                continue
            a, w = reach(n, i, p)
            at = clkat(i, ckp, c2)
            s = q
            if typ(i)[:3] == 'DFF' and p == 'D':
                d = drvr[n][0]
                if w[0] in 'ABCD':
                    k = lut(w[0], pos[i][2] > 5)
                    s = (q[0] + max(k), q[1] + max(k))
                elif w[:3] == 'SEL':
                    s = (0.205, 0.262)
                elif typ(d)[:4] == 'MUX2':
                    s = (-0.009, -0.011)
            for c, (u, v) in a.items():
                rel = 10.0 if c == c2 == 'rf' else 20.0 if c == c2 else 19.965
                ends.append((rel + at - max(u + s[0], v + s[1]), c, c2, i, p, n))
    ends.sort(key=lambda e: e[0])
    return ends


def show_dsp():
    """DBG=1: one DSP block in detail"""
    i = next(k for k, c in enumerate(cells) if (c[2] + '/' + c[3]).endswith('wc[7].e[1].v_0_s'))
    print(
        'DSP',
        pos[i],
        [(p, ARR.get(pin[i][p]), cc.get((i, p))) for p in ('C2', 'C5', 'SIA3', 'SIA0')],
        arcs(i, 'DOUT21')[:9],
        ARR.get(pin[i]['DOUT21']),
        drvr.get(pin[i]['DOUT21']),
    )
    j = drvr[pin[i]['C2']]
    print(cells[j[0]], j, clk(j[0]), pin[j[0]], arcs(*j))


def trace(e):
    """the path that ends in end point e"""
    sl, c, c2, i, p, n = e
    out = []
    while n:
        x, y, w = cc[i, p]
        d, o = drvr[n]
        out.append(
            (
                typ(d) + '.' + o,
                pos[d],
                'net %.3f' % max(x, y),
                'to ' + typ(i) + '.' + p,
                pos[i],
                round(max(ARR[n][c]), 3),
            )
        )
        f = FROM[n].get(c)
        if not f:
            out.append(('from', pin_name(d, o)))
            break
        i, p, n = d, f, pin[d][f]
    return out[::-1]


def show_setup(ends):
    print('connections', dict(stat), '| estimated:', collections.Counter(est).most_common(5))
    print('endpoints', len(ends), '%.0f s' % (time.time() - t00))
    for a, b, per in (
        ('gpu', 'gpu', 20.0),
        ('rf', 'rf', 10.0),
        ('gpu', 'rf', 20.0),
        ('rf', 'gpu', 20.0),
    ):
        v = [e for e in ends if e[1] == a and e[2] == b]
        if v:
            print(
                '%s to %s: endpoints %d, worst slack %.3f ns -> %.3f MHz, below zero %d, below 1'
                ' ns %d'
                % (
                    a,
                    b,
                    len(v),
                    v[0][0],
                    1000 / (per - v[0][0]),
                    sum(e[0] < 0 for e in v),
                    sum(e[0] < 1 for e in v),
                )
            )
    for c, c2 in (('gpu', 'gpu'), ('rf', 'rf')):
        seen = set()
        for e in ends:
            if e[1] == c and e[2] == c2:
                q = trace(e)
                k = (q[0][1].split('[')[0][:70], re.sub(r'\d+', '#', pin_name(e[3], e[4])))
                if k in seen:
                    continue
                seen.add(k)
                print(
                    '%.3f %s -> %s | logic %d, nets %.2f'
                    % (
                        e[0],
                        q[0][1],
                        pin_name(e[3], e[4]),
                        len(q) - 2,
                        sum(float(z[2][4:]) for z in q[1:]),
                    )
                )
                if len(seen) == 1:
                    for z in q[1:]:
                        print('    ', z)
                if len(seen) > 5:
                    break


def write_urgency(ends, path):
    """slack of every connection, turned into 0..1 for the router (env NAMES, TOPSLACK, FBOUT)"""
    REQ = {}
    con = {}
    ends_ = collections.defaultdict(lambda: 1e9)
    for sl, c, c2, i, p, n in ends:
        ends_[i, p, c] = min(ends_[i, p, c], sl)
    byin = collections.defaultdict(list)
    for n, (i, o) in drvr.items():
        for p, x, y in arcs(i, o):
            if p[:3] != 'clk':
                byin[i, p].append((n, x, y))
    sinks = collections.defaultdict(list)
    for i, ps in pin.items():
        for p, n in ps.items():
            if n in drvr and not isout(p):
                sinks[n].append((i, p))
    for n in reversed(order()):
        for c, arr in ARR.get(n, {}).items():
            best = 1e9
            am = max(arr)
            for i, p in sinks[n]:
                if (i, p) not in cc:
                    continue
                nx, ny, w = cc[i, p]
                s1 = ends_.get((i, p, c), 1e9)  # slack through this pin
                for m, x, y in byin.get((i, p), ()):
                    if (m, c) not in REQ:
                        continue
                    if x is None:
                        x, y = lut(
                            w[0] if w and w[0] in 'ABCD' else 'A',
                            pos[i][2] > 5 if pos[i] else False,
                        )
                    s1 = min(s1, REQ[m, c] - am - max(nx, ny) - max(x, y))
                if s1 < 1e8:
                    con[n, i, p] = min(con.get((n, i, p), 1e9), s1)
                    best = min(best, s1)
            if best < 1e8:
                REQ[n, c] = am + best
    Ni = {w: k for k, w in enumerate(open(os.environ['NAMES']).read().split()[:W])}
    k = 0
    lo = min(0.0, min(con.values()))
    top_ = float(os.environ.get('TOPSLACK', 6))
    with open(path, 'w') as f:
        for (n, i, p), s1 in con.items():
            if s1 > top_ - 0.3:
                continue
            a, pa = drvr[n]
            o = outw(a, pa)
            q = inpins(i, p)
            if not o or not q or pos[a] is None:
                continue
            w = cc[i, p][2]
            q = [z for z in q if z[2] == w] or q[:1]
            v = ((top_ - s1) / (top_ - lo)) ** 1.5 * 0.95
            k += 1
            f.write(
                '%d %d %.3f\n'
                % (
                    (o[0][0] * C + o[0][1]) * W + Ni[o[0][2]],
                    (q[0][0] * C + q[0][1]) * W + Ni[q[0][2]],
                    v,
                )
            )
    if os.environ.get('FBOUT'):
        pickle.dump(
            {(i, p): (max(cc[i, p][:2]), s1) for (n, i, p), s1 in con.items()},
            open(os.environ['FBOUT'], 'wb'),
        )
    v = sorted(con.values())
    print(
        'connections with a slack',
        len(v),
        'urgencies written',
        k,
        'below zero',
        sum(z < 0 for z in v),
        'below 1',
        sum(z < 1 for z in v),
    )


def compare_setup(ends):
    """our own figures against those of Gowin's report, element by element and end point by end
    point"""
    byend = {(pin_name(e[3], e[4]), e[1]): e[0] for e in reversed(ends)}
    # element by element against the paths of the report
    eN = collections.defaultdict(list)
    eC = collections.defaultdict(list)

    def fx(q):
        return re.sub(r'\[(\d+)\]$', r'\1', q)

    for p in report:
        if 'Setup' not in p['sec']:
            continue
        q = p['arr']
        for k in range(1, len(q)):
            x, y = fx(q[k - 1][6]).rsplit('/', 1), fx(q[k][6]).rsplit('/', 1)
            i, j = nm.get(x[0]), nm.get(y[0])
            if i is None or j is None:
                continue
            if q[k][2] == 'tNET' and (j, y[1]) in cc:
                u, v, w = cc[j, y[1]]
                a, pa = drvr[pin[j][y[1]]]
                how = (
                    'direct'
                    if w == '-'
                    else (
                        'traced'
                        if any(
                            wire(glob0(*g))[0] in {glob0(*h) for h in outw(a, pa)}
                            for g in inpins(j, y[1])
                        )
                        else 'not traced'
                    )
                )
                eN[
                    how,
                    typ(a)
                    + '.'
                    + re.sub(r'\d+$', '#', pa)
                    + '>'
                    + typ(j)
                    + '.'
                    + re.sub(r'\d+$', '#', y[1]),
                ].append((round(min(abs(u - q[k][1]), abs(v - q[k][1])), 4), q[k][1], x, y))
            elif i == j and q[k][2] in ('tINS', 'tC2Q'):
                z = [
                    m
                    for m in arcs(i, y[1])
                    if m[0] == x[1] or m[0][:3] == 'clk' and x[1][:3] == 'CLK'
                ]
                if z:
                    u, v = z[0][1:]
                    if u is None:
                        w = cc.get((i, x[1]), (0, 0, 'A'))[2]
                        u, v = lut(w[0] if w[0] in 'ABCD' else 'A', pos[i][2] > 5)
                    eC[typ(i), re.sub(r'\d+$', '#', x[1]), re.sub(r'\d+$', '#', y[1])].append(
                        (
                            round(min(abs(u - q[k][1]), abs(v - q[k][1])), 4),
                            q[k][1],
                            round(u, 4),
                            round(v, 4),
                            x[0][-40:],
                            pos[i],
                        )
                    )
    for nme, g in (('nets', eN), ('cells', eC)):
        v = sorted(g.items(), key=lambda e: -max(z[0] for z in e[1]))
        print(
            'report,',
            nme,
            ': elements',
            sum(len(z) for z in g.values()),
            'within 2 ps %.3f'
            % (
                sum(q[0] < 0.0025 for z in g.values() for q in z)
                / max(1, sum(len(z) for z in g.values()))
            ),
        )
        for k, z in v[:9]:
            print(
                '   ',
                *k,
                'n',
                len(z),
                'off by more than 2 ps',
                sum(q[0] >= 0.0025 for q in z),
                'worst',
                max(z)[:6],
            )
    z = []
    for p in report:
        if 'Setup' in p['sec']:
            k = re.sub(r'\[(\d+)\]$', r'\1', p['arr'][-1][6])
            c = {'clk_gpu': 'gpu', 'clk_rf': 'rf'}[p['Launch']]
            if (k, c) in byend:
                z.append((byend[k, c] - p['slack'], p['slack'], k))
            else:
                stat['report endpoint not found'] += 1
    lk = {
        (q[k - 1][6], q[k][6]): q[k][1]
        for p in report
        if 'Setup' in p['sec']
        for q in (p['arr'],)
        for k in range(1, len(q))
        if q[k][2] == 'tNET'
    }
    print(
        'long lines: Gowin minus our part after them',
        sorted(round(lk[a, b] - x, 3) for a, b, x in lwd if (a, b) in lk),
    )
    v = np.array([a for a, *_ in z])
    print(
        'against the report: endpoints',
        len(z),
        "our slack minus Gowin's: mean %.3f rms %.3f worst %.3f"
        % (v.mean(), np.sqrt((v**2).mean()), v[np.argmax(abs(v))]),
        'within 20 ps %.2f' % (abs(v) < 0.02).mean(),
        dict(stat),
    )
    for q in sorted(z, key=lambda e: -abs(e[0]))[:8]:
        print('   ', *q)
    rep = {re.sub(r'\[(\d+)\]$', r'\1', p['arr'][-1][6]) for p in report if 'Setup' in p['sec']}
    mx = max(p['slack'] for p in report if p['sec'].startswith('3.3.1.1'))
    print(
        "gpu endpoints we put below the report's 100th (%.3f) that the report does not list:" % mx,
        sum(
            e[1] == e[2] == 'gpu' and e[0] < mx - 0.03 and pin_name(e[3], e[4]) not in rep
            for e in ends
        ),
    )


# ---- hold: the same connections with the fast corner, shortest way first
AF = {}


def reachf(n, i, p):
    if (i, p) not in cc:
        cc[i, p] = conn(n, i, p)
    if (i, p) not in ccf:
        ccf[i, p] = connf(n, i, p)
    x, y, w = ccf[i, p]
    return {c: (v[0] + x, v[1] + y) for c, v in AF.get(n, {}).items()}, w


def fast_arrivals():
    for n in order():
        i, o = drvr[n]
        res = {}
        for p, x, y in arcf(i, o):
            if p[:3] == 'clk':
                c = clk(i, {'clkA': 'CLKA', 'clkB': 'CLKB'}.get(p, 'CLK'))
                if c and pos[i]:
                    at = clkf(i, p, c)
                    res[c] = (at + x, at + y)
                continue
            a, w = reachf(pin[i][p], i, p) if pin[i][p] in drvr else ({}, '-')
            if x is None:
                x, y = lutf(
                    w[0] if w and w[0] in 'ABCD' else 'D', pos[i] is not None and pos[i][2] > 5
                )
            for c, (u, v) in a.items():
                m = min(u, v)
                old = res.get(c, (1e9, 1e9))
                new = (min(old[0], m + x), min(old[1], m + y))
                res[c] = new
        if res:
            AF[n] = res


def hold_endpoints():
    """(slack, launching clock, latching clock, cell, pin, net), worst first"""
    he = []
    for i, ps in pin.items():
        for p, n in ps.items():
            q = None if isout(p) or n not in drvr else holdt(i, p)
            if q is None or pos[i] is None:
                continue
            ckp = clock_pin(p, ps)
            c2 = clk(i, ckp)
            if not c2:
                continue
            a, w = reachf(n, i, p)
            at = clkf(i, ckp, c2)
            s = q
            if typ(i)[:3] == 'DFF' and p == 'D':
                d = drvr[n][0]
                if w[0] in 'ABCD':
                    k = lutf(w[0], pos[i][2] > 5)
                    s = (q[0] - min(k), q[1] - min(k))
                elif w[:3] == 'SEL':
                    s = (-0.048, -0.061)
                elif typ(d)[:4] == 'MUX2':
                    s = (0.0117, 0.0225)
            for c, (u, v) in a.items():
                he.append(
                    (min(u - s[0], v - s[1]) - at - (0.0 if c == c2 else 0.035), c, c2, i, p, n)
                )
    he.sort(key=lambda e: e[0])
    return he


def show_hold(he):
    for a, b in (('gpu', 'gpu'), ('rf', 'rf'), ('gpu', 'rf'), ('rf', 'gpu')):
        v = [e for e in he if e[1] == a and e[2] == b]
        if v:
            print(
                'hold %s to %s: endpoints %d, worst slack %.3f ns, below zero %d | %s -> %s'
                % (
                    a,
                    b,
                    len(v),
                    v[0][0],
                    sum(e[0] < 0 for e in v),
                    pin_name(*drvr[v[0][5]]),
                    pin_name(v[0][3], v[0][4]),
                )
            )


def compare_hold(he):
    hb = {}
    for e in reversed(he):
        hb[pin_name(e[3], e[4]), e[1]] = e
    z = []
    for p in report:
        if p['arr'][0][1] < 3:
            k = (
                re.sub(r'\[(\d+)\]$', r'\1', p['arr'][-1][6]),
                {'clk_gpu': 'gpu', 'clk_rf': 'rf'}[p['Launch']],
            )
            if k in hb:
                z.append((hb[k][0] - p['slack'], p['slack'], k[0]))
    v = np.array([q[0] for q in z])
    print(
        "hold against the report: endpoints %d, ours minus Gowin's: mean %.4f rms %.4f worst %.4f"
        % (len(v), v.mean(), np.sqrt((v**2).mean()), v[np.argmax(abs(v))])
    )
    for q in sorted(z, key=lambda e: -abs(e[0]))[:5]:
        print('   ', *q)
    rep = {k for _, _, k in z}
    top = max(p['slack'] for p in report if 'Hold' in p['sec'])
    w = [
        e
        for e in he
        if e[1] == e[2] == 'gpu' and e[0] < top - 0.002 and pin_name(e[3], e[4]) not in rep
    ]
    print(
        "hold endpoints we put below the report's last (%.3f) that it does not list: %d"
        % (top, len(w))
    )
    for e in w[:8]:
        print(
            '   ',
            round(e[0], 4),
            pin_name(e[3], e[4]),
            typ(drvr[e[5]][0]),
            drvr[e[5]][1],
            ccf[e[3], e[4]],
        )


def show_clocks(ends):
    """pulse width, registers without a clock, unregistered crossings"""
    late = {}
    for i in range(len(cells)):
        c = (
            clk(i)
            if pin.get(i)
            and any(q.startswith('CLK') for q in pin[i])
            and typ(i) != 'PLL'
            and pos[i]
            else None
        )
        if c:
            s1 = clkat(i, 'CLK', c)
            s2 = 2.080 + 0.613 + 0.2744 * (s1 - PLLT)
            per = 10.0 if c == 'rf' else 20.0
            w = per / 2 + s2 - s1 - 0.9
            late.setdefault(c, []).append((w, i))
    for c, v in late.items():
        v.sort()
        print(
            'clock %s: clocked cells %d, smallest pulse-width slack %.3f ns (needs 0.900) at %s'
            % (c, len(v), v[0][0], pin_name(v[0][1], ''))
        )
    # Gowin's report only lists block RAMs here
    for c, v in late.items():
        q = [z for z in v if typ(z[1]) in ('DPB', 'SDPB', 'SDPX9B')]
        if q:
            print(
                'clock %s: block RAMs only: smallest pulse-width slack %.3f ns at %s'
                % (c, q[0][0], pin_name(q[0][1], ''))
            )
    no = [i for i in pin if typ(i)[:3] == 'DFF' and not clk(i)] + [
        i for i in pin if typ(i) in ('DPB', 'SDPB', 'SDPX9B') and not clk(i, 'CLKA')
    ]
    cr = collections.Counter((e[1], e[2]) for e in ends if e[1] != e[2])
    asy = [i for i in pin if typ(i)[:3] == 'DFF' and any(q in pin[i] for q in ('CLEAR', 'PRESET'))]
    print(
        'clocked cells without a known clock: %d, clock crossings checked: %s, registers with'
        ' asynchronous reset (recovery/removal): %d, %.0f s'
        % (len(no), dict(cr), len(asy), time.time() - t00)
    )


def run(args, hold, crit=None, sdf=None):
    """args: DESIGN.pickle NETLIST.vg TR.pickle [ROUTE NAMES]"""
    design, netlist, tr, *own = args
    read_design(design, tr, *own[:2], W=W)
    setup_model.load(netlist, sdf)
    arrivals()
    ends = endpoints()
    if os.environ.get('DBG'):
        show_dsp()
    show_setup(ends)
    if crit:
        write_urgency(ends, crit)
    if not own:
        compare_setup(ends)
    if not hold:
        return
    fast_arrivals()
    he = hold_endpoints()
    show_hold(he)
    if not own:
        compare_hold(he)
    show_clocks(ends)
