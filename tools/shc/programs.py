#!/usr/bin/env python3
"""shaders/toon.cpp, toon_first.cpp and other programs for the same (tools/shc/same: by hand, or by tools/shc) on the same made-up launches, by tools/shc/sim32.py: every word of the memory has to be the same.
python3 tools/shc/programs.py [launches, default 3]     prints instructions of the program and instructions run a warp"""
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", ".."); SAME = os.path.join(HERE, "same")
sys.path[:0] = [HERE, os.path.join(ROOT, "sim")]
import numpy as np                                          # noqa: E402
import cpp as shc                                               # noqa: E402
import sim32                                                # noqa: E402

U, FL = np.uint32, np.float32; FAR = 0x200000               # (as the toon demo's launches have them: whole memory from here on)
fb = lambda x: np.asarray(x, FL).view(U)
half = lambda a, b: (np.asarray(a).astype(np.int64) & 0xFFFF | (np.asarray(b).astype(np.int64) & 0xFFFF) << 16).astype(U)


def hand(name):
    return "\n".join(x.split(";")[0].rstrip() for x in open(os.path.join(SAME, name + ".s")))


def first_vs(r, n):
    mem = r.integers(0, 2 ** 32, 0x20000, U); far = np.zeros(1 << 21, U); c = np.zeros(16, U)
    for i in range(n):
        s = 0x10000 + 16 * i; mem[s: s + 3] = fb(r.uniform(-10, 10, 3)); mem[s + 3: s + 6] = fb(np.rint(r.uniform(-127, 127, 3))); mem[s + 6] = fb(r.uniform(-60, 90))
    a = r.uniform(0, 6.28); c[:15] = fb([45., np.cos(a), -np.sin(a), np.sin(a), 5120., 9000., 3840., -9000., 30000., -90000., .004, .006, -.004, .17, -.17]); c[15] = r.integers(0, 4000)
    return mem, far, c


