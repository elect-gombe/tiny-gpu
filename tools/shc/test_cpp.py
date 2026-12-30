#!/usr/bin/env python3
"""Tests of the shader compiler: every operation of the language, compiled, before and after order.py, run by tools/shc/sim32.py (the core's instructions, its 18-bit floating point) against Python
on edge values and random ones; then the programs of shaders/ against the hand-written ones, word by word of the memory. python3 tools/shc/test_cpp.py [random inputs, default 40]"""
import os
import random
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
sys.path[:0] = [HERE, os.path.join(ROOT, "sim")]
import numpy as np                                          # noqa: E402
import cpp as shc                                               # noqa: E402
import sim32                                                # noqa: E402

U, FL = np.uint32, np.float32
s32 = lambda x: (int(x) + 2 ** 31) % 2 ** 32 - 2 ** 31
s16 = lambda x: (int(x) + 0x8000) % 0x10000 - 0x8000
u = lambda x: int(x) & 0xFFFFFFFF
u16 = lambda x: int(x) & 0xFFFF
A = lambda b: np.array([b & 0xFFFFFFFF], U).view(FL)
B = lambda a: int(a.view(U)[0])
cutb = lambda b: b & 0xFFFFFFC0
def fop(f, *b):
    """an operation of the core on bits"""
    return B(sim32.flush(sim32.once(f(*(sim32.flush(A(cutb(x))).astype(np.float64) for x in b)))))
add, sub, mul = (lambda p, q: fop(np.add, p, q)), (lambda p, q: fop(np.subtract, p, q)), (lambda p, q: fop(np.multiply, p, q))
rcp = lambda p: B(sim32.frcp(A(cutb(p))))
enc = lambda x: B(sim32.once(np.array([float(x)])))
key = lambda b: int(sim32.order(A(cutb(b)))[0])
def fti(p):
    v = float(A(cutb(p))[0]); return 0 if v != v else int(max(min(v, 32767), -32768))
def darker(c):
    r, g, b = c >> 11 & 31, c >> 5 & 63, c & 31; return c & ~0xFFFF | r - r // 4 << 11 | g - g // 4 - g // 8 << 5 | b - b // 4 - b // 8
fnum = lambda s: enc(np.float64(np.float32(s)))

