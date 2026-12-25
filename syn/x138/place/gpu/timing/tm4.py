# tm4.py PICKLE : Gowin's wire delay straight from the delay tables (no fitting): rise and fall
# summed apart, larger one x 0.9, taps counted only where really used
import sys, os, collections, pickle

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import numpy as np
from delays import cls, flag, ln, one

D = pickle.load(open(sys.argv[1], 'rb'))
L, cells, pos = D['L'], D['cells'], D['pos']
used = collections.defaultdict(set)
for p in L:
    if len(p[5]) == 1:
        q = p[5][0][1]
        for k in range(1, len(q)):
            used[q[k][0]].add(q[k - 1][0])
fn = {g: len(v) for g, v in used.items()}
R = []
by = collections.defaultdict(list)
for p in L:
    if len(p[5]) != 1:
        continue
    w, q = p[5][0]
    t = [sum(one(g, a, b, fn[g], e) for g, a, b, s, dd in q[1:]) for e in (2, 3)]
    if cells[p[2]][1][:3] == 'DFF' and w[0] in 'ABCD' and w[:2] not in ('CE', 'CL') and p[3] == 'D':
        kind = 'D through a LUT'
    elif cells[p[2]][1][:3] == 'DFF' and p[3] == 'D' and w[:3] == 'SEL':
        kind = 'D through SEL'
    else:
        kind = 'plain'
    d = 0.9 * max(t) - p[4][2]
    R.append((kind, d, p, t))
    by[kind].append(d)
for k, v in by.items():
    v = np.array(v)
    print(
        k,
        len(v),
        'mean %.4f rms %.4f' % (v.mean(), np.sqrt((v**2).mean())),
        'within 2 ps %.3f' % (abs(v) < 0.002).mean(),
        '20 ps %.3f' % (abs(v) < 0.02).mean(),
    )
print('used 0.260-ish for the LUT pin:')
C = collections.defaultdict(collections.Counter)
for k, d, p, t in R:
    if k != 'plain':
        C[p[5][0][0][0], pos[p[2]][2] > 5][round(d, 3)] += 1
for k, v in C.items():
    print(k, v.most_common(4))
# where the plain ones go wrong: error against the set of special wires
S = collections.defaultdict(list)
for k, d, p, t in R:
    if k == 'plain':
        fs = sorted(
            {
                cls(ln(g)) + ':%d' % flag(g, a, b)
                for g, a, b, s, dd in p[5][0][1][1:]
                if flag(g, a, b)
            }
        )
        mx = max(fn[z[0]] for z in p[5][0][1][1:])
        S[
            '+'.join(fs) if len(fs) < 2 else 'several',
            'taps<5' if mx < 5 else 'taps<13' if mx < 13 else 'taps>=13',
        ].append(d)
for k, v in sorted(S.items(), key=lambda e: -len(e[1]))[:40]:
    v = np.array(v)
    print(
        '%-22s %-9s n %5d mean %+.4f within 2 ps %.3f'
        % (*k, len(v), v.mean(), (abs(v) < 0.002).mean()),
        collections.Counter(np.round(v, 3)).most_common(3),
    )