def first_setup(r, n):
    """corners near each other in the vertex memory's places, every way through the program"""
    mem = r.integers(0, 2 ** 32, 0x20000, U); far = np.zeros(1 << 21, U); c = np.zeros(16, U); nv = 480; at = 0x6000
    x = r.integers(-300, 9000, nv); y = r.integers(-300, 7000, nv); g = np.arange(nv) // 6; x = x[g * 6] + r.integers(-90, 90, nv); y = y[g * 6] + r.integers(-90, 90, nv)
    v = mem[at: at + 4 * nv].reshape(nv, 4); v[:, 0] = half(x, y); v[:, 1] = half(r.integers(-20000, 20000, nv), r.integers(0, 2, nv)); v[:, 2] = fb(r.uniform(-3000, 3000, nv)) & 0xFFFFFFC0; v[:, 3] = half(x + r.integers(-20, 20, nv), y + r.integers(-20, 20, nv))
    for i in range(n):
        s = mem[0x10000 + 32 * i:][:32]; k = 6 * r.integers(0, nv // 6) + r.permutation(6)[:4]; k[3] = k[0] if r.random() < .2 else k[3]; p = 2 * (at + 4 * k); s[0], s[1] = p[0] | p[1] << 16, p[2] | p[3] << 16
        s[[2, 3, 4, 5, 6, 7, 16, 17, 20, 23]] = fb(np.rint(r.uniform(-9000, 9000, 10))); s[18] = r.choice([0, 1, 2, 3, 2, 2]); s[19] = r.choice([0, 0, 1 + n + i])
    c[0], c[1], c[4] = (0x400000 | w * 2 for w in (0x88400, 0xF8000, 0x88000)); c[2:4] = fb([.25, 3.5]); return mem, far, c


def toon_vs(r, n):
    mem, far, c = first_vs(r, n); c[15] = 0xC000 + 8 * r.integers(0, 200); return mem, far, c


def toon_setup(r, n):
    mem, far, c = first_setup(r, n)
    for i in range(n):
        s = mem[0x10000 + 32 * i:][:32]; two = s[19] != 0; s[18] = r.choice([0, 1, 2, 3, 3, 3]) | 4 * two
    return mem, far, c


def toon_light_vs(r, n):
    mem, far, c = first_vs(r, n); c[:11] = fb([512., 9., -21., 1024., 21., 9., 30., 13., 700., -700., -990.]); c[15] = 0xC000 + 8 * r.integers(0, 200); return mem, far, c


def toon_light_setup(r, n):
    return first_setup(r, n)


def toon_vs_shadow(r, n):
    """places that stay in the map of depths"""
    mem, far, c = first_vs(r, n); far[:] = r.integers(0, 2 ** 32, 1 << 21, U)
    for i in range(n):
        s = 0x10000 + 16 * i; mem[s: s + 3] = fb(r.uniform(-3, 3, 3))
    a, l = r.uniform(0, 6.28), 182.; c[0] = fb(.03); c[10:15] = fb([l * np.cos(a), l, l * np.sin(a), .1, .0005]); c[15] = 0xC000 + 8 * r.integers(0, 200); return mem, far, c


# name -> (its launches, threads, the source)
CASES = {"first_vs": (first_vs, 252, "toon_first.cpp"), "first_setup": (first_setup, 252, "toon_first.cpp"), "toon_vs": (toon_vs, 252, "toon.cpp"), "toon_setup": (toon_setup, 252, "toon.cpp"),
         "toon_light_vs": (toon_light_vs, 252, "toon.cpp"), "toon_light_setup": (toon_light_setup, 252, "toon.cpp"), "toon_vs_shadow": (toon_vs_shadow, 252, "toon.cpp")}


def run(text, mem, far, c, n, warp=4):
    m = sim32.Machine(text, mem.copy(), fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in c])); m.far = far.copy(); keep = sim32.Warp.space, sim32.FAR
    try:
        sim32.FAR = FAR; sim32.Warp.space = lambda self, s, w, k: (self.m.far, w - FAR) if w >= FAR else (self.m.mem, w); m.run(n, {}, warp=warp)
    finally:
        sim32.Warp.space, sim32.FAR = keep
    return m


def compare(name, launches=3, text=None):
    """-> (instructions run a warp by the hand-written program, by ours, what differs or None)"""
    make, n, _ = CASES[name]; h = hand(name); a = b = 0
    for seed in range(launches):
        r = np.random.default_rng(seed); s = make(r, n); p, q = run(h, *s, n), run(text, *s, n); a += p.steps; b += q.steps
        nan = lambda x: np.where(x & 0x7FFFFFFF > 0x7F800000, U(0x7FC00000), x)
        for what, x, y in (("memory", p.mem, q.mem), ("SDRAM", p.far, q.far)):
            d = np.nonzero(nan(x) != nan(y))[0]
            if len(d):
                return a, b, f"launch {seed}, {what}: {len(d)} words, first {int(d[0]):x}: {int(y[d[0]]):08x}, there {int(x[d[0]]):08x}"
    k = launches * (n // 4); return a / k, b / k, None


def one(job):
    name, order, n = job; count = lambda t: sum(bool(l.strip()) and not l.strip().endswith(":") for l in t.split("\n"))
    p = shc.compile_shader(os.path.join(ROOT, "shaders", CASES[name][2]), name, order=order); a, b, e = compare(name, n, p.text)
    return e, f"{name}{' ordered' * order}: there {count(hand(name))} instructions, {a:.1f} run a warp; compiled {count(p.text)}, {b:.1f}: {e or 'the same memory'}"


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    with ProcessPoolExecutor(int(os.environ.get("JOBS", os.cpu_count()))) as pool:
        r = list(pool.map(one, [(name, order, n) for name in CASES for order in (True, False)]))
    print("\n".join(t for _, t in r)); bad = sum(bool(e) for e, _ in r); print(f"{'FAIL' if bad else 'PASS'}: {len(r)} programs, {bad} differ"); sys.exit(bool(bad))


if __name__ == "__main__":
    main()