# (C++, what it must give: x, y signed 32 bits; p, q the bits of floats). An int, or a float where the C++ starts with F
OPS = [
    ("x + y", lambda x, y, p, q: x + y), ("x - y", lambda x, y, p, q: x - y), ("x * y", lambda x, y, p, q: x * y), ("x - 100", lambda x, y, p, q: x - 100), ("100 - x", lambda x, y, p, q: 100 - x),
    ("x & y", lambda x, y, p, q: x & y), ("x | y", lambda x, y, p, q: x | y), ("x ^ y", lambda x, y, p, q: x ^ y), ("~x", lambda x, y, p, q: ~x), ("-x", lambda x, y, p, q: -x), ("x * 100", lambda x, y, p, q: x * 100),
    ("x << 3", lambda x, y, p, q: x << 3), ("x >> 3", lambda x, y, p, q: x >> 3), ("x >> 31", lambda x, y, p, q: x >> 31), ("(uint)x >> 5", lambda x, y, p, q: u(x) >> 5), ("x << (y & 31)", lambda x, y, p, q: x << (y & 31)),
    ("(uint)x >> (y & 31)", lambda x, y, p, q: u(x) >> (y & 31)), ("x >> (y & 31)", lambda x, y, p, q: x >> (y & 31)),
    ("min(x, y)", lambda x, y, p, q: min(x, y)), ("max(x, y)", lambda x, y, p, q: max(x, y)), ("min(x, 77)", lambda x, y, p, q: min(x, 77)), ("max(x, -5)", lambda x, y, p, q: max(x, -5)),
    ("(int)((uint)x < (uint)y ? x : y)", lambda x, y, p, q: min(u(x), u(y))), ("(int)((uint)x > 99u ? x : 99)", lambda x, y, p, q: max(u(x), 99)),
    # 16-bit halves
    ("lo16(x)", lambda x, y, p, q: s16(x)), ("hi16(x)", lambda x, y, p, q: x >> 16), ("pack(x, y)", lambda x, y, p, q: u16(x) | u16(y) << 16), ("min(lo16(x), lo16(y))", lambda x, y, p, q: min(s16(x), s16(y))),
    ("max(lo16(x), hi16(y))", lambda x, y, p, q: max(s16(x), y >> 16)), ("pack(min(lo16(x), hi16(y)), max(hi16(x), 3))", lambda x, y, p, q: u16(min(s16(x), y >> 16)) | u16(max(x >> 16, 3)) << 16),
    ("lo16(x) < lo16(y)", lambda x, y, p, q: s16(x) < s16(y)), ("lo16(x) >= hi16(y)", lambda x, y, p, q: s16(x) >= y >> 16), ("lo16(x) < 0", lambda x, y, p, q: s16(x) < 0), ("hi16(x) >= 0", lambda x, y, p, q: x >= 0),
    ("lo16(x) == lo16(y)", lambda x, y, p, q: s16(x) == s16(y)), ("lo16(x) > 200", lambda x, y, p, q: s16(x) > 200), ("lo16(x) + lo16(y)", lambda x, y, p, q: s16(x) + s16(y)), ("min(lo16(x), lo16(y)) - 8 & 0xFC00", lambda x, y, p, q: min(s16(x), s16(y)) - 8 & 0xFC00),
    ("(min(lo16(x), lo16(y)) & 0xFC00u) >> 6", lambda x, y, p, q: (min(s16(x), s16(y)) & 0xFC00) >> 6), ("min(x & 255, y & 1023)", lambda x, y, p, q: min(x & 255, y & 1023)), ("max(min(lo16(x), 500), -500)", lambda x, y, p, q: max(min(s16(x), 500), -500)),
    ("(max(lo16(x), lo16(y)) ^ 0x8000) << 4 & 0xF0000", lambda x, y, p, q: (max(s16(x), s16(y)) ^ 0x8000) << 4 & 0xF0000), ("lo16(x) * lo16(y) >> 3", lambda x, y, p, q: s32(s16(x) * s16(y)) >> 3), ("lo16(lo16(x) + lo16(y)) / 1 & -1", lambda x, y, p, q: s16(x + y)),
    ("shade(x, y)", lambda x, y, p, q: darker(u(x)) if y & 0x8000 else x), ("shade(x & 0xFFFF, lo16(y) - 100)", lambda x, y, p, q: darker(x & 0xFFFF) if (s16(y) - 100) & 0x8000 else x & 0xFFFF),
    # conditions
    ("x < y", lambda x, y, p, q: x < y), ("x <= y", lambda x, y, p, q: x <= y), ("x > y", lambda x, y, p, q: x > y), ("x >= y", lambda x, y, p, q: x >= y), ("x == y", lambda x, y, p, q: x == y), ("x != y", lambda x, y, p, q: x != y),
    ("(uint)x < (uint)y", lambda x, y, p, q: u(x) < u(y)), ("(uint)x >= (uint)y", lambda x, y, p, q: u(x) >= u(y)), ("x < 0", lambda x, y, p, q: x < 0), ("x >= 0", lambda x, y, p, q: x >= 0), ("x < 1000", lambda x, y, p, q: x < 1000),
    ("x > -7", lambda x, y, p, q: x > -7), ("x <= 5", lambda x, y, p, q: x <= 5), ("(uint)x > 40000u", lambda x, y, p, q: u(x) > 40000), ("x == 5", lambda x, y, p, q: x == 5), ("x < 0x7FFFFFFF", lambda x, y, p, q: x < 0x7FFFFFFF),
    ("(x & 1) != 0 ? y : 3", lambda x, y, p, q: y if x & 1 else 3), ("(x & 4) ? 3 : y", lambda x, y, p, q: 3 if x & 4 else y), ("(x & 4) == 0", lambda x, y, p, q: not x & 4), ("(x >> 5 & 1) + y", lambda x, y, p, q: (x >> 5 & 1) + y),
    ("x < y ? x : 7", lambda x, y, p, q: x if x < y else 7), ("x > 3 ? 12 : 99", lambda x, y, p, q: 12 if x > 3 else 99), ("x != 0 ? y : 0", lambda x, y, p, q: y if x else 0), ("x != 0 ? 0 : y", lambda x, y, p, q: 0 if x else y), ("x > y ? 64 : 0", lambda x, y, p, q: 64 if x > y else 0),
    ("x > y ? 77 : 0", lambda x, y, p, q: 77 if x > y else 0), ("(x & 2) ? y : 0", lambda x, y, p, q: y if x & 2 else 0), ("x < 0 ? -x : x", lambda x, y, p, q: abs(x)), ("x < 0 || y > 9", lambda x, y, p, q: x < 0 or y > 9), ("x < 0 && y > 9", lambda x, y, p, q: x < 0 and y > 9),
    ("x != 3 && y != 9 ? 5 : y", lambda x, y, p, q: 5 if x != 3 and y != 9 else y), ("x != 3 || y != 9 ? 5 : y", lambda x, y, p, q: 5 if x != 3 or y != 9 else y), ("x < 5 && y != 9 ? 5 : y", lambda x, y, p, q: 5 if x < 5 and y != 9 else y),
    ("x < 5 || y != 9 ? x : y", lambda x, y, p, q: x if x < 5 or y != 9 else y), ("(x < 0) != (y < 0)", lambda x, y, p, q: (x < 0) != (y < 0)), ("(x < 0) == (y > 3)", lambda x, y, p, q: (x < 0) == (y > 3)), ("!(x < y)", lambda x, y, p, q: not x < y),
    ("(x & 1) && (y & 2) ? x : y", lambda x, y, p, q: x if x & 1 and y & 2 else y), ("((x & 1) || (y & 2)) * 5", lambda x, y, p, q: 5 if x & 1 or y & 2 else 0), ("-(int)(x < y) & y", lambda x, y, p, q: y if x < y else 0),
    # floating point
    ("F f + g", lambda x, y, p, q: add(p, q)), ("F f - g", lambda x, y, p, q: sub(p, q)), ("F f * g", lambda x, y, p, q: mul(p, q)), ("F -f", lambda x, y, p, q: p ^ 0x80000000), ("F f + 0.1f", lambda x, y, p, q: add(p, fnum(.1))), ("F f - 0.1f", lambda x, y, p, q: sub(p, fnum(.1))),
    ("F f * g + f", lambda x, y, p, q: add(mul(p, q), p)), ("F f * g - f", lambda x, y, p, q: sub(mul(p, q), p)), ("F f * frame(0) + g", lambda x, y, p, q: add(mul(p, C[0]), q)), ("F f * frame(1) + frame(0)", lambda x, y, p, q: add(mul(p, C[1]), C[0])),
    ("F f * frame(1) + frame(2)", lambda x, y, p, q: add(mul(p, C[1]), C[2])), ("F f * frame(1) + g * frame(2)", lambda x, y, p, q: add(mul(p, C[1]), mul(q, C[2]))), ("F [&] { float t = f * frame(1); return t * g + t; }()", lambda x, y, p, q: add(mul(mul(p, C[1]), q), mul(p, C[1]))),
    ("F [&] { float t = f * frame(1); return t + t; }()", lambda x, y, p, q: add(mul(p, C[1]), mul(p, C[1]))), ("F f * frame(3)", lambda x, y, p, q: mul(p, C[3])), ("F frame(3) * frame(1)", lambda x, y, p, q: mul(C[3], C[1])), ("F frame(1) + f", lambda x, y, p, q: add(p, C[1])),
    ("F f * 3.5f + g * 3.5f", lambda x, y, p, q: add(mul(p, fnum(3.5)), mul(q, fnum(3.5)))), ("framei(4) + x", lambda x, y, p, q: C[4] + x), ("F rcp(f)", lambda x, y, p, q: rcp(p)), ("F g / f", lambda x, y, p, q: mul(q, rcp(p))), ("F fmin(f, g)", lambda x, y, p, q: p if key(p) < key(q) else q),
    ("F to_float(x)", lambda x, y, p, q: enc(s16(x))), ("F to_float(x >> 16)", lambda x, y, p, q: enc(x >> 16)), ("F (float)(x & 0xFFFF)", lambda x, y, p, q: enc(x & 0xFFFF)), ("F (float)lo16(x)", lambda x, y, p, q: enc(s16(x))), ("F (float)(x >> 14)", lambda x, y, p, q: enc(x >> 14) if abs(x >> 14) < 1 << 18 else None),
    ("F (float)(x < y)", lambda x, y, p, q: enc(x < y)), ("to_int(f)", lambda x, y, p, q: fti(p)), ("pack(to_int(f), to_int(g))", lambda x, y, p, q: u16(fti(p)) | u16(fti(q)) << 16), ("to_int(f * frame(1) + g)", lambda x, y, p, q: fti(add(mul(p, C[1]), q))),
    ("to_int(f * frame(1) + frame(0))", lambda x, y, p, q: fti(add(mul(p, C[1]), C[0]))), ("to_int(f * g)", lambda x, y, p, q: fti(mul(p, q))), ("to_int(f * frame(2))", lambda x, y, p, q: fti(mul(p, C[2]))), ("to_int(f) < to_int(g)", lambda x, y, p, q: fti(p) < fti(q)),
    ("[&] { float t = f * g; int k = to_int(t); return k + to_int(t + f); }()", lambda x, y, p, q: fti(mul(p, q)) + fti(add(mul(p, q), p))),
    ("hi(f)", lambda x, y, p, q: p >> 16), ("bits_of(f) + 1", lambda x, y, p, q: cutb(p) + 1), ("F bits(x & 0xFFFFFFC0)", lambda x, y, p, q: cutb(x)), ("f < g", lambda x, y, p, q: key(p) < key(q)), ("f >= g", lambda x, y, p, q: key(p) >= key(q)), ("f == g", lambda x, y, p, q: key(p) == key(q)),
    ("f != g ? x : y", lambda x, y, p, q: x if key(p) != key(q) else y), ("f < 0", lambda x, y, p, q: key(p) < 0), ("0 < f", lambda x, y, p, q: key(p) > 0), ("2.5f <= f ? x : 0", lambda x, y, p, q: x if key(p) >= key(fnum(2.5)) else 0), ("F f < g ? f : 0.0f", lambda x, y, p, q: p if key(p) < key(q) else 0),
    ("F x < y ? f : g", lambda x, y, p, q: p if x < y else q), ("F __builtin_fabsf(f)", lambda x, y, p, q: p & 0x7FFFFFFF),
]
C = [enc(v) for v in (3.25, -.75, 1000., 1 / 3)] + [0x12345678, 3] + [0] * 10
def turns(x, y, n):
    for _ in range(n):
        y = y * 3 + x
    return y
