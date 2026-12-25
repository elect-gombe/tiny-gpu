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
    o32 = int(os.environ.get('ONLY32', '0'))      # 1: the FP32-18-only unit (its FCVT kind 2 is a plain copy, not checked)
    insts = []
    for i in range(n):
        lanes = C.gen(4, [0, 1], rng, with_int=False)
        f = 1 if o32 else rng.choice([0, 1]); op = rng.choice([0xA, 0xB, 0xC, 0xD, 0xE]); sub = rng.choice([0, 1, 2, 3] if os.environ.get('RCP', '1') != '0' else [0, 1, 2])
        lanes = [(op, f, sub, C.rand_float(f, rng) if not (op == 0xE and sub == 0) else rng.getrandbits(16),
                  C.rand_float(f, rng)) for _ in range(4)]
        if o32 and op == 0xE and sub == 2:
            sub = 0; lanes = [(l[0], l[1], 0, rng.getrandbits(16), l[4]) for l in lanes]
        insts.append((op, f, sub, lanes))
    with open(os.path.join(work, 'vec.hex'), 'w') as fh:
        for op, f, sub, lanes in insts:
            fh.write('%01x%01x%01x' % (op, f, sub) + ''.join('%08x' % l[3] for l in lanes) + ''.join('%08x' % l[4] for l in lanes) + '\n')
    root = C.ROOT
    net = os.path.join(work, 'dut.v')
    rcp = os.environ.get('RCP', '1')
    cmd = ('read_slang -j 1 --top fp_exec -G NFP=%d -G RCP=%s -G ONLY32=%d %s/src/addsub.sv %s/src/fpu32r.sv %s/src/frcp.sv %s/src/frcp_tab.sv %s/src/fp_exec.sv; '
           'hierarchy -top fp_exec; proc; flatten; opt_clean; write_verilog -noattr %s' % (nfp, rcp, o32, root, root, root, root, root, net))
    if os.environ.get('GATES'):        # (the ROM in logic: cells_sim.v has no block RAM model)  check the LUT / ALU netlist of syn/host/synth.sh's mapping steps instead
        it = '&st;&dch,-f;&if,-a,-K,4;&mfs'
        sg = 'synth_gowin -top fp_exec -family gw2a -nowidelut -nodsp -nobram -noiopads'
        cmd = cmd.replace('read_slang -j 1', 'read_slang -j 1 -D TG_ADDSUB').replace('--top fp_exec', '--top fp_exec %s/syn/gowin_prims.sv' % root)
        cmd = cmd[:cmd.index('proc;')] + ('proc; setattr -unset rom_style m:* w:* c:*; %s -run :map_gates; techmap -map %s/syn/tg_map.v; techmap -max_iter 4 -map +/techmap.v t:$alu r:Y_WIDTH<=11 %%i; opt -fast; '
               '%s -run map_gates:map_luts; sort; read_verilog -icells -lib -specify -DTIMING=1 +/abc9_model.v; scratchpad -set abc9.D 15000; '
               'abc9 -maxlut 4 -W 500 -script +&scorr;&sweep;&dc2;&syn3;&syn3;&dc2;%s;%s;%s;%s; clean; %s -run map_cells:; stat; write_verilog -noattr %s'
               % (sg, root, sg, it, it, it, it, sg, net))
        if os.environ['GATES'] == '2':     # synth_gowin's own mapping, to compare
            cmd = cmd[:cmd.index('techmap -max_iter')] + '%s -run map_gates:; write_verilog -noattr %s' % (sg, net)
    subprocess.run(['yowasp-yosys', '-q', '-p', cmd], check=True)
    if os.environ.get('GATES'):
        import glob
        lib = [x for x in glob.glob(os.path.join(root, '.venv/lib/python*/site-packages/yowasp_yosys/share/gowin/cells_sim.v'))][0]
        open(net, 'a').write(open(lib).read())
    exe = os.path.join(work, 'sim')
    subprocess.run([os.path.join(C.ROOT, 'sim', 'vcc'), '-g2005', '-o', exe, '-P', 'tb.N=%d' % n, '-P', 'tb.GAP=%d' % gap, '-P', 'tb.NFP=%d' % nfp,
                    os.path.join(C.HERE, 'tb_exec.v'), net], check=True)
    r = subprocess.run([os.path.join(C.ROOT, 'sim', 'vrun'), exe], cwd=work, check=True, capture_output=True, text=True)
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
