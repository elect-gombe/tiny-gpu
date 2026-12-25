"""The synthesized netlist (Gowin's .vg) flattened, and Gowin's placement table (.db) for it.

read_netlist(PATH) gives cells, nets and modules:
  cells  list of (kind number of Gowin's table, type, path of the module, name)
  nets   name -> list of (cell, pin)
  mods   module -> (ports, instances, wires, names of the 32-bit block RAMs)
  INVP   (cell, pin) that are read inverted
  KON    (cell, pin) -> 0 or 1 for pins on a constant; only with number_pins

number_pins  pins of a bus get their number (DI3 and not DI), and the constants are noted
as_gowin     True: the cells as Gowin's own placement table has them: 32-bit block RAMs in two
             halves, inverters taken into the pins they feed.
             False: the reader of ../export.py, whose cell numbers the files of the slot programs
             (slotcst.py, slots.py, slotcheck.py) count with
"""

import collections
import re
import struct
from types import SimpleNamespace

KINDS = {
    'LUT1': 21,
    'LUT2': 22,
    'LUT3': 23,
    'LUT4': 24,
    'MUX2_LUT5': 33,
    'MUX2_LUT6': 34,
    'MUX2_LUT7': 35,
    'MUX2_LUT8': 36,
    'DFFRE': 64,
    'DFFSE': 68,
    'ALU': 106,
    'RAM16SDP4': 97,
    'RAM16SDP2': 96,
    'RAM16SDP1': 95,
    'RAM16S4': 94,
    'DPB': 201,
    'SDPB': 199,
    'SDPX9B': 200,
    'MULTALU27X18': 185,
    'MULT27X36': 188,
    'MULT12X12': 187,
    'IBUF': 115,
    'OBUF': 116,
    'PLL': 213,
}
OUTP = set('F O Q SUM COUT DO DOA DOB DOUT CASO SO CLKOUT0 CLKOUT1 LOCK'.split())
PIN = re.compile(r'\.(\\?\S+?)\s*\(((?:[^()]|\([^()]*\))*)\)')
MODULE = re.compile(r'^module\s+(\S+)\s*\((.*?)^endmodule', re.S | re.M)


def full_name(cell):
    """the name of a cell as Gowin's reports and constraints write it"""
    return (cell[2] + '/' + cell[3]).replace('\\', '').strip('/')


def base(pn):
    """pin name without its number"""
    return re.sub(r'\d+$', '', pn)


def parse(path):
    mods = {}
    for m in MODULE.finditer(open(path).read()):
        name, body = m.groups()
        ports = {}
        for q in re.finditer(
            r'^\s*(input|output|inout)\s*(?:\[(\d+):(\d+)\])?\s*([^;]+);', body, re.M
        ):
            for z in q[4].split(','):
                ports[z.strip()] = (
                    q[1],
                    int(q[2]) if q[2] else None,
                    int(q[3]) if q[3] else None,
                )
        inst = re.findall(
            r'^\s{2}(\\?[A-Za-z_]\S*)\s+(\\?\S+)\s*\(\s*\n(.*?)\n\);', body, re.S | re.M
        )
        wires = {}
        for q in re.finditer(r'^\s*wire\s*(?:\[(\d+):(\d+)\])\s*([^;]+);', body, re.M):
            for z in q[3].split(','):
                wires[z.strip()] = (int(q[1]), int(q[2]))
        w32 = set(re.findall(r'defparam\s+(\\?\S+)\s*\.BIT_WIDTH_[01]\s*=\s*32\s*;', body))
        mods[name] = (ports, inst, wires, w32)
    return mods


def bits(s, one_name=True):
    """the single nets of an expression, highest bit first

    one_name: '\\a[1] [2]' and bit 2 of '\\a[1] [7:0]' are one net"""
    s = s.strip()
    if s.startswith('{'):
        r = []
        for x in s[1:-1].split(','):
            r += bits(x, one_name)
        return r
    k = re.match(r'(.*)\[(\d+):(\d+)\]$', s, re.S)
    if k:
        a, b = int(k[2]), int(k[3])
        return [
            '%s[%d]' % (k[1].strip(), i)
            for i in (range(a, b - 1, -1) if a >= b else range(a, b + 1))
        ]
    if not s:
        return []
    return [re.sub(r'\s+(?=\[)', '', s) if one_name else s]


