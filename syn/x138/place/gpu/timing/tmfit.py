# tmfit.py PICKLE : which share of Gowin's wire delay comes from which wire, by least squares on the
# real paths
import sys, os, collections, pickle

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import numpy as np
from delays import cls, flag, ln

D = pickle.load(open(sys.argv[1], 'rb'))
L, fan = D['L'], D['fan']


def feats(path):
    f = collections.Counter()
    f['into ' + cls(ln(path[0][0]))] += 1
    for k in range(1, len(path)):
        g, a, b, s, dd = path[k]
        c = cls(ln(g))
        n = fan[g]
        if c in ('F', 'Q', 'OF'):
            f['fan ' + c] += n
            continue
        fl = flag(g, a, b)
        f[c + ('' if not fl else ' over %d' % fl)] += 1
        f['fan ' + c] += n
    return f


if __name__ == '__main__':
    rows = [(feats(p[5][0][1]), p[4], p) for p in L if len(p[5]) == 1]
    names = sorted({k for f, _, _ in rows for k in f})
    A = np.array([[f[k] for k in names] for f, _, _ in rows], float)
    for col, nm in ((2, 'max'), (0, 'min')):
        y = np.array([t[col] for _, t, _ in rows])
        x, *_ = np.linalg.lstsq(A, y, rcond=None)
        e = A @ x - y
        print(
            '==',
            nm,
            'connections',
            len(y),
            'mean delay %.3f' % y.mean(),
            'rms error %.4f' % np.sqrt((e**2).mean()),
            'worst %.3f' % abs(e).max(),
            'within 5 ps %.3f' % (abs(e) < 0.005).mean(),
            '20 ps %.3f' % (abs(e) < 0.02).mean(),
        )
        if nm == 'max':
            for n, v, k in zip(names, x, (A != 0).sum(0)):
                print('  %-16s %8.4f  (/0.9 = %.4f)  used by %d' % (n, v, v / 0.9, k))
            for i in np.argsort(-abs(e))[:10]:
                print(
                    '  off %.3f' % e[i],
                    y[i],
                    [(z[0], fan.get(z[0]), z[1] + 1, z[2] + 1) for z in rows[i][2][5][0][1]],
                )
