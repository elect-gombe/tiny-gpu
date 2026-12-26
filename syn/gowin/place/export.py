"""export.py PNRDIR OUT [WEIGHTS]: a placed build of Gowin's (prj.vo: the flat netlist, prj.db: the places, prj.tr: the paths) for anneal.cpp: OUT, OUT.names.
The synthesis result itself (.vg) is encrypted in the Education edition; prj.vo has the same cells under the same names."""
import collections, re, struct, sys
D, OUT = sys.argv[1:3]
CODE = {'LUT1': 21, 'LUT2': 22, 'LUT3': 23, 'LUT4': 24, 'MUX2_LUT5': 33, 'MUX2_LUT6': 34, 'MUX2_LUT7': 35, 'MUX2_LUT8': 36, 'MULTADDALU18X18': 42, 'MULT18X18': 43, 'PADD18': 47,
        'DFF': 50, 'DFFE': 56, 'DFFP': 58, 'DFFR': 62, 'DFFRE': 64, 'DFFS': 66, 'DFFSE': 68, 'RAM16S4': 94, 'RAM16SDP4': 97, 'ALU': 106, 'SDPB': 199, 'SDPX9B': 200, 'DPB': 201,
        'IBUF': 115, 'OBUF': 116, 'IOBUF': 120, 'rPLL': 197, 'OSER10': 155, 'TLVDS_OBUF': 122, 'CLKDIV': 101}
KIND = lambda t: 0 if t[:3] == 'LUT' else 1 if t[:3] == 'DFF' else 2 if t == 'ALU' else 3 if t[:3] == 'RAM' else 4 if t in ('SDPB', 'SDPX9B', 'DPB') else 5 if t == 'MULT18X18' else 6 if t == 'MULTADDALU18X18' else 7 if t[:4] == 'MUX2' else 8
OUTP = {'F', 'O', 'Q', 'SUM', 'COUT', 'DO', 'DOA', 'DOB', 'DOUT', 'CASO', 'SO', 'SOA', 'SOB', 'CLKOUT'}
t = open(D + '/prj.vo').read()
cells = []; nets = collections.defaultdict(list)
def bits(s):
    s = s.strip()
    if s.startswith('{'):
        return [b for x in s[1:-1].split(',') for b in bits(x)]
    m = re.match(r'(.*)\[(\d+):(\d+)\]$', s, re.S)
    if m:
        a, b = int(m[2]), int(m[3]); return ['%s[%d]' % (m[1].strip(), i) for i in range(a, b - 1, -1)]
    return [] if s in ('GND', 'VCC', '') else [re.sub(r'\s+', '', s)]
W = {re.sub(r'\s', '', n): (int(a), int(b)) for a, b, ns in re.findall(r'^wire \[(\d+):(\d+)\] ([^;]+);', t, re.M) for n in ns.split(',')}
for ty, nm, con in re.findall(r'^([A-Za-z_]\w*)\s+(\\\S+ |\w+)\s*\(\s*\n(.*?)\n?\);', t, re.S | re.M):
    if ty not in CODE and ty != 'INV': continue
    i = len(cells); cells.append((ty, nm.strip().lstrip('\\')))
    for pn, net in re.findall(r'\.(\w+)\(((?:[^()]|\([^()]*\))*)\)', con):
        for b in bits(net):
            for x in (['%s[%d]' % (b, j) for j in range(W[b][1], W[b][0] + 1)] if b in W else [b]):
                nets[x].append((i, pn))
b = open(D + '/prj.db', 'rb').read(); m = struct.unpack('<I', b[:4])[0]
R = collections.defaultdict(list)
for i in range(1, m + 1):
    if 24 + 20 * i <= len(b):
        r = struct.unpack('<HHHHIII', b[4 + 20 * i:24 + 20 * i]); R[r[0]].append(r[1:4])
C = collections.defaultdict(list)
for i, (ty, nm) in enumerate(cells):
    if ty != 'INV': C[CODE[ty]].append(i)
pos = [None] * len(cells)
for k, v in sorted(C.items()):
    if len(R[k]) != len(v): print('type', k, cells[v[0]][0], len(v), 'cells,', len(R[k]), 'places')
tr = {}                                 # places named in the timing report: where the tool added a cell of its own the order slips by one
for l in open(D + '/prj.tr'):
    q = re.search(r'\sR(\d+)C(\d+)\[\d\]\[[AB]\]\s+(\S+)/[^/\s]+\s*$', l)
    if q: tr[q[3]] = (int(q[1]), int(q[2]))
