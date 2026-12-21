#!/usr/bin/env python3
"""Runs an FP16 / FP32-18 kernel on the whole tiny-gpu (1 core, 4 warps, pipeline, icache,
16-bit data, FP_LANES lanes) and checks every stored word against the exact reference.

Usage: run_fp.py [FP_LANES=2] [LATS="0 4 16"]
"""
import os, random, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'sim', 'fpu'))
import check as C

R13, R14, R15 = 29, 30, 31        # %blockIdx, %blockDim, %threadIdx (wide ISA)


def enc(op, rd=0, rs=0, rt=0, low=0):
    return (op << 28) | (rd << 23) | (rs << 18) | (rt << 13) | low


def ADD(d, s, t): return enc(0x3, d, s, t)
def MUL(d, s, t): return enc(0x5, d, s, t)
def CONST(d, imm): return (0x9 << 28) | (d << 23) | (imm & 0xFFFF)
def LDR(d, s): return enc(0x7, d, s, 0)
def STR(s, t): return enc(0x8, 0, s, t)
def FADD(d, s, t, f=0): return enc(0xA, d, s, t, f << 12)
def FSUB(d, s, t, f=0): return enc(0xB, d, s, t, f << 12)
def FMUL(d, s, t, f=0): return enc(0xC, d, s, t, f << 12)
def FCMP(s, t, f=0): return enc(0xD, 0, s, t, f << 12)
def FCVT(d, s, k, f=0): return enc(0xE, d, s, 0, (f << 12) | (k << 10))
def BR(nzp, target): return (0x1 << 28) | (nzp << 25) | target   # nzp bits {gt, eq, lt} as CMP sets them
RET = 0xF0000000


def program():
    p = []
    def at(base, reg_addr, reg_val):           # mem[base + i] = reg_val   (uses R1, R3)
        p.extend([CONST(1, base), ADD(3, 1, 0), STR(3, reg_val)])
    def ld(base, rd):
        p.extend([CONST(1, base), ADD(3, 1, 0), LDR(rd, 3)])
    p += [MUL(0, R13, R14), ADD(0, 0, R15)]   # R0 = i
    ld(0, 4)                                   # a  (FP16)
    ld(16, 5)                                  # b  (FP16)
    p += [FMUL(6, 4, 5), FADD(6, 6, 4), FSUB(7, 6, 5)]   # c = a*b + a ; d = c - b
    at(32, 3, 6)
    at(48, 3, 7)
    p += [FCVT(8, 6, 1)]; at(64, 3, 8)         # int16(c)
    p += [FCVT(9, 0, 0), FMUL(9, 9, 4)]; at(80, 3, 9)   # float(i) * a
    p += [FCVT(10, 6, 2)]                      # (R10,R11) = FP32-18(c)
    ld(128, 4); ld(144, 5)                     # (R4,R5) = A32 (lo, hi)
    p += [FMUL(6, 10, 4, 1), FADD(6, 6, 10, 1), FSUB(8, 6, 4, 1)]   # e = c32*A32 + c32 ; g = e - A32
    at(160, 3, 6); at(176, 3, 7); at(192, 3, 8); at(208, 3, 9)
    p += [FCVT(10, 6, 2, 1)]; at(224, 3, 10)   # FP16(e)
    p += [CONST(11, 7), FCMP(6, 4, 1)]
    skip = len(p) + 2
    p += [BR(0b110, skip), CONST(11, 9)]       # lane 0 decides (no divergence): R11 = 7 if e >= A32 else 9
    at(240, 3, 11)
    p += [RET]
    return p


def program_poly(steps=8, f=0):
    """FP-heavy kernel: y = x; repeat: y = y*x + x  (2 FP ops per step), in FP16 (f=0) or FP32-18 (f=1)"""
    p = [MUL(0, R13, R14), ADD(0, 0, R15), CONST(2, 0)]
    if f == 0:
        p += [CONST(1, 0), ADD(3, 1, 0), LDR(4, 3), ADD(6, 4, 3)]   # R6 = R4 + 0 ... (copy via int add of 0)
        p[-1] = ADD(6, 4, 2)                                        # R2 = 0 (unused register, reset 0)
    else:
        p += [CONST(1, 128), ADD(3, 1, 0), LDR(4, 3), CONST(1, 144), ADD(3, 1, 0), LDR(5, 3),
              ADD(6, 4, 2), ADD(7, 5, 2)]
    for _ in range(steps):
        p += [FMUL(6, 6, 4, f), FADD(6, 6, 4, f)]
    p += [CONST(1, 32), ADD(3, 1, 0), STR(3, 6)]
    if f == 1:
        p += [CONST(1, 48), ADD(3, 1, 0), STR(3, 7)]
    p += [RET]
    return p


def expected_poly(mem, steps=8, f=0):
    out = {}
    for i in range(16):
        x = mem[i] if f == 0 else mem[128 + i] | (mem[144 + i] << 16)
        y = x
        for _ in range(steps):
            y = C.ref(0xA, f, 0, C.ref(0xC, f, 0, y, x, 1, 0)[1], x, 1, 0)[1]
        out[32 + i] = y & 0xFFFF
        if f == 1:
            out[48 + i] = y >> 16
    return out