def split_wide_rams(mods):
    """a block RAM 32 bits wide becomes two of 16 bits with the same addresses, the upper half in a
    cell of its own (as Gowin does)"""
    for m, (d, inst, wires, w32) in list(mods.items()):
        if not w32:
            continue
        new = []
        add = []
        for ty, nm, con in inst:
            if ty != 'SDPB' or nm not in w32:
                new.append((ty, nm, con))
                continue
            half = ['', '']
            for pn, net in PIN.findall(con):
                if pn in ('DI', 'DO'):
                    b = bits(net)
                    if len(b) == 1 and b[0] not in ('GND', 'VCC'):
                        w = wires.get(b[0]) or d.get(b[0], (0, None, None))[1:]
                        if w and w[0] is not None:
                            b = ['%s[%d]' % (b[0], i) for i in range(w[0], w[1] - 1, -1)]
                    half[0] += '.%s({%s}),' % (pn, ','.join(b[-16:]))
                    half[1] += '.%s({%s}),' % (pn, ','.join(b[:-16])) if len(b) > 16 else ''
                else:
                    half[0] += '.%s(%s),' % (pn, net)
                    half[1] += '.%s(%s),' % (pn, net)
            new.append((ty, nm, half[0]))
            upper = ('\\' if nm[0] == '\\' else '') + 'gowin_add_SDPB_' + nm.lstrip('\\')
            add.append((ty, upper, half[1]))
        # before the next module inside, the order of Gowin's table
        last = max(j for j, q in enumerate(new) if q[0] == 'SDPB')
        sub = next((j for j in range(last, len(new)) if new[j][0] in mods), len(new))
        mods[m] = (d, new[:sub] + add + new[sub:], wires, w32)


def flatten(mods, top, number_pins, as_gowin):
    """cells and nets of the whole design, nets joined through the hierarchy from the top down"""
    cells = []
    nets = collections.defaultdict(list)
    KON = {}

    def go(m, path, pmap):
        ports, inst, wires = mods[m][:3]

        def res(n):
            n = n.strip()
            if n in ('GND', 'VCC'):
                return None
            return pmap.get(n) or path + '/' + n

        for ty, nm, con in inst:
            if ty in mods:
                pm = {}
                for pn, net in PIN.findall(con):
                    bs = bits(net, as_gowin)
                    dd = mods[ty][0].get(pn)
                    if dd and dd[1] is not None:
                        a, b = dd[1], dd[2]
                        ix = list(range(a, b - 1, -1)) if a >= b else list(range(a, b + 1))
                        if len(bs) == 1 and len(ix) > 1:
                            w = wires.get(bs[0]) or (ports.get(bs[0]) or (0, None, None))[1:]
                            if w and w[0] is not None:
                                up = w[0] >= w[1]
                                bs = [
                                    bs[0] + '[%d]' % i
                                    for i in (
                                        range(w[0], w[1] - 1, -1) if up else range(w[0], w[1] + 1)
                                    )
                                ]
                        for i, x in zip(ix, bs):
                            pm['%s[%d]' % (pn, i)] = res(x)
                    elif bs:
                        pm[pn] = res(bs[0])
                go(ty, path + '/' + nm, pm)
            elif ty in KINDS or ty == 'INV' and as_gowin:
                i = len(cells)
                cells.append((KINDS.get(ty, 0), ty, path, nm))
                for pn, net in PIN.findall(con):
                    bb = bits(net, as_gowin)
                    for k, x in enumerate(bb):
                        r = res(x)
                        q = pn + str(len(bb) - 1 - k) if number_pins and len(bb) > 1 else pn
                        if r:
                            nets[r].append((i, q))
                        elif number_pins:
                            KON[i, q] = int(x.strip() == 'VCC')

    go(top, '', {})
    return cells, nets, KON


def can_invert(t, pn):
    """can this pin of a cell of type t invert what it reads?"""
    b = base(pn)
    if t[:3] == 'DFF':
        return b in ('CE', 'RESET', 'SET', 'CLEAR', 'PRESET')
    if t in ('DPB', 'SDPB', 'SDPX9B'):
        return b in (
            *('CEA', 'CEB', 'OCE', 'OCEA', 'OCEB'),
            *('RESET', 'RESETA', 'RESETB', 'WREA', 'WREB'),
        )
    return t == 'ALU' and pn in ('I0', 'I1', 'I3') or t[:4] == 'MULT' and b in ('CE', 'RESET')


