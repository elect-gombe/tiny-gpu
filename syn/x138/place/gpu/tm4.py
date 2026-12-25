# tm4.py PICKLE : Gowin's wire delay straight from the delay tables (no fitting): rise and fall summed apart, larger one x 0.9, taps counted only where really used
import sys, os
exec(open(os.path.dirname(os.path.abspath(__file__)) + '/tmfit.py').read().split("if __name__")[0])
TM = db.timing['C1/I0']; XW, XF, LU = TM['xwire'], TM['xfanout'], TM['lut']
used = collections.defaultdict(set)
for p in L:
    if len(p[5]) == 1:
        q = p[5][0][1]
        for k in range(1, len(q)): used[q[k][0]].add(q[k - 1][0])
fn = {g: len(v) for g, v in used.items()}
KIND = {2: '_VBUF_EBR', 4: '_VBUF_DSP', 6: '_HBUF_VIQ', 7: '_HOS_RPT', 9: '_HOS_SPINE'}
def flag(g, a, b):
    r0, c0 = org(g); fl = 0
    for p, v in RX.items():
        if min(r0, a) <= p < max(r0, a): fl = v
    for p, v in CX.items():
        if min(c0, b) <= p < max(c0, b): fl = v
    return fl
def ratio(name, n, e):
    s = '_range_1_5' if n < 5 else '_range_5_9' if n < 9 else '_range_9_13' if n < 13 else ''
    return XF.get('FAN_RATIO_' + name + s, XF['FAN_RATIO_' + name])[e]
def full(g, a, b):
    # the far end of the whole wire, whichever tap is used
    w = ln(g); m = re.match(r'([NSEW])([28])\d', w)
    if not m: return a, b
    r0, c0 = org(g); l = int(m[2]); return {'N': (max(0, r0 - l), c0), 'S': (min(db.rows - 1, r0 + l), c0), 'W': (r0, max(0, c0 - l)), 'E': (r0, min(db.cols - 1, c0 + l))}[m[1]]
def one(g, a, b, n, e):
    c = cls(ln(g))
    if c in ('F', 'Q', 'OF'): return ratio('OFX' if c == 'OF' else c, n, e) * n
    fl = flag(g, a, b); fl = fl if fl in (2, 4, 6) else flag(g, *full(g, a, b)); base = c; k = 1.0; cut = 0   # slow columns: the whole wire counts; buffers: only taps behind them
    if fl in (2, 4, 6) and flag(g, a, b) not in (2, 4, 6): fl = 0
    if fl in (2, 4, 6) and c != 'X0':
        base = c + KIND[fl]; k = 1.1          # buffered crossings: the table is for the fast case, x 1.1 like the plain wires
        if c == 'X8': r0, c0 = org(g); at = [abs(p - r0) for p, v in RX.items() if v == fl and min(r0, a) <= p < max(r0, a)] + [abs(p - c0) for p, v in CX.items() if v == fl and min(c0, b) <= p < max(c0, b)]; cut = (8 - at[0]) * XW['X8_LOAD_DERATE'][e]
    if c == 'X8' and not cut:
        r0, c0 = org(g); A, B = full(g, a, b); far = [abs(p - r0) for p, v in RX.items() if v in (2, 4) and min(r0, A) <= p < max(r0, A)] + [abs(p - c0) for p, v in CX.items() if v == 6 and min(c0, B) <= p < max(c0, B)]
        if far and fl not in (2, 4, 6): cut = (8 - far[0]) * XW['X8_LOAD_DERATE'][e]     # a buffer further on takes load off this part
    v = XW[base][e] * k + ratio(base, n, e) * n - cut
    if fl in (7, 9) and c != 'X0': v += XW[c + KIND[fl]][e]
    return v
if __name__ == '__main__':
    R = []; by = collections.defaultdict(list)
    for p in L:
        if len(p[5]) != 1: continue
        w, q = p[5][0]; t = [sum(one(g, a, b, fn[g], e) for g, a, b, s, dd in q[1:]) for e in (2, 3)]
        if cells[p[2]][1][:3] == 'DFF' and w[0] in 'ABCD' and w[:2] not in ('CE', 'CL') and p[3] == 'D': kind = 'D through a LUT'
        elif cells[p[2]][1][:3] == 'DFF' and p[3] == 'D' and w[:3] == 'SEL': kind = 'D through SEL'
        else: kind = 'plain'
        d = .9 * max(t) - p[4][2]; R.append((kind, d, p, t)); by[kind].append(d)
    for k, v in by.items(): v = np.array(v); print(k, len(v), 'mean %.4f rms %.4f' % (v.mean(), np.sqrt((v ** 2).mean())), 'within 2 ps %.3f' % (abs(v) < .002).mean(), '20 ps %.3f' % (abs(v) < .02).mean())
    print('used 0.260-ish for the LUT pin:'); C = collections.defaultdict(collections.Counter)
    for k, d, p, t in R:
        if k != 'plain': C[p[5][0][0][0], pos[p[2]][2] > 5][round(d, 3)] += 1
    for k, v in C.items(): print(k, v.most_common(4))
    # where the plain ones go wrong: error against the set of special wires
    S = collections.defaultdict(list)
    for k, d, p, t in R:
        if k == 'plain':
            fs = sorted({cls(ln(g)) + ':%d' % flag(g, a, b) for g, a, b, s, dd in p[5][0][1][1:] if flag(g, a, b)}); mx = max(fn[z[0]] for z in p[5][0][1][1:])
            S['+'.join(fs) if len(fs) < 2 else 'several', 'taps<5' if mx < 5 else 'taps<13' if mx < 13 else 'taps>=13'].append(d)
    for k, v in sorted(S.items(), key=lambda e: -len(e[1]))[:40]: v = np.array(v); print('%-22s %-9s n %5d mean %+.4f within 2 ps %.3f' % (*k, len(v), v.mean(), (abs(v) < .002).mean()), collections.Counter(np.round(v, 3)).most_common(3))
