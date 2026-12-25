# fswrite.py GOWIN.fs PRE.pickle NETS ROUTE GRAPH.names OUR.let GOWIN.let OUT.fs : a bitstream with
# OUR wiring.
# From Gowin's file come the settings of the blocks, the clock network, the pads, the PLL and the
# constants; every signal switch and every logic table is written here.
# LUTs and registers may sit elsewhere than in Gowin's placement (OUR.let and GOWIN.let hold the two
# placements): their old slots are emptied as Gowin leaves an empty slot, and the register bits of
# the half cells are written by the rule in fsreg.py
import sys, os, pickle, collections

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import numpy as np
from chip import C, H, Wires, all_switch_bits, db, switch_bits
from logic import Letters
from paths import FS
from apycula import attrids
from fsrw import Fs

GF, PF_, NF, RF, GN, OL, GL, OUT = sys.argv[1:9]
# wire names, and the local names of a wire in a tile
wires = Wires(open(GN).read().split())
name, local = wires.name, wires.local
P = pickle.load(open(PF_, 'rb'))
drv, up, src = P['drv'], P['up'], P['src']
f = Fs(GF)
G = f.grid()
G0 = G.copy()
K = collections.Counter()
# four lines of ones follow the last tile
Y = np.cumsum([0] + [db[r, 0].height for r in range(H)])
X = [np.cumsum([0] + [db[r, c].width for c in range(C)]) for r in range(H)]
assert Y[-1] <= G.shape[0] and G[Y[-1] :].all() and all(x[-1] == G.shape[1] for x in X)
hold = {(drv[d][0], drv[d][1], drv[d][3]) for d in P['hold']}
old = {(a, b, d): s for (a, b, s, d) in drv.values()}
rm = {}


def root(d):
    st = []
    while d not in rm:
        st.append(d)
        if d not in up:
            rm[d] = d
            break
        d = up[d]
    for z in st:
        rm[z] = rm[d]
    return rm[d]


group = {}


# every bit that belongs to the switches of wire d
def U(r, c, d):
    t = db[r, c]
    k = (t.ttyp, d)
    if k not in group:
        group[k] = all_switch_bits(t, d)
    return group[k]


def put(r, c, S, v):
    for y, x in S:
        G[Y[r] + y, X[r][c] + x] = v


# ---- cells that moved
import fsreg

LO, LG = pickle.load(open(OL, 'rb')), pickle.load(open(GL, 'rb'))
assert [c[1:] for c in LO['cells']] == [c[1:] for c in LG['cells']], 'two different netlists'
MV = sorted(fsreg.changes(LO['cells'], LG['pos'], LO['pos']))
MVS = set(MV)
RN, RG = (
    fsreg.Rule(LO['cells'], p, LO['pin'], LO['KON'], LO['INVP']) for p in (LO['pos'], LG['pos'])
)


def kt(r, c, s, A):
    return {LO['cells'][i][1][:3] for i in A.at.get((r, c, s), ())}


for r, c, s in MV:
    assert 'LUT0' in db[r, c].bels, ('no logic tile', r + 1, c + 1)
    a, b = kt(r, c, s, RG), kt(r, c, s, RN)
    assert (a | b) <= {'LUT', 'DFF', 'MUX'} and ('MUX' in a) == ('MUX' in b), (
        (
            'RULE FOR THE ROUTER: only LUTs and registers may move, and none into or out of a slot'
            ' of an adder or a small memory'
        ),
        r + 1,
        c + 1,
        s,
        a,
        b,
    )
    assert not ((r, c) in RN.ram and s < 6), (
        'RULE FOR THE ROUTER: slots 0-5 of a tile with a small memory must stay as they are',
        r + 1,
        c + 1,
        s,
    )
