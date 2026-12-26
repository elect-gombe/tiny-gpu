#!/usr/bin/env python3
"""Check alu32f / alu16f against an exact software reference (Python Fractions).

Usage: check.py <dut> [N]   dut = 32 (alu32f FP16+FP32-18), 16only (alu32f HAS32=0),
                                 16 (alu16f FTZ RNE), 16dn (alu16f subnormals), 16rz (alu16f truncation)
The reference rounds the exact result once. Subnormals are flushed (inputs and results)
unless denorm is on; a result is flushed when its exact value is below the smallest normal.
For FP16 with subnormals and RNE, results are also compared with numpy.float16 (IEEE).
"""
import functools, os, random, subprocess, sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

FMT = {0: dict(E=5, F=10, Fin=10, bias=15, width=16), 1: dict(E=8, F=17, Fin=23, bias=127, width=32)}
OP = dict(CMP=0x2, ADD=0x3, SUB=0x4, MUL=0x5, DIV=0x6, FADD=0xA, FSUB=0xB, FMUL=0xC, FCMP=0xD, FCVT=0xE)


def decode(x, f, denorm):
    p = FMT[f]
    s = (x >> (p['width'] - 1)) & 1
    e = (x >> p['Fin']) & ((1 << p['E']) - 1)
    m = x & ((1 << p['Fin']) - 1)
    m >>= p['Fin'] - p['F']                 # FP32-18 ignores the low 6 fraction bits
    if e == (1 << p['E']) - 1:
        return ('nan',) if (x & ((1 << p['Fin']) - 1)) else ('inf', s)
    if e == 0:
        if not denorm or m == 0:
            return ('num', s, Fraction(0))
        return ('num', s, Fraction(m, 1 << p['F']) * Fraction(2) ** (1 - p['bias']))
    return ('num', s, (1 + Fraction(m, 1 << p['F'])) * Fraction(2) ** (e - p['bias']))


def nanbits(f):
    return 0x7E00 if f == 0 else 0x7FC00000


def infbits(f, s):
    return (s << 15 | 0x7C00) if f == 0 else (s << 31 | 0x7F800000)


def zerobits(f, s):
    return s << (FMT[f]['width'] - 1)


def encode(v, f, rne, denorm, zsign=0):
    p = FMT[f]
    F, bias = p['F'], p['bias']
    if v == 0:
        return zerobits(f, zsign)
    s = 1 if v < 0 else 0
    a = -v if s else v
    k = a.numerator.bit_length() - a.denominator.bit_length()
    if Fraction(2) ** k > a:
        k -= 1
    emin = 1 - bias
    if k < emin:
        if not denorm:
            return zerobits(f, s)
        q = Fraction(2) ** (emin - F)
        k_field = 0
    else:
        q = Fraction(2) ** (k - F)
    t = a / q
    M = t.numerator // t.denominator
    r = t - M
    if rne and (r > Fraction(1, 2) or (r == Fraction(1, 2) and M & 1)):
        M += 1
    if k < emin:
        bits = M                       # carry into the exponent field works out
    else:
        if M == 1 << (F + 1):
            M >>= 1
            k += 1
        if k + bias >= (1 << p['E']) - 1:
            return infbits(f, s)
        bits = ((k + bias) << F) | (M - (1 << F))
    if bits >> F >= (1 << p['E']) - 1:
        return infbits(f, s)
    bits <<= p['Fin'] - F
    return (s << (p['width'] - 1)) | bits


def to_int16(x):
    return x - 0x10000 if x & 0x8000 else x


