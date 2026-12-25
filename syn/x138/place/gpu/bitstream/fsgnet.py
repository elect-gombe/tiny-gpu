# fsgnet.py OUT DESIGN.pickle NETLIST.vg TR.pickle GOWIN.let.pads OUR.dump : the circuit for the
# simulator, as gnet.py makes it, but side B from the bitstream alone.
# Side A is the synthesized netlist; side B what fsdump.py read from the file: tables, register
# settings, and where every pin comes from
import sys, os, re, collections, pickle

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
import circuit, fsreg
from circuit import FILE, P1, SETS, TABLES, byo, extra, net
from design import cells, glob0, outw, pos, typ
from setup_model import drvr, pin

# ---- side B from the bitstream alone: the four inputs of every table, the table itself, the way a
# register takes its data
*ARGS, GLT, DMP = sys.argv[1:]
circuit.load(ARGS[1:], sdf=os.environ.get('SDF'))
DU = pickle.load(open(DMP, 'rb'))
TB, PIN_, SD_ = DU['T'], DU['PIN'], DU['SD']
PADW = pickle.load(open(GLT, 'rb'))
FN_ = collections.Counter()
FLO = int(os.environ.get('FLOAT', '0'))
whoB = {}
for (i, p), n in byo.items():
    if typ(i) in ('IBUF', 'PLL'):
        if n in PADW:
            whoB[PADW[n]] = net[n]
        continue
    if pos[i] and typ(i) != 'PLL':
        for q in outw(i, p):
            # the carry reaches the wiring only through an empty next slot
            if p != 'COUT':
                whoB[glob0(*q)] = net[n]
for (i, p), n in byo.items():
    # and only where the table of that slot is 0000, which is how the file marks it; a register may
    # sit after a carry that nobody reads
    if p == 'COUT' and pos[i]:
        y, x, s = pos[i]
        z = (y - 1, x - 1, s + 1) if s < 5 else (y - 1, x, 0)
        if TB.get(z) == 0:
            for q in outw(i, p):
                whoB.setdefault(glob0(*q), net[n])
# an input the table does not look at is left out: it cannot matter, and idle inputs close loops
# that are none
made = {}
TK = {}


def dep(v, j):
    return any((v >> a & 1) != (v >> (a ^ 1 << j) & 1) for a in range(16))


for i, q in enumerate(pos):
    if q and typ(i)[:3] in ('LUT', 'ALU', 'RAM', 'MUX'):
        TK[tuple(q)] = i


def srcB(w):
    """what a wire of the file carries: a net, a constant, or the output of a table no cell of the
    netlist owns"""
    if w == 'VCC':
        return 1
    if w == 'VSS':
        return 0
    if w in whoB:
        return whoB[w] * 2
    m = re.match(r'R(\d+)C(\d+)_(F|Q|OF)(\d)$', w or '')
    if m and m[3] == 'F' and (int(m[1]) - 1, int(m[2]) - 1, int(m[4])) in TB:
        return slotB(int(m[1]), int(m[2]), int(m[4]))
    FN_[
        'input on '
        + (
            'the output of an empty register or block'
            if m
            else 'nothing known: ' + re.sub(r'\d+', '#', str(w))
        )
    ] += 1
    return FLO


def slotB(y, x, s):
    if (y, x, s) in made:
        return made[y, x, s]
    v = TB[y - 1, x - 1, s]
    if v in (0, 65535):
        made[y, x, s] = v & 1
        return v & 1
    k = len(net) + 1 + len(extra)
    made[y, x, s] = k * 2
    extra.append(None)
    z = len(extra) - 1
    extra[z] = (
        v,
        k,
        [
            srcB(PIN_.get((y - 1, x - 1, q + str(s)))) if dep(v, j) else 0
            for j, q in enumerate('ABCD')
        ],
        (y, x, s),
    )
    return k * 2


for i, c in enumerate(cells):
    if not pos[i]:
        continue
    y, x, s = pos[i]
    t = c[1]
    if t[:3] == 'LUT':
        TABLES[i] = (
            TB[y - 1, x - 1, s],
            [
                srcB(PIN_[y - 1, x - 1, q + str(s)]) if dep(TB[y - 1, x - 1, s], j) else 0
                for j, q in enumerate('ABCD')
            ],
        )
    elif t[:3] == 'DFF':
        rb = DU['RB'][y - 1, x - 1, s // 2]
        g_ = min(s // 2, 2)
        SETS[i] = 1 - rb[s % 2]

        def ln_(w):
            return srcB(PIN_[y - 1, x - 1, f'{w}{g_}'])

        FILE[i, 'CE'] = ln_('CE') ^ rb[4]
        FILE[i, 'SET'] = FILE[i, 'RESET'] = ln_('LSR') ^ rb[3]
        if rb[2] or (y - 1, x - 1, f'CLK{g_}') not in DU['SETP']:
            FILE[i, 'CE'] = FILE[i, 'SET'] = FILE[i, 'RESET'] = 0
            FN_['REGISTER THAT NEVER LOADS (no clock switch or switched off)'] += 1
        if any((y - 1, x - 1, s, q) in SD_ for q in (15, 17)):
            FILE[i, 'D'] = srcB(PIN_[y - 1, x - 1, f'SEL{s}'])
            FN_['register over SEL'] += 1
        # the slot's output belongs to a cell that sits in another slot
        elif (y, x, s) not in TK and TB[y - 1, x - 1, s] == 0 and f'R{y}C{x}_F{s}' in whoB:
            FILE[i, 'D'] = whoB[f'R{y}C{x}_F{s}'] * 2
            FN_['register behind a small memory or a carry'] += 1
        elif (y, x, s) not in TK:
            FILE[i, 'D'] = slotB(y, x, s)
            FN_['register through its empty table'] += 1
        else:
            FN_['register behind the cell of its slot'] += 1
    # the input the adder's table reads for each pin, whatever hangs there
    elif t == 'ALU':
        m = fsreg.adder(P1(i) or {}, TB[y - 1, x - 1, s])
        if m is None:
            FN_['ADDER WITH A TABLE NOT KNOWN FOR ITS MODE'] += 1
        for p, q in (m or {}).items():
            if pin[i].get(p) in drvr:
                FILE[i, p] = srcB(PIN_[y - 1, x - 1, q + str(s)]) ^ (
                    p == 'I3' and fsreg.adderinv(P1(i) or {}, TB[y - 1, x - 1, s])
                )
    elif t == 'RAM16S4':
        for z in range(4):
            FILE[i, f'WAD{z}'] = srcB(PIN_[y - 1, x - 1, 'ABCD'[z] + '4'])
print('FROM THE FILE:', dict(FN_), '| tables no cell of the netlist owns', len(extra))
circuit.write(ARGS[0], two_tables=True)