def take_in_inverters(cells, nets, KON):
    """INV cells are taken into the pin they feed where that can invert (enable, set/reset, controls
    of blocks, adder inputs) and become a LUT1 anywhere else. Gives cells, KON and the inverted
    pins.
    """
    INVP = set()
    invc = [i for i, c in enumerate(cells) if c[1] == 'INV']
    at = collections.defaultdict(dict)
    for n, ps in nets.items():
        for i, pn in ps:
            if cells[i][1] == 'INV':
                at[i][pn] = n
    gone = set()
    for i in invc:
        a, b = at[i].get('I'), at[i].get('O')
        sk = [q for q in nets.get(b, []) if q[0] != i] if b else []
        if a and all(can_invert(cells[j][1], pn) for j, pn in sk):
            gone.add(i)
            nets[a] = [q for q in nets[a] if q[0] != i] + sk
            INVP ^= set(sk)
            nets.pop(b, None)
        else:
            cells[i] = (KINDS['LUT1'], 'LUT1') + cells[i][2:]
            for n, x, y in ((a, 'I', 'I0'), (b, 'O', 'F')):
                if n:
                    nets[n] = [(j, y if j == i else pn) for j, pn in nets[n]]
    if gone:
        nw = {}  # old number -> new number
        for i in range(len(cells)):
            if i not in gone:
                nw[i] = len(nw)
        cells = [c for i, c in enumerate(cells) if i not in gone]
        INVP = {(nw[i], pn) for i, pn in INVP}
        KON = {(nw[i], pn): v for (i, pn), v in KON.items() if i in nw}
        for n in list(nets):
            nets[n] = [(nw[i], pn) for i, pn in nets[n]]
    return cells, KON, INVP


def read_netlist(path, top='top_x138', number_pins=False, as_gowin=True):
    mods = parse(path)
    if as_gowin:
        split_wide_rams(mods)
    cells, nets, KON = flatten(mods, top, number_pins, as_gowin)
    INVP = set()
    if as_gowin:
        cells, KON, INVP = take_in_inverters(cells, nets, KON)
    return SimpleNamespace(cells=cells, nets=nets, mods=mods, KON=KON, INVP=INVP)


def read_places(path, cells, as_gowin=True):
    """(row, column, slot) of every cell from Gowin's .db, None where there is none.

    20 bytes a cell from byte 24 on: kind, row, column, slot ..; the netlist's order, with a few
    cells of the tool's own between. as_gowin=False: without the last cell, as ../export.py reads
    it"""
    pos = [None] * len(cells)
    b = open(path, 'rb').read()
    m = struct.unpack('<I', b[:4])[0]
    R = [
        struct.unpack('<HHHHIII', b[4 + 20 * i : 24 + 20 * i])
        for i in range(1, m + 1 if as_gowin else m)
        if 24 + 20 * i <= len(b)
    ]
    a = [c[0] for c in cells]
    seq = [r[0] for r in R]
    i = j = 0
    while i < len(a) and j < len(seq):
        if a[i] == seq[j] and (a[i : i + 12] == seq[j : j + 12] or len(a) - i < 12):
            pos[i] = R[j][1:4]
            i += 1
            j += 1
            continue
        best = next(  # the fewest cells to pass over, here and there, until twelve fit again
            (
                (d, s - d)
                for s in range(1, 60)
                for d in range(s + 1)
                if a[i + d : i + d + 12] == seq[j + s - d : j + s - d + 12]
            ),
            None,
        )
        if not best:
            i += 1
            j += 1
            continue
        for k in range(min(best)):
            if a[i + k] == seq[j + k]:
                pos[i + k] = R[j + k][1:4]
        i += best[0]
        j += best[1]
    return pos


def instances(path):
    """module -> list of (type, name) of everything in it"""
    return {
        m[1]: re.findall(r'^\s*(\S+)\s+(\\\S+|\w+)\s*\(\s*(?:\n|\.)', m[2], re.M)
        for m in MODULE.finditer(open(path).read())
    }


def verilog_int(v):
    """value of a Verilog number: 4'b0101, 16'hCAFE or 12"""
    return (
        int(v.split("'h")[-1], 16)
        if "'h" in v
        else int(v.split("'b")[-1], 2)
        if "'b" in v
        else int(v)
    )
