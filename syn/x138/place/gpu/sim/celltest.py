# celltest.py FILE.sim NETLIST.vg : our cell models against Gowin's own (prim_sim.v, run with
# iverilog): one cell of every kind and setting used in the design, random inputs
import sys, os, re, pickle, collections, random, subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from netlist import instances

F, VG = sys.argv[1:3]
ORD, OUTS, KON, cells = pickle.load(open(F + '.ord', 'rb'))
SIM = open(os.path.expanduser('~/oss/sim/prim_sim.v')).read()
random.seed(5)
raw = {}
for m in re.finditer(r'^module\s+(\S+)\s*\((.*?)^endmodule', open(VG).read(), re.S | re.M):
    d = raw[m[1]] = collections.defaultdict(list)
    for q in re.finditer(r'defparam\s+(\\?\S+)\s*\.(\w+)\s*=\s*([^;]+);', m[2]):
        d[q[1]].append((q[2], q[3].strip()))
mods = instances(VG)
P = {}


def walk(m, path):
    for ty, n in mods[m]:
        if ty in mods:
            walk(ty, path + '/' + n)
        elif ty not in ('module', 'input', 'output', 'wire', 'assign', 'defparam'):
            P[path + '/' + n] = raw[m].get(n, [])


walk('top_x138', '')
rep = {}
seen = collections.Counter()
for i, c in enumerate(cells):
    if c[1] in ('IBUF', 'OBUF', 'PLL') or i not in ORD or 'gowin_add' in c[3]:
        continue
    pr = P.get(c[2] + '/' + c[3])
    if pr is None:
        seen['no parameters found'] += 1
        continue
    if any(k.startswith('BIT_WIDTH') and v == '32' for k, v in pr):
        continue
    key = (
        c[1],
        tuple(
            sorted(
                (k, v)
                for k, v in pr
                if not k.startswith('INIT_RAM') and not (k[:4] == 'INIT' and c[1][:5] == 'RAM16')
            )
        ),
        any(k.startswith('INIT_RAM') for k, v in pr),
    )
    if c[1][:3] == 'LUT':
        if seen[c[1]] >= 12:
            continue
    if key in rep:
        continue
    seen[c[1]] += 1
    rep[key] = i
