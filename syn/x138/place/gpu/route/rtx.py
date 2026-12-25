# rtx.py STATICDIR DESIGN.pickle NETLIST.vg NETS OUT.tim (Ubuntu-24.04) : what the router needs to
# know for its own timing: per connection of the timing graph
# (order of STATICDIR/names.pickle) either a fixed delay, or the net of NETS, the input wires that
# count and what is added. Rules: conn_wires of sta.py.
# Also once: rt/graph.org (the real wire behind every node of the graph) and rt/wires.txt (Gowin's
# wire delays)
import sys, os, pickle, re, time, collections

t0 = time.time()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/lib')
from chip import C, H, W
from delays import CX, RX, XF, XW, cls
from design import glob0, inpins, outw, pos, read_design, typ
from paths import GPU, RT
import movable, setup_model
from setup_model import conn_wires, drvr, pin

SD, DP, VG, NT, OUT = sys.argv[1:6]
NAMES = GPU + '/rt/graph.bin.names'
read_design(DP, RT + 't8g_tr.pickle', GPU + '/rt/empty.route', NAMES)
setup_model.load(VG)
import numpy as np

N_ = open(NAMES).read().split()[:W]
ixn = {n: k for k, n in enumerate(N_)}
if not os.path.exists(GPU + '/rt/graph.org'):
    a = np.zeros(H * C * W, 'i4')
    bad = collections.Counter()
    for r in range(H):
        for c in range(C):
            for k, w in enumerate(N_):
                g = glob0(r, c, w)
                m = re.match(r'R(\d+)C(\d+)_(.*)', g)
                q = ixn.get(m[3], ixn.get(m[3] + '0')) if m else None
                if q is None:
                    bad[w, m and m[3]] += 1
                    a[(r * C + c) * W + k] = -1
                    continue
                a[(r * C + c) * W + k] = ((int(m[1]) - 1) * C + int(m[2]) - 1) * W + q
    a.tofile(GPU + '/rt/graph.org')
    print(
        'real wires written; without one:',
        sum(bad.values()),
        bad.most_common(5),
        '| other than itself',
        int((a != np.arange(len(a))).sum()),
    )
    with open(GPU + '/rt/wires.txt', 'w') as f:
        for w in N_:
            f.write('C %s\n' % cls(w))
        for k, v in RX.items():
            f.write('R %d %d\n' % (k, v))
        for k, v in CX.items():
            f.write('K %d %d\n' % (k, v))
        for k, v in XW.items():
            f.write('W %s %r %r\n' % (k, float(v[2]), float(v[3])))
        for k, v in XF.items():
            f.write('F %s %r %r\n' % (k, float(v[2]), float(v[3])))
nd, cl_, ep = pickle.load(open(SD + '/names.pickle', 'rb'))
L_ = open(NT).read().split('\n')[1:]
bys = {}
pinof = []
org_ = np.fromfile(GPU + '/rt/graph.org', 'i4')
for l in L_:
    z = l.split()
    if not z:
        continue
    assert int(org_[int(z[0])]) not in bys, 'two nets on one source'
    bys[int(org_[int(z[0])])] = len(pinof)
    pinof.append({int(org_[int(q)]): int(q) for t in z[2:] for q in t.split('|')})


def no(q):
    r, c, w = q
    return int(org_[(r * C + c) * W + ixn[w]])


def LETT(w):
    return (
        'ABCD'.index(w[0])
        if w and w[0] in 'ABCD'
        else 4
        if w and w[:3] == 'SEL'
        else 5
        if w == '-'
        else 6
    )


net_, x_, y_, let_, co, cn, cl2 = [], [], [], [], [0], [], []
kinds = collections.Counter()
for i, p in cl_:
    n = pin[i][p]
    a, pa = drvr[n]
    ta, tb = typ(a), typ(i)
    r = None
    if pos[a] is not None and pos[i] is not None:
        ow = {no(q) for q in outw(a, pa) if q[2] in ixn}
        k = next((bys[q] for q in ow if q in bys), None)
        if k is not None:
            cand = inpins(i, p)
            add = 0.219 if pa == 'COUT' else 0.0
            if tb == 'ALU' and p == 'CIN':
                rr, c, s = pos[i][0] - 1, pos[i][1] - 1, pos[i][2]
                q = (rr, c, s - 1) if s else (rr, c - 1, 5)
                cand = [(rr, c, f'D{s}'), (q[0], q[1], f'B{q[2]}')]
                add += 0.49
            m = [(pinof[k][no(q)], LETT(q[2])) for q in cand if no(q) in pinof[k]]
            # the carry enters on B and D of the slot before; the adder's own D is another input
            if tb == 'ALU' and p == 'CIN' and any(l == 1 for _, l in m):
                m = [z for z in m if z[1] == 1]
            if m:
                r = (k, add, m)
    # with an empty routing: the fixed cases, else the estimate
    v = conn_wires(n, i, p)
    if v[2] == '-' or r is None:
        net_.append(-1)
        x_.append(v[0])
        y_.append(v[1])
        let_.append(LETT(v[2]))
        kinds[
            'fixed' if v[2] == '-' else 'estimated ' + ta + '>' + tb + '.' + re.sub(r'\d+$', '#', p)
        ] += 1
    else:
        net_.append(r[0])
        x_.append(r[1])
        y_.append(r[1])
        let_.append(6)
        for q, l in r[2]:
            cn.append(q)
            cl2.append(l)
        kinds['by the wires'] += 1
    co.append(len(cn))
P3 = np.array([p if p else (0, 0, 0) for p in pos], int)
with open(OUT, 'wb') as f:

    def w(a, t='i4'):
        return f.write(np.asarray(a).astype(t).tobytes())

    w([0x74696D31, len(pos), len(cl_), len(cn), len(pinof)])
    w(P3[:, 0])
    w(P3[:, 1])
    w(np.minimum(P3[:, 2], 7))
    w(net_)
    w(np.rint(np.array(x_) * (1 << 20)))
    w(np.rint(np.array(y_) * (1 << 20)))
    w(let_)
    w(co)
    w(cn)
    w(cl2)
print('connections', len(cl_), dict(kinds.most_common(8)), '| %.0f s' % (time.time() - t0))
movable.write_movable(OUT[:-4] + '.mv', L_, bys, len(pinof), no, ixn)