def turn3(p, r):
    s = 0
    for _ in range(3):
        s, p, r = p, r, p * r + s
    return p + s
LOOPS = [
    ("int s = 0; int n = (x & 7) + 1; do { s += y; } while (--n != 0); o[0] = s;", lambda x, y: ((x & 7) + 1) * y),
    ("int s = 0; for (int i = 0; i < 5; i++) s += a[i & 1] * i; o[0] = s;", lambda x, y: 4 * y + 6 * x),
    ("int s = 0, n = x & 15; for (int i = 0; i < n; i++) s += i ^ y; o[0] = s;", lambda x, y: sum(i ^ y for i in range(x & 15))),
    ("int p = x, r = y, n = (y & 3) + 1; while (n) { int t = p; p = r; r = t; n--; } o[0] = p - r;", lambda x, y: (x - y) if (y & 3) + 1 & 1 == 0 else y - x),
    ("int i = x & 7, e = i + 5 * 3, s = 0; do { s += i * y; i += 3; } while (all_differ(i, e)); o[0] = s;", lambda x, y: y * (5 * (x & 7) + 30)),
    ("int s = 1; if (x & 1) { s = y * 3; o[1] = 5; } else o[1] = 9; o[0] = s + 2;", lambda x, y: (y * 3 if x & 1 else 1) + 2),
    ("int s = 0, i = x & 3; do { int j = 3; do s += i + j; while (--j); i--; } while (i > 0); o[0] = s;", lambda x, y: sum(3 * i + 6 for i in range(1, (x & 3) + 1)) if x & 3 else 6),
    ("int s = 0, n = 5; do { int k = x + n * 3000; if (k < 0) s += 2; else { s += k & y; o[2] = s; } } while (--n != 0); o[0] = s;", lambda x, y: sum(2 if s32(x + n * 3000) < 0 else s32(x + n * 3000) & y for n in range(1, 6))),
    ("if (x > 0) { if (y > 0) o[0] = 1; else { o[0] = 2; if (x > 9) o[1] = 3; } } else if (y & 1) o[0] = 4; else o[0] = x;", lambda x, y: (1 if y > 0 else 2) if x > 0 else 4 if y & 1 else x),
    ("mem<2, int> t(index() * 32); t[0] = x; t[1] = y; int s = t[0] - t[1]; t.done(0, 5); o[0] = s;", lambda x, y: x - y),
    ("int n = framei(5) + (x & 1), s = y; do { int t = s; s = s * 3 + x; o[2] = t; } while (--n); o[0] = s;", lambda x, y: turns(x, y, 3 + (x & 1))),
    ("int n = framei(5), p = x, r = y, s = 0; do { int t = p * r + s; s = p; p = r; r = t; } while (--n); o[0] = p + s; o[1] = r;", lambda x, y: turn3(x, y)),
    ("int n = 0; while (n < framei(5) && (x >> n & 1)) n++; o[0] = n * 100 + (y & 7);", lambda x, y: next((k for k in range(3) if not x >> k & 1), 3) * 100 + (y & 7)),
    ("switch (y & 3) { case 0: o[0] = x; break; case 1: o[0] = 5; break; case 2: o[0] = 9; break; default: o[0] = y; }", lambda x, y: [x, 5, 9, y][y & 3]),      # (a branch looks at bit 0 only: a number has to be compared with 0)
    ("switch (y & 7) { case 0: o[0] = x; break; case 4: o[0] = 5; break; case 6: o[0] = 9; break; default: o[0] = y; }", lambda x, y: {0: x, 4: 5, 6: 9}.get(y & 7, y)),
    ("switch (y) { case 0: o[0] = x; break; case 1: o[0] = 5; break; case -1: o[0] = 9; break; default: o[0] = y; }", lambda x, y: {0: x, 1: 5, -1: 9}.get(y, y)),
    ("o[0] = 5; if (x < y) return; o[0] = o[0] + x;", lambda x, y: 5 if x < y else 5 + x),
    # C[4] in both kinds of registers: an F register has not all bits of the integer
    ("if (x > 0) o[0] = framei(4) + y; else o.as<float>()[0] = f + frame(4);", lambda x, y: C[4] + y if x > 0 else None),
    ("if (x > 0) o.as<float>()[0] = f + frame(4); else o[0] = framei(4) * y;", lambda x, y: None if x > 0 else C[4] * y),
    ("o.as<float>()[1] = f + frame(4); o[0] = framei(4) + y;", lambda x, y: C[4] + y),
    ("o.as<float>()[1] = f + frame(4); if (x > 0) o[0] = framei(4) * y; else o[0] = framei(4) - y;", lambda x, y: C[4] * y if x > 0 else C[4] - y),
]
BAD = [("KERNEL(t)() { mem<0, int> o(64); o[0] = o[1] / o[2]; }", "not supported"), ("KERNEL(t)() { mem<0, int> o(64); int a[4] = {1, 2, 3, 4}; a[o[1] & 3] = 9; o[0] = a[o[2] & 3]; }", "in memory"), ("KERNEL(t)() { mem<0, float> o(64); o[0] = frame(to_int(o[1])); }", "has to be known"),
       ("PIXEL(t)(float x, float y) { if (x < y) emit(1, 1); }", "one emit")]