@functools.lru_cache(1 << 20)
def ref(op, f, sub, rs, rt, rne, denorm):
    """returns (kind, value): kind 'f' float bits in format, 'i' 16-bit int, 'nzp' 3-bit, 'fo' float in other fmt"""
    w = FMT[f]['width']
    if op in (OP['FADD'], OP['FSUB'], OP['FMUL'], OP['FCMP']):
        a = decode(rs & ((1 << w) - 1), f, denorm)
        b = decode(rt & ((1 << w) - 1), f, denorm)
    if op in (OP['FADD'], OP['FSUB']):
        if op == OP['FSUB'] and b[0] != 'nan':
            b = ('inf', 1 - b[1]) if b[0] == 'inf' else ('num', 1 - b[1], b[2])
        if a[0] == 'nan' or b[0] == 'nan':
            return ('f', nanbits(f))
        if a[0] == 'inf' and b[0] == 'inf':
            return ('f', nanbits(f) if a[1] != b[1] else infbits(f, a[1]))
        if a[0] == 'inf' or b[0] == 'inf':
            return ('f', infbits(f, (a if a[0] == 'inf' else b)[1]))
        va = -a[2] if a[1] else a[2]
        vb = -b[2] if b[1] else b[2]
        zs = a[1] & b[1] if (a[2] == 0 and b[2] == 0) else 0
        return ('f', encode(va + vb, f, rne, denorm, zs))
    if op == OP['FMUL']:
        if a[0] == 'nan' or b[0] == 'nan':
            return ('f', nanbits(f))
        s = (a[1] if a[0] != 'nan' else 0) ^ (b[1] if b[0] != 'nan' else 0)
        if a[0] == 'inf' or b[0] == 'inf':
            other = b if a[0] == 'inf' else a
            if other[0] == 'num' and other[2] == 0:
                return ('f', nanbits(f))
            return ('f', infbits(f, s))
        v = a[2] * b[2]
        if v == 0:
            return ('f', zerobits(f, s))
        return ('f', encode(-v if s else v, f, rne, denorm))
    if op == OP['FCMP']:
        if a[0] == 'nan' or b[0] == 'nan':
            return ('nzp', 0)
        def val(x):
            if x[0] == 'inf':
                return Fraction(-10 ** 60) if x[1] else Fraction(10 ** 60)
            return -x[2] if x[1] else x[2]
        d = val(a) - val(b)
        return ('nzp', 4 if d > 0 else (2 if d == 0 else 1))
    if op == OP['FCVT']:
        if sub == 0:
            v = to_int16(rs & 0xFFFF)
            return ('f', encode(Fraction(v), f, rne, denorm))
        a = decode(rs & ((1 << w) - 1), f, denorm)
        if sub == 1:
            if a[0] == 'nan':
                return ('i', 0)
            if a[0] == 'inf':
                return ('i', 0x8000 if a[1] else 0x7FFF)
            v = a[2]
            t = int(v)  # toward zero
            if t > 32767:
                return ('i', 0x8000 if a[1] else 0x7FFF)
            return ('i', (-t if a[1] else t) & 0xFFFF)
        g = 1 - f
        if a[0] == 'nan':
            return ('fo', nanbits(g))
        if a[0] == 'inf':
            return ('fo', infbits(g, a[1]))
        return ('fo', encode(-a[2] if a[1] else a[2], g, rne, denorm, a[1]))
    x, y = rs & 0xFFFF, rt & 0xFFFF
    if op == OP['ADD']:
        return ('i', (x + y) & 0xFFFF)
    if op == OP['SUB']:
        return ('i', (x - y) & 0xFFFF)
    if op == OP['MUL']:
        return ('i', (x * y) & 0xFFFF)
    if op == OP['DIV']:
        return ('i', x // y)
    if op == OP['CMP']:
        a, b = to_int16(x), to_int16(y)
        return ('nzp', 4 if a > b else (2 if a == b else 1))


def isnan_bits(x, f):
    p = FMT[f]
    e = (x >> p['Fin']) & ((1 << p['E']) - 1)
    return e == (1 << p['E']) - 1 and (x & ((1 << p['Fin']) - 1)) != 0


def rand_float(f, rng):
    p = FMT[f]
    r = rng.random()
    s = rng.getrandbits(1)
    if r < 0.05:      # specials and edges
        e = rng.choice([0, 0, 1, (1 << p['E']) - 1, (1 << p['E']) - 2])
    elif r < 0.25:    # anywhere
        e = rng.getrandbits(p['E'])
    else:             # around 1
        e = p['bias'] + rng.randint(-6, 6)
    m = rng.getrandbits(p['Fin'])
    if rng.random() < 0.1:
        m &= ~((1 << (p['Fin'] - 3)) - 1)
    return (s << (p['width'] - 1)) | (e << p['Fin']) | m


def gen(n, fmts, rng, with_int=True, cvt_other=True):
    vecs = []
    fops = [OP['FADD'], OP['FSUB'], OP['FMUL'], OP['FCMP'], OP['FCVT']]
    for i in range(n):
        f = rng.choice(fmts)
        r = rng.random()
        if with_int and r < 0.08:
            op = rng.choice([OP['ADD'], OP['SUB'], OP['MUL'], OP['DIV'], OP['CMP']])
            rs, rt = rng.getrandbits(16), rng.getrandbits(16)
            if op == OP['DIV'] and rt == 0:
                rt = 1
            vecs.append((op, 0, 0, rs, rt))
            continue
        op = rng.choice(fops)
        sub = 0
        a = rand_float(f, rng)
        b = rand_float(f, rng)
        if op in (OP['FADD'], OP['FSUB']) and rng.random() < 0.3:   # close exponents: cancellation
            b = (b & ~(((1 << FMT[f]['E']) - 1) << FMT[f]['Fin'])) | (a & (((1 << FMT[f]['E']) - 1) << FMT[f]['Fin']))
            if rng.random() < 0.5:
                b ^= rng.getrandbits(3)
        if op == OP['FCMP'] and rng.random() < 0.2:
            b = a
        if op == OP['FCVT']:
            sub = rng.choice([0, 1, 2] if cvt_other else [0, 1])
            if sub == 0:
                a = rng.getrandbits(16) if rng.random() < 0.5 else (rng.randint(-300, 300) & 0xFFFF)
        vecs.append((op, f, sub, a, b))
    return vecs


def main():
    dut = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 50000
    rng = random.Random(1)
    cfg = {
        '32':     dict(fmts=[0, 1], top='alu32f', defs=[], P=dict(HAS32=1, RNE=1, PIPE=1), rne=1, dn=0),
        '32p0':   dict(fmts=[0, 1], top='alu32f', defs=[], P=dict(HAS32=1, RNE=1, PIPE=0), rne=1, dn=0),
        '32rz':   dict(fmts=[0, 1], top='alu32f', defs=[], P=dict(HAS32=1, RNE=0, PIPE=1), rne=0, dn=0),
        '16only': dict(fmts=[0], top='alu32f', defs=[], P=dict(HAS32=0, RNE=1, PIPE=1), rne=1, dn=0),
        '16':     dict(fmts=[0], top='alu16f', defs=['-DALU16'], P=dict(DENORM=0, RNE=1, PIPE=1), rne=1, dn=0),
        '16dn':   dict(fmts=[0], top='alu16f', defs=['-DALU16'], P=dict(DENORM=1, RNE=1, PIPE=1), rne=1, dn=1),
        '16rz':   dict(fmts=[0], top='alu16f', defs=['-DALU16'], P=dict(DENORM=0, RNE=0, PIPE=1), rne=0, dn=0),
    }[dut]
    vecs = gen(n, cfg['fmts'], rng, cvt_other=(cfg['top'] == 'alu32f' and len(cfg['fmts']) == 2))
    work = os.path.join(HERE, 'build_' + dut)
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, 'vec.hex'), 'w') as fh:
        for op, f, sub, a, b in vecs:
            fh.write('%01x%01x%01x%08x%08x\n' % (op, f, sub, a, b))
    src = os.path.join(ROOT, 'src', 'addsub.sv') + ' ' + os.path.join(ROOT, 'src', 'fpu32r.sv' if cfg['top'] == 'alu32f' else 'fpu16.sv')
    net = os.path.join(work, 'dut.v')
    g = ' '.join('-G %s=%d' % kv for kv in cfg['P'].items())
    subprocess.run(['yowasp-yosys', '-q', '-p', 'read_slang -j 1 --top %s %s %s; hierarchy -top %s; proc; flatten; '
                    'opt_clean; write_verilog -noattr %s' % (cfg['top'], g, src, cfg['top'], net)], check=True)
    lat = 1 + cfg['P']['PIPE']
    exe = os.path.join(work, 'sim')
    subprocess.run([os.path.join(ROOT, 'sim', 'vcc'), '-g2005', *cfg['defs'], '-o', exe, '-P', 'tb.N=%d' % n, '-P', 'tb.LAT=%d' % lat,
                    os.path.join(HERE, 'tb_fpu.v'), net], check=True)
    subprocess.run([os.path.join(ROOT, 'sim', 'vrun'), exe], cwd=work, check=True, stdout=subprocess.DEVNULL)
    outs = open(os.path.join(work, 'out.txt')).read().split('\n')
    try:
        import numpy as np
    except ImportError:
        np = None
    bad = {}
    count = {}
    ieee_bad = 0
    ieee_n = 0
    shown = 0
    for (op, f, sub, a, b), line in zip(vecs, outs):
        o, z = line.split()
        o = int(o, 16)
        z = int(z, 2)
        kind, want = ref(op, f, sub, a, b, cfg['rne'], cfg['dn'])
        name = [k for k, v in OP.items() if v == op][0] + ('' if op < 0xA else ('.h' if f == 0 else '.s')) + \
            (('/%d' % sub) if op == OP['FCVT'] else '')
        count[name] = count.get(name, 0) + 1
        if kind == 'nzp':
            ok = z == want
        elif kind == 'i':
            ok = o == want
        else:
            g = f if kind == 'f' else 1 - f
            ok = (o == want) or (isnan_bits(o, g) and isnan_bits(want, g) and o == nanbits(g))
        if not ok:
            bad[name] = bad.get(name, 0) + 1
            if shown < 12:
                shown += 1
                print('MISMATCH %s rs=%08x rt=%08x got=%08x nzp=%d want=%s %x' % (name, a, b, o, z, kind, want))
        # IEEE check for FP16 against numpy (only meaningful with subnormals + RNE)
        if np is not None and cfg['dn'] and cfg['rne'] and f == 0 and op in (OP['FADD'], OP['FSUB'], OP['FMUL']):
            x = np.array([a & 0xFFFF], dtype=np.uint16).view(np.float16)[0]
            y = np.array([b & 0xFFFF], dtype=np.uint16).view(np.float16)[0]
            with np.errstate(all='ignore'):
                r = x + y if op == OP['FADD'] else (x - y if op == OP['FSUB'] else x * y)
            rb = int(np.array([r], dtype=np.float16).view(np.uint16)[0])
            ieee_n += 1
            if not (rb == o or (np.isnan(r) and isnan_bits(o, 0))):
                ieee_bad += 1
    total = sum(count.values())
    print('RESULT dut=%s vectors=%d mismatches=%d' % (dut, total, sum(bad.values())))
    for k in sorted(count):
        print('  %-10s %6d  bad %d' % (k, count[k], bad.get(k, 0)))
    if ieee_n:
        print('  numpy float16 (IEEE) compare: %d vectors, %d differ' % (ieee_n, ieee_bad))


if __name__ == '__main__':
    main()
