"""Gowin's wire delay straight from the delay tables of the database (no fitting)."""

import re

from chip import db

TM = db.timing['C1/I0']
RX = {int(k[1:]): v for k, v in TM['xcross'].items() if k[0] == 'R'}  # rows and columns where a
CX = {int(k[1:]): v for k, v in TM['xcross'].items() if k[0] == 'C'}  # wire passes something slow
XW, XF = TM['xwire'], TM['xfanout']
KIND = {2: '_VBUF_EBR', 4: '_VBUF_DSP', 6: '_HBUF_VIQ', 7: '_HOS_RPT', 9: '_HOS_SPINE'}


def org(g):
    """tile (from 0) where wire g starts"""
    return tuple(int(z) - 1 for z in re.match(r'R(\d+)C(\d+)_', g).groups())


def ln(g):
    """name of wire g without its tile"""
    return g.split('_', 1)[1]


def cls(w):
    """kind of a wire"""
    if re.match(r'X0\d', w):
        return 'X0'
    if re.match(r'(SN|EW)\d', w) or re.match(r'[NSEW]1\d', w):
        return 'X1'
    if re.match(r'[NSEW]2\d', w):
        return 'X2'
    if re.match(r'[NSEW]8\d', w):
        return 'X8'
    if re.match(r'(CE|LSR)\d', w):
        return 'CTL'
    if re.match(r'(F|Q|OF)\d', w):
        return w[:-1]
    if re.match(r'SEL', w):
        return 'SEL'
    if re.match(r'[ABCD]\d', w):
        return 'IN'
    return re.sub(r'\d+', '#', w)


def flag(g, a, b):
    """the slow row or column that wire g crosses on its way to tile a, b (0 = none)"""
    r0, c0 = org(g)
    fl = 0
    for p, v in RX.items():
        if min(r0, a) <= p < max(r0, a):
            fl = v
    for p, v in CX.items():
        if min(c0, b) <= p < max(c0, b):
            fl = v
    return fl


def full(g, a, b):
    """the far end of the whole wire, whichever tap is used"""
    w = ln(g)
    m = re.match(r'([NSEW])([28])\d', w)
    if not m:
        return a, b
    r0, c0 = org(g)
    l = int(m[2])
    return {
        'N': (max(0, r0 - l), c0),
        'S': (min(db.rows - 1, r0 + l), c0),
        'W': (r0, max(0, c0 - l)),
        'E': (r0, min(db.cols - 1, c0 + l)),
    }[m[1]]


def delay_function(XW, XF, buffered, capped):
    """one(g, a, b, n, e): delay of wire g up to tile a, b with n taps, column e of the tables.

    buffered: factor on the table values of a buffered crossing; capped: the load that a buffer
    takes off never makes more than the wire's own delay."""

    def ratio(name, n, e):
        s = '_range_1_5' if n < 5 else '_range_5_9' if n < 9 else '_range_9_13' if n < 13 else ''
        return XF.get('FAN_RATIO_' + name + s, XF['FAN_RATIO_' + name])[e]

    def one(g, a, b, n, e):
        c = cls(ln(g))
        if c in ('F', 'Q', 'OF'):
            return ratio('OFX' if c == 'OF' else c, n, e) * n
        # slow columns: the whole wire counts; buffers: only taps behind them
        fl = flag(g, a, b)
        fl = fl if fl in (2, 4, 6) else flag(g, *full(g, a, b))
        base = c
        k = 1.0
        cut = 0
        if fl in (2, 4, 6) and flag(g, a, b) not in (2, 4, 6):
            fl = 0
        if fl in (2, 4, 6) and c != 'X0':
            base = c + KIND[fl]
            k = buffered
            if c == 'X8':
                r0, c0 = org(g)
                at = [
                    abs(p - r0) for p, v in RX.items() if v == fl and min(r0, a) <= p < max(r0, a)
                ]
                at += [
                    abs(p - c0) for p, v in CX.items() if v == fl and min(c0, b) <= p < max(c0, b)
                ]
                cut = (8 - at[0]) * XW['X8_LOAD_DERATE'][e]
        if c == 'X8' and not cut:
            r0, c0 = org(g)
            A, B = full(g, a, b)
            far = [
                abs(p - r0) for p, v in RX.items() if v in (2, 4) and min(r0, A) <= p < max(r0, A)
            ]
            far += [abs(p - c0) for p, v in CX.items() if v == 6 and min(c0, B) <= p < max(c0, B)]
            # a buffer further on takes load off this part
            if far and fl not in (2, 4, 6):
                cut = (8 - far[0]) * XW['X8_LOAD_DERATE'][e]
        v = XW[base][e] * k + ratio(base, n, e) * n - (min(cut, XW['X8'][e]) if capped else cut)
        if fl in (7, 9) and c != 'X0':
            v += XW[c + KIND[fl]][e]
        return v

    return one


# the slow corner; buffered crossings: the table is for the fast case, x 1.1 like the plain wires
one = delay_function(XW, XF, buffered=1.1, capped=False)