HEAD = '#include "tgpu.h"\n#pragma GCC diagnostic ignored "-Wall"\nKERNEL(t)() { int n_ = index(); mem<0, int> a(n_ * 8), o(0x10000 + n_ * 8); int x = a[0], y = a[1]; float f = a.as<float>()[2], g = a.as<float>()[3]; '


def ir(src, flags=()):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.cpp"); open(p, "w").write(src); return shc.to_ir(p, flags=flags)


def inputs(rnd, n):
    e = [0, 1, -1, 2, 5, 7, 100, -100, 0x7FFF, 0x8000, -0x8000, 0xFFFF, 0x10000, 0x7FFFFFFF, -0x80000000, 0x7FFF8000, -0x7FFF8001]; fe = [0., -0., 1., -1., .5, 2.5, 32767., 32768., -32768., -40000., 1e-3, 70000., 3.99, -3.99]
    i = lambda: rnd.choice([rnd.choice(e), rnd.getrandbits(32), rnd.randrange(-300, 300), rnd.randrange(-40000, 40000)]) & 0xFFFFFFFF; f = lambda: enc(rnd.choice([rnd.choice(fe), rnd.uniform(-50, 50), rnd.uniform(-60000, 60000), rnd.gauss(0, 1) * 2. ** rnd.randrange(-20, 20)]))
    return [(i(), i(), f(), f()) for _ in range(n)]