print('kinds and settings tested:', dict(seen))
tb = ['`timescale 1ns/1ps', "module tb; GSR GSR(.GSRI(1'b1)); reg clk = 0; integer n;"]
N = 400
run = []
for z, (key, i) in enumerate(rep.items()):
    t = cells[i][1]
    m = re.search(r'^module\s+' + t + r'\s*\((.*?)\);(.*?)^endmodule', SIM, re.S | re.M)
    w = {}
    dr = {}
    pr = dict(P[cells[i][2] + '/' + cells[i][3]])
    for q in re.finditer(r'^\s*(input|output)\s*(\[(\d+):0\])?\s*([^;]+);', m[2], re.M):
        for x in q[4].split(','):
            w[x.strip()] = int(q[3]) + 1 if q[3] else 1
            dr[x.strip()] = q[1]
    names = list(dict.fromkeys(ORD[i]))
    bs = [int(re.sub(r".*'b", '', pr.get(f'BLK_SEL_{k}', "3'b000")), 2) for k in (0, 1)]
    ix = {p: k for k, p in enumerate(names)}
    con = []
    dead = set(names)
    clk = [p for p in w if p.startswith('CLK')]
    for p in w:
        if p in clk:
            con.append(f'.{p}({"{" + str(w[p]) + "{clk}}"})')
            continue
        if dr[p] == 'output':
            con.append(f'.{"O" if t == "LUT1" and not pr else p}(o{z}_{p})')
            tb.append(f'wire [{w[p] - 1}:0] o{z}_{p};')
            continue
        b = []
        for k in range(w[p]):
            q = p + (str(k) if w[p] > 1 else '')
            if q in ix:
                b.append(f'p{z}[{ix[q]}]')
                dead.discard(q)
            else:
                b.append("1'b%d" % KON.get((i, q), KON.get((i, p), 0)))
        con.append(
            f'.{"I" if t == "LUT1" and not pr and p == "I0" else p}({{'
            + ','.join(reversed(b))
            + '})'
        )
    tb.append(f'reg [{len(names) - 1}:0] p{z};')
    tb.append(
        ('INV' if t == 'LUT1' and not pr else t)
        + ' '
        + ('#(' + ', '.join(f'.{k}({v})' for k, v in pr.items()) + ') ' if pr else '')
        + f'u{z} ('
        + ', '.join(con)
        + ');'
    )
    st = []
    for p, k in ix.items():
        if p in dead:
            st.append(f'p{z}[{k}] = {KON.get((i, p), 0)};')
            continue
        if (i, p) in KON and not re.match(r'(ADA|ADB)[01]$', p) and t[:4] != 'MULT':
            st.append(f'p{z}[{k}] = {KON[i, p]};')
            continue
        a = re.match(r'AD([AB])(\d+)$', p)
        e = '$random & 1'
        if a and int(a[2]) > 5:
            e = f'n < {N // 2} ? $random & 1 : 0'
        elif re.match(r'BLKSEL', p):
            e = f'($random & 7) ? {bs[p[6] == "B"] >> int(p[7]) & 1} : $random & 1'
        elif re.match(r'(CE|OCE)', p):
            e = '($random & 3) != 0'
        elif re.match(r'(RESET|SET)', p):
            e = '($random & 15) == 0'
        # two writes to one place at once: no defined result
        elif p == 'WREB' and 'WREA' in ix:
            e = f'p{z}[{ix["WREA"]}] ? 0 : $random & 1'
        st.append(f'p{z}[{k}] = {e};')
    outs = []
    for o in OUTS[i]:
        q = re.match(r'([A-Z]+?)(\d*)$', o)
        q = q and q.groups()
        outs.append(
            f'o{z}_{o}'
            if o in w
            else f'o{z}_{q[0]}[{q[1]}]'
            if q and q[0] in w and q[1]
            else "1'bz"
        )
    d = (
        f'$display("V {i} %b %b", {{'
        + ','.join(f'p{z}[{ix[p]}]' for p in ORD[i])
        + '}, {'
        + ','.join(outs)
        + '});'
    )
    run.append(
        f'for (n = 0; n < {N}; n = n + 1) begin '
        + ' '.join(st)
        + f' #50 {d} clk = 1; #50 {d} clk = 0; #50; end $display("E");'
    )
tb.append('initial begin #10; ' + '\n'.join(run) + ' $finish; end endmodule')
W = os.path.expanduser('~/oss/gs/')
open(W + 'ct.v', 'w').write('\n'.join(tb))
B = os.path.expanduser('~/oss/oss-cad-suite/bin/')
need = {cells[i][1] for i in rep.values()} | {'INV', 'GSR', 'MUX2', 'MUX4', 'MUX8', 'MUX16'}
lib = [
    m[0] for m in re.finditer(r'^module\s+(\w+).*?^endmodule', SIM, re.S | re.M) if m[1] in need
] + re.findall(r'^primitive.*?^endprimitive', SIM, re.S | re.M)
open(W + 'cl.v', 'w').write('`timescale 1ns/1ps\n' + '\n'.join(lib))
os.environ['PATH'] = B + ':' + os.environ['PATH']
r = subprocess.run(
    [B + 'iverilog', '-g2012', '-s', 'tb', '-o', W + 'ct.vvp', W + 'ct.v', W + 'cl.v'],
    capture_output=True,
    text=True,
)
print(r.stderr[:1500])
r = subprocess.run([B + 'vvp', W + 'ct.vvp'], capture_output=True, text=True)
open(F + '.vec', 'w').write(r.stdout)
print('vectors', r.stdout.count('\nV'), r.stderr[:500])
