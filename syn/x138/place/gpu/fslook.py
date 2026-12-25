# fslook.py FILE.fs LETTERS.pickle : does the model of the bits hold on Gowin's own file? tables of the logic cells, switch bits, register inputs
import sys, os, pickle, collections; FN, LF = sys.argv[1:3]; here = os.path.dirname(os.path.abspath(__file__)); sys.argv = ['rt1.py', FN]; exec(open(here + '/rt1.py').read())
from apycula import attrids
L = pickle.load(open(LF, 'rb')); cells, pos, pin, LET, KON, INVP, PF, PADP = (L[k] for k in ('cells', 'pos', 'pin', 'LET', 'KON', 'INVP', 'PF', 'PADP')); K = collections.Counter(); ex = collections.defaultdict(list)
ih = lambda v: int(v.split("'h")[-1], 16) if "'h" in v else int(v.split("'b")[-1], 2) if "'b" in v else int(v)
def table(r, c, s): t = bm.get((r, c)); fl = db[r, c].bels[f'LUT{s}'].flags; return 0xffff if t is None else 0xffff ^ sum(1 << f for f, b in fl.items() if all(t[y][x] for y, x in b))
def want(i):
    t = cells[i][1]; k = int(t[3]); ini = ih(PF[i].get('INIT', "2'h1" if t == 'LUT1' else '0')); r = 0; w = []
    for z in range(k):
        p = f'I{z}'
        if (i, p) in LET: w.append(('ABCD'.index(LET[i, p][0]), (i, p) in INVP))
        elif (i, p) in PADP and len(PADP[i, p]) == 1: w.append(('ABCD'.index(PADP[i, p][0][0]), (i, p) in INVP))
        elif (i, p) in KON: w.append((None, KON[i, p]))
        else: return None
    for a in range(16):
        x = sum((((a >> l & 1) ^ v) if l is not None else v) << z for z, (l, v) in enumerate(w)); r |= (ini >> x & 1) << a
    return r
for i, c in enumerate(cells):
    if c[1][:3] != 'LUT' or not pos[i]: continue
    y, x, s = pos[i]; w = want(i); g = table(y - 1, x - 1, s); k = 'no letter' if w is None else 'equal' if w == g else 'differs'; K['LUT', k] += 1
    if k != 'equal': ex['LUT', k].append((i, c[1], c[3][:30], pos[i], w is not None and '%04x' % w, '%04x' % g, PF[i].get('INIT'), [(p, LET.get((i, p)), PADP.get((i, p)), KON.get((i, p)), (i, p) in INVP) for p in ('I0', 'I1', 'I2', 'I3')]))
at = collections.defaultdict(list)
for i, q in enumerate(pos):
    if q: at[tuple(q)].append(i)
bits = lambda t, S: all(t[y][x] for y, x in S)
AT = {}
def cls(r, c, k):
    if (r, c, k) not in AT: AT[r, c, k] = gu.parse_attrvals(bm[r, c], db.rev_logicinfo('SLICE'), db.shortval[db[r, c].ttyp][f'CLS{k}'], attrids.cls_attrids, 'CLS')
    return AT[r, c, k]
for i, c in enumerate(cells):
    if c[1][:3] != 'DFF' or not pos[i]: continue
    y, x, s = pos[i]; l = LET.get((i, 'D')); sd = f'REG{s % 2}_SD' in cls(y - 1, x - 1, s // 2); oth = [cells[j][1][:3] for j in at[y, x, s] if j != i]; kind = 'SEL' if l and l[:3] == 'SEL' else 'letter' if l and l[0] in 'ABCD' else str(l)
    K['DFF', kind, 'REG_SD set' if sd else 'not set', 'other cell in the slot' if oth else 'alone'] += 1
    if kind == 'letter' and not oth: g = table(y - 1, x - 1, s); q = 'ABCD'.index(l[0]); K['DFF alone, table passes its input on', g == sum((a >> q & 1) << a for a in range(16))] += 1
# switches: the bits every set switch should have, with the extra ones of the alone table
tot = collections.Counter(); shared = collections.Counter()
seen = set()
for (r, c), t in bm.items():
    td = db[r, c]
    if td.ttyp not in seen:
        seen.add(td.ttyp); U = {d: set().union(*v.values()) | set().union(*[b for _, b in td.alonenode.get(d, [])], set()) for d, v in td.pips.items()}; cnt = collections.Counter(b for u in U.values() for b in u); shared['bits used by two switch groups', max(cnt.values(), default=0) > 1] += 1
        lb = {b for n, be in td.bels.items() if n[:3] == 'LUT' for f in be.flags.values() for b in f}; shared['switch bits that are table bits', bool(lb & set(cnt))] += 1
    for d, v in td.pips.items():
        a = td.alonenode.get(d, []); u = set().union(*v.values()) | set().union(*[b for _, b in a], set()); on = {b for b in u if t[b[0]][b[1]]}
        hit = [q for q, b in v.items() if b | set().union(*[z for ss, z in a if q not in ss], set()) == on]
        tot['nothing set' if not on else 'one switch' if len(hit) == 1 else 'several fit' if hit else 'no switch fits'] += 1
        if on and not hit and len(ex['sw']) < 6: ex['sw'].append((r, c, d, on, {q: (b, [ss for ss, z in a]) for q, b in v.items() if b <= on}))
        if len(hit) > 1 and len(ex['sev']) < 4: ex['sev'].append((r, c, d, hit, on))
print('cells', {str(k): v for k, v in K.items()}); print('switch groups', dict(tot), {str(k): v for k, v in shared.items()})
for k, v in ex.items(): print(k, len(v)); [print('   ', str(z)[:420]) for z in v[:6]]