def execute(text, words, n):
    """the program on n threads -> the memory from half word 0x10000 on"""
    mem = np.zeros(65536 * 2, U); mem[: 4 * n] = np.array(words, U).ravel(); m = sim32.Machine(text, mem, fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in C])); m.r1 = None
    space = sim32.Warp.space
    try:
        sim32.Warp.space = lambda self, s, w, k: (self.m.mem, w); m.run(n, {}, warp=4)
    finally:
        sim32.Warp.space = space
    return mem, m


def one(job):
    k, seed, n = job; rnd = random.Random(seed); n = n + 3 & ~3
    if k < len(OPS):
        src, want = OPS[k]; flt = src[:2] == "F "; code = HEAD + (f"o.as<float>()[0] = {src[2:]};" if flt else f"o[0] = {src};") + " }"
    else:
        src, want = LOOPS[k - len(OPS)]; flt = False; code = HEAD + src + " }"
    text = ir(code); data = inputs(rnd, n); out = []; count = 0
    for order in (False, True):
        try:
            p = shc.compile_ir(text, "kn_t", order=order)
        except Exception as e:
            import traceback
            return src, 0, [f"{src}: {traceback.format_exc()[-500:]}"]
        mem, m = execute(p.text, data, n); count = p.info["instructions"]
        for i, (x, y, f, g) in enumerate(data):
            w = want(s32(x), s32(y), f, g) if k < len(OPS) else want(s32(x), s32(y))
            if w is None:
                continue
            got = int(mem[0x8000 + 4 * i]); same = got == u(int(w)) or flt and (got & 0x7FFFFFFF) > 0x7F800000 < (int(w) & 0x7FFFFFFF)
            if not same:
                out.append(f"{src}: x={s32(x)} y={s32(y)} f={A(f)[0]} g={A(g)[0]}: {got:08x}, not {u(int(w)):08x} (order={order})\n{p.text}"); break
    return src, count, out


