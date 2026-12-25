# letters.py OUT DESIGN.pickle NETLIST.vg TR.pickle [ROUTE NAMES] : which physical input every logic
# pin sits on, and what the netlist says about the cells
import sys, os, pickle, re, collections

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import circuit
from circuit import INVP, KON, PF, root, used
from design import cells, glob0, inpins, pos, typ
from setup_model import cc, drvr, isout, pin, wire

OUTF = sys.argv[1]
circuit.load(sys.argv[2:], sdf=os.environ.get('SDF'))
# (cell, pin) -> letter or wire
LET = {}
for i, v in used.items():
    for w, p in v:
        LET[i, p] = w
for i, ps in pin.items():
    if typ(i)[:3] == 'DFF' and 'D' in ps:
        LET[i, 'D'] = (cc.get((i, 'D')) or (0, 0, None))[2]
lone = collections.Counter()
PADP = {}
# inputs that come from a pad or the PLL: the one input wire whose source is not one of ours
for i, ps in pin.items():
    t = typ(i)
    if t[:3] in ('LUT', 'ALU', 'DFF'):
        for p, n in ps.items():
            if isout(p) or p == 'CLK' or n not in drvr or typ(drvr[n][0]) not in ('IBUF', 'PLL'):
                continue
            c = [
                q[2]
                for q in inpins(i, p)
                if (
                    lambda r: (
                        r is not None
                        and r != glob0(*q)
                        and r not in root
                        and not r.endswith(('VCC', 'VSS'))
                    )
                )(wire(glob0(*q))[0])
            ]
            # a pad's wire starts in an edge tile
            if typ(drvr[n][0]) == 'IBUF':
                c = [
                    z
                    for z, q in ((z, wire(glob0(*q))[0]) for q in inpins(i, p) for z in (q[2],))
                    if z in c and re.match(r'R(1|109)C\d+_|R\d+C(1|182)_', q)
                ]
            lone[t[:3], p, len(c)] += 1
            PADP[i, p] = c
            if t[:3] == 'DFF' and p == 'D':
                LET.pop((i, p), None)
                LET.update({(i, p): c[0]} if len(c) == 1 else {})
print('letters', len(LET), 'pins fed by a pad or the PLL', dict(lone))
pickle.dump(
    dict(
        LET=LET,
        PADP=PADP,
        KON=KON,
        INVP=set(INVP),
        PF={
            i: {k: v for k, v in (PF.get(c[2] + '/' + c[3]) or {}).items() if k[:8] != 'INIT_RAM'}
            for i, c in enumerate(cells)
        },
        cells=cells,
        pos=pos,
        pin={i: dict(v) for i, v in pin.items()},
        drvr=dict(drvr),
    ),
    open(OUTF, 'wb'),
)
