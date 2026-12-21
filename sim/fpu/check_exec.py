#!/usr/bin/env python3
"""fp_exec (2 FP lanes x 4 threads) against the same exact reference as check.py."""
import os, random, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check as C
import frcp_model as R

def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    nfp = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    gap = 4 // nfp
    rng = random.Random(7)
    work = os.path.join(C.HERE, 'build_exec%d' % nfp)
    os.makedirs(work, exist_ok=True)
    insts = []
    for i in range(n):
        lanes = C.gen(4, [0, 1], rng, with_int=False)
        f = rng.choice([0, 1]); op = rng.choice([0xA, 0xB, 0xC, 0xD, 0xE]); sub = rng.choice([0, 1, 2, 3] if os.environ.get('RCP', '1') != '0' else [0, 1, 2])
        lanes = [(op, f, sub, C.rand_float(f, rng) if not (op == 0xE and sub == 0) else rng.getrandbits(16),
                  C.rand_float(f, rng)) for _ in range(4)]
        insts.append((op, f, sub, lanes))
    with open(os.path.join(work, 'vec.hex'), 'w') as fh:
        for op, f, sub, lanes in insts:
            fh.write('%01x%01x%01x' % (op, f, sub) + ''.join('%08x' % l[3] for l in lanes) + ''.join('%08x' % l[4] for l in lanes) + '\n')
    root = C.ROOT
    net = os.path.join(work, 'dut.v')
    rcp = os.environ.get('RCP', '1')
    cmd = ('read_slang -j 1 --top fp_exec -G NFP=%d -G RCP=%s %s/src/fpu32r.sv %s/src/frcp.sv %s/src/fp_exec.sv; '
           'hierarchy -top fp_exec; proc; flatten; opt_clean; write_verilog -noattr %s' % (nfp, rcp, root, root, root, net))
    subprocess.run(['yowasp-yosys', '-q', '-p', cmd], check=True)
    exe = os.path.join(work, 'sim')
    subprocess.run(['iverilog', '-g2005', '-o', exe, '-P', 'tb.N=%d' % n, '-P', 'tb.GAP=%d' % gap, '-P', 'tb.NFP=%d' % nfp,
                    os.path.join(C.HERE, 'tb_exec.v'), net], check=True)
    r = subprocess.run(['vvp', '-n', exe], cwd=work, check=True, capture_output=True, text=True, timeout=int(os.environ.get('SIM_TIMEOUT', '900')))
    print(r.stdout.strip())
    lines = open(os.path.join(work, 'out.txt')).read().split('\n')
    bad = 0
    for (op, f, sub, lanes), line in zip(insts, lines):
        parts = line.split()
        outs = [int(x, 16) for x in parts[:4]]
        nzp = int(parts[4], 2)
        for k, (o, l) in enumerate(zip(outs, lanes)):
            if op == 0xE and sub == 3:
                kind, want = 'f', R.frcp(l[3] & (0xFFFFFFFF if f else 0xFFFF), f) & (0xFFFFFFFF if f else 0xFFFF)
                o &= 0xFFFFFFFF if f else 0xFFFF
            else:
                kind, want = C.ref(op, f, sub, l[3], l[4], 1, 0)
            if kind == 'nzp':
                ok = (k != 0) or nzp == want
            elif kind == 'i':
                ok = o == want
            else:
                g = f if kind == 'f' else 1 - f
                ok = o == want or (C.isnan_bits(o, g) and C.isnan_bits(want, g))
            if not ok:
                bad += 1
                if bad < 8:
                    print('MISMATCH op=%x f=%d sub=%d lane=%d got=%08x want=%x' % (op, f, sub, k, o, want))
    print('RESULT fp_exec NFP=%d instructions=%d lanes=%d mismatches=%d' % (nfp, n, 4 * n, bad))

main()
