# tmfit.py PICKLE : which share of Gowin's wire delay comes from which wire, by least squares on the real paths
import sys, os, re, collections, pickle
sys.path.insert(0, os.path.expanduser('~/oss/py')); import numpy as np; from apycula import chipdb
D = pickle.load(open(sys.argv[1], 'rb')); L, fan, cells, pos = D['L'], D['fan'], D['cells'], D['pos']
db = chipdb.load_chipdb(os.path.expanduser('~/oss/py/apycula/GW5AST-138C.msgpack.xz')); X = db.timing['C1/I0']['xcross']; RX = {int(k[1:]): v for k, v in X.items() if k[0] == 'R'}; CX = {int(k[1:]): v for k, v in X.items() if k[0] == 'C'}
org = lambda g: tuple(int(z) - 1 for z in re.match(r'R(\d+)C(\d+)_', g).groups()); ln = lambda g: g.split('_', 1)[1]
def cls(w):
    if re.match(r'X0\d', w): return 'X0'
    if re.match(r'(SN|EW)\d', w) or re.match(r'[NSEW]1\d', w): return 'X1'
    if re.match(r'[NSEW]2\d', w): return 'X2'
    if re.match(r'[NSEW]8\d', w): return 'X8'
    if re.match(r'(CE|LSR)\d', w): return 'CTL'
    if re.match(r'(F|Q|OF)\d', w): return w[:-1]
    if re.match(r'SEL', w): return 'SEL'
    if re.match(r'[ABCD]\d', w): return 'IN'
    return re.sub(r'\d+', '#', w)
def feats(path):
    f = collections.Counter(); f['into ' + cls(ln(path[0][0]))] += 1
    for k in range(1, len(path)):
        g, a, b, s, dd = path[k]; c = cls(ln(g)); r0, c0 = org(g); n = fan[g]
        if c in ('F', 'Q', 'OF'): f['fan ' + c] += n; continue
        fl = 0
        for p, v in RX.items():
            if min(r0, a) <= p < max(r0, a): fl = v
        for p, v in CX.items():
            if min(c0, b) <= p < max(c0, b): fl = v
        f[c + ('' if not fl else ' over %d' % fl)] += 1; f['fan ' + c] += n
    return f
if __name__ == '__main__':
    rows = [(feats(p[5][0][1]), p[4], p) for p in L if len(p[5]) == 1]; names = sorted({k for f, _, _ in rows for k in f}); A = np.array([[f[k] for k in names] for f, _, _ in rows], float)
    for col, nm in ((2, 'max'), (0, 'min')):
        y = np.array([t[col] for _, t, _ in rows]); x, *_ = np.linalg.lstsq(A, y, rcond=None); e = A @ x - y
        print('==', nm, 'connections', len(y), 'mean delay %.3f' % y.mean(), 'rms error %.4f' % np.sqrt((e ** 2).mean()), 'worst %.3f' % abs(e).max(), 'within 5 ps %.3f' % (abs(e) < .005).mean(), '20 ps %.3f' % (abs(e) < .02).mean())
        if nm == 'max':
            for n, v, k in zip(names, x, (A != 0).sum(0)): print('  %-16s %8.4f  (/0.9 = %.4f)  used by %d' % (n, v, v / .9, k))
            for i in np.argsort(-abs(e))[:10]: print('  off %.3f' % e[i], y[i], [(z[0], fan.get(z[0]), z[1] + 1, z[2] + 1) for z in rows[i][2][5][0][1]])