def narrow():
    """comparisons of i16 and i8 written into clang's output (which versions of clang leave one is not the same)"""
    bad = []; rnd = random.Random(7); data = inputs(rnd, 60); t = ir(HEAD + "o[0] = x < y; }"); m = re.search(r"icmp slt i32 (%[\w.]+), (%[\w.]+)", t); at = t.rfind("\n", 0, m.start()) + 1
    P = dict(eq=lambda a, b: a == b, ne=lambda a, b: a != b, slt=lambda a, b: a < b, sle=lambda a, b: a <= b, sgt=lambda a, b: a > b, sge=lambda a, b: a >= b)
    for n in (16, 8):
        s = lambda v: (int(v) + (1 << n - 1)) % (1 << n) - (1 << n - 1); w = lambda v: int(v) % (1 << n)
        for p, f in [*P.items(), *(("u" + k[1:], g) for k, g in P.items() if k[0] == "s")]:
            for c in (None, 0, -1, 100, -100, (1 << n - 1) - 1, -(1 << n - 1)):
                code = t[:at] + f"  %na = trunc i32 {m[1]} to i{n}\n  %nb = trunc i32 {m[2]} to i{n}\n" + t[at: m.start()] + f"icmp {p} i{n} %na, {'%nb' if c is None else c}" + t[m.end():]; v = w if p[0] == "u" else s
                q = shc.compile_ir(code, "kn_t", order=False); mem, _ = execute(q.text, data, 60)
                bad += [f"BAD: icmp {p} i{n}, {c}: x={x:x} y={y:x}\n{q.text}" for i, (x, y, _, _) in enumerate(data) if int(mem[0x8000 + 4 * i]) != int(f(v(x), v(y if c is None else c)))][:1]
    return bad


