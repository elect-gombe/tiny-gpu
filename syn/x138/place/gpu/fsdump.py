# fsdump.py FILE.fs OUT : tables, register switches and where every pin comes from, read from the file alone
import sys, os, pickle; FN, OUT = sys.argv[1:3]; here = os.path.dirname(os.path.abspath(__file__)); sys.argv = ['rt1.py', FN]; exec(open(here + '/rt1.py').read().split("end = collections.Counter(); hops")[0].replace("chipdb.tile_bitmap(db, bitmap)", "chipdb.tile_bitmap(db, bitmap, True)"))     # with the empty tiles: they have default connections too
up = {d: (s if s in ('VCC', 'VSS') else glob(a, b, s)) for d, (a, b, s, dd) in drv.items()}; R = {}
def root(d):
    st = []
    while d not in R:
        st.append(d)
        if d not in up or len(st) > 500: R[d] = d; break
        d = up[d]
        if d in ('VCC', 'VSS'): R[d] = d
    for z in st: R[z] = R[d]
    return R[d]
from fsreg import rbits, mbits; RB = {}; MB = {}; SETP = set(); SW = {}                # register bits and adder bits of the half cells; pins with any switch bit set
T = {}; SD = set(); PIN = {}; DF = set(); bysw = {(a, b, dd): s for a, b, s, dd in drv.values()}
for (r, c), t in bm.items():
    td = db[r, c]
    for d in td.pips:
        if re.match(r'([ABCD]\d|CE\d|CLK\d|LSR\d|SEL\d)$', d): PIN[r, c, d] = root(glob(r, c, d)); s = SW[r, c, d] = bysw.get((r, c, d)); (s is None or not td.pips[d].get(s, 1)) and DF.add((r, c, d))
    if 'LUT0' not in td.bels: continue
    for d in td.pips:
        if re.match(r'([ABCD]\d|CE\d|CLK\d|LSR\d|SEL\d)$', d) and any(t[y][x] for y, x in set().union(*td.pips[d].values()) | set().union(*[b for _, b in td.alonenode.get(d, [])], set())): SETP.add((r, c, d))
    for k in range(4): RB[r, c, k] = tuple(int(all(t[y][x] for y, x in b)) for b in rbits(db, td.ttyp, k)); MB[r, c, k] = tuple(int(b is not None and all(t[y][x] for y, x in b)) for b in mbits(db, td.ttyp, k))
    for s in range(8):
        T[r, c, s] = 0xffff ^ sum(1 << f for f, b in td.bels[f'LUT{s}'].flags.items() if all(t[y][x] for y, x in b))
        for cd in ((15, 16) if s % 2 == 0 else (17, 18)):
            b = db.shortval[td.ttyp][f'CLS{s // 2}'].get((cd, 0))
            if b and all(t[y][x] for y, x in b): SD.add((r, c, s, cd))
pickle.dump(dict(SW={k: v for k, v in SW.items() if k[2][:3] == 'CLK'}, RB=RB, MB=MB, SETP=SETP, T=T, SD=SD, PIN=PIN, DF=DF, ENT={(a, b, x) for a, b, x, dd in drv.values() if dd[:2] == 'LT'}), open(OUT, 'wb')); print('dumped', len(T), len(SD), len(PIN))