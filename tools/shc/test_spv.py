#!/usr/bin/env python3
"""Tests of the Vulkan shader path without a circuit: SPIR-V, compiled and run by sim32.py, against Python. python3 tools/shc/test_spv.py [N inputs an operation, default 200]   (JOBS=4 ORDER=1 PROGRAMS=150: random ones)
> test_ops.py: every operation; here: the shaders of shaders/ as a whole, random programs with branches and loops that each thread takes on its own way, what has to be refused."""
import math
import os
import random
import struct
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import k138
import shc
import sim32
import spirv
import spv
import test_ops
from test_ops import b_of, f_of

U, FL = np.uint32, np.float32
path = lambda n: os.path.join(HERE, "shaders", n + ".spvasm")
fbits = lambda a: np.asarray(a, FL).ravel().view(U)
DIV = [(0, 0), (0, 1), (1, 0)]                              # what skin.vert's pixel shader has in perspective
close = lambda got, want, tol: abs(got - want) <= tol * max(1, abs(want))


WARP = [16]
ORDER = os.environ.get("ORDER") == "1"                     # the 138K programs as shc.py --order makes them


def compile(data, state=None, nreg=(32, 32), tri=12):
    """nreg None: for the 138K core, and what has a word of its own is read back from it"""
    if nreg is not None:
        return spv.compile(data, state, nreg)
    sh = spv.compile(data, state, target="138k", threads=WARP[0], tri=tri)
    if ORDER:
        try:
            sh.text = shc.ordered(sh)
        except spirv.Err as e:                              # (instructions it leaves alone: the program as it was)
            assert "--order cannot move" in str(e)
    sh.text, sh.info["words"], sh.info["rest"] = k138.through_words(sh.text); return sh


