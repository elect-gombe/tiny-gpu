# tm10.py T8G.pickle TR.pickle : each net delay in Gowin's timing report against the delay tables, edge by edge; cell delays by pin
import sys, os, re, collections, pickle
sys.path.insert(0, os.path.expanduser('~/oss/py')); import numpy as np; from apycula import chipdb
here = os.path.dirname(os.path.abspath(__file__)); src = open(here + '/tm4.py').read()
db = chipdb.load_chipdb(os.path.expanduser('~/oss/py/apycula/GW5AST-138C.msgpack.xz')); X = db.timing['C1/I0']['xcross']; RX = {int(k[1:]): v for k, v in X.items() if k[0] == 'R'}; CX = {int(k[1:]): v for k, v in X.items() if k[0] == 'C'}
ft = open(here + '/tmfit.py').read(); exec(ft[ft.index('org = '):ft.index('def feats')])
exec(src[src.index('TM = '):src.index('used = ')] + src[src.index('KIND = '):src.index("if __name__ == '__main__':")])
D = pickle.load(open(sys.argv[1], 'rb')); P = pickle.load(open(sys.argv[2], 'rb')); par, fan, cells, pos, learn = (D[k] for k in ('par', 'fan', 'cells', 'pos', 'learn')); C = db.cols
def glob0(r, c, w): return chipdb.wire2global(r + 1, c + 1, db, w)
nm = {(c[2] + '/' + c[3]).replace('\\', '').strip('/'): i for i, c in enumerate(cells)}
def split(node):
    a, b = node.rsplit('/', 1); m = re.match(r'(\w+)(?:\[(\d+)\])?$', b); return nm.get(a), m[1] + (m[2] or '')
grp = lambda s: 0 if s < 2 else 1 if s < 4 else 2
FIX = D.get('fix', {})
def inpins(i, p):
    if (i, p) in FIX: return FIX[i, p] or []
    t = cells[i][1]; r, c, s = pos[i]; r -= 1; c -= 1
    if t[:3] in ('LUT', 'ALU'): return [(r, c, q + str(s)) for q in 'ABCD']
    if t[:3] == 'DFF': return [(r, c, f'CE{grp(s)}')] if p == 'CE' else [(r, c, f'LSR{grp(s)}')] if p in ('SET', 'RESET') else [(r, c, q + str(s)) for q in 'ABCD'] + [(r, c, f'SEL{s}')]
    if t[:4] == 'MUX2': return [(r, c, f'SEL{s}')]
    if t[:5] == 'RAM16':
        if p == 'WRE': return [(r, c, 'LSR2')]
        k, b = (p[:-1], int(p[-1])) if p[-1].isdigit() else (p, 0); return [(r, c, 'ABCD'[b] + '5')] if k == 'DI' else [(r, c, 'ABCD'[b] + '4')] if k == 'WAD' else [(r, c, 'ABCD'[b] + str(z)) for z in range(4)]
    for q in (p, p + '0'):
        k = learn.get((t, q, 'in'))
        if k: return [(r, c + d, w) for d, w in k]
    return []
def outw(i, p):
    if (i, p) in FIX: return FIX[i, p] or []
    t = cells[i][1]; r, c, s = pos[i]; r -= 1; c -= 1
    if t[:3] == 'LUT' or t == 'ALU' and p == 'SUM': return [(r, c, f'F{s}')]
    if p == 'COUT': return [(r, c, f'F{s+1}') if s < 5 else (r, c + 1, 'F0')]
    if t[:3] == 'DFF': return [(r, c, f'Q{s}')]
    if t[:4] == 'MUX2': return [(r, c, f'OF{s}')]
    if t[:5] == 'RAM16': return [(r, c, 'F' + (p[2:] or '0'))]
    for q in (p, p + '0'):
        k = learn.get((t, q, 'out'))
        if k: return [(r, c + d, w) for d, w in k]
    return []
def way(a, pa, b, pb):
    ow = {glob0(*q) for q in outw(a, pa)}
    for q in inpins(b, pb):
        cur = glob0(*q); path = [(cur, q[0], q[1])]; k = 0
        while cur in par and cur not in ow and k < 200: g, r, c = par[cur]; path.append((g, r, c)); cur = g; k += 1
        if cur in ow: return q[2], path
def net(path, e): return .9 * sum(one(g, a, b, fan.get(g, 1), e) for g, a, b in path[1:])
if __name__ == '__main__':
    seen = {}; bad = collections.Counter(); cd = collections.defaultdict(collections.Counter)
    for p in P:
        if 'Setup' not in p['sec']: continue
        a = p['arr']; pinof = {}
        for k in range(1, len(a)):
            at, dl, ty, rf, fo, loc, node = a[k]
            if ty == 'tNET' and a[k - 1][2] != 'tCL':
                x, px = split(a[k - 1][6]); y, py = split(node)
                if x is None or y is None or pos[x] is None or pos[y] is None: bad['no place'] += 1; continue
                w = way(x, px, y, py) if py != 'CIN' or px != 'COUT' else None
                if py == 'CIN' and px == 'COUT' or cells[y][1][:4] == 'MUX2' and py[0] == 'I': bad['direct, %.3f' % dl] += 1; continue
                if w is None: bad[cells[x][1] + '.' + re.sub(r'\d+$', '#', px) + ' > ' + cells[y][1] + '.' + re.sub(r'\d+$', '#', py) + (' %.3f' % dl if dl < .01 else '')] += 1; continue
                e = 2 if rf[1] == 'R' else 3; seen[a[k - 1][6], node, rf] = (dl, net(w[1], e), w, cells[y][1] + '.' + re.sub(r'\d+$', '#', py), e); pinof[k] = w[0]
            elif ty == 'tINS':
                x, px = split(node); s = pos[x][2] if x is not None and pos[x] else -1; t = cells[x][1]; q = pinof.get(k - 1); ip = split(a[k - 1][6])[1]
                cd[(t if t[:3] != 'LUT' else 'LUT'), (q[0] if q and t[:3] in ('LUT', 'ALU') else re.sub(r'\d+$', '#', ip)), 'hi' if s > 5 else 'lo', re.sub(r'\d+$', '#', px), rf][dl] += 1
    v = list(seen.values()); d = np.array([m - g for g, m, *_ in v]); g = np.array([x[0] for x in v])
    print('different connections', len(v), 'mean delay %.3f' % g.mean(), '| ours minus Gowin: mean %.4f rms %.4f worst %.3f' % (d.mean(), np.sqrt((d ** 2).mean()), abs(d).max()), 'within 2 ps %.3f 20 ps %.3f' % ((abs(d) < .0025).mean(), (abs(d) < .02).mean())); print('not compared', bad.most_common(12))
    K = collections.defaultdict(list)
    for (gg, m, w, k, e), z in zip(v, d): K[k, 'max taps ' + ('<9' if max(fan.get(q[0], 1) for q in w[1][1:]) < 9 else '9-13' if max(fan.get(q[0], 1) for q in w[1][1:]) < 14 else '>13')].append(z)
    for k, z in sorted(K.items(), key=lambda e: -len(e[1]))[:24]: z = np.array(z); print(k, len(z), 'mean %+.4f rms %.4f' % (z.mean(), np.sqrt((z ** 2).mean())))
    for j in np.argsort(-abs(d))[:14]: print('%+.3f of %.3f %s' % (d[j], g[j], v[j][3]), [(q[0], fan.get(q[0]), q[1] + 1, q[2] + 1) for q in v[j][2][1][1:]])
    print('--- cells'); [print(k, sum(c.values()), c.most_common(3)) for k, c in sorted(cd.items())]