def loose():
    """FAST, EXACT and --fast: which of them make a program shorter, and that its numbers stay near"""
    body = "f = 1.f + f * f * .001f; g = 1.f + g * g * .001f; float k = o.as<float>()[1]; o.as<float>()[0] = f * g + f * k - g * (f + 2.f);"; rnd = random.Random(5); data = [(0, 0, enc(rnd.uniform(-50, 50)), enc(rnd.uniform(-50, 50))) for _ in range(40)]; r = {}; bad = []
    for name, flags in (("", ()), ("", shc.LOOSE), ("FAST", ()), ("EXACT", shc.LOOSE)):
        src = HEAD.replace("{ int n_", "{ " + name + " int n_") + body + " }"; p = shc.compile_ir(ir(src), "kn_t", order=False, loose=ir(src, flags) if flags else None); mem, _ = execute(p.text, data, 40)
        r[name, bool(flags)] = p.info["instructions"], [A(int(mem[0x8000 + 4 * i]))[0] for i in range(40)]
    n, v = r["", False]
    if not (r["", True][0] < n and r["FAST", False][0] < n and r["EXACT", True] == (n, v)):
        bad.append(f"BAD: FAST, EXACT, --fast: {[(k, x[0]) for k, x in r.items()]}")
    if any(abs(a - b) > 2e-4 * (1 + abs(b)) for k in r for a, b in zip(r[k][1], v)):
        bad.append(f"BAD: FAST or --fast: {r}")
    return bad


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40; bad = 0
    with ProcessPoolExecutor(int(os.environ.get("JOBS", os.cpu_count()))) as pool:
        r = list(pool.map(one, [(k, k, n) for k in range(len(OPS) + len(LOOPS))]))
    for src, c, out in r:
        for x in out[:1]:
            bad += 1; print("BAD", x)
    if os.environ.get("V"):
        print("\n".join(f"{c - 14:4d}  {src}" for src, c, _ in r))
    for src, why in BAD:
        try:
            shc.compile_ir(ir('#include "tgpu.h"\n' + src), "px_t" if "PIXEL" in src else "kn_t", order=False); bad += 1; print("BAD: compiled:", src)
        except shc.Err as e:
            if why not in str(e):
                bad += 1; print("BAD message:", e, "for", src)
    for x in narrow() + loose():
        bad += 1; print(x)
    print(f"{'FAIL' if bad else 'PASS'}: {len(OPS)} operations, {len(LOOPS)} programs with branches, {len(BAD)} refused; {n} inputs each; mismatches={bad}"); sys.exit(bool(bad))


if __name__ == "__main__":
    main()
