#!/usr/bin/env python3
"""GLSL (glsl/) through a real glslang, for both targets, on sim32.py against Python: python3 tools/spv/test_glsl.py [seeds, default 1]      (JOBS=4 ONLY="quads.frag scan.comp")
> Needs glslang; with SPIRV-Tools each module is validated, and tried after spirv-opt -O too. The shaders that shaders/ has by hand are checked by test.py's functions, the others here."""
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import traceback
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sim32
import spirv
import test
from test_ops import b_of, clz, f_of, half, rev, s32

U, FL = np.uint32, np.float32
ENVS = ("vulkan1.0", "vulkan1.1", "vulkan1.2", "vulkan1.3")
lerp = lambda a, b, t: a + (b - a) * t
clamp = lambda x, a=0., b=1.: min(max(x, a), b)
k138 = lambda sh: sh.info if "words" in sh.info else None


def modules(at, only=()):
    """-> {name: [(how, module)]}"""
    out = {}; run = lambda *a: subprocess.run(a, capture_output=True, text=True); val, opt, dis = (shutil.which(x) for x in ("spirv-val", "spirv-opt", "spirv-dis"))
    for f in sorted(os.listdir(os.path.join(HERE, "glsl"))):
        if only and f not in only:
            continue
        l = out[f] = []
        for e in ENVS:
            p = os.path.join(at, f"{f}.{e}.spv"); r = run(shutil.which("glslang") or "glslangValidator", "-V", "--target-env", e, *(["-g"] if e == "vulkan1.1" else []), "-o", p, os.path.join(HERE, "glsl", f))
            if r.returncode:
                raise SystemExit(f"{f}: {r.stdout}")
            l.append((e, p))
            if opt:
                q = p[:-4] + ".O.spv"; assert run(opt, "-O", p, "-o", q).returncode == 0; l.append((e + " -O", q))
        for how, p in l:
            assert not val or run(val, "--target-env", how.split()[0], p).returncode == 0, p
        l[:] = [(h, open(p, "rb").read()) for h, p in l]
        if dis:                                             # what spirv-dis writes, back through our assembler
            l += [(h + " as text", spirv.assemble(run(dis, p).stdout)) for h, p in ((ENVS[0], os.path.join(at, f"{f}.{ENVS[0]}.spv")),)]
    return out


def machine(sh, mem, c, T=(), **kw):
    return sim32.Machine(sh.text, mem, c, T, frame=sh.info["frame"], shared=sh.info["shared"], k138=k138(sh), **kw)


