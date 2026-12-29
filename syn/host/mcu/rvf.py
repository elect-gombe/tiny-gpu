"""rv_pipe.sv's float instructions, bit by bit (FPU = 1). python3 rvf.py: the model itself against this computer's floats; rvf.py sum: what examples/floats.c is to print"""
import random, struct, sys
M = 0xFFFFFFFF
F = lambda v: struct.unpack("<f", struct.pack("<I", v & M))[0]
U = lambda f: struct.unpack("<I", struct.pack("<f", f))[0]
def top(e, m, s, st=0):                                     # m: any whole number whose bit 31 has the exponent e; rounded to nearest, even
    if not m: return s << 31
    n = m.bit_length() - 32; e += n
    if n > 0: st |= m & (1 << n) - 1; m >>= n
    else: m <<= -n
    if e <= 0: return s << 31
    if e >= 255: return s << 31 | 0x7F800000
    r = (e << 23 | m >> 8 & 0x7FFFFF) + (m >> 7 & 1 & (m >> 8 | int(bool(m & 127 or st)))); return s << 31 | r
def fma(a, b, c, np=0, nc=0, mul=0):
    ea, eb, ec = (x >> 23 & 255 for x in (a, b, c)); sp = a >> 31 ^ b >> 31 ^ np; sc = sp if mul else c >> 31 ^ nc; p = (a & 0x7FFFFF | 1 << 23) * (b & 0x7FFFFF | 1 << 23); e = ea + eb - 127 + (p >> 47); s = 16 if p >> 47 else 15
    p = p >> s & M | int(bool(p & (1 << s) - 1)); kp = (e, p) if ea and eb and e > 0 else (0, 0); kc = (ec, (c & 0x7FFFFF | 1 << 23) << 8) if ec and not mul else (0, 0)
    (ex, x), (ey, y), s = (kp, kc, sp) if kp > kc else (kc, kp, sc); d = ex - ey; q = y >> d | int(bool(y & (1 << d) - 1))
    v = x - q if sp != sc else x + q; return top(ex, v, s if v or sp == sc else 0)
def key(a): m = a & 0x7FFFFFFF; return -m if a >> 31 else m
def ftoi(a): e = a >> 23 & 255; m = (a & 0x7FFFFF | 1 << 23) << 8; m = 0 if not e else m >> 158 - e if e <= 158 else m; return -m & M if a >> 31 and e < 158 else m      # beyond 32 bits: not as in the ISA
def itof(a, uns): s = 0 if uns else a >> 31; return top(158, -a & M if s else a, s)
def sgn(a, b, k): return a & 0x7FFFFFFF | [b >> 31, 1 ^ b >> 31, a >> 31 ^ b >> 31][k] << 31
def num(rng):                                               # numbers that meet: near exponents, few bits, ends of the range
    k = rng.random(); s = rng.getrandbits(1) << 31
    if k < .08: return s
    if k < .12: return s | rng.choice([1, 0x7FFFFF, 0x800000, 0x800001, 0x7F7FFFFF, 0x7F000000, 0x3F800000, 0x3F7FFFFF])
    e = rng.randrange(120, 136) if k < .8 else rng.randrange(1, 255); m = rng.choice([rng.getrandbits(23), rng.getrandbits(23), 0, 0x7FFFFF, 1, 1 << rng.randrange(23), 0x7FFFFF ^ 1 << rng.randrange(23)]); return s | e << 23 | m
def total():                                                # examples/floats.c: sum()
    h = 0; r = 1
    def rnd():
        nonlocal r; r ^= r << 13 & M; r ^= r >> 17; r ^= r << 5 & M; return r
    def n(): x = rnd(); return x & 0x807FFFFF | (x >> 24 & 31) + 112 << 23
    for _ in range(4096):
        a = n(); b = n(); c = n(); O = 0x3F800000
        for v in (fma(a, O, b), fma(a, O, b, 0, 1), fma(a, b, 0, mul=1), fma(a, b, c), fma(a, b, c, 1), sgn(a, b, 2), int(key(a) < key(b)), int(key(a) <= key(b)), ftoi(a), itof(rnd(), 0)):
            h = (h << 5 | h >> 27) + v & M
    return h
if __name__ == "__main__" and sys.argv[1:] == ["sum"]: print(f"{total():08x}")
elif __name__ == "__main__":
    import math, fractions
    rng = random.Random(5); Q = fractions.Fraction; n = bad = off = 0
    def right(x):                                           # an exact number -> the nearest float (Python: to double by 53 bits would round twice)
        if x == 0: return 0
        s = int(x < 0); x = abs(x); e = 0; k = x.numerator.bit_length() - x.denominator.bit_length() - 40; y = x / Q(2) ** k; m = int(y); return top(127 + 31 + k, m, s, int(y != m))
    ok = lambda v: v & 0x7FFFFFFF == 0 or v >> 23 & 255
    for _ in range(200000):
        a, b, c = num(rng), num(rng), num(rng)
        if not (ok(a) and ok(b) and ok(c)): continue
        A, B, C = Q(F(a)), Q(F(b)), Q(F(c)); n += 1
        for g, w in ((fma(a, b, 0, mul=1), A * B), (fma(a, 0x3F800000, b), A + B), (fma(a, 0x3F800000, b, 0, 1), A - B)):
            w = right(w); bad += (g != w) and not (g << 1 & M == 0 and w << 1 & M == 0)
        g, w = fma(a, b, c), right(A * B + C); off += g != w; i = rng.getrandbits(32); bad += itof(i, 1) != U(float(i)) if i < 1 << 24 else itof(i, 1) != right(Q(i)); bad += itof(i, 0) != right(Q(i - (i >> 31 << 32)))
        if abs(A) < 1 << 31: bad += ftoi(a) != int(F(a)) & M
        bad += (key(a) < key(b)) != (F(a) < F(b))
        x = F(a) * F(b)                                      # doubles hold the product exactly: the computer's own rounding, once
        if 2.0 ** -126 <= abs(x) < 2.0 ** 128 * (1 - 2 ** -25): bad += fma(a, b, 0, mul=1) != U(x)
    print(f"{'PASS' if not bad else 'FAIL'}: {n} triples, {bad} wrong; FMADD differs from the exactly rounded one in {100 * off / n:.2f} %")
