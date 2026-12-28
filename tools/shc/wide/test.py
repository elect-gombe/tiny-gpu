#!/usr/bin/env python3
"""Tests of the shader compiler without a circuit: every operation of the language, compiled, before and after sim/sched.py (loops searched too: sim/order_loop.py), run by the small interpreter
below against Python on edge values and random ones. python3 tools/shc/wide/test.py [N random inputs, default 40]"""
import multiprocessing
import os
import random
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "..", "sim"), os.path.join(HERE, "..", "..", "..", "sim", "fpu")]
import asm
import check as C
import frcp_model
import sched
import shc

fop = lambda op, a, b=0, sub=0: C.ref(op, 1, sub, a, b, 1, 0)[1]
s16 = lambda x: (x & 0xFFFF) - 0x10000 if x & 0x8000 else x & 0xFFFF


def run(ws, mem, block=0, thread=0, quads=None, entry=0, tex=None, limit=20000, const=None):
    """one thread; mem: {(region, address): 16 bits}. Pixels: quads: [(the triangle's constants and the frame's, x, y, px, py)], like the core: the first one's
    registers are written before the program starts, the next one's after an EMITR, and the program goes on at entry -> what the EMITs got"""
    r = [0xDEAD] * 32; f = [0x7FC00000] * 32; r[29], r[31] = block, thread
    pc = nzp = 0; out = []; tri = const                    # (const: the frame's constants for a kernel, 0 .. 31)
    def preload():
        nonlocal tri
        tri, f[0], f[1], r[2], r[3] = quads[len(out)]; r[1] = 0
    if quads:
        preload()
    while limit:
        limit -= 1
        w = ws[pc]; pc += 1
        op, sub, d, s, t = w >> 28, w >> 8 & 15, w >> 23 & 31, w >> 18 & 31, w >> 13 & 31
        a, b = r[s], r[t]; x = y = None
        if op == 15:
            return None
        if op == 1:
            if w >> 25 & 7 & nzp:
                pc = (w & 0xFF) | (w >> 12 & 3) << 8
        elif op == 2:
            nzp = 2 if a == b else 4 | a >> 15              # HASCMP = 0: equal or not; p: not equal and rs < 0 (in all threads: the others are taken to be like this one)
        elif op in (3, 4, 5):
            x = {3: a + b, 4: a - b, 5: a * b}[op]
        elif op in (7, 8):
            q = (w >> 11 & 3, (a + (w >> 5 & 63)) & (0x1FFF if w >> 11 & 3 == 2 else 0xFFFF)); q1 = (q[0], q[1] + 1); wide = w >> 4 & 1
            assert not wide or q[1] % 2 == 0, "a float at an odd address"
            if op == 7 and wide:
                y = mem[q] | mem[q1] << 16
            elif op == 7:
                x = mem[q]
            elif wide:
                mem[q], mem[q1] = f[t] & 0xFFFF, f[t] >> 16
            else:
                mem[q] = b
        elif op == 9:
            if w >> 22 & 1:
                y = (w & 0xFFFF) << 16
            else:
                x = w & 0xFFFF
        elif op == 0xC and w >> 11 & 1:
            k = w >> 7 & 15 | w & 16
            y = fop(0xA, fop(0xC, f[s], tri[k]), tri[k - 1] if w >> 6 & 1 else f[t])
            if w >> 5 & 1:
                x, y = fop(0xE, y, sub=1), None
        elif op in (0xA, 0xB, 0xC):
            y = fop(op, f[s], f[t])
        elif op == 0xE:
            k = w >> 10 & 3
            if k == 0:
                y = fop(0xE, a)
            elif k == 1:
                x = fop(0xE, f[s], sub=1)
            elif k == 2:
                x = f[s] >> 16
            else:
                y = frcp_model.frcp(f[s], 1)
        elif op == 0 and sub == 2:
            out.append((a, b ^ (w >> 4 & 1) << 15))
            if len(out) == len(quads):
                return out
            pc = entry; preload()
        elif op == 0 and sub == 9:                          # (R1 is 0 here: the triangle's constants, 16 on: the frame's)
            k = w >> 13 & 31
            if w >> 12 & 1:
                y = tri[a + k // 2]
            else:
                x = tri[a + k // 2] >> 16 * (k & 1) & 0xFFFF
        elif op == 0:
            assert sub not in (5, 6) or b < 16, "a shift by 16 or more"
            x = {1: lambda: tex(a, b), 3: lambda: a & b, 4: lambda: a | b, 5: lambda: a << b, 6: lambda: a >> b, 8: lambda: a * b >> 16,
                 10: lambda: min(s16(a), s16(b)), 11: lambda: max(s16(a), s16(b)), 12: lambda: darker(a) if b >> 15 else a}[sub]()
        else:
            raise ValueError(f"{w:08x}")
        if x is not None:
            r[d] = x & 0xFFFF
        if y is not None:
            f[d] = y
    raise ValueError("does not end")


def darker(c):
    """SHADE: an RGB565 colour less 1/4 of red, 1/4 + 1/8 of green and of blue, each part rounded down"""
    r, g, b = c >> 11, c >> 5 & 63, c & 31
    return r - r // 4 << 11 | g - g // 4 - g // 8 << 5 | b - b // 4 - b // 8


enc = lambda v: C.encode(C.Fraction(v), 1, 1, 0)
u = lambda x: x & 0xFFFF
fl = lambda b: float((-1 if C.decode(b, 1, 0)[1] else 1) * C.decode(b, 1, 0)[2])
F2 = lambda op: lambda x, y, p, q: fop(op, p, q)
tz = lambda v: int(v)
# (C++, what it must give: x, y signed; p, q the bits of floats). An int, or a float where the C++ starts with F
OPS = [
    ("x + y", lambda x, y, p, q: x + y), ("x - y", lambda x, y, p, q: x - y), ("x * y", lambda x, y, p, q: x * y), ("x - 100", lambda x, y, p, q: x - 100),
    ("x & y", lambda x, y, p, q: x & y), ("x | y", lambda x, y, p, q: x | y), ("x ^ y", lambda x, y, p, q: x ^ y), ("~x", lambda x, y, p, q: ~x), ("-x", lambda x, y, p, q: -x),
    ("x ^ 0x8000", lambda x, y, p, q: x ^ 0x8000), ("x << 3", lambda x, y, p, q: x << 3), ("x << 1", lambda x, y, p, q: x << 1), ("x >> 3", lambda x, y, p, q: x >> 3), ("x >> 15", lambda x, y, p, q: x >> 15),
    ("(uint)x >> 5", lambda x, y, p, q: u(x) >> 5), ("x << (y & 15)", lambda x, y, p, q: x << (y & 15)), ("(uint)x >> (y & 15)", lambda x, y, p, q: u(x) >> (y & 15)),
    ("mulhu(x, y)", lambda x, y, p, q: u(x) * u(y) >> 16), ("min(x, y)", lambda x, y, p, q: min(x, y)), ("max(x, y)", lambda x, y, p, q: max(x, y)),
    ("shade(x, y)", lambda x, y, p, q: darker(u(x)) if y < 0 else x), ("shade(x, -1)", lambda x, y, p, q: darker(u(x))),
    ("x < y", lambda x, y, p, q: x < y), ("x <= y", lambda x, y, p, q: x <= y), ("x > y", lambda x, y, p, q: x > y), ("x >= y", lambda x, y, p, q: x >= y),
    ("x == y", lambda x, y, p, q: x == y), ("x != y", lambda x, y, p, q: x != y), ("(uint)x < (uint)y", lambda x, y, p, q: u(x) < u(y)), ("(uint)x >= (uint)y", lambda x, y, p, q: u(x) >= u(y)),
    ("x < 0", lambda x, y, p, q: x < 0), ("x >= 0", lambda x, y, p, q: x >= 0), ("x < 1000", lambda x, y, p, q: x < 1000), ("x > -7", lambda x, y, p, q: x > -7), ("(uint)x > 40000u", lambda x, y, p, q: u(x) > 40000),
    ("x == 5", lambda x, y, p, q: x == 5), ("(uint)x >= 32768u", lambda x, y, p, q: u(x) >= 32768),
    ("x < y ? x : 7", lambda x, y, p, q: x if x < y else 7), ("x > 3 ? 12 : 99", lambda x, y, p, q: 12 if x > 3 else 99), ("x != 0 ? y : 0", lambda x, y, p, q: y if x else 0), ("x != 0 ? 0 : y", lambda x, y, p, q: 0 if x else y),
    ("x < 0 ? -x : x", lambda x, y, p, q: abs(x)), ("x < 0 || y > 9", lambda x, y, p, q: x < 0 or y > 9), ("x < 0 && y > 9", lambda x, y, p, q: x < 0 and y > 9), ("!(x < y)", lambda x, y, p, q: not x < y),
    ("(x < 0) != (y < 0)", lambda x, y, p, q: (x < 0) != (y < 0)), ("(uint)x < (uint)y ? x : y", lambda x, y, p, q: min(u(x), u(y))), ("(uint)x > (uint)y ? x : y", lambda x, y, p, q: max(u(x), u(y))),
    ("(x << 5) | ((uint)x >> 11)", lambda x, y, p, q: u(x) << 5 | u(x) >> 11), ("(x << 4) + 3 | 64", lambda x, y, p, q: (x << 4) + 3 | 64), ("(x & 1) - 1 & y", lambda x, y, p, q: (x & 1) - 1 & y),
    # what opt.py rewrites: masks made of signs, two signs in a word, sums with numbers that cancel
    ("(x >> 15) & y", lambda x, y, p, q: y if x < 0 else 0), ("((uint)x >> 15) - 1 & y", lambda x, y, p, q: 0 if x < 0 else y), ("(x >> 15 | y >> 15) & 100", lambda x, y, p, q: 100 if x < 0 or y < 0 else 0),
    ("((x >> 15 | y >> 15) & 1) | 2 | (x >> 15 & y & 0x70)", lambda x, y, p, q: 2 + (x < 0 or y < 0) | (y & 0x70 if x < 0 else 0)), ("(x >> 15) + (x >> 15 & y)", lambda x, y, p, q: y - 1 if x < 0 else 0),
    ("(x & 0x8000) | (uint)(y & 0x8000) >> 1 | 1", lambda x, y, p, q: x & 0x8000 | (y & 0x8000) >> 1 | 1),
    ("((x & 0x8000) | (uint)(y & 0x8000) >> 1) + (((uint)x >> 15) * 5 ^ ((uint)y >> 15))", lambda x, y, p, q: (x & 0x8000 | (y & 0x8000) >> 1) + (u(x) >> 15) * 5 - (u(y) >> 15) + 2 * (~(u(x) >> 15) & u(y) >> 15)),
    ("[&] { int r = x + (y & 255) - 128; return (y + ((uint)x >> 8) - 128 - r) * r; }()", lambda x, y, p, q: (y + (u(x) >> 8) - x - (y & 255)) * (x + (y & 255) - 128)),
    ("F f + g", F2(0xA)), ("F f - g", F2(0xB)), ("F f * g", F2(0xC)), ("F -f", lambda x, y, p, q: p ^ 0x80000000), ("F f + 0.1f", lambda x, y, p, q: fop(0xA, p, enc(C.Fraction(0.1)))),
    ("F f * g + f", lambda x, y, p, q: fop(0xA, fop(0xC, p, q), p)), ("F f * g - f", lambda x, y, p, q: fop(0xB, fop(0xC, p, q), p)), ("F rcp(f)", lambda x, y, p, q: frcp_model.frcp(p, 1)), ("F 1.0f / f", lambda x, y, p, q: frcp_model.frcp(p, 1)),
    ("F g / f", lambda x, y, p, q: fop(0xC, q, frcp_model.frcp(p, 1))), ("F to_float(x)", lambda x, y, p, q: fop(0xE, u(x))), ("F (float)(uint)x", lambda x, y, p, q: enc(u(x))), ("to_int(f)", lambda x, y, p, q: fop(0xE, p, sub=1)),
    ("hi(f)", lambda x, y, p, q: p >> 16), ("f < g", lambda x, y, p, q: fl(p) < fl(q)), ("f > g", lambda x, y, p, q: fl(p) > fl(q)), ("f < 0", lambda x, y, p, q: fl(p) < 0),
    ("F f < g ? f : g", lambda x, y, p, q: enc(C.Fraction(min(fl(p), fl(q))))), ("F x < y ? f : 0.0f", lambda x, y, p, q: p if x < y else 0),
]
def walk(at, x, y):
    s = 0
    for k in range(at, at + 9):
        s = s * 3 + {0: x, 1: y}.get(k, 0xBAD)
    return s


def walk2(x, y):
    m = {70 + (x & 1) + 2 * k: 5 - k for k in range(5)}; m.update({80 + k: y for k in range(5)})
    return m.get(70, 0xBAD) * 100 + m.get(78, 0xBAD)


LOOPS = [
    ("int s = 0; int n = (x & 7) + 1; do { s += y; } while (--n != 0); o[0] = s;", lambda x, y: ((x & 7) + 1) * y),
    ("int s = 0; for (int i = 0; i < 5; i++) s += a[i & 1] * i; o[0] = s;", lambda x, y: 4 * y + 6 * x),
    ("int s = 0, n = x & 15; for (int i = 0; i < n; i++) s += i ^ y; o[0] = s;", lambda x, y: sum(i ^ y for i in range(x & 15))),
    ("int p = x, r = y, n = (y & 3) + 1; while (n) { int t = p; p = r; r = t; n--; } o[0] = p - r;", lambda x, y: (x - y) if (y & 3) + 1 & 1 == 0 else y - x),
    ("int i = thread_id() + (x & 7), e = i + 5 * 3, s = 0; do { s += i * y; i += 3; } while (all_differ(i, e)); o[0] = s;", lambda x, y: y * (5 * (x & 7) + 30)),
    ("mem<0, int> t(x & 1); int s = 0, n = 9; do { s = s * 3 + t[0]; t = t + 1; } while (--n != 0); o[0] = s;", lambda x, y: walk(x & 1, x, y)),
    ("mem<0, int> t(70 + (x & 1)); mem<0, int> v(80); int n = 5; do { t[0] = n; t = t + 2; v[0] = y; v = v + 1; } while (--n != 0); o[0] = o[6] * 100 + o[14];", lambda x, y: walk2(x, y)),
    ("int s = 1; if (x & 1) { s = y * 3; o[1] = 5; } else o[1] = 9; o[0] = s + 2;", lambda x, y: (y * 3 if x & 1 else 1) + 2),
    ("int s = 0, i = x & 3; do { int j = 3; do s += i + j; while (--j); i--; } while (i > 0); o[0] = s;", lambda x, y: sum(3 * i + 6 for i in range(1, (x & 3) + 1)) if x & 3 else 6),
    ("if (all_negative(x)) o[0] = 7; else o[0] = y;", lambda x, y: 7 if x < 0 else y),
    ("if (!all_negative(x | y)) o[0] = x - y; else { o[1] = 3; o[0] = 9; }", lambda x, y: 9 if x < 0 or y < 0 else x - y),
    ("int s = 0, n = 5; do { int k = x + n * 3000; if (all_negative(k)) s += 2; else { s += k & y; o[2] = s; } } while (--n != 0); o[0] = s;",
     lambda x, y: sum(2 if s16(x + n * 3000) < 0 else (x + n * 3000) & u(y) for n in range(1, 6))),
]
BAD = [("KERNEL(t)() { mem<0, int> o(64); if (thread_id() == 1) o[0] = 1; }", "branch depends"), ("KERNEL(t)() { mem<0, int> o(64); o[0] = o[1] / o[2]; }", "not supported"),
       ("KERNEL(t)() { mem<0, float> f(0); mem<0, int> o(64); o[0] = f[0] == f[1]; }", "compared with")]


def compiled(src, defs=()):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.cpp"); open(p, "w").write('#pragma GCC diagnostic ignored "-Wall"\n#include "tgpu.h"\n' + src)
        return shc.to_ir(p, defs)


def forms(t, lat=(6, 4, 20), bias=0, search=False):
    w, lb = asm.assemble(t, want_labels=True); e = lb.get("main", 0)
    n, _, e2 = sched.schedule(w, {}, lat, e, bias)
    return ((w, e), (n, e2)) + (((sched.schedule(w, {}, lat, search=300)[0], 0),) if search else ())


KERNELS = [("setup.cpp", "pairs", {"YBIT": 0, "HR": 1, "HB": 0, "CULL": c, "FLAT": f, "PART": p, "LIT": 1, "AWAY": 64, "MARK": 1, "SKIP": s}) for c, f, p, s in ((-1, 0, 0, 0), (1, 0, 0, 0), (1, 0, 0, 1), (0, 1, 1, 0), (0, 1, 1, 1), (0, 1, 2, 0), (0, 1, 2, 1), (1, 1, 0, 0), (1, 1, 0, 1))] + \
    [("vertex.cpp", n, {"STRIDE": 8, "VIEW": 32, "LA": "0x3f000000UL", "LB": "0x3e000000UL", "LC": "0xbe800000UL", "WX": "0x3f400000UL", "WY": "0x3f200000UL", "THR": "1638.f"}) for n in ("plain", "lit", "all", "light", "mix")] + [("vertex.cpp", "copy", {"COPY_W": 52, "COPY_H": 56, "COPY_TU": 46, "COPY_TV": 33, "COPY_S": 384})]


def kernels(rnd, n):
    """the frame's own kernels: memory after the search's order of the loop as after the compiler's, and as without opt.py's rewrites -> (runs, differences)"""
    with multiprocessing.Pool(int(os.environ.get("JOBS", "4"))) as pool:
        r = pool.map(kernel, [(k, n, rnd.random()) for k in range(len(KERNELS))], 1)
    return sum(a for a, _ in r), sum(b for _, b in r)


def kernel(a):
    k, n, seed = a; rnd = random.Random(seed); ran = bad = 0
    for f, name, d in KERNELS[k:k + 1]:
        one = shc.Slots(2, range(16, 30)); one.at.update({0x3F800000: 30, 0xBF800000: 31}); const = [0] * 30 + [0x3F800000, 0xBF800000]      # (as port.py has them)
        P = forms(shc.compile_shader(os.path.join(HERE, "..", "..", "..", "shaders", f), name, d, slots=one), (9, 5, 34) if f[0] == "s" else (6, 4, 20), search=True)
        o = os.environ.get("SHC_OPT"); os.environ["SHC_OPT"] = "0"      # and the same without opt.py and without constants of the frame
        P += forms(shc.compile_shader(os.path.join(HERE, "..", "..", "..", "shaders", f), name, d))[:1]
        os.environ.pop("SHC_OPT") if o is None else os.environ.update(SHC_OPT=o)
        for _ in range(max(1, n // 10)):
            data = {}; out = []; seed = rnd.random()
            for w, _ in P:
                g = random.Random(seed); m = Memory(data, g)
                for k, v in {0: 3, 1: 2, 2: 4, 3: 16, 4: 0x8000, 5: 4, 12: 32}.items():        # (the header: 3 turns)
                    m[1, k] = v
                run(w, m, 1, 2, const=const); out.append(dict(m)); ran += 1
            for k in set().union(*out):
                a = [o.get(k, data.get(k)) for o in out]
                if any(x != a[0] for x in a):
                    bad += 1; print(f"BAD {name} {d}: word {k}: {a}") if bad < 20 else None
    return ran, bad


class Memory(dict):
    """random numbers where nothing was written, the same for every program that shares `data`; floats near 1 in even words (their upper halves in odd ones)"""
    def __init__(self, data, g):
        self.data, self.g = data, g

    def __missing__(self, k):
        if k not in self.data:
            self.data[k] = random.Random(f"{k} {self.data.setdefault('seed', self.g.random())}").choice((0x3F80, 0x4010, 0xBF40, 0x3E80, 0x4120)) if k[1] & 1 else 64 * random.Random(f"{k}").randint(0, 511)
        return self.data[k]


def pixels(rnd, n):
    """shaders/pixel.cpp, as compiled and scheduled, against the reference model of sim/raster/run_raster.py (that of the hand-written shaders too, but for gself's look
    into the map) -> (runs, mismatches)"""
    sys.path[:0] = [os.path.join(HERE, "..", "..", "..", x) for x in ("sim/raster", "syn/host")]
    import port
    import run_setup as S
    import run_vtx as V
    RR = S.RR
    num = lambda lo, hi: enc(C.Fraction(rnd.choice([1, -1]) * rnd.uniform(lo, hi)))
    RR.FMA = 1; S.self_numbers = lambda *a: None
    port.model(V, S, RR, True)
    # gself's numbers: (X, Y, depth) to a texel in the map and a depth from the light of 600 .. 15600; t = 1 / depth is -1/3000 .. -1/33000
    near = lambda x: enc(C.Fraction(x * rnd.uniform(.9, 1.1)))
    N = dict(g=0, uc=near(-1e7), ua=near(-2e4), ud=near(49000), vc=near(-8e6), va=0, vb=near(-2e4), vd=near(35500), dc=near(-9e6), da=near(-3e4), db=near(-4e4), dd=near(3000))
    RR.SELF = dict(N=[N[k] for k in RR.SELF_REG], at=(0, 0, 256, 256), num=[(0, 0)] * 12)
    word = lambda u, v: (u >> 8) * 40503 + (v >> 8) * 30011 & 0xFFFF
    deep = lambda i: word((i & 255) << 8, i & 0xFF00) % 15000 + 600           # (the model reads the map as tex[...]; the shader the same words)
    class Map:
        __getitem__ = lambda self, i: deep(i)
    ran = bad = 0; seen = {}
    for name, axis in (("gtexi", 0), ("gdepth", 0), ("gtoon", 0), ("gself", 0), ("gself", 1), ("gself", 2)):
        RR.SELF["axis"] = axis; look = port.pixel(V, RR, port.numbers_of(RR), axis)
        t, frame = port.build_px(RR, name); frame = (frame + [0] * 16)[:16]
        P = forms(t, RR.SHADER_LAT, RR.SHADER_BIAS)
        for _ in range(n):
            q, want = [], []
            while len(q) < 3:
                px, py = rnd.randrange(320), rnd.randrange(240); o = [16 * p + rnd.randrange(-900, 900) for p in (px, py)]
                planes = [(num(1, 28000), num(.01, 4), num(.01, 4)) for _ in range(3)] + [(num(1, 9000), num(.01, 4), num(.01, 4))]
                if name == "gself":
                    planes[0] = (enc(C.Fraction(rnd.uniform(-29000, -7000))), *planes[0][1:])
                    if rnd.random() < .4:
                        planes[3] = (port.DARK, *planes[3][1:])
                z, u, v, l = RR.gen_attrs(planes, px, py, o)
                c = word(u, v) if name != "gself" else deep(v >> 8 << 8 | u >> 8)
                try:
                    c = {"gtexi": lambda: c, "gdepth": lambda: z ^ 0x8000, "gtoon": lambda: RR.toon_model(c, l), "gself": lambda: look(Map(), c, px, py, dict(gplanes=planes, org=o))}[name]()
                except AssertionError:                      # outside the map, or a number too large
                    continue
                seen[name] = seen.get(name, 0) + 1
                x, y = (S.i2f(16 * p + 8 - a) for p, a in zip((px, py), o))
                q.append(([a for p in planes for a in p] + [0] * 4 + frame, x, y, px, py)); want.append((c, z))
            for form, (w, e) in zip(("compiled", "scheduled"), P):
                got = run(w, {}, quads=q, entry=e, tex=word if name != "gself" else lambda u, v: deep(v >> 8 << 8 | u >> 8)); ran += 1
                if got != want:
                    bad += 1; print(f"BAD {name} ({form}): {got}, not {want}") if bad < 5 else None
    return ran, bad


def main():
    rnd = random.Random(5); n = int(sys.argv[1]) if len(sys.argv) > 1 else 40; bad = 0
    edge = [0, 1, -1, 5, 7, 8, 1000, 32767, -32768, -7]
    ints = [(x, y) for x in edge for y in edge] + [(rnd.randint(-32768, 32767), rnd.randint(-32768, 32767)) for _ in range(n)]
    fval = lambda: enc(C.Fraction(rnd.choice([1, -1]) * rnd.uniform(0.5, 2) * 2.0 ** rnd.randint(-6, 17)))
    ints = [(x, y, fval(), fval()) for x, y in ints]; ints[0] = (*ints[0][:2], enc(1), enc(1))
    # every operation on its own, then eight in one program (common parts, registers)
    head = "mem<0, int> a(0), o(64); mem<0, float> fa(16), fo(128); int x = a[0], y = a[1]; float f = fa[0], g = fa[1]; "
    st = [f"fo[{i}] = {c[2:]};" if c.startswith("F ") else f"o[{i}] = {c};" for i, (c, _) in enumerate(OPS[:64])]
    many = [list(range(i, min(i + 8, len(st)))) for i in range(0, len(st), 8)]
    P = [[i] for i in range(len(st))] + many
    ir = compiled("".join(f"KERNEL(t{k})() {{ {head}{' '.join(st[i] for i in q)} }}\n" for k, q in enumerate(P)) + "".join(f"KERNEL(l{k})() {{ {head}{s} }}\n" for k, (s, _) in enumerate(LOOPS)))
    def mem0(v):
        m = {(0, i): 0xBAD for i in range(300)}
        m.update({(0, 0): u(v[0]), (0, 1): u(v[1]), (0, 16): v[2] & 0xFFFF, (0, 17): v[2] >> 16, (0, 18): v[3] & 0xFFFF, (0, 19): v[3] >> 16})
        return m
    ran = 0
    for k, q in enumerate(P):
        for form, (w, _) in zip(("compiled", "scheduled"), forms(shc.compile_ir(ir, f"kn_t{k}"))):
            for v in ints if len(q) == 1 else ints[::4]:
                m = mem0(v); run(w, m); ran += 1
                for i in q:
                    fl_ = OPS[i][0].startswith("F "); want = int(OPS[i][1](*v)) & (0xFFFFFFFF if fl_ else 0xFFFF)
                    got = m[0, 128 + 2 * i] | m[0, 129 + 2 * i] << 16 if fl_ else m[0, 64 + i]
                    if got != want and not (fl_ and (got | want) << 1 & 0xFFFFFFFF == 0):       # (0 and -0 are equal)
                        bad += 1
                        if bad < 20:
                            print(f"BAD {OPS[i][0]} ({form}, {len(q)} together): x {v[0]} y {v[1]} f {v[2]:08x} g {v[3]:08x} -> {got:x}, not {want:x}")
    for k, (s, ref) in enumerate(LOOPS):
        for form, (w, _) in zip(("compiled", "scheduled", "searched"), forms(shc.compile_ir(ir, f"kn_l{k}"), search=True)):
            for v in ints:
                m = mem0(v); run(w, m); ran += 1
                if m[0, 64] != u(ref(v[0], v[1])):
                    bad += 1; print(f"BAD {s} ({form}): x {v[0]} y {v[1]} -> {m[0, 64]:x}, not {u(ref(v[0], v[1])):x}") if bad < 20 else None
    for s, why in BAD:
        try:
            shc.compile_ir(compiled(s), "kn_t"); bad += 1; print("BAD: compiled", s)
        except shc.Err as e:
            if why not in str(e):
                bad += 1; print(f"BAD: {s}: {e}")
    r, b = pixels(rnd, n); ran += r; bad += b
    r, b = kernels(rnd, n); ran += r; bad += b
    print(f"{'FAIL' if bad else 'PASS'}: {len(P) + len(LOOPS) + 4 + len(KERNELS)} programs, {ran} runs, mismatches={bad}")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