class Draw:
    """64 pixels in quads of a triangle; planes: {(location, component): number (flat) or (kind, at the origin, step in x, in y)}"""
    N = 64; PX = np.array([2 * (k // 4 % 8) + k % 2 for k in range(64)]); PY = np.array([2 * (k // 32) + k // 2 % 2 for k in range(64)])

    def __init__(self, rnd, sh, planes, mem, c, warp, fp18, front=1, **kw):
        f = rnd.uniform; self.iw = [f(.5, 1), f(-4e-3, 4e-3), f(-4e-3, 4e-3)]; self.z = [f(.2, .8), 1e-3, -1e-3]; self.planes = planes; T = np.zeros(256, U); T[:6] = test.fbits([*self.z, *self.iw]); self.rgb = sh.color
        for v in sh.info["varyings"]:
            p = front if v.get("builtin") else planes[v["location"], v["component"]]; T[v["tri"]: v["tri"] + 3] = [p if isinstance(p, int) else b_of(p), 0, 0] if not isinstance(p, tuple) else test.fbits(p[1:])
            if v["kind"] == "flat":
                T[v["tri"] + 1: v["tri"] + 3] = 0
            assert v.get("builtin") or v["kind"] == (p[0] if isinstance(p, tuple) else "flat")
        self.cover = np.array([rnd.random() < .85 for _ in range(self.N)]); m = machine(sh, mem, c, T, fp18=fp18, **kw); self.got = m.run(self.N, dict(dx=self.PX * 1., dy=self.PY * 1., px=self.PX, py=self.PY, cover=self.cover, front=front), warp=max(warp, 4)); self.k138 = k138(sh); self.fp18 = fp18

    def at(self, k, j):
        p = self.planes[k]
        if not isinstance(p, tuple):
            return p
        g = lambda q: q[0] + q[1] * self.PX[j] + q[2] * self.PY[j]; return g(p[1:]) / (g(self.iw) if p[0] == "perspective" else 1)

    def quad(self, f, j):
        """f's differences in x and y"""
        return f(j | 1) - f(j & ~1), f(j | 2) - f(j & ~2)

    def check(self, f, slack=.02):
        """f(pixel) -> None: discarded, "?": too close to a limit, or (colour, depth or None)"""
        bad = []; drawn = 0
        for j in range(self.N):
            w = f(j) if self.cover[j] else None; g = self.got[j]
            if w == "?":
                continue
            if w is not None and w[1] is not None and self.k138 and w[1] > .9999:
                w = None if g is None else w                # (the far end of the depth is never drawn)
            if w is None or g is None:
                if (w is None) != (g is None):
                    bad.append((j, "drawn" if w is None else "not drawn", bool(self.cover[j]), w))
                continue
            drawn += 1; c, z = w; z = self.z[0] + self.z[1] * self.PX[j] + self.z[2] * self.PY[j] if z is None else clamp(z); c = [*c, 1.][:4] if len(c) < 4 else c
            q = [((g[0] >> s & k) / k, k) for s, k in (((11, 31), (5, 63), (0, 31)) if self.rgb == "rgb565" else ((0, 255), (8, 255), (16, 255), (24, 255)))]
            if any(abs(x - clamp(y)) * k > .5 + (.1 if self.fp18 else slack) for (x, k), y in zip(q, c)) or abs(clamp(g[1]) - z) > 1e-4:
                bad.append((j, [x for x, _ in q], c, g[1], z))
        return bad + ([] if drawn else ["nothing drawn"])


def compiled(mod, st, nreg):
    st = {**st, "color": "rgb565" if nreg is None else "rgba8"}; sh = test.compile(mod, st, nreg=nreg); sh.color = st["color"]
    assert nreg is not None or set(sh.info["missing"]) <= ({"BARRIER"} if test.WARP[0] % math.prod(sh.info["local"]) else set()), sh.info["missing"]
    return sh


# ---- the shaders: (random numbers, module, threads of a warp, registers (None: 138K), 18 bits?) -> (the program, what differs)
def quads(rnd, mod, warp, nreg, fp18):
    sh = compiled(mod, {}, nreg); bad = []; f = rnd.uniform
    for mode in (0, 1, 2):
        d = Draw(rnd, sh, {(0, 0): ("linear", f(-.5, .5), f(-.2, .2), f(-.2, .2)), (0, 1): ("linear", f(-.5, .5), f(-.2, .2), f(-.2, .2)), (1, 0): mode, (2, 0): ("perspective", f(.3, .5), f(-.03, .03), f(.05, .08) * rnd.choice((1, -1)))}, np.zeros(1, U), test.const(sh), warp, fp18)
        x, y, a = ((lambda j, k=k: d.at(k, j)) for k in ((0, 0), (0, 1), (2, 0))); q = lambda j: x(j) * y(j) + .25 * x(j); late = lambda j: 2 * a(j) * x(j) + y(j)
        def want(j):
            m = [a(j) - .1, 3.3 - 4 * a(j)] + ([.9 - x(j)] if mode == 2 else [])
            if min(map(abs, m)) < 1e-3:
                return "?"
            dq, dl, w = d.quad(q, j), d.quad(late, j), d.quad(lambda j: late(j) + q(j), j); s = -1 if mode == 2 else 1
            return None if min(m) < 0 else ([dq[mode == 1] + .5, s * dl[0] + .5, s * dl[1] + .5, a(j)], abs(w[0]) + abs(w[1]))
        bad += [(mode, x) for x in d.check(want)]
    return sh, bad


def cutout(rnd, mod, warp, nreg, fp18):
    f = rnd.uniform; bad = []
    for diff in (0, 1):                                     # without differences a discarded pixel goes straight to the end
        sh = compiled(mod, {"spec": {0: diff}}, nreg); d = Draw(rnd, sh, {(0, 0): ("perspective", f(.1, .3), f(-.02, .03), f(-.03, .03)), (0, 1): ("perspective", f(.09, .12), f(-.004, .004), f(-.006, .006))}, np.zeros(1, U), test.const(sh, {}, [3]), warp, fp18); X, Y = ((lambda j, k=k: d.at((0, k), j)) for k in (0, 1))
        def find(x):
            m = 9.
            while True:
                m = min(m, abs(x - .9), abs(x - .65), abs(x - .8))
                if x > .9:
                    return None, m
                x += .15
                if .65 < x < .8:
                    return x, m
        def want(j):
            r, m = find(X(j)); y = Y(j); m = min(m, abs(y - .6), abs(y - .1), *(abs(y * k - .5) for k in (1, 2)))
            if m < 2e-3:
                return "?"
            if r is None or y > .6 or y < .1 or any(y * k > .5 for k in (1, 2)):
                return None
            q = d.quad(lambda j: X(j) * Y(j), j)[0] * 8 if diff else 0; return [r, y, q + .5], None
        bad += [(diff, x) for x in d.check(want)]
    return sh, [x for x in bad if x[1] != "nothing drawn" or len(bad) > 1]


def demote(rnd, mod, warp, nreg, fp18):
    sh = compiled(mod, {}, nreg); f = rnd.uniform; d = Draw(rnd, sh, {(0, k): ("perspective", f(.2, .5), f(-.02, .03), f(-.05, .06)) for k in range(3)}, np.zeros(1, U), test.const(sh), warp, fp18); v = lambda j: [d.at((0, k), j) for k in range(3)]
    def t(j):
        x, y, z = v(j); return ((y * z) * .5 + x) * .5 + x
    def want(j):
        x, _, z = v(j); q = d.quad(t, j); return "?" if min(abs(x - .3), abs(z - .7)) < 1e-3 else None if x < .3 or z > .7 else ([abs(q[0]) * 4, (abs(q[0]) + abs(q[1])) * 4, z * 4], None)
    return sh, d.check(want)


def lit(rnd, mod, warp, nreg, fp18):
    sh = compiled(mod, {}, nreg); f = rnd.uniform; unit = lambda v: np.array(v) / np.linalg.norm(v); eye = [f(-2, 2), f(-2, 2), 4., 1.]; turn = np.array([[f(-1, 1) for _ in range(3)] for _ in range(3)]) + 2 * np.eye(3); base = [f(.3, 1) for _ in range(3)]; shine = f(2, 20); count = rnd.randint(1, 3); bad = []
    L = [(unit([f(-1, 1), f(-1, 1), f(.1, 1)]), f(.2, .8), [f(0, 1) for _ in range(3)]) for _ in range(3)]; mem = np.zeros(64, U); mem[:4] = test.fbits(eye); mem[40] = count
    for c in range(3):
        mem[4 + 4 * c: 7 + 4 * c] = test.fbits(turn[:, c]); mem[16 + 8 * c: 16 + 8 * c + 7] = test.fbits([*L[c][0], L[c][1], *L[c][2]])
    for front in (0, 1):
        P = {(k // 3, k % 3): ("perspective", f(-.5, .5) + (.7 if front else -.7) * (k == 2), f(-.05, .05), f(-.05, .05)) for k in range(6)}; d = Draw(rnd, sh, P, mem, test.const(sh, {(0, 0): (0, 164)}, [*test.fbits(base), b_of(shine)]), warp, fp18, front)
        def want(j):
            n = unit(turn @ [d.at((0, k), j) for k in range(3)]) * (1 if front else -1); v = unit(np.array(eye[:3]) - [d.at((1, k), j) for k in range(3)]); c = np.array(base) * .1; spec = 0.
            for w, p, col in L[:count]:
                x = n @ w
                if abs(x) < 1e-3:
                    return "?"
                if x > 0:
                    r = -w + 2 * x * n; spec += max(r @ v, 0.) ** shine * p; c = c + np.array(base) * np.array(col) * x * p
            t = clamp((spec - .2) / .8); c = c + (1 - c) * t * t * (3 - 2 * t); return [clamp(x) ** (1 / 2.2) for x in c], None
        bad += [(front, x) for x in d.check(want, .05)]
    return sh, bad


class Image:
    def __init__(self, rnd, w, h):
        self.w, self.h, self.t = w, h, [rnd.getrandbits(32) for _ in range(w * h)]

    def texel(self, x, y):
        return [(self.t[y * self.w + x] >> 8 * k & 255) / 255 for k in range(4)]

    def four(self, u, v, wrap, off=(0, 0)):
        e = (lambda i, n: i % n) if wrap == "repeat" else (lambda i, n: min(max(i, 0), n - 1)) if wrap == "clamp" else (lambda i, n: (lambda k: k if k < n else 2 * n - 1 - k)(i % (2 * n))); x, y = u * self.w - .5, v * self.h - .5; x0, y0 = math.floor(x), math.floor(y)
        return [self.texel(e(x0 + i + off[0], self.w), e(y0 + j + off[1], self.h)) for j in (0, 1) for i in (0, 1)], x - x0, y - y0

    def linear(self, u, v, wrap):
        t, a, b = self.four(u, v, wrap); return [lerp(lerp(t[0][k], t[1][k], a), lerp(t[2][k], t[3][k], a), b) for k in range(4)]

    def nearest(self, u, v, off=(0, 0)):
        x, y = u * self.w, v * self.h; return None if min(abs(x - round(x)), abs(y - round(y))) < 2e-2 else self.texel(min(max(math.floor(x) + off[0], 0), self.w - 1), min(max(math.floor(y) + off[1], 0), self.h - 1))


def lookups(rnd, mod, warp, nreg, fp18):
    bad = []; f = rnd.uniform; far = nreg is None and rnd.random() < .5; I = {(0, 0): Image(rnd, 8, 16), (0, 2): Image(rnd, 9, 5), (0, 3): Image(rnd, 7, 6), (0, 4): Image(rnd, 5, 3), (0, 5): Image(rnd, 6, 4)}; I[0, 5].t = [b_of(rnd.uniform(0, 1)) for _ in range(24)]; at = 16; mem = [0xDEADBEEF] * 16; A = {}
    for k, i in I.items():
        A[k] = ((0x800000 if far else 0) + 4 * at, 4 * len(i.t), i.w, i.h); at += len(i.t); mem += i.t
    mem = np.array(mem, U)
    for what in range(12):
        wrap = rnd.choice(("repeat", "clamp", "mirror")); st = {"spec": {0: what}, "images": {(0, 1): dict(filter="linear", wrap=wrap), (0, 2): dict(filter="nearest", wrap="clamp"), (0, 4): dict(format="r32ui"), (0, 5): dict(filter="linear", wrap="clamp", format="r32f")}}; sh = compiled(mod, st, nreg); c = test.const(sh, {k: v for k, v in A.items() if k in sh.info["descriptors"]})
        if (0, 2) in sh.info["descriptors"]:
            a = sh.info["descriptors"][0, 2] // 4 + 4; c[a: a + 3] = A[0, 3][0], A[0, 3][1], A[0, 3][2] | A[0, 3][3] << 16
        wide = 1.5 if what in (0, 3) else .5; d = Draw(rnd, sh, {(0, k): ("perspective", f(.1, .3) if wide < 1 else f(-1, 1), f(.01, .03), f(.01, .03)) for k in range(2)}, mem if not far else np.zeros(1, U), c, warp, fp18, far=mem if far else None)
        def want(j):
            u, v = d.at((0, 0), j), d.at((0, 1), j); ids = I[0, 4]; x, y = int(d.PX[j]) % ids.w, int(d.PY[j]) % ids.h; r = None
            if what in (0, 3):
                r = I[0, 0].linear(u, v, wrap)
            elif what == 1:
                r = I[0, 3].nearest(u, v, (1, -1))
            elif what == 2:
                t, a, b = I[0, 2].four(u, v, "clamp"); r = None if min(a, b, 1 - a, 1 - b) < 2e-2 else [t[k][1] for k in (2, 3, 1, 0)]
            elif what == 4:
                r = I[0, 2].texel(x + 1, y)
            elif what == 5:
                r = [(ids.t[y * ids.w + x] >> s & 255) / 255 for s in (0, 8, 16)] + [1.]
            elif what == 7:
                g = lambda i, y, n: None if min(abs(4 * y - round(4 * y)), i.h - 4 * y) < 1e-2 else [sum(i.texel(k, math.floor(4 * y))[c] for k in range(n)) / n for c in range(4)]; p, q = g(I[0, 2], v, 2), g(I[0, 3], u, 3); r = p and q and [(a + b) / 2 for a, b in zip(p, q)]
            elif what == 8:
                q = [I[0, 2].four(u, v, "clamp", o) for o in ((0, 0), (1, 2), (-1, 0), (2, -1))]; r = None if min(q[0][1], q[0][2], 1 - q[0][1], 1 - q[0][2]) < 2e-2 else [t[0][0][2] for t in q]
            elif what == 9:
                i = I[0, 5]; i.texel = lambda x, y: [f_of(i.t[y * i.w + x])] * 4; t, a, b = i.four(u, v, "clamp"); s = lambda ref: [float(ref <= x[0]) for x in t]; pcf = lambda q: lerp(lerp(q[0], q[1], a), lerp(q[2], q[3], a), b)
                r = None if min(a, b, 1 - a, 1 - b) < 2e-2 else [s(.5)[k] * .75 + pcf(s(.25)) * .125 + pcf(s(.75)) * .125 for k in (2, 3, 1, 0)]
            elif what == 10:
                r = I[0, 2 + (x & 1)].nearest(u, v)
            elif what == 11:
                q = [d.quad(lambda j: d.at((0, k), j) * (9, 5)[k], j) for k in (0, 1)]; r = [.5, math.log2(max(math.hypot(q[0][k], q[1][k]) for k in (0, 1))) * .1 + .5, 1., 1.]
            else:
                p, q = I[0, 3].nearest(2 * u, 2 * v), I[0, 0].linear(v, u, wrap); r = p and [(a + b) / 2 for a, b in zip(p, q)]
            return "?" if r is None else (r, None)
        bad += [(what, wrap, x) for x in d.check(want, .05)]
    return sh, bad


def wave(rnd, mod, warp, nreg, fp18):
    f = lambda a=-1.5, b=1.5: rnd.uniform(a, b); n = 16; st = {"vertex": {0: dict(binding=0, stride=32, offset=0, format="rgba32f"), 1: dict(binding=0, stride=32, offset=16, format="rgb32f"), 2: dict(binding=0, stride=32, offset=28, format="rgba8")}}; sh = compiled(mod, st, nreg); bad = []
    mats = [np.array([[f() for _ in range(4)] for _ in range(4)]) for _ in range(3)]
    for m in mats[1:]:
        m[:3, :3] += 4 * np.eye(3); m[3] = 0, 0, 0, 1
    time, size = f(0, 3), [f(), f()]; mem = np.zeros(1024, U); mem[:51 + 1] = test.fbits([*(x for m in mats for x in m.T.ravel()), time, 0, *size]); V = []; r = sh.info["record"]; mem[960: 960 + len(sh.data)] = sh.data
    for v in range(n):
        p, q, c = [f(), f(), f(), 1.], [f() for _ in range(3)], rnd.getrandbits(32); V.append((p, q, c)); mem[64 + 8 * v: 72 + 8 * v] = [*test.fbits(p + q), c]
    for inst in (0, 1, 2):
        machine(sh, mem, test.const(sh, {(0, 0): (0, 208)}, b160=256, b148=3840), fp18=fp18).run(n, dict(vertex=np.arange(n), instance=inst, vout=2048 + np.arange(n) * r), warp=warp); m = mats[1 + (inst & 1)]
        for v, (p, q, c) in enumerate(V):
            w = m @ p; w[1] += math.sin(w[0] * 2 + time) * .25 + math.cos(w[2] + time) * .125; pos = mats[0] @ w; nn = np.linalg.inv(m[:3, :3]).T @ q; uv = [(v & 1) * size[0], (v >> 1 & 1) * size[1]]; col = [(c >> 8 * k & 255) / 255 for k in (2, 1, 0, 3)]
            want = {("Position", j): pos[j] for j in range(4)} | {("PointSize", 0): 1. + v % 3} | {(0, j): nn[j] for j in range(3)} | {(1, j): uv[j] for j in range(2)} | {(2, j): col[j] for j in range(4)} | {(3, 0): math.sqrt(sum(x * x for x in w[:3])), (4, 0): math.atan2(w[1], w[0])}; seen = 0
            for o in sh.info["outputs"]:
                k = (o["builtin"], o["word"] if o["builtin"] == "Position" else 0) if o["builtin"] else (o["location"], o["component"]); g = f_of(int(mem[512 + (v * r) // 4 + o["word"]])); seen += k in want
                if k in want and not test.close(g, want[k], 5e-3 if fp18 else 1e-4) and not (k == (4, 0) and abs(abs(g - want[k]) - 2 * math.pi) < 1e-2):
                    bad.append((inst, v, k, g, want[k]))
            if seen != len(want):
                bad.append(("outputs missing", seen))
    return sh, bad


def scan(rnd, mod, warp, nreg, fp18):
    bad = []
    for kind in range(4):
        n = rnd.choice((8, 16)); sh = compiled(mod, {"spec": {0: n}}, nreg); assert sh.info["local"][0] == n; v = [rnd.getrandbits(rnd.choice((3, 16, 32))) for _ in range(48)]; seed = rnd.getrandbits(32); mem = np.zeros(80, U); mem[:48] = v; mem[64: 64 + len(sh.data)] = sh.data
        make = [lambda x: x & (0xFF, 0xFFFF, 0xF0F0F0F0, 0xFFFFFFFF)[x >> 30], lambda x: 31 - clz(x) + ((x >> 4 & 127) << 8), lambda x: rev(x) ^ seed, lambda x: x.bit_count() ^ seed][kind]
        test.dispatch(sh, mem, test.const(sh, {(0, 0): (0, 192)}, [seed, kind], b148=256), (48 // n, 1, 1), warp); w = [sum(make(x) for x in v[k // n * n: k + 1]) % 2 ** 32 for k in range(48)]; bad += [(kind, n, k, int(g), x) for k, (g, x) in enumerate(zip(mem, w)) if g != x]
    return sh, bad


def images(rnd, mod, warp, nreg, fp18):
    w, h = rnd.randint(5, 8), rnd.randint(3, 6); n = w * h; st = {"images": {(0, 3): dict(filter="linear", wrap="clamp")}}; sh = compiled(mod, st, nreg); H = [rnd.randint(0, 64) / 64 for _ in range(n)]; B = [rnd.getrandbits(32) for _ in range(n)]; S = Image(rnd, w, h)
    mem = np.concatenate([test.fbits(H), np.zeros(n, U), np.array(B + S.t, U)]); test.dispatch(sh, mem, test.const(sh, {(0, k): (4 * n * k, 4 * n, w, h) for k in range(4)}), (2, 3, 1), warp, fp18=fp18); bad = []; hf = lambda x: next(k for k in range(0x8000) if half(k) == x)
    for k in range(n):
        x, y = k % w, k // w; l, r = H[y * w + max(x - 1, 0)], H[y * w + min(x + 1, w - 1)]; d = [l - r, .5, .25]; e = math.sqrt(sum(a * a for a in d)); want = [a / e * .5 + .5 for a in d] + [S.texel(x, y)[3]]; b = (hf(l) | hf(r) << 16) ^ S.t[k] ^ B[k] ^ (l > r)
        if any(abs((int(mem[n + k]) >> 8 * j & 255) - 255 * a) > .55 for j, a in enumerate(want)) or int(mem[2 * n + k]) != b:
            bad.append((k, hex(mem[n + k]), [round(255 * a) for a in want], hex(mem[2 * n + k]), hex(b)))
    return sh, bad


def nested(rnd, mod, warp, nreg, fp18):
    depth, flip, scale = rnd.choice((2, 4, 6)), rnd.random() < .5, rnd.choice((1., 1.5)); sh = compiled(mod, {"spec": {1: depth, 2: flip, 3: scale}}, nreg); nodes = [[0., 0., 2., 2., 1, rnd.getrandbits(16)]]; k = 0; bad = []
    while k < len(nodes):                                   # boxes cut in two that overlap a little
        x0, y0, x1, y1, _, tag = nodes[k]
        if len(nodes) < 24 and x1 - x0 > .3:
            nodes[k][4] = len(nodes); m, o = (x0 + x1) / 2, (y0 + y1) / 2; nodes += [[x0, y0, m + .125, y1, 0, rnd.getrandbits(16)], [m - .125, y0, x1, o + .125, 0, rnd.getrandbits(16)]]
        else:
            nodes[k][4] = -1
        k += 1
    P = [[rnd.uniform(0, 1.3), rnd.uniform(0, 1.3)] for _ in range(8)]; on = [rnd.randrange(2) for _ in range(2)]; mem = np.zeros(400, U); G = 4
    for k, q in enumerate(nodes):
        mem[6 * k: 6 * k + 6] = [*test.fbits(q[:4]), q[4] & 0xFFFFFFFF, q[5]]
    for k, p in enumerate(P):
        mem[200 + 4 * k: 202 + 4 * k] = test.fbits(p)
    mem[232: 234] = on; test.dispatch(sh, mem, test.const(sh, {(1, 0): (0, 800), (1, 1): (1024, 16 * 8 * G), (0, 2): (800, 136)}), (G, 1, 1), warp, fp18=fp18)
    for g in range(G):
        for l in range(8):
            p = [x * scale + g * .125 for x in P[l]]; p = p[::-1] if flip else p; st = [0]; c = [0, 0, 0]; s = 0.; near = False
            while st:
                n = nodes[st.pop()]; near |= any(abs(p[k & 1] - n[k]) < 1e-3 for k in range(4))
                if not (p[0] >= n[0] and p[1] >= n[1] and p[0] < n[2] and p[1] < n[3]):
                    continue
                c = [c[0] + 1, c[1] + (n[4] < 0), c[2] + n[5] % 5 - 2]; s += (n[2] - n[0]) * (n[3] - n[1])
                if n[4] < 0:
                    continue
                if len(st) + 2 > depth:
                    break
                st += [n[4], n[4] + 1]
            want = [s, *((-x if q else x) for x, q in zip(c, (0, on[1], not on[0])))]; got = [f_of(int(x)) for x in mem[256 + 4 * (8 * g + l): 260 + 4 * (8 * g + l)]]
            if not near and any(not test.close(a, b, 1e-4 if fp18 else 1e-5) for a, b in zip(got, want)):
                bad.append((g, l, got, want))
    return sh, bad


def copies(rnd, mod, warp, nreg, fp18):
    sh = compiled(mod, {}, nreg); n = 16; bad = []; w = [[float(rnd.randint(-9, 9)) for _ in range(10)] + [rnd.randrange(4), rnd.randrange(2)] for _ in range(n)]; mem = np.zeros(20 * n, U)
    for k, x in enumerate(w):
        mem[12 * k: 12 * k + 12] = [*test.fbits(x[:10]), *x[10:]]
    test.dispatch(sh, mem, test.const(sh, {(0, 0): (0, 48 * n), (0, 1): (48 * n, 32 * n)}), (n // 4, 1, 1), warp)
    for t, x in enumerate(w):
        a = [x[2 * k: 2 * k + 2] for k in range(4)]; b, k, same = x[8:10], x[10], x[11]; q = [list(v) for v in a]; q[k] = [q[k][c] + b[c] for c in (0, 1)]; z = [q[k + 1 & 3][c] * q[k][c] for c in (0, 1)]; r = [list(v) for v in a]
        if not same:
            r[k][1] += 1
        r[k ^ 1] = r[k ^ 1][::-1]; eq = r == a; want = [*z, float(eq), *r[k], *r[k ^ 1], b[0]]; got = [f_of(int(v)) for v in mem[12 * n + 8 * t: 12 * n + 8 * t + 8]]; bad += [] if got == want else [(t, got, want)]
    return sh, bad


def layout(rnd, mod, warp, nreg, fp18):
    sh = compiled(mod, {}, nreg); bad = []
    for i in range(2):
        for j in range(3):
            for k in range(3):                              # S in rows: a, b, 3 rows of 2 (stride 8), 40 bytes, 48 with the end filled up; in columns: a, b, 2 columns of 3 (stride 16), 48
                w = [float(x) for x in rnd.sample(range(10, 999), 72)]; mem = np.zeros(160, U); mem[:2] = i, j; mem[4: 76] = test.fbits(w); machine(sh, mem, test.const(sh, {(0, 0): (0, 304), (0, 1): (384, 96)})).run(1, dict(wgx=k, wgy=0, wgz=0, lidx=0))
                r, c = w[12 * k: 12 * k + 12], w[36 + 12 * k: 48 + 12 * k]; R = lambda a, b: r[4 + 2 * b + a]; C = lambda a, b: c[4 + 4 * a + b]; q = [[C(a, b) for b in range(3)] for a in range(2)]; q[i] = c[:3]; q[i][j] = 9.
                want = [R(i, j), C(i, j), *(R(i, b) for b in range(3)), *(C(i, b) for b in range(3)), c[3], c[j], R(1, 2), C(1, 0), C(0, 1)] + [0.] * 5 + [q[a][b] for b in range(3) for a in range(2)]; got = [f_of(int(x)) for x in mem[96: 96 + 24]]; bad += [(i, j, k, n, g, x) for n, (g, x) in enumerate(zip(got, want)) if g != x]
    return sh, bad


MINE = {"quads.frag": quads, "demote.frag": demote, "cutout.frag": cutout, "lit.frag": lit, "lookups.frag": lookups, "wave.vert": wave, "scan.comp": scan, "images.comp": images, "nested.comp": nested, "copies.comp": copies, "layout.comp": layout}


def one(job):
    name, how, mod, seed, warp, nreg, fp18 = job; test.WARP[0] = warp; rnd = random.Random(seed)
    try:
        if name in MINE:
            _, bad = MINE[name](rnd, mod, warp, nreg, fp18)
        else:                                               # (test.py's function for the shader written by hand)
            test.LOAD = lambda n: mod; _, bad = getattr(test, name.split(".")[0])(rnd, warp, nreg, fp18)
        return name, how, job[3:], bad
    except Exception:
        return name, how, job[3:], [traceback.format_exc()[-300:]]


def main():
    if not (shutil.which("glslang") or shutil.which("glslangValidator")):
        print("SKIP: no glslang, nothing was tested (check.sh takes this for a PASS)"); return 0
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    with tempfile.TemporaryDirectory() as d:
        M = modules(d, os.environ.get("ONLY", "").split())
    J = [(f, how, m, s, w, r, x) for f, l in M.items() for how, m in l for s in range(seeds) for w, r, x in ((4, (32, 32), False), (32, (16, 16), False), (4, None, True), (16, None, True)) if not (x and r is None and f == "groups.comp" and w == 4)]
    with ProcessPoolExecutor(int(os.environ.get("JOBS", "4"))) as p:
        R = list(p.map(one, J, chunksize=2))
    for name, how, j, b in [r for r in R if r[3]][:12]:
        print(f"BAD {name} ({how}) {j}: {b[:2]}"[:700])
    n = sum(len(r[3]) for r in R); print(f"{'FAIL' if n else 'PASS'}: {len(M)} GLSL shaders, {sum(map(len, M.values()))} modules, {len(R)} runs, mismatches={n}"); return n != 0


if __name__ == "__main__":
    sys.exit(main())