def expected(mem):
    """per-address expected words (None = don't care)"""
    out = {}
    ref = lambda op, f, sub, a, b: C.ref(op, f, sub, a, b, 1, 0)
    lane0 = {}
    for i in range(16):
        a, b = mem[i], mem[16 + i]
        t = ref(0xC, 0, 0, a, b)[1]
        c = ref(0xA, 0, 0, t, a)[1]
        d = ref(0xB, 0, 0, c, b)[1]
        out[32 + i], out[48 + i] = c, d
        out[64 + i] = ref(0xE, 0, 1, c, 0)[1]
        fi = ref(0xE, 0, 0, i, 0)[1]
        out[80 + i] = ref(0xC, 0, 0, fi, a)[1]
        c32 = ref(0xE, 0, 2, c, 0)[1]
        A32 = mem[128 + i] | (mem[144 + i] << 16)
        e = ref(0xA, 1, 0, ref(0xC, 1, 0, c32, A32)[1], c32)[1]
        g = ref(0xB, 1, 0, e, A32)[1]
        out[160 + i], out[176 + i] = e & 0xFFFF, e >> 16
        out[192 + i], out[208 + i] = g & 0xFFFF, g >> 16
        out[224 + i] = ref(0xE, 1, 2, e, 0)[1]
        if i % 4 == 0:
            lane0[i // 4] = ref(0xD, 1, 0, e, A32)[1]
    for i in range(16):
        nzp = lane0[i // 4]
        out[240 + i] = 7 if (nzp & 0b110) else 9
    return out


def same(got, want, addr):
    return got == want          # NaNs are canonical in both hardware and reference


def main():
    nfp = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    lats = (sys.argv[2] if len(sys.argv) > 2 else '0 4 16').split()
    rng = random.Random(3)
    mem = [0] * 256
    for i in range(16):
        mem[i] = C.rand_float(0, rng)
        mem[16 + i] = C.rand_float(0, rng)
        v = C.rand_float(1, rng)
        mem[128 + i], mem[144 + i] = v & 0xFFFF, v >> 16
    kern = os.environ.get('KERNEL', 'mix')
    if kern == 'mix':
        prog = program()
    else:
        f = 0 if kern == 'poly16' else 1
        prog = program_poly(8, f)
    assert len(prog) < 256
    work = os.path.join(HERE, 'build_fp%d_%s_w%s' % (nfp, os.environ.get('KERNEL', 'mix'), os.environ.get('WARPS', '4')))
    os.makedirs(work, exist_ok=True)
    open(os.path.join(work, 'prog.hex'), 'w').write('\n'.join('%08x' % w for w in prog) + '\n')
    open(os.path.join(work, 'mem.hex'), 'w').write('\n'.join('%04x' % w for w in mem) + '\n')
    net = os.path.join(work, 'gpu.v')
    nw = int(os.environ.get('WARPS', '4'))
    g = ('-G NUM_CORES=1 -G WARPS_PER_CORE=%d -G PIPELINE=1 -G PROGRAM_MEM_NUM_CHANNELS=1 -G ICACHE=1 -G WIDE=1 '
         '-G DATA_MEM_DATA_BITS=16 -G PROGRAM_MEM_DATA_BITS=32 -G FP_LANES=%d -G FP32=1 -G HAS_DIV=%s'
         % (nw, nfp, os.environ.get('HAS_DIV', '1')))
    srcs = ' '.join(os.path.join(ROOT, 'src', f) for f in sorted(os.listdir(os.path.join(ROOT, 'src'))) if f.endswith('.sv'))
    subprocess.run(['yowasp-yosys', '-q', '-p', 'read_slang -j 1 --top gpu %s %s; hierarchy -top gpu; proc; flatten; '
                    'setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr %s' % (g, srcs, net)],
                   check=True, stderr=subprocess.DEVNULL)
    want = expected(mem) if kern == 'mix' else expected_poly(mem, 8, f)
    for lat in lats:
        exe = os.path.join(work, 'sim')
        subprocess.run(['iverilog', '-g2005', '-DSTATS', '-DFPP=%d' % (4 // nfp), '-o', exe, '-P', 'tb.LAT=%s' % lat,
                        os.path.join(HERE, 'tb_fp.v'), net], check=True)
        r = subprocess.run(['vvp', '-n', exe], cwd=work, check=True, capture_output=True, text=True, timeout=int(os.environ.get('SIM_TIMEOUT', '900')))
        line = [l for l in r.stdout.split('\n') if l.startswith('RESULT')][0]
        dump = [int(x, 16) for x in open(os.path.join(work, 'dump.txt')).read().split()]
        bad = [(a, dump[a], w) for a, w in sorted(want.items()) if not same(dump[a], w, a)]
        print('%s kernel=%s warps=%d fp_lanes=%d checked=%d mismatches=%d' % (line, kern, nw, nfp, len(want), len(bad)))
        for a, gword, w in bad[:8]:
            print('   addr %3d got %04x want %04x' % (a, gword, w))


if __name__ == '__main__':
    main()