for k, v in C.items():
    r = R[k]
    for _ in range(max(0, len(r) - len(v))):
        good = lambda d: sum(tr.get(cells[i][1]) == (r[:d] + r[d + 1:])[j][:2] for j, i in enumerate(v) if cells[i][1] in tr)
        d = max(range(0, len(r), max(1, len(r) // 200)), key=good); r = r[:d] + r[d + 1:]
    for i, p in zip(v, r): pos[i] = p
bad = [n for i, (ty, n) in enumerate(cells) if n in tr and pos[i] and pos[i][:2] != tr[n]]
nb = collections.defaultdict(set)
for ps in nets.values():
    if len(ps) <= 40:
        for i, _ in ps:
            if pos[i] is None: nb[i] |= {j for j, _ in ps if pos[j]}
for i, js in nb.items():
    if js: a = sorted(pos[j][0] for j in js); c = sorted(pos[j][1] for j in js); pos[i] = (a[len(a) // 2], c[len(c) // 2], 0)
# nets on the reported setup paths count more: the closer to failing the more
wt = collections.Counter(); T = open(D + '/prj.tr').read(); T = T[T.rindex('3.3.1 Setup Analysis Report'):]; T = T[:T.index('3.3.2 Hold Analysis Report')]
drive = {}
for n, ps in nets.items():
    for i, pn in ps:
        if pn in OUTP: drive.setdefault((cells[i][1], pn), n)
hot = collections.Counter()
for p in re.split(r'\n\s*Path\d+\s*\n', T)[1:]:
    s = float(re.search(r'Slack\s*: (\S+)', p)[1]); a = p[p.index('Data Arrival Path'):p.index('Data Required Path')]
    for n, pn in re.findall(r'\s(\S+)/([^/\s]+)\s*$', a, re.M):
        pn = re.sub(r'\[\d+\]', '', pn)
        if (n, pn) in drive: hot[drive[(n, pn)]] = max(hot[drive[(n, pn)]], 1 + max(0, 1.5 - s))
o = open(OUT, 'w')
for i, (ty, n) in enumerate(cells):
    k = 0 if ty == 'INV' else KIND(ty); p = pos[i] or (28, 28, 0)
    o.write('c %d %d %d %d\n' % (9 if ty == 'INV' else k, *p))
cnt = 0
for n, ps in nets.items():
    s = sorted(set(i for i, _ in ps))
    if 2 <= len(s) <= 300 and not re.match(r'(clk|sclk)', n): o.write('n %.2f %d %s\n' % (hot.get(n, 1), len(s), ' '.join(map(str, s)))); cnt += 1
drv = {n: i for n, ps in nets.items() for i, pn in ps if pn in ('O', 'F')}
cin = {i: n for n, ps in nets.items() for i, pn in ps if pn == 'CIN' and cells[i][0] == 'ALU'}; cout = {n: i for n, ps in nets.items() for i, pn in ps if pn == 'COUT'}
prev = {i: cout[n] for i, n in cin.items() if n in cout}; nxt = {p: i for i, p in prev.items()}; ng = 0
for i, x in enumerate(cells):
    if x[0] == 'ALU' and i not in prev:
        q = [i]
        while q[-1] in nxt: q.append(nxt[q[-1]])
        if len(q) > 1:
            r0, c0, s0 = pos[q[0]]          # the chain keeps its first slot
            o.write('g %d %s\n' % (len(q), ' '.join('%d %d' % (c, (k + s0) // 6) for k, c in enumerate(q)))); ng += 1
top = set(); inp = collections.defaultdict(list)
for n, ps in nets.items():
    for i, pn in ps:
        if cells[i][0][:4] == 'MUX2' and pn in ('I0', 'I1'): inp[i].append(n)
def tree(i, out):
    if i in top: return
    top.add(i); out.append(i)
    if cells[i][0][:4] == 'MUX2':
        for n in inp[i]:
            if n in drv and cells[drv[n]][0][:3] in ('MUX', 'LUT'): tree(drv[n], out)
for i in sorted((i for i, x in enumerate(cells) if x[0][:4] == 'MUX2'), key=lambda i: cells[i][0], reverse=True):
    if i not in top:
        out = []; tree(i, out)
        if len(out) > 1: o.write('g %d %s\n' % (len(out), ' '.join('%d 0' % c for c in out))); ng += 1
o.close()
with open(OUT + '.names', 'w') as f: f.writelines('%s %s\n' % x for x in cells)
print(len(cells), 'cells,', cnt, 'nets,', ng, 'groups,', len(hot), 'nets on reported paths; places that differ from the report:', len(bad))
