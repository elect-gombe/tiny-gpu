"""emit.py NETLIST PLACEMENT > constraints: the search's places as Gowin constraints. R (default 1): LUTs, registers, multiplexers, LUT RAMs and the first cell of a
carry chain get a window of +- R tiles; block RAMs and multipliers (half a DSP block) their site. ONLY=hard: block RAMs and multipliers alone."""
import os, re, sys
R = int(os.environ.get('R', 1)); hard = os.environ.get('ONLY') == 'hard'
names = [l.split(' ', 1) for l in open(sys.argv[1] + '.names').read().split('\n') if l]
pl = [tuple(map(int, l.split())) for l in open(sys.argv[2])]
grp = [list(map(int, l.split()[2:]))[::2] for l in open(sys.argv[1]) if l[0] == 'g']
body = {i for g in grp if pl[g[0]][0] == 2 for i in g[1:]}
SITE = {y: [x for x in range(2, 54, 3) if (not 26 <= x <= 29 and x <= 47 if y == 28 else 5 <= x <= 50)] for y in (10, 28, 46)}
def win(c, lo, hi, gaps=()):
    a, b = max(lo, c - R), min(hi, c + R); return '[%d:%d]' % (a, b)
out = []
for i, ((ty, n), (k, y, x, s)) in enumerate(zip(names, pl)):
    if k == 4: out.append((0, 'INS_LOC "%s" BSRAM_R%d[%d];' % (n, y, SITE[y].index(x))))
    elif k in (5, 6): out.append((0, 'INS_LOC "%s" DSP_R%d[%d][%s];' % (n, y, (x - 2) // 9, 'AB'[s >> 1 if k == 5 else s])))
    elif k in (0, 1, 2, 3, 7) and not hard and i not in body: out.append(({2: 1, 3: 2, 7: 3}.get(k, 4), 'INS_LOC "%s" R%sC%s;' % (n, win(y, 2, 54), win(x, 2, 55))))
out.sort(key=lambda q: q[0]); print('\n'.join(q[1] for q in out)); sys.stderr.write('%d constraints\n' % len(out))
