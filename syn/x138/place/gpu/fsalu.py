# fsalu.py RUN.. : which table inputs carry which adder pin in Gowin's own files, by adder mode and
# table
import sys, pickle, os, collections

H = os.path.expanduser('~/oss/fs/')
K = collections.Counter()
ex = {}
for run in sys.argv[1:]:
    L, D = (pickle.load(open(H + f'g_{run}.{x}', 'rb')) for x in ('let', 'dump'))
    cells, pos, pin, drvr, KON = (L[k] for k in ('cells', 'pos', 'pin', 'drvr', 'KON'))

    def out(n):
        i, o = drvr[n]
        if not pos[i]:
            return None
        y, x, s = pos[i]
        t = cells[i][1]
        return (
            f'R{y}C{x}_Q{s}'
            if t[:3] == 'DFF'
            else f'R{y}C{x}_F{s}'
            if t[:3] in ('LUT', 'ALU') and o != 'COUT'
            else None
        )

    for i, c in enumerate(cells):
        if c[1] != 'ALU' or not pos[i]:
            continue
        y, x, s = pos[i]
        t = D['T'][y - 1, x - 1, s]
        dep = ''.join(
            q
            for j, q in enumerate('ABCD')
            if any((t >> a & 1) != (t >> (a ^ 1 << j) & 1) for a in range(16))
        )
        r = []
        for p in ('I0', 'I1', 'I3', 'CIN'):
            n = pin[i].get(p)
            w = out(n) if n in drvr else f'const{KON.get((i, p))}'
            if p == 'CIN' and (n not in drvr or w is None):
                continue
            r.append(
                p
                + ':'
                + (
                    ''.join(q for q in 'ABCD' if D['PIN'][y - 1, x - 1, q + str(s)] == w)
                    if w and w[0] == 'R'
                    else w or '?'
                )
            )
        k = (L['PF'][i].get('ALU_MODE', '0'), '%04x' % t, 'reads ' + dep, *r)
        K[k] += 1
        ex.setdefault(k, (run, y, x, s))
for k, n in K.most_common(45):
    print(n, *k, ex[k])
print('kinds', len(K))
