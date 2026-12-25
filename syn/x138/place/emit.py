"""emit.py NETLIST PLACEMENT [FREE] [R=1] > constraints: the annealer's places as Gowin constraints.
LUTs, multiplexers, LUT RAMs and the first cell of a carry chain get a window of +- R tiles; block RAMs and multipliers their site.
NEVER a register: Gowin then puts it behind a LUT that is not its own, where nothing can reach it (13,639 of them, 12,116 nets not routed)."""
import re, sys, os
def bram(r, k):
    """The k-th block RAM site (column 3 k + 2) of row r (rows 28, 46, 64, 82), the name as the timing reports give it.
    Names go single, pair A, pair B; k = 28 .. 31 are two pairs, which rows 28 and 82 do not have."""
    gap = r in (28, 82)
    if gap and k in (2, 57): return 'BSRAM_R%d[%d]' % (r, 0 if k == 2 else 35)      # half a pair, at either end
    if 28 <= k <= 31: return None if gap else 'BSRAM_R%d[%d]%s' % (r, 18 + (k - 28) // 2, '[A]' if k % 2 == 0 else '[B]')
    n, m = divmod(k if k < 28 else k - 32, 3)
    i = 2 * n - 1 + (m != 0) if k < 28 else 20 - 2 * gap + 2 * n + (m != 0)
    return 'BSRAM_R%d[%d]%s' % (r, i, ['', '[A]', '[B]'][m])
R = int(os.environ.get('R', 1))
names = [l.split(' ', 1) for l in open(sys.argv[1] + '.names').read().split('\n') if l]
pl = [tuple(map(int, l.split())) for l in open(sys.argv[2])]
net = [list(map(int, l.split()[2:])) for l in open(sys.argv[1]) if l[0] == 'n']
grp = [list(map(int, l.split()[2:]))[::2] for l in open(sys.argv[1]) if l[0] == 'g']
head = {g[0] for g in grp if pl[g[0]][0] == 2}              # a carry chain: its first cell, the rest follows
body = {i for g in grp if pl[g[0]][0] == 2 for i in g[1:] if pl[i][0] == 2}
cnt = {}; out = []
free = set(open(sys.argv[3]).read().split('\n')) if len(sys.argv) > 3 else set()     # cells to leave to Gowin: it had put their registers elsewhere
for g in grp:                                               # a chain or tree is left alone as a whole
    if any(names[i][1] in free for i in g): free |= {names[i][1] for i in g}
def site(r, k):
    if r in (10, 100):                                            # one more than row 46 has, from column 2 on
        s = bram(46, k); i = int(re.search(r'\[(-?\d+)\]', s)[1]); return s.replace('R46[%d]' % i, 'R%d[%d]' % (r, i + 1))
    return bram(r, k)
for i, ((tn, nm), (k, y, x)) in enumerate(zip(names, pl)):
    if k in (0, 2, 3, 7):
        if i in body or nm in free or not re.match('LUT|ALU|MUX2|RAM16', tn): continue
        a, b, c, d = max(2, y - R), min(108, y + R), max(2, x - R), min(181, x + R)
        out.append((k, 'INS_LOC "%s" R[%d:%d]C[%d:%d];' % (nm, a, b, c, d)))
    elif k == 4: out.append((k, 'INS_LOC "%s" %s;' % (nm, site(y, (x - 2) // 3))))
    # (row 55 has no sites 29 and 30, and its names go on without them)
    elif k in (5, 6): out.append((k, 'INS_LOC "%s" DSP_R%d[%d];' % (nm, y, (x - 2) // 3 - 2 * (y == 55 and x > 88))))
    else: continue
    cnt[k] = cnt.get(k, 0) + 1
out.sort(key=lambda q: [5, 6, 1, 2, 0, 0, 0, 3][q[0]])     # what is hard to place first: sites, chains, LUT RAMs, multiplexers
print('\n'.join(q[1] for q in out))
sys.stderr.write('constrained %s of %d\n' % (cnt, len(pl)))
