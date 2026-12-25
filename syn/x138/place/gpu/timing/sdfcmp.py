# sdfcmp.py DIR (Ubuntu-24.04, HOLD=0 W=141 NAMES=..): our delay of every connection of Gowin's
# routing against the value in its .sdf; writes ~/oss/rt/sdf_DIR.pickle {(cell index, pin): (min,
# typ, max)}
import sys, os, re, collections, pickle, numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import setup_model
from design import cells, read_design, typ
from netlist import full_name
from paths import RT
from setup_model import conn, drvr, est, isout, pin, stat

RUN = sys.argv[1]
read_design(RT + f'g_{RUN}.pickle', RT + f'g_{RUN}_tr.pickle')
setup_model.load(f'gw/{RUN}/net.vg', os.environ.get('SDF'))
N = {full_name(c).replace(' ', ''): i for i, c in enumerate(cells)}
SD_ = {}
miss = collections.Counter()
ex = []
many = 0
for l in open(f'gw/{RUN}/prj/impl/pnr/net.sdf', errors='replace'):
    if 'INTERCONNECT' not in l:
        continue
    m = re.match(r'\s*\(INTERCONNECT\s+(\S+)\s+(\S+)\s+\(([\d.]+):([\d.]+):([\d.]+)\)(.*)\)\s*$', l)
    if not m:
        miss['line not read'] += 1
        ex.append(l.strip()[:200])
        continue
    if m[6].strip():
        many += 1
    q = m[2].replace('\\', '')
    c, p = q.rsplit('/', 1)
    p = re.sub(r'\[(\d+)\]', r'\1', p)
    i = N.get(c)
    if i is None:
        miss['cell unknown'] += 1
        ex.append(q)
        continue
    SD_[i, p] = tuple(float(x) for x in m.group(3, 4, 5))
print('values in the sdf', len(SD_), dict(miss), 'with a second triple', many, ex[:6])
pickle.dump(SD_, open(RT + f'sdf_{RUN}.pickle', 'wb'))
G = collections.defaultdict(list)
nopin = collections.Counter()
est.clear()
LL = []
for i, c in enumerate(cells):
    for p, n in pin[i].items():
        if isout(p) or n not in drvr or p in ('CLK', 'CLKA', 'CLKB', 'CLK0', 'CLK1'):
            continue
        s = SD_.get((i, p))
        k0 = collections.Counter(stat)
        try:
            v = conn(n, i, p)
        except Exception as e:
            nopin['error ' + type(e).__name__] += 1
            continue
        how = [k for k in stat if stat[k] != k0[k]]
        how = how[0] if how else 'fixed 0'
        if s is None:
            nopin['not in the sdf: ' + how + ' ' + typ(i) + '.' + re.sub(r'\d+$', '#', p)] += 1
            continue
        G[how].append(
            (
                max(v[:2]),
                min(v[:2]),
                s[2],
                s[0],
                typ(drvr[n][0]),
                drvr[n][1],
                typ(i),
                p,
                i,
                drvr[n][0],
            )
        )
print('no partner', nopin.most_common(12))
for k, v in G.items():
    a = np.array([x[0] for x in v])
    b = np.array([x[2] for x in v])
    r = a - b
    print(
        '%-42s n %6d within 2 ps %.4f 20 ps %.4f | ours-sdf mean %.3f rms %.3f worst %.3f %.3f'
        % (
            k,
            len(v),
            (abs(r) < 0.0021).mean(),
            (abs(r) < 0.0201).mean(),
            r.mean(),
            (r * r).mean() ** 0.5,
            r.min(),
            r.max(),
        )
    )
    if k == 'traced':
        W = collections.defaultdict(list)
        for x in v:
            d = x[0] - x[2]
            if abs(d) > 0.02:
                W[
                    x[4]
                    + '.'
                    + re.sub(r'\d+$', '#', x[5])
                    + '>'
                    + x[6]
                    + '.'
                    + re.sub(r'\d+$', '#', x[7])
                ].append(d)
        for q, z in sorted(W.items(), key=lambda t: -len(t[1]))[:14]:
            print(
                '     %5d %-44s mean %.3f  %s'
                % (len(z), q, np.mean(z), collections.Counter(np.round(z, 2)).most_common(3))
            )
pickle.dump(dict(G), open(RT + f'sdfcmp_{RUN}.pickle', 'wb'))