emptied = []
for r, c, gq in sorted({(r, c, min(s // 2, 2)) for r, c, s in MV}):

    def ctl(R_, i):
        return tuple(
            fsreg.value(i, p, LO['pin'], LO['KON'], LO['INVP'])
            for p in (('CLK',), ('CE',), ('SET', 'RESET'))
        )

    a, b = {ctl(RG, i) for i in RG.group(r, c, gq)}, {ctl(RN, i) for i in RN.group(r, c, gq)}
    assert b <= a, (
        (
            'RULE FOR THE ROUTER: a register may only go to a group (slots 0-1, 2-3, 4-7) that'
            " holds one with the same clock, enable and set/reset in Gowin's placement"
        ),
        r + 1,
        c + 1,
        gq,
    )
    if a and not b:
        emptied.append((r, c, gq))
# pins that held something for the old cells only
free = (
    {(r, c, q + str(s)) for r, c, s in MV for q in ('A', 'B', 'C', 'D')}
    | {(r, c, f'SEL{s}') for r, c, s in MV if 'MUX' not in kt(r, c, s, RN)}
    | {(r, c, f'{w}{gq}') for r, c, gq in emptied for w in ('CLK', 'CE', 'LSR')}
)
# but an adder beside the slot may use its inputs for the carry
for r, c, s in MV:
    if (
        any('ALU' in kt(r, c, z, RG) for z in (s - 1, s + 1))
        or s in (0, 5)
        and any('ALU' in kt(r, z, 5 - s, RG) for z in (c - 1, c + 1))
    ):
        q = [d for d in ('A', 'B', 'C', 'D') if (r, c, d + str(s)) in hold]
        if q:
            K['inputs beside an adder that must stay'] += len(q)
            free -= {(r, c, d + str(s)) for d in q}
K['cells moved'] = sum(tuple(a) != tuple(b) for a, b in zip(LO['pos'], LG['pos']) if a and b)
K['slots with other cells'] = len(MV)
K['register groups emptied'] = len(emptied)
K['held pins set free'] = len(hold & free)
hold -= free
# an idle wire goes on a constant only where a Gowin file shows that very setting, else on its
# default, as Gowin leaves many
PARK = pickle.load(open(FS + 'voc.pickle.park', 'rb'))
new = {}
for l in open(RF):
    for e in l.split()[2:]:
        x, y = map(int, e.split('>'))
        r, c, w = name(y)
        z = [q for q in local(r, c).get(name(x), ()) if q in db[r, c].pips.get(w, {})]
        assert z, ('no such switch', name(x), name(y))
        assert (r, c, w) not in new, 'wire driven twice'
        assert (r, c, w) not in hold, ('a wire that must stay', r, c, w)
        new[r, c, w] = z[0]
gone = {
    k
    for d, k in ((d, (a, b, w)) for d, (a, b, s, w) in drv.items())
    if root(d) in src and k not in hold and k[2] in db[k[0], k[1]].pips
}
# nothing set at all, as in every empty slot and idle group of Gowin's
for r, c, d in free - set(new):
    if d in db[r, c].pips:
        K['old settings of moved cells taken away'] += int(
            any(G[Y[r] + y, X[r][c] + x] for y, x in U(r, c, d))
        )
        put(r, c, U(r, c, d), 0)
for k in (gone - free) | set(new):
    r, c, d = k
    put(r, c, U(r, c, d), 0)
    s = new.get(k)
    if s is None:
        s = next(
            (
                v
                for v in ('VCC', 'VSS')
                if v in db[r, c].pips[d] and PARK.get((db[r, c].ttyp, d), {}).get(v)
            ),
            None,
        )
        K['freed wires put on a constant' if s else 'freed wires left on their default'] += 1
        if s is None:
            continue
    else:
        K['our switches'] += 1
        K["of these the same as in Gowin's file"] += old.get(k) == s
    put(r, c, switch_bits(db[r, c], d, s), 1)
# ---- logic tables, by the inputs our wiring uses
L = Letters(OL)
cells, pos, pin, drvr, LET, KON = L.cells, L.pos, L.pin, L.drvr, L.LET, L.KON
GLT = pickle.load(open(GL, 'rb'))['LET']
ex = collections.defaultdict(list)


def settable(r, c, s, v):
    for k, b in db[r, c].bels[f'LUT{s}'].flags.items():
        put(r, c, b, 0 if v >> k & 1 else 1)


def ext(i, p):
    # an input fed by a pad or the PLL: its wires stay as Gowin set them, so the cell's settings
    # must stay too
    return p in pin[i] and pin[i][p] in drvr and cells[drvr[pin[i][p]][0]][1] in ('IBUF', 'PLL')


SI = db.logicinfo['SLICE']


# the bits of "this register takes its data from SEL"
def sdbits(r, c, s):
    # of the two values in the table Gowin only ever sets '0', never 'SIG'
    t = db[r, c]
    tb = db.shortval[t.ttyp][f'CLS{s // 2}']
    a = attrids.cls_attrids[f'REG{s % 2}_SD']
    cd = [SI[a, attrids.cls_attrvals['0']]]
    return {tuple(b) for k, b2 in tb.items() if any(z in cd for z in k if z) for b in b2}, [
        k for k in tb if any(z in cd for z in k if z)
    ]


# every slot with other cells starts empty
for r, c, s in MV:
    # nothing there in the netlist, or a lone register: does Gowin use the table all the same?
    if not kt(r, c, s, RG) & {'LUT', 'MUX'}:
        t0 = sum(
            1 << k
            for k, b in db[r, c].bels[f'LUT{s}'].flags.items()
            if not all(G0[Y[r] + y, X[r][c] + x] for y, x in b)
        )
        f0 = RG.ff(r, c, s)
        assert (
            t0 == 0xFFFF
            or f0 is not None
            and (
                t0 in (0xFF00, 0xF0F0, 0xCCCC, 0xAAAA) or t0 == 0 and LO['KON'].get((f0, 'D')) == 0
            )
        ), (
            (
                'RULE FOR THE ROUTER: no cell into or out of a slot whose table Gowin uses without'
                ' a LUT of the netlist: the carry into or out of an adder, or a small memory'
            ),
            r + 1,
            c + 1,
            s,
            '%04x' % t0,
        )
    settable(r, c, s, 0xFFFF)
    put(r, c, sdbits(r, c, s)[0], 0)
for r, c, k in sorted({(r, c, s // 2) for r, c, s in MV}):
    ty = db[r, c].ttyp
    mode = [
        int(b is not None and all(G0[Y[r] + y, X[r][c] + x] for y, x in b))
        for b in fsreg.mbits(db, ty, k)
    ]
    was = tuple(int(all(G0[Y[r] + y, X[r][c] + x] for y, x in b)) for b in fsreg.rbits(db, ty, k))
    w0, w1 = RG.half(r, c, k, mode), RN.half(r, c, k, mode)
    assert w0 is not None and w1 is not None and was == w0, (
        'the rule for the register bits does not give what Gowin set here',
        r + 1,
        c + 1,
        k,
        was,
        w0,
    )
    K['half cells with other register bits'] += w1 != was
    for b, v in zip(fsreg.rbits(db, ty, k), w1):
        put(r, c, b, v)
at = collections.defaultdict(list)
for i, z in enumerate(pos):
    if z:
        at[tuple(z)].append(i)
for i, c in enumerate(cells):
    if c[1][:3] != 'LUT' or not pos[i]:
        continue
    if any(ext(i, f'I{z}') for z in range(int(c[1][3]))):
        K['TABLE WITH AN INPUT FROM A PAD, NOT WRITTEN'] += 1
        ex['nolet'].append((i, c, pos[i]))
        continue
    w = L.table(i)
    if w is None:
        K['LUT WITHOUT A LETTER'] += 1
        ex['nolet'].append((i, c, pos[i]))
        continue
    y, x, s = pos[i]
    settable(y - 1, x - 1, s, w)
    K['logic tables written'] += 1
shown = 0
for i, c in enumerate(cells):
    if c[1][:3] != 'DFF' or not pos[i]:
        continue
    y, x, s = pos[i]
    moved = (y - 1, x - 1, s) in MVS
    if ext(i, 'D'):
        assert not moved, (
            'RULE FOR THE ROUTER: a register or LUT fed by a pad or the PLL must stay',
            i,
            c,
        )
        K['registers fed by a pad, left as Gowin set them'] += 1
        continue
    # an empty table gives the constant, as in Gowin's files
    if (
        moved
        and (pin[i].get('D') is None or pin[i]['D'] not in drvr)
        and not any(cells[j][1][:3] in ('LUT', 'ALU') for j in at[y, x, s] if j != i)
    ):
        settable(y - 1, x - 1, s, 0xFFFF if KON[i, 'D'] else 0)
        K['moved registers with constant data'] += 1
        continue
    l = LET.get((i, 'D'))
    o = GLT.get((i, 'D'))
    if not l or l == '-':
        continue
    B, ks = sdbits(y - 1, x - 1, s)
    was = all(G0[Y[y - 1] + a, X[y - 1][x - 1] + b] for a, b in B)
    sel = l[:3] == 'SEL'
    if shown < 2:
        print('register from SEL: keys', ks, 'bits', B, 'slot', s)
        shown += 1
    if not moved and o not in (None, '-') and was != (o[:3] == 'SEL'):
        K['register: Gowin letter and bit disagree'] += 1
    K['registers fed over SEL' if sel else 'registers fed through their empty table'] += 1
    put(y - 1, x - 1, B, 1 if sel else 0)
    if not sel:
        if any(cells[j][1][:3] in ('LUT', 'ALU') for j in at[y, x, s] if j != i):
            K['REGISTER ON A TAKEN TABLE'] += 1
            continue
        q = 'ABCD'.index(l[0])
        settable(y - 1, x - 1, s, sum((a >> q & 1) << a for a in range(16)))
f.put(G)
u = f.write(OUT)
print({k: v for k, v in K.items()})
print(
    "bits that differ from Gowin's file",
    int((G != G0).sum()),
    'of',
    G.size,
    '| UserCode %04X' % u,
    ex.get('nolet', [])[:3],
)
