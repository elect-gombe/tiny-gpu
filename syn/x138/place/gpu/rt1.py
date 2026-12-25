# usage rt1.py FILE.fs : reads the switches Gowin set in a bitstream and follows every used cell input back to its driver
# with the Apicula wire model. Every path must end at a block output (or VCC/VSS/clock); a path that breaks off = a hole in the data.
import os, sys, time, re, collections
sys.path.insert(0, os.path.expanduser('~/oss/py'))
from apycula import chipdb, gowin_unpack as gu
from apycula.bslib import read_bitstream
DEV = 'GW5AST-138C'; t0 = time.time()
db = chipdb.load_chipdb(os.path.expanduser(f'~/oss/py/apycula/{DEV}.msgpack.xz')); gu._device = DEV
bitmap, *_ = read_bitstream(sys.argv[1]); bm = chipdb.tile_bitmap(db, bitmap); print('bitstream read, tiles with bits', len(bm), '%.0f s' % (time.time() - t0))
alias = {}
for nm, nd in db.nodes.items():
    root = None
    for r, c, w in sorted(nd[1], key=lambda e: len(e[2])):
        g = f'R{r+1}C{c+1}_{w}'
        if root is None: root = g
        else: alias[g] = root
for r in range(db.rows):
    for c in range(db.cols):
        for i in (1, 2):
            for rr, cc, w, n in ((r, c+1, f'N1{i}1', 'SN'), (r+2, c+1, f'S1{i}1', 'SN'), (r+1, c, f'W1{i}1', 'EW'), (r+1, c+2, f'E1{i}1', 'EW')):
                alias[chipdb.wire2global(rr, cc, db, w)] = f'R{r+1}C{c+1}_{n}{i}0'
def glob(r, c, w):
    g = chipdb.wire2global(r+1, c+1, db, w); k = 0
    while g in alias and k < 9: g = alias[g]; k += 1
    return g
drv = {}; pins = []; multi = 0; npips = 0; bad = collections.Counter(); err = collections.Counter()
for (r, c), t in bm.items():
    try: bels, pips, cpips = gu.parse_tile_(db, r, c, t, bm)
    except Exception as e: err[type(e).__name__ + ' ' + str(e)[:60] + ' type ' + str(db[r, c].ttyp)] += 1; continue
    for p in (pips, cpips):
        for d, s in p.items():
            if s in ('VCC', 'VSS') and p is pips and d not in db[r, c].pips: continue
            npips += 1; g = glob(r, c, d)
            if g in drv and drv[g][:2] != (r, c): multi += 1
            drv[g] = (r, c, s, d)
            if re.match(r'([ABCD]\d|CE\d|CLK\d|LSR\d|SEL\d)$', d): pins.append((r, c, d, g))
print('switches set', npips, 'wires driven twice', multi, 'tiles not read', dict(err.most_common(5)))
end = collections.Counter(); hops = collections.Counter(); show = []
for r, c, d, g in pins:
    seen = 0; cur = g
    while cur in drv and seen < 400:
        a, b, s, dd = drv[cur]; seen += 1
        if s in ('VCC', 'VSS'): cur = s; break
        cur = glob(a, b, s)
    w = cur.split('_')[-1]; kind = 'const' if w in ('VCC', 'VSS') else 'block output' if re.match(r'(F|Q|OF)\d$', w) else 'clock tree' if re.match(r'(GB|GT|GBO|SPINE|PCLK|LB|LBO|LT)', w) else 'other ' + re.sub(r'\d+', '#', w)
    end[kind] += 1; hops[seen] += 1
    if kind.startswith('other') and len(show) < 12: show.append((r+1, c+1, d, '->', cur, seen))
print('cell inputs', len(pins)); print('paths end at', end.most_common()); print('switches in a path', sorted(hops.items())); print(*show, sep='\n'); print('%.0f s' % (time.time() - t0))
