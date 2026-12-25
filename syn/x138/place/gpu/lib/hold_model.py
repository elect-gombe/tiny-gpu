"""Delays of cells, wires and clocks in the fast corner, for hold: the same connections as in
setup_model, shortest way first."""

import pickle, re

from delays import cls, delay_function, ln
from design import fan, glob0, inpins, outw, par, pos, typ
from paths import RT
from setup_model import (
    ALF,
    M12,
    SDF,
    TABLED,
    alud,
    arcs,
    blk,
    cc,
    cksdf,
    clkrule,
    drvr,
    params,
    pin,
)

ccf = {}  # (cell, pin) -> fast (rise, fall, pin letter) of the connection in front

FA = pickle.load(open(RT + 'fast.pickle', 'rb'))
XWF = dict(FA['xwire'])
for k in list(XWF):
    if ('_VBUF_' in k or '_HBUF_' in k) and not k.endswith('DERATE'):
        XWF[k] = tuple(a + b for a, b in zip(FA['xwire'][k], FA['xwire'][k[:2]]))
onef = delay_function(XWF, FA['xfanout'], buffered=1.0, capped=True)
mf = {}


def wiref(g):
    """as wire of setup_model"""
    st = []
    cur = g
    while cur not in mf:
        if cur not in par or len(st) > 400:
            mf[cur] = (cur, 0.0, 0.0)
            break
        st.append(cur)
        cur = par[cur][0]
    while st:
        w = st.pop()
        p, a, b = par[w]
        r, x, y = mf[p]
        ok = cls(ln(p)) in TABLED
        n = max(fan.get(p, 1), 1)
        mf[w] = (
            r,
            x + (0.9 * onef(p, a, b, n, 0) if ok else 0.2),
            y + (0.9 * onef(p, a, b, n, 1) if ok else 0.2),
        )
    return mf[g]


LF = {q: tuple(0.9 * z for z in FA['lut'][q.lower() + '_f']) for q in 'ABCD'}
LFH = {'A': (0.243, 0.243), 'B': (0.234, 0.234), 'C': (0.178, 0.178), 'D': (0.133, 0.133)}


def lutf(q, hi):
    return (LFH if hi else LF)[q]


def connf(n, i, p):
    """fast (rise, fall, pin letter) of a connection, by the way the slow pass found"""
    x, y, w = cc[i, p]
    a, pa = drvr[n]
    if w == '-':
        return (x * 0.43, y * 0.43, w)
    if (i, p) in SDF and SDF[i, p][2] > 0:
        s = SDF[i, p]
        lf_ = (
            min(lutf(w[0], pos[i][2] > 5))
            if typ(i)[:3] == 'DFF' and p == 'D' and w[0] in 'ABCD'
            else 0.0
        )
        return max(0.0, s[0] - lf_), max(0.0, s[0] - lf_), w
    ow = {glob0(*q) for q in outw(a, pa)}
    add = 0.0945 if pa == 'COUT' else 0.0
    for q in inpins(i, p):
        if q[2] != w:
            continue
        root, u, v = wiref(glob0(*q))
        if root in ow:
            return u + add, v + add, w
    return x * 0.4, y * 0.4, w  # not traced: a share of the slow estimate


def clkf(i, p='CLK', c='gpu'):
    v = cksdf(i, p)
    return 2.080 + (v[0] if v else clkrule('fast', i, p, c))


def arcf(i, o):
    """as arcs of setup_model"""
    t = typ(i)
    P_ = pin[i]
    if t[:3] == 'DFF':
        return [('clk', 0.1296, 0.1269)]
    if t[:3] == 'LUT':
        return [(p, None, None) for p in P_ if p[0] == 'I']
    if t == 'ALU':
        z = alud(i, o, ALF)
        return [(p, *z[p]) for p in P_ if p in z]
    if t[:4] == 'MUX2':
        d = 0.083 if t[-1] == '5' else 0.027
        return [
            (p, *((0.091, 0.0955) if p == 'S0' else (d, d))) for p in P_ if p in ('I0', 'I1', 'S0')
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
            [('clkA', *((0.1017, 0.0981) if r else (0.5184, 0.5373)))]
            if o[:3] == 'DOA'
            else [('clkB', *((0.0864, 0.081) if r else (0.4779, 0.4932)))]
        )
    if t[:4] == 'MULT':
        if o[:3] == 'SOA':
            return [(p, 0.27, 0.27) for p, x, y in arcs(i, o)]
        if t == 'MULT12X12' and pos[i] and pos[i][2] % 2 == 0:
            return [
                (p, *(M12.get((p, o), (v, v))[0],) * 2) for p, v in blk(i)[2].get(o, ()) if p in P_
            ]
        return [
            ('clk' if p in ('CLK', 'CLK0') else p, v, v)
            for p, v in blk(i)[2].get(o, ())
            if p in ('CLK', 'CLK0') or p in P_
        ]
    return []


def holdt(i, p):
    """hold time (rise, fall) of an endpoint pin, or None"""
    t = typ(i)
    k = re.sub(r'\d+$', '', p)
    if t[:3] == 'DFF':
        return {
            'D': (0.0117, 0.0225),
            'CE': (-0.0621, -0.0558),
            'RESET': (-0.0846, -0.099),
            'SET': (-0.0846, -0.099),
        }.get(p)
    if t[:5] == 'RAM16':
        return (0.045, 0.045) if k in ('WRE', 'DI', 'WAD') or t == 'RAM16S4' and k == 'AD' else None
    if t in ('DPB', 'SDPB', 'SDPX9B'):
        v = {
            'ADA': 0.0333,
            'DIA': 0.0333,
            'DI': 0.0333,
            'ADB': 0.0315,
            'DIB': 0.0315,
            'CEA': -0.0135,
            'CEB': -0.0153,
            'WREA': 0.009,
            'WREB': 0.009,
            'OCE': -0.0027,
            'OCEA': 0.0,
            'OCEB': -0.0027,
            'RESETA': -0.0099,
            'RESETB': -0.0153,
            'RESET': -0.0153,
            'BLKSEL': -0.0135,
            'BLKSELA': -0.0135,
            'BLKSELB': -0.0135,
        }.get(k)
        return None if v is None else (v, v)
    if t[:4] == 'MULT':
        v = blk(i)[3].get(p)
        return None if v is None else (v, v)