def const(sh, desc=(), push=(), **words):
    """the constant memory as a driver would fill it: desc: {(set, binding): (address, bytes, width, height)}, words: {place: number}"""
    c = np.zeros(1024, U); c[: len(push)] = push
    for k, v in dict(desc).items():
        a = sh.info["descriptors"][k] // 4; v = (*v, 0, 0)[:4]; c[a: a + 3] = v[0], v[1], v[2] | v[3] << 16
    for k, v in words.items():
        c[int(k[1:]) // 4] = v
    return c


def dispatch(sh, mem, c, groups, warp, **kw):
    n = math.prod(sh.info["local"]); m = sim32.Machine(sh.text, mem, c, shared=sh.info["shared"], frame=sh.info["frame"], k138=sh.info if "words" in sh.info else None, **kw)
    if m.k138 and not sh.info["shared"]:                    # (a row of work groups at once: the threads count their groups themselves)
        for z in range(groups[2]):
            for y in range(groups[1]):
                m.run(n * groups[0], dict(wgx=np.arange(n * groups[0]) // n, wgy=y, wgz=z, lidx=0), warp=warp)
        return m
    for z in range(groups[2]):
        for y in range(groups[1]):
            for x in range(groups[0]):
                m.run(n, dict(wgx=x, wgy=y, wgz=z, lidx=np.arange(n)), warp=warp)
    return m


# ---- the shaders
def collatz(rnd, warp, nreg, fp18):
    sh = compile(spv.load(path("collatz.comp")), nreg=nreg); v = [rnd.randint(0, 500) for _ in range(64)]; mem = np.array(v, U); most = 60
    dispatch(sh, mem, const(sh, {(0, 0): (0, 256)}, [most]), (4, 1, 1), warp)
    def f(n):
        i = 0
        while n > 1:
            if i >= most:
                return 0xFFFFFFFF
            n = n // 2 if n % 2 == 0 else 3 * n + 1; i += 1
        return i
    return sh, [(k, int(g), f(n)) for k, (g, n) in enumerate(zip(mem, v)) if g != f(n)]


def groups(rnd, warp, nreg, fp18):
    sh = compile(spv.load(path("groups.comp")), {"spec": {3: 3}}, nreg=nreg); G = (3, 2, 1); n = 8 * 3 * 4; v = [rnd.randint(0, 9999) for _ in range(n)]
    mem = np.zeros(6 + 2 * n, U); mem[6: 6 + n] = v; c = const(sh, {(0, 0): (0, 4 * len(mem))}, b128=G[0], b132=G[1], b136=G[2]); dispatch(sh, mem, c, G, warp)
    want = np.zeros(6 + 2 * n, np.int64); want[6: 6 + n] = v
    for gy in range(2):
        for gx in range(3):
            at = [gx * 8 + l % 8 + 24 * (gy * 2 + l // 8) for l in range(16)]; s = [v[k] * 3 for k in at]; a = [s[(l + 5) & 15] for l in range(16)]
            want[0] += sum(a); want[1] = max(want[1], *a)
            for l, k in enumerate(at):
                for j in {0: [0], 5: [0], 1: [1, 2], 2: [2]}.get(v[k] & 7, [3]):
                    want[2 + j] += 1
                want[len(want) - 1 - k] = a[l] + gy
    return sh, [(k, int(g), int(w)) for k, (g, w) in enumerate(zip(mem, want)) if g != w]


def blur(rnd, warp, nreg, fp18):
    sh = compile(spv.load(path("blur.comp")), nreg=nreg); w, h = 12, 8; src = np.array([rnd.getrandbits(32) for _ in range(w * h)], U); W = [.0625, .25, .375, .25, .0625]; n = w * h
    mem = np.concatenate([src, np.zeros(n + 8, U)]); mem[2 * n: 2 * n + len(sh.data)] = sh.data; c = const(sh, {(0, 0): (0, 4 * n, w, h), (0, 1): (4 * n, 4 * n, w, h)}, b148=8 * n); dispatch(sh, mem, c, (3, 2, 1), warp, fp18=fp18); bad = []
    for k in range(n):
        x, y = k % w, k // w
        for j in range(4):
            e = sum((int(src[y * w + x + i - 2]) >> 8 * j & 255) * W[i] for i in range(5) if 0 <= x + i - 2 < w); g = int(mem[n + k]) >> 8 * j & 255
            if abs(g - e) > .5 + (.01 if fp18 else 1e-3):
                bad.append((x, y, j, g, e))
    return sh, bad


def layout(rnd, warp, nreg, fp18):
    """every column i and row j of matrices in both orders"""
    sh = compile(spv.load(path("layout.comp")), nreg=nreg); bad = []
    for i in range(2):
        for j in range(3):
            k = rnd.randrange(3); w = [float(x) for x in rnd.sample(range(10, 999), 64)]; mem = np.zeros(128, U); mem[:2] = i, j; mem[4: 64] = fbits(w[:60]); dispatch(sh, mem, const(sh, {(0, 0): (0, 256), (0, 1): (256, 96)}), (1, 1, 1), warp) if k == 0 else \
                sim32.Machine(sh.text, mem, const(sh, {(0, 0): (0, 256), (0, 1): (256, 96)}), frame=sh.info["frame"], k138=sh.info if "words" in sh.info else None).run(1, dict(wgx=k, wgy=0, wgz=0, lidx=0))
            s = w[20 * k: 20 * k + 20]; R = lambda c, r: s[4 + 2 * r + c]; C = lambda c, r: s[12 + 4 * c + r]; q = [[C(c, r) for r in range(3)] for c in range(2)]; q[i] = s[:3]; q[i][j] = 9.
            want = [R(i, j), C(i, j), *(R(i, r) for r in range(3)), *(C(i, r) for r in range(3)), s[3], s[j], R(1, 2), C(1, 0), R(0, 1)] + [0.] * 5 + [q[c][r] for r in range(3) for c in range(2)]
            got = [f_of(int(x)) for x in mem[64: 64 + 24]]; bad += [(i, j, n, g, x) for n, (g, x) in enumerate(zip(got, want)) if g != x]
    return sh, bad


def triangle(rnd, warp, nreg, fp18):
    sh = compile(spv.load(path("triangle.vert")), nreg=nreg); r = sh.info["record"]; mem = np.zeros(3 * r // 4 + 8, U); mem[3 * r // 4: 3 * r // 4 + len(sh.data)] = sh.data; c = const(sh, b148=3 * r)
    m = sim32.Machine(sh.text, mem, c, frame=sh.info["frame"], k138=sh.info if "words" in sh.info else None); m.run(3, dict(vertex=np.arange(3), instance=0, vout=np.arange(3) * r), warp=warp); bad = []
    for v, p in enumerate(((0, -.5), (.5, .5), (-.5, .5))):
        want = {("Position", j): x for j, x in enumerate((*p, 0, 1))} | {(None, j): float(j == v) for j in range(3)}
        for o in sh.info["outputs"]:
            k = (o["builtin"], o["component"] if o["builtin"] is None else o["word"])
            if k in want and f_of(int(mem[v * r // 4 + o["word"]])) != want[k]:
                bad.append((v, k, f_of(int(mem[v * r // 4 + o["word"]])), want[k]))
    return sh, bad


def skin(rnd, warp, nreg, fp18):
    f = lambda a=-2, b=2: rnd.uniform(a, b); n = 24; stride = 44; r32 = lambda x: np.asarray(x, FL)
    st = {"vertex": {0: dict(binding=0, stride=stride, offset=0, format="rgb32f"), 1: dict(binding=0, stride=stride, offset=12, format="rgb32f"), 2: dict(binding=0, stride=stride, offset=24, format="rg16"), 3: dict(binding=0, stride=stride, offset=28, format="rgba8ui"),
                     4: dict(binding=1, stride=16, offset=0, format="rgba32f")}}
    if nreg is None and rnd.random() < .5:                  # (the triangles' program's part for a vertex, done here)
        st["screen"] = {"size": (320, 240), "perspective": DIV}
    sh = compile(spv.load(path("skin.vert")), st, nreg=nreg); B = r32([[[f() for _ in range(4)] for _ in range(4)] for _ in range(8)]); VP, WO = (r32([[f() for _ in range(4)] for _ in range(4)]) for _ in range(2)); L = r32([f() for _ in range(3)]); K = f(.5, 1)
    mem = np.zeros(4096, U); mem[: 36] = np.concatenate([fbits(VP.T), fbits(WO), fbits([*L, K])]); mem[64: 64 + 128] = fbits(np.transpose(B, (0, 2, 1))); V = []
    for v in range(n):
        p, nn = [f() for _ in range(3)], [f() for _ in range(3)]; uv = [rnd.getrandbits(16) for _ in range(2)]; bo = [rnd.randrange(8) for _ in range(4)]; w = [f(0, 1) if rnd.random() < .6 else 0. for _ in range(4)]; w[0] = w[0] or .5
        a = 256 + v * stride // 4; mem[a: a + 6] = fbits(p + nn); mem[a + 6] = uv[0] | uv[1] << 16; mem[a + 7] = sum(x << 8 * j for j, x in enumerate(bo)); mem[1024 + 4 * v: 1028 + 4 * v] = fbits(w); V.append((p, nn, uv, bo, w))
    r = sh.info["record"]; out = 8192; c = const(sh, {(0, 0): (0, 144), (0, 1): (256, 512)}, b160=1024, b164=4096)
    m = sim32.Machine(sh.text, mem, c, frame=sh.info["frame"], k138=sh.info if "words" in sh.info else None, fp18=fp18); m.run(n, dict(vertex=np.arange(n), instance=7, vout=out + np.arange(n) * r), warp=warp); bad = []; tol = 3e-3 if fp18 else 3e-5
    for v, (p, nn, uv, bo, w) in enumerate(V):
        M = sum(B[b].astype(float) * x for b, x in zip(bo, w)); q = VP.astype(float) @ (WO.astype(float) @ (M @ np.array(p + [1]))); q3 = M[:3, :3] @ np.array(nn); l = max(float(q3 / np.linalg.norm(q3) @ L), 0) * K
        want = {("Position", j): q[j] for j in range(4)} | {(0, j): uv[j] / 65535 for j in range(2)} | {(1, 0): l, (2, 0): 7}
        if "screen" in st:
            w_ = q[3]; x = int(mem[(out + v * r) // 4]); g = [(x >> 16 * j & 0xFFFF ^ 0x8000) - 0x8000 for j in (0, 1)]; e = [min(max(8 * n * (q[j] / w_ + 1), -32768), 32767) for j, n in ((0, 320), (1, 240))]; one = tol * 40 * (1 + max(map(abs, q)) / abs(w_)) / abs(w_)
            bad += [(v, "screen", j, g[j], e[j]) for j in (0, 1) if not abs(g[j] - e[j]) <= 1.01 + one * 1280 + abs(e[j]) * tol]
            want = {("Screen", 1): q[2] / w_, ("Screen", 2): 1 / w_, (2, 0): 7} | {k: want[k] / w_ for k in DIV}; bad += [(v, "a corner's own", o) for o in sh.info["outputs"] if o["builtin"] in ("Position", "PointSize")]
        for o in sh.info["outputs"]:
            k = (o["builtin"], o["word"]) if o["builtin"] else (o["location"], o["component"])
            if k in want:
                b = int(mem[(out + v * r) // 4 + o["word"]]); g = b if k == (2, 0) else f_of(b)
                if not (close(g, want[k], tol * 20) if "screen" not in st else abs(g - want[k]) <= one * (1 + abs(want[k]))):
                    bad.append((v, k, g, want[k]))
    return sh, bad



def skinned(rnd, warp, nreg, fp18):
    """palette.comp, then skinned.vert with what it left; or palette64.comp and skinned64.vert, their place in the shadow map made of gl_Position"""
    small = False; clip = np.zeros(12, FL)
    SC = {(0, 0): (65536., 0.), (1, 0): (100., -.5), "z": (65535., -32768.)}; f = lambda a=-2, b=2: rnd.uniform(a, b); n, nb, np_ = 24, 6, 8; stride = rnd.choice((36, 40)); r32 = lambda x: np.asarray(x, FL)
    st = {"vertex": {0: dict(binding=0, stride=stride, offset=0, format="rgb32f"), 1: dict(binding=0, stride=stride, offset=12, format="rgb32f"), 2: dict(binding=0, stride=stride, offset=24, format="rg32f"), 3: dict(binding=0, stride=stride, offset=32, format="r32ui")}}
    if nreg is None and rnd.random() < .5:                  # (the pixel shader does not read location 2)
        st["screen"] = {"size": (320, 240), "perspective": DIV}; st["reads"] = [*DIV, (3, 0), (3, 1), (3, 2)]
        if rnd.random() < .7:                               # (and it wants some of them times a number, plus one)
            st["screen"]["scaled"] = {k: tuple(int(x) for x in fbits(SC[k])) for k in SC}
        if rnd.random() < .5:                               # (the setup makes z / w of 1 / w)
            st["screen"]["depth"] = True; st["screen"].get("scaled", {}).pop("z", None)
            if rnd.random() < .6:
                small = True; clip = np.asarray([rnd.uniform(-2, 2) for _ in range(12)], FL); st["screen"]["clip"] = {(3, j): 64 + 16 * j for j in range(3)}
        if rnd.random() < .5:                               # (records of 64 bytes, a word written last)
            st["record"] = {"stride": 64, "done": (12, 1 << 16)}
    if stride == 40:                                        # (a word in the vertex that says that it has been read)
        st["release"] = (0, 36, 1 << 17)
    A = r32([[f() for _ in range(4)] for _ in range(4)]); P = r32([[f() for _ in range(4)] for _ in range(3)]); L = r32([f() for _ in range(3)]); K = f(.5, 1); B = r32([[[f() for _ in range(4)] for _ in range(3)] for _ in range(nb)])
    use = [(rnd.randrange(nb), rnd.randrange(nb), *((1., 0.) if rnd.random() < .5 else (.3, .7))) for _ in range(np_)]
    mem = np.zeros(4096, U); mem[: 32] = np.concatenate([fbits(A.T), fbits(P), fbits([*L, K])]); mem[64: 64 + 12 * nb] = fbits(B)
    for j, (a, b, x, y) in enumerate(use):
        mem[256 + 4 * j: 260 + 4 * j] = a, b, *fbits([x, y])
    name = lambda a: path(a.replace(".", "64.") if small else a); pw = 16 if small else 32
    c = compile(spv.load(name("palette.comp")), {"launch": [(0, j) for j in range(4)]} if nreg is None else None, nreg=nreg); m = dispatch(c, mem, const(c, {(0, 0): (0, 128), (0, 1): (256, 48 * nb), (0, 2): (1024, 16 * np_), (0, 3): (2048, 4 * pw * np_)}), (np_, 1, 1), warp, fp18=fp18); bad = []; tol = 3e-3 if fp18 else 3e-5
    M = [np.vstack([B[a].astype(float) * x + B[b].astype(float) * y, [0, 0, 0, 1]]) for a, b, x, y in use]; A4, P4 = A.astype(float), P.astype(float)
    for j, q in enumerate(M):
        g = m.mem[512 + pw * j: 511 + pw + pw * j].copy().view(FL); w = np.concatenate([(A4 @ q)[[0, 1, 3]].ravel() if small else np.append((A4 @ q).T.ravel(), (P4 @ q).ravel()), L @ q[:3, :3] * K / (np.linalg.norm(q[:3, :3]) / 3 ** .5)]); bad += [(j, "matrix", k, float(x), float(y)) for k, (x, y) in enumerate(zip(g, w)) if not close(float(x), y, tol * 20)]
    V = []; mem = m.mem
    for v in range(n):
        p, nn, uv, b = [f() for _ in range(3)], [f() for _ in range(3)], [f(), f()], rnd.randrange(np_); a = 1024 + v * stride // 4; mem[a: a + 9] = [*fbits(p + nn + uv), b]; V.append((p, nn, uv, M[b]))
    sh = compile(spv.load(name("skinned.vert")), st, nreg=nreg); r = sh.info["record"]; out = 8192; m = sim32.Machine(sh.text, mem, const(sh, {(0, 0): (2048, 4 * pw * np_)}, [0] * 16 + [*fbits(clip)], b160=4096), frame=sh.info["frame"], k138=sh.info if "words" in sh.info else None, fp18=fp18); m.run(n, dict(vertex=np.arange(n), instance=7, vout=out + np.arange(n) * r), warp=warp)
    if "release" in st:
        ls = [l.split() for l in sh.text.split("\n") if l.strip() and l.split()[0][:2] == "ST"]; bad += [("not released", v) for v in range(n) if m.mem[1024 + 10 * v + 9] != 1 << 17] + ([] if ls[-1][3] in ("#36],", "#18],") else [("the last store is another", ls[-1])])
    if "record" in st:
        bad += [("the record's end", v) for v in range(n) if m.mem[(out + v * r) // 4 + 12] != 1 << 16]; ls = [l.split() for l in sh.text.split("\n") if l.strip()]
        if "release" not in st and [l[3] for l in ls if l[0][:2] == "ST"][-1:] not in (["#48],"], ["#24],"]):
            bad.append(("the last store is another", sh.text[-300:]))
    if "reads" in st and (r != (64 if "record" in st else 36 - 4 * st["screen"].get("depth", False)) or any(o["location"] == 2 or (o["builtin"], o["component"]) == ("Screen", 1) and "depth" in st["screen"] for o in sh.info["outputs"])):
        bad.append(("an output nobody reads", r))
    for v, (p, nn, uv, q) in enumerate(V):
        h = np.array(p + [1]); c4 = A4 @ q @ h; pc = P4 @ q @ h; l = max(float(q[:3, :3] @ nn @ L) * K / (np.linalg.norm(q[:3, :3]) / 3 ** .5), 0)
        want = {("Position", j): c4[j] for j in range(4)} | {(0, j): uv[j] for j in range(2)} | {(1, 0): l, (2, 0): 7} | {(3, j): pc[j] if not small else float(clip[4 * j: 4 * j + 4].astype(float) @ [c4[0], c4[1], c4[3], 1]) for j in range(3)}; one = tol
        big = {}                                            # (how large the numbers were before the summand)
        if "screen" in st:
            w_ = c4[3]; one = tol * 40 * (1 + max(map(abs, c4)) / abs(w_)); want = {("Screen", 1): c4[2] / w_, ("Screen", 2): 1 / w_} | {k: x / w_ if k in DIV else x for k, x in want.items() if k[0] in (0, 1, 3)}
            for k, (a, b) in ((k, SC[k]) for k in st["screen"].get("scaled", ())):
                q_ = ("Screen", 1) if k == "z" else k; big[q_] = abs(want[q_] * a); want[q_] = want[q_] * a + b * (1 if k == "z" else 1 / w_); one = tol * 40 * (1 + max(map(abs, c4)) / abs(w_)) * 2
        for o in sh.info["outputs"]:
            k = (o["builtin"], o["component"] if o["builtin"] == "Screen" else o["word"]) if o["builtin"] else (o["location"], o["component"])
            if k in want:
                b = int(m.mem[(out + v * r) // 4 + o["word"]]); g = b if k == (2, 0) else f_of(b)
                if not (close(g, want[k], tol * 20) if "screen" not in st else abs(g - want[k]) <= one * (1 + max(abs(want[k]), big.get(k, 0)))):
                    bad.append((v, k, g, want[k]))
    return sh, bad

def texl(rnd, warp, nreg, fp18):
    """the toon shader, its colour texture in the raster unit's (TEX.L: 5-6-5, so nothing is discarded)"""
    return toon(rnd, warp, nreg, fp18, unit=nreg is None)


def toon(rnd, warp, nreg, fp18, unit=False):
    """quads at places all over a triangle; the reference samples and filters by itself"""
    st = {"images": {(1, 0): dict(filter="linear", wrap="repeat"), (1, 1): dict(filter="linear", wrap="clamp", format="r32f")}, "color": rnd.choice(("rgba8", "rgb565")) if nreg else "rgb565"}
    if nreg is None and rnd.random() < .5:                  # (programs for images of a known size)
        st["images"][1, 0]["size"], st["images"][1, 1]["size"] = (16, 8), (32, 32)
    if unit:
        st["images"][1, 0].update(unit=True, format="rgb565", size=(16, 8))
    sh = compile(spv.load(path("toon.frag")), st, nreg=nreg, tri=12 if warp == 4 else 28)      # (138k: a core with 12 numbers a triangle, and one with 28)
    w, h, sw = 16, 8, 32; tex = [rnd.getrandbits(24) | rnd.choice((255, 255, 255, 40)) << 24 for _ in range(w * h)]; dep = [rnd.uniform(0, 1) for _ in range(sw * sw)]; D = sh.info["descriptors"]
    t5 = np.array([rnd.getrandbits(16) for _ in range(w * h)], U).reshape(h, w)      # (unit)
    fetch = lambda x, y, d: tex[y * w + x] if d == D[1, 0] else b_of(dep[y * sw + x])
    tint = [[rnd.uniform(0, 1) for _ in range(4)] for _ in range(2)]; limit = .4; push = [*fbits(tint), b_of(limit)]; c = const(sh, {(1, 0): (0, 0, w, h), (1, 1): (512, 0, sw, sw)}, push); store = np.array(tex + [b_of(x) for x in dep], U); bad = []; seen = dict(kill=0, pink=0, dark=0, lit=0)
    for tri in range(6):
        f = rnd.uniform; steep = tri == 5; iw = [f(.5, 1), f(-1e-3, 1e-3), f(-1e-3, 1e-3)]; pl = {}; T = np.zeros(256, U); T[:6] = fbits([f(.2, .8), 1e-3, -1e-3, *iw]); ident = rnd.randrange(4)
        for v in sh.info["varyings"]:
            k = (v["location"], v["component"])
            if v["kind"] == "flat":
                T[v["tri"]] = ident; continue
            s = .3 if steep and k[0] == 0 else 6e-3; pl[k] = [f(-1, 1) if k[0] == 0 else f(.1, .8) if k[0] == 1 else f(.1, .7), f(-s, s) if not steep or k[0] else s, f(-s, s)]; T[v["tri"]: v["tri"] + 3] = fbits(pl[k])
        n = 64; qx = np.array([2 * (k // 4 % 8) + k % 2 for k in range(n)]); qy = np.array([2 * (k // 32) + k // 2 % 2 for k in range(n)]); dx, dy = qx * 3. + .5 * 0, qy * 3.
        z0 = f_of(int(T[0])); sim32.scaled(sh.info, T, c)
        for k, e in sh.info.get("derived", ()):              # (what the setup looks up)
            T[k] = c[sim32.tree(e, c, T) // 4]
        mem = np.concatenate([store, T]); T138 = T.copy()
        if sh.info.get("tri_pointer"):
            T138[11] = 2 * len(store); T138[12:16] = 0x7FC00000      # (the rasterizer has 12 words a triangle)
        m = sim32.Machine(sh.text, mem, c, T138, frame=sh.info["frame"], k138=sh.info if "words" in sh.info else None, texel=fetch, fp18=fp18); m.unit = t5; got = m.run(n, dict(dx=dx, dy=dy, px=qx, py=qy), warp=max(warp, 4))
        def at(k, j):
            p = pl[k]; return (p[0] + p[1] * dx[j] + p[2] * dy[j]) / (iw[0] + iw[1] * dx[j] + iw[2] * dy[j])
        def lin(u, v, W, H, wrap, g):
            x, y = u * W - .5, v * H - .5; x0, y0 = math.floor(x), math.floor(y); a, b = x - x0, y - y0; e = (lambda i, n: i % n) if wrap else (lambda i, n: min(max(i, 0), n - 1)); t = [g(e(x0 + i, W), e(y0 + j, H)) for j in (0, 1) for i in (0, 1)]
            return (t[0] * (1 - a) + t[1] * a) * (1 - b) + (t[2] * (1 - a) + t[3] * a) * b
        for j in range(n):
            u, v = at((0, 0), j), at((0, 1), j); q = j & ~3; col = [lin(u, v, w, h, True, lambda x, y: (tex[y * w + x] >> 8 * i & 255) / 255) for i in range(4)]
            if unit:                                        # places are whole 16ths of a texel, the blend a whole number
                p = u * w * 16 - 8, v * h * 16 - 8
                if min(abs(x % 1 - .5) for x in p) < .04:
                    continue
                col = [lin((round(p[0]) + 8) / 16 / w, (round(p[1]) + 8) / 16 / h, w, h, True, lambda x, y: int(t5[y, x]) >> a & k) for a, k in ((11, 31), (5, 63), (0, 31))]; col = [math.floor(x + .5) / k for x, k in zip(col, (31, 63, 31))] + [1.]
            if abs(col[3] - .5) < (6e-3 if fp18 else 1e-3):
                continue
            if col[3] < .5:
                seen["kill"] += 1
                if got[j] is not None:
                    bad.append((tri, j, "not discarded"))
                continue
            l, ref = at((1, 0), j), at((3, 2), j); pcf = [lin(*(min(max(at((3, i), j), 0), 1) for i in (0, 1)), sw, sw, False, lambda x, y: ref + e <= FL(dep[y * sw + x])) if l > 0 else 1. for e in (-1e-5, 1e-5)]
            fw = abs(at((0, 0), q + (j & 2) + 1) - at((0, 0), q + (j & 2))) + abs(at((0, 0), q + 2 + (j & 1)) - at((0, 0), q + (j & 1))); fc = abs(at((0, 0), q + 1) - at((0, 0), q)) + abs(at((0, 0), q + 2) - at((0, 0), q))      # (138K: one difference for the four)
            if abs(pcf[0] - pcf[1]) > 1e-3 or abs(l * pcf[0] - limit) < 1e-3 or abs(fw - .25) < 1e-3 or fp18 and (abs(fw - .25) < .01 or abs(fc - .25) < .01 or (fc > .25) != (fw > .25)):
                continue                                    # (too close to a limit to say which side)
            dark = l * pcf[0] < limit; seen["dark" if dark else "lit"] += 1; col = [x * (.625 if dark else 1) * t for x, t in zip(col[:3], tint[ident & 1])] + [col[3]]
            if fw > .25:
                col = [1, 0, 1, 1]; seen["pink"] += 1
            if got[j] is None:
                bad.append((tri, j, "discarded", col)); continue
            g = [(got[j][0] >> s & k) / k for s, k in (((11, 31), (5, 63), (0, 31)) if st["color"] == "rgb565" else ((0, 255), (8, 255), (16, 255), (24, 255)))]; s = [31, 63, 31] if st["color"] == "rgb565" else [255] * 4
            if any(abs(x - y) * k > .5 + (.6 if fp18 else .02) for x, y, k in zip(g, col, s)) or abs(got[j][1] - (z0 + 1e-3 * dx[j] - 1e-3 * dy[j])) > 1e-4:
                bad.append((tri, j, g, col))
    if min(v for k, v in seen.items() if k != "kill" or not unit) == 0:
        bad.append(("a way of the shader was not tried", seen))
    return sh, bad


def cel(rnd, warp, nreg, fp18):
    """the 138K core's own texture unit, a shadow map in the same texture: the reference takes the texels by itself; without that unit (nreg given): the same shader, images in memory"""
    D3 = rnd.random() < .4; S = D3 or rnd.random() < .5; W, H, mx, my, mw, mh = 256, 256, 130, 60, 40, 48; unit = nreg is None; name = "cel3d.frag" if D3 else "celshadow.frag" if S else "cel.frag"
    I = {(1, 0): dict(filter="nearest", wrap="inside", format="rgb565", at=(128, 128), size=(W, H)), (1, 1): dict(filter="nearest", wrap="inside", format="d15", at=(mx, my), size=(mw, mh))} if unit else {(1, 0): dict(filter="nearest", wrap="repeat"), (1, 1): dict(filter="nearest", wrap="clamp", format="r32f")}
    sh = compile(spv.load(path(name)), {"images": I, "color": "rgb565"}, nreg=nreg, tri=rnd.choice((12, 28)) if unit else 12); bad = []; seen = dict.fromkeys(("lit", "dark"), 0); f = rnd.uniform
    tex = np.array([rnd.getrandbits(16) for _ in range(W * H)], U).reshape(H, W); dep = np.array([rnd.randrange(32768) for _ in range(mw * mh)], U).reshape(mh, mw); limit = .3; push = [*fbits([1.] * 8), b_of(limit)]
    if unit:
        tex = np.roll(tex, 128, (0, 1)); tex[my: my + mh, mx: mx + mw] = dep; store = np.zeros(4, U); c = const(sh, {}, push);
    else:
        ex = lambda x, k: (x * 255 + k // 2) // k; store = np.concatenate([(ex(tex >> 11, 31) | ex(tex >> 5 & 63, 63) << 8 | ex(tex & 31, 31) << 16 | 255 << 24).ravel(), fbits((dep / 32767).ravel())]).astype(U); at = {(1, 0): (0, 0, W, H), (1, 1): (4 * W * H, 0, mw, mh)}; c = const(sh, {k: v for k, v in at.items() if k in sh.info["descriptors"]}, push)
    for tri in range(6):
        T = np.zeros(256, U); pl = {}; z0 = f(.2, .8); T[:3] = fbits([z0, 1e-3, -1e-3]); iw = [f(.02, 1), f(-1e-4, 1e-4), f(-1e-4, 1e-4)] if D3 else [1, 0, 0]; T[3:6] = fbits(iw)
        for v in sh.info["varyings"]:
            k = v["location"], v["component"]; s = 1e-3; q = v["kind"] == "perspective"; pl[k] = [f(.1, .9) if k[0] == 0 else f(.2, .4) if k[0] == 1 else f(.1, .7), f(-s, s), f(-s, s)]; pl[k] = [x * iw[0] for x in pl[k]] if q else pl[k]; T[v["tri"]: v["tri"] + 3] = fbits(pl[k])
        n = 64; qx = np.array([2 * (k // 4 % 8) + k % 2 for k in range(n)]); qy = np.array([2 * (k // 32) + k // 2 % 2 for k in range(n)]); dx, dy = qx * 3., qy * 3.; sim32.scaled(sh.info, T, c)
        for k, e in sh.info.get("derived", ()):
            T[k] = c[sim32.tree(e, c, T) // 4]
        mem = np.concatenate([store, T]); T138 = T.copy()
        if sh.info.get("tri_pointer"):
            T138[11] = 2 * len(store); T138[12:16] = 0x7FC00000
        fetch = lambda x, y, d: int(store[(y * W + x) if d == sh.info["descriptors"][1, 0] else W * H + y * mw + x])
        m = sim32.Machine(sh.text, mem, c, T138, frame=sh.info["frame"], k138=sh.info if "words" in sh.info else None, fp18=fp18, texel=fetch); m.unit = tex.ravel(); got = m.run(n, dict(dx=dx, dy=dy, px=qx, py=qy), warp=max(warp, 4)); g = lambda k, j: (pl[k][0] + pl[k][1] * dx[j] + pl[k][2] * dy[j]) / (iw[0] + iw[1] * dx[j] + iw[2] * dy[j]); e = .06 if D3 else .02
        for j in range(n):
            u, v = g((0, 0), j) * W, g((0, 1), j) * H; l = g((1, 0), j); near = min(abs(x - round(x)) for x in (u, v)) < e or abs(l - limit) < 1e-3; dark = l < limit
            if S:
                a, b, r = g((3, 0), j) * mw, g((3, 1), j) * mh, g((3, 2), j); near |= min(abs(x - round(x)) for x in (a, b)) < e; t = dep[int(b), int(a)] / 32767; near |= abs(t - r) < 1e-3; dark |= t < r
            if near:
                continue
            t = int(tex[int(v) + 128 & 255, int(u) + 128 & 255] if unit else tex[int(v), int(u)]); seen["dark" if dark else "lit"] += 1; k = (.75, .625, .625) if dark else (1, 1, 1); w = [(t >> 11) * k[0], (t >> 5 & 63) * k[1], (t & 31) * k[2]]; q = int(got[j][0]) if got[j] else 0; q = (q >> 11, q >> 5 & 63, q & 31)
            if got[j] is None or any(abs(x - y) > ((1.7 if unit else .6) if dark else 0 if unit else .6) for x, y in zip(q, w)) or abs(got[j][1] - (z0 + 1e-3 * dx[j] - 1e-3 * dy[j])) > 1e-4:
                bad.append((tri, j, got[j], q, w, unit))
    return sh, bad + ([("a way of the shader was not tried", seen)] if min(seen.values()) == 0 else [])


# ---- random programs: nested if, else, loops with break and continue, on 32-bit integers; every thread has other numbers
class Program:
    BIN = dict(IAdd=lambda a, b: a + b, ISub=lambda a, b: a - b, IMul=lambda a, b: a * b, BitwiseAnd=lambda a, b: a & b, BitwiseOr=lambda a, b: a | b, BitwiseXor=lambda a, b: a ^ b)
    CMP = dict(ULessThan=lambda a, b: a < b, SGreaterThan=lambda a, b: test_ops.s32(a) > test_ops.s32(b), IEqual=lambda a, b: a % 4 == b % 4)

    def __init__(self, seed):
        self.r = random.Random(seed); self.n = 0; self.nvar = self.r.randint(3, 9); self.o = []; self.tree = self.block(3, None)

    def block(self, depth, loop):
        return [self.stmt(depth, loop) for _ in range(self.r.randint(1, 4))]

    def stmt(self, depth, loop):
        r = self.r; var = lambda: r.randrange(self.nvar); x = r.random(); cond = (r.choice(list(self.CMP)), var(), var())
        if r.random() < .15:                                # (two or three values change places: copies in a circle at a loop's end)
            return ("swap", r.sample(range(self.nvar), r.choice((2, 3))))
        if depth == 0 or x < .45:
            return ("set", var(), r.choice(list(self.BIN)), var(), r.choice((var(), ("c", r.choice((1, 2, 3, 7, 255, 0x80000001))))))
        if x < .7:
            return ("if", cond, self.block(depth - 1, loop), self.block(depth - 1, loop) if r.random() < .6 else None)
        if x < .9:
            return ("loop", (var(), r.choice((1, 3, 7))), self.block(depth - 1, True), cond)
        return ("leave", cond, r.choice(("break", "continue"))) if loop else ("store", var())

    def run(self, v):
        """one thread in Python"""
        out = [0] * 2
        def go(b):
            for s in b:
                if s[0] == "set":
                    y = s[4][1] if isinstance(s[4], tuple) else v[s[4]]; v[s[1]] = self.BIN[s[2]](v[s[3]], y) & 0xFFFFFFFF
                elif s[0] == "swap":
                    x = [v[k] for k in s[1]]
                    for k, y in zip(s[1], x[1:] + x[:1]):
                        v[k] = y
                elif s[0] == "store":
                    out[1] = (out[1] * 31 + v[s[1]]) & 0xFFFFFFFF
                elif s[0] == "if":
                    w = go(s[2]) if self.CMP[s[1][0]](v[s[1][1]], v[s[1][2]]) else go(s[3]) if s[3] else None
                    if w:
                        return w
                elif s[0] == "leave":
                    if self.CMP[s[1][0]](v[s[1][1]], v[s[1][2]]):
                        return s[2]
                else:
                    for _ in range((v[s[1][0]] & s[1][1]) + 1):    # (a number of turns that clang does not know)
                        if self.CMP[s[3][0]](v[s[3][1]], v[s[3][2]]) and _ > 0:
                            break
                        if go(s[2]) == "break":
                            break
        go(self.tree)
        for x in v:
            out[0] = (out[0] * 33 ^ x) & 0xFFFFFFFF
        return out

    def id(self):
        self.n += 1; return f"%t{self.n}"

    def asm(self):
        o = self.o = []; cs = set()
        def cond(c):
            a, b, q = self.id(), self.id(), self.id(); o.append(f"{a} = OpLoad %uint %v{c[1]}"); o.append(f"{b} = OpLoad %uint %v{c[2]}")
            if c[0] == "IEqual":                            # (of the low two bits, so that it is not always false)
                x, y = self.id(), self.id(); o.append(f"{x} = OpBitwiseAnd %uint {a} %u3"); o.append(f"{y} = OpBitwiseAnd %uint {b} %u3"); a, b = x, y
            o.append(f"{q} = Op{c[0]} %bool {a} {b}"); return q
        def go(b, brk, cont):                               # -> does the end of the block go on?
            for s in b:
                if s[0] == "set":
                    x, y, q = self.id(), self.id(), self.id(); o.append(f"{x} = OpLoad %uint %v{s[3]}")
                    if isinstance(s[4], tuple):
                        cs.add(s[4][1]); y = f"%k{s[4][1]}"
                    else:
                        o.append(f"{y} = OpLoad %uint %v{s[4]}")
                    o.append(f"{q} = Op{s[2]} %uint {x} {y}"); o.append(f"OpStore %v{s[1]} {q}")
                elif s[0] == "swap":
                    x = [self.id() for _ in s[1]]; o.extend([f"{a} = OpLoad %uint %v{k}" for a, k in zip(x, s[1])] + [f"OpStore %v{k} {a}" for a, k in zip(x[1:] + x[:1], s[1])])
                elif s[0] == "store":
                    x, y, z, q = (self.id() for _ in range(4)); cs.add(31); o.extend([f"{x} = OpLoad %uint %acc", f"{y} = OpLoad %uint %v{s[1]}", f"{z} = OpIMul %uint {x} %k31", f"{q} = OpIAdd %uint {z} {y}", f"OpStore %acc {q}"])
                elif s[0] == "if":
                    t, e, m = self.id(), self.id(), self.id(); c = cond(s[1]); o.append(f"OpSelectionMerge {m} None"); o.append(f"OpBranchConditional {c} {t} {e if s[3] else m}"); o.append(f"{t} = OpLabel"); go(s[2], brk, cont); o.append(f"OpBranch {m}")
                    if s[3]:
                        o.append(f"{e} = OpLabel"); go(s[3], brk, cont); o.append(f"OpBranch {m}")
                    o.append(f"{m} = OpLabel")
                elif s[0] == "leave":
                    t, m = self.id(), self.id(); c = cond(s[1]); o.append(f"OpSelectionMerge {m} None"); o.append(f"OpBranchConditional {c} {t} {m}"); o.append(f"{t} = OpLabel"); o.append(f"OpBranch {brk if s[2] == 'break' else cont}"); o.append(f"{m} = OpLabel")
                else:
                    h, t, t2, t3, b2, ct, m, i, i1, c0, c1, pre, no = (self.id() for _ in range(13)); l0, l1, l2 = (self.id() for _ in range(3)); cs.add(s[1][1])
                    o.extend([f"{l0} = OpLoad %uint %v{s[1][0]}", f"{l1} = OpBitwiseAnd %uint {l0} %k{s[1][1]}", f"{l2} = OpIAdd %uint {l1} %u1"])
                    o.extend([f"OpBranch {pre}", f"{pre} = OpLabel", f"OpBranch {h}", f"{h} = OpLabel", f"{i} = OpPhi %uint %u0 {pre} {i1} {ct}", f"OpLoopMerge {m} {ct} None", f"OpBranch {t}", f"{t} = OpLabel", f"{c0} = OpULessThan %bool {i} {l2}", f"OpBranchConditional {c0} {t2} {m}", f"{t2} = OpLabel"])
                    c = cond(s[3]); o.extend([f"{c1} = OpINotEqual %bool {i} %u0", f"{no} = OpLogicalAnd %bool {c} {c1}", f"OpBranchConditional {no} {m} {b2}", f"{b2} = OpLabel"]); go(s[2], m, ct)
                    o.extend([f"OpBranch {ct}", f"{ct} = OpLabel", f"{i1} = OpIAdd %uint {i} %u1", f"OpBranch {h}", f"{m} = OpLabel"])
        go(self.tree, None, None); N = self.nvar; cs |= {33, N, *range(N)}
        head = test_ops.HEAD + "%pfu = OpTypePointer Function %uint\n" + "".join(f"%k{c} = OpConstant %uint {c}\n" for c in sorted(cs)); L = ["%main = OpFunction %void None %fnt", "%entry = OpLabel", "%acc = OpVariable %pfu Function"] + [f"%v{k} = OpVariable %pfu Function" for k in range(N)]
        L += ["OpStore %acc %u0", "%pidx = OpAccessChain %piu %id %u0", "%idx = OpLoad %uint %pidx", f"%base = OpIMul %uint %idx %k{N}"]
        for k in range(N):
            L += [f"%o{k} = OpIAdd %uint %base %k{k}", f"%p{k} = OpAccessChain %psu %inp %u0 %o{k}", f"%x{k} = OpLoad %uint %p{k}", f"OpStore %v{k} %x{k}"]
        E = []; h = "%u0"
        for k in range(N):
            a, b, c = self.id(), self.id(), self.id(); E += [f"{a} = OpLoad %uint %v{k}", f"{b} = OpIMul %uint {h} %k33", f"{c} = OpBitwiseXor %uint {b} {a}"]; h = c
        E += ["%q0 = OpIMul %uint %idx %u2", "%q1 = OpIAdd %uint %q0 %u1", "%z0 = OpAccessChain %psu %outp %u0 %q0", "%z1 = OpAccessChain %psu %outp %u0 %q1", f"OpStore %z0 {h}", "%acc1 = OpLoad %uint %acc", "OpStore %z1 %acc1", "OpReturn", "OpFunctionEnd"]
        return head + "\n".join(L + o + E) + "\n"


def randoms(rnd, warp, nreg, fp18):
    seed = rnd.getrandbits(30); p = Program(seed); sh = compile(spirv.assemble(p.asm()), nreg=nreg); n = 32; N = p.nvar; v = [[rnd.getrandbits(rnd.choice((2, 4, 32))) for _ in range(N)] for _ in range(n)]; mem = np.zeros(n * (N + 2), U); mem[: n * N] = np.array(v, U).ravel()
    m = sim32.Machine(sh.text, mem, const(sh, {(0, 0): (0, 4 * n * N), (0, 1): (4 * n * N, 8 * n)}), frame=sh.info["frame"], k138=sh.info if "words" in sh.info else None); m.run(n, dict(wgx=np.arange(n), wgy=0, wgz=0, lidx=0), warp=warp); bad = []; sh.info["depth"] = m.depth
    for k in range(n):
        g = [int(x) for x in mem[n * N + 2 * k: n * N + 2 * k + 2]]; w = p.run(list(v[k]))
        if g != w:
            bad.append((seed, k, g, w))
    return sh, bad


SHADERS = [collatz, groups, blur, layout, triangle, skin, skinned, toon, texl, cel]


def whole(job):
    f, seed, warp, nreg, fp18 = job; fp18 = fp18 or nreg is None; WARP[0] = warp
    try:
        sh, bad = f(random.Random(seed), warp, nreg, fp18); return f.__name__, bad, sh.info
    except Exception:
        return f.__name__, [(job[1:], traceback.format_exc()[-1500:])], {}


def refused():
    bad = []; ops = lambda b: test_ops.source(("", "u", b, None, None, 0))
    for what, src, why in (("64-bit integers", test_ops.HEAD.replace("%bool = OpTypeBool", "%bool = OpTypeBool\n%long = OpTypeInt 64 0"), "64-bit integers"), ("Float64", "OpCapability Float64\n" + test_ops.HEAD, "capability Float64"), ("a stage", test_ops.HEAD.replace("GLCompute", "Geometry"), "Geometry"),
                           ("fp64 packing", ops("%q = OpBitwiseAnd %uint %x0 %x1\n%r = OpExtInst %uint %glsl PackDouble2x32 %q"), "PackDouble2x32"), ("another file", None, "not a SPIR-V module")):
        try:
            spv.compile(spirv.assemble(src) if src else b"#version 450 ...." * 4); bad.append(f"{what}: compiled")
        except spirv.Err as e:
            if why not in str(e):
                bad.append(f"{what}: {e}")
    return bad


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200; bad = runs = 0; info = {}
    def say(name, b):
        nonlocal bad
        bad += len(b)
        for x in b[:2]:
            print(f"BAD {name}: {x}"[:900])
    J = [(f, s, w, r, x) for f in SHADERS for s in (1, 2) for w, r, x in ((4, (32, 32), False), (32, (32, 32), False), (4, (32, 32), True), (8, (16, 16), False), (4, (64, 64), False), (4, None, False), (16, None, True)) if not (x and f in (collatz, groups, layout, triangle))]
    J += [(randoms, 1000 + k, (4, 8, 32, 16)[k % 4], ((32, 32), (8, 8), (6, 6), None)[k % 4], False) for k in range(int(os.environ.get("PROGRAMS", "150")))]
    with ProcessPoolExecutor(int(os.environ.get("JOBS", "4"))) as pool:
        a = pool.map(test_ops.check, [(k, n, k, x) for x in ("full", "138k") for k in range(len(test_ops.OPS))], chunksize=4); b = pool.map(whole, J, chunksize=2)
        for op, (r, x, _) in zip(test_ops.OPS * 2, a):
            runs += r; say(op[0], x)
        for j, (name, x, i) in zip(J, b):
            runs += 1; say(f"{name} {j[1:]}", x)
            if i and j[3] == (32, 32):
                info.setdefault(name, i)
            if i and j[3] is None and name != "randoms":
                info.setdefault(name + " 138k", i)
            for k in ("spills", "depth"):
                info[k] = max(info.get(k, 0), i.get(k, 0))
    say("refused", refused())
    if "-v" in sys.argv or bad == 0:
        for f in SHADERS:
            i = info.get(f.__name__)
            if i:
                print(f"  {f.__name__:10} {i['stage']:10} {i['instructions']:4} instructions, registers {i['registers'][0]} + {i['registers'][1]}" + (f", {i['spills']} spilled" if i["spills"] else "") + (lambda q: f"; 138k: {q['instructions']}, {q['words']} of them with a word" if q else "")(info.get(f.__name__ + " 138k")))
        print(f"  random programs: at most {info['depth']} entries on the stack of branches, {info['spills']} registers spilled")
    print(f"{'FAIL' if bad else 'PASS'}: {len(test_ops.OPS)} operations, {len(SHADERS)} shaders, {len(J)} runs of whole programs, {runs} runs, mismatches={bad}")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
