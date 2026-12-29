#!/usr/bin/env python3
"""A SPIR-V pixel shader (tools/spv of the vulkan-shader branch, --target 138k) on the whole 20K system with I32 = 1: the rasterizer starts its warps,
the band renderer draws, and every pixel of the frame is compared with sim32.py's run of the same program.

The triangles' numbers are worked out here, as a setup program will do on the GPU: records for band_ctl (LIT: 12 numbers a triangle) hold t[0] .. t[11];
t[11] is the address of all of a triangle's numbers in SDRAM.

Usage: python3 syn/host/run_spv_138k.py [N=24 pairs] [SEED=1] [SIZE=60] [OUT=dir] [NOSIM=1] [SCENE=mmd [PART=0/4]]"""
import os, random, struct, subprocess, sys
if os.environ.get("X138"):              # syn/x138: 16 lanes a warp, 8 warps, a DDR3 model of 24 cycles
    for k, v in dict(T="16", FP_LANES="16", WARPS="8", SLW="10", IW="64", BW="8").items():
        os.environ.setdefault(k, v)
for k, v in dict(SUBMIT="0", HASCMP="0", WARPS="4", FP_LANES="4", FP_FPIPE="3", LFP="10", FMA="1", FPRF="1", SB="2", FP16="0", FP_IREG="0", PAIRS="1", LIT="1", SHADER="gtoon", ATTR="0", I32="1", RF2X="2").items():
    os.environ.setdefault(k, v)
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
SPV = os.path.abspath(os.environ.get("SPV", os.path.join(HERE, "../../tools/spv"))); os.environ.setdefault("T138", os.path.join(HERE, "../..")); sys.path.insert(0, SPV)
import numpy as np
import run_setup as S
import circuit, k138, sim32, spv
import sched32
RR, U, F = S.RR, np.uint32, np.float32
T = int(os.environ.get("T", "4")); X138 = bool(os.environ.get("X138"))
TRI = int(os.environ.get("TRI", "28"))       # a triangle's numbers in the core: 28 (records of 64 words a pair, CTRL bits 4 and 5) or 12 (32 words; the others by LD)
FARW = 0x140000                       # SDRAM word of the shader's data; its address for the shader is 0x200000 more (sim32.FAR)
assert sim32.FAR == 0x200000 + FARW
bits = lambda x: struct.unpack("<I", struct.pack("<f", float(x)))[0]


def program(name, state):
    s = spv.compile(spv.load(f"{SPV}/shaders/{name}"), state, target="138k", threads=T, **({"tri": TRI} if TRI != 12 else {})); w = k138.words(s.text); no = [l for l, x in w if x is None and not l.endswith(":")]
    assert not no, f"operations without a word: {no[:5]}"
    return s, circuit.sbann.annotate(sched32.schedule([x for _, x in w if x is not None]), True)


def plane(p, a):
    """p: three corners in 1/16 pixel, a: their numbers -> value at the first, its steps for 1/16 pixel"""
    (x0, y0), (x1, y1), (x2, y2) = p; d = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0); a1, a2 = a[1] - a[0], a[2] - a[0]
    return a[0], (a1 * (y2 - y0) - a2 * (y1 - y0)) / d, (a2 * (x1 - x0) - a1 * (x2 - x0)) / d


def numbers(sh, c, p, z, w, attr, off):
    """the numbers of a triangle (uint32); attr: (location, component) -> three numbers, or one (flat); off: the place of the first corner of the planes"""
    n = np.zeros(sh.info["numbers"], U); put = lambda k, a: n.__setitem__(slice(k, k + 3), [bits(x) for x in plane(p, a)]); put(0, z); put(3, [1 / x for x in w])
    for v in sh.info["varyings"]:
        a = attr[v["location"], v["component"]]
        if v["kind"] == "flat":
            n[v["tri"]] = a
        else:
            put(v["tri"], [x / y for x, y in zip(a, w)] if v["kind"] == "perspective" else a)
    sim32.scaled(sh.info, n, c)                             # (planes that the shader wants times a number, plus a number)
    for k, e in sh.info.get("derived", ()):
        n[k] = c[sim32.tree(e, c, n) // 4]
    return n


def scene(rnd, n, size):
    """pairs of triangles all over the frame: [(4 corners in 1/16 pixel, depths 0 .. 1, w, {(location, component): 4 numbers}, flat numbers)]"""
    out = []
    for k in range(n):
        cx, cy = rnd.uniform(0, 320), rnd.uniform(0, 240); r = size if k % 5 else size * 3; a = rnd.uniform(0, 6.28); q = []
        for i in range(4):
            t = a + i * 1.57 + rnd.uniform(-.4, .4); d = r * rnd.uniform(.5, 1); q.append((int(16 * (cx + d * np.cos(t))), int(16 * (cy + d * np.sin(t)))))
        z = [rnd.uniform(.1, .9)] * 4; z = [min(.98, max(.01, x + rnd.uniform(-.05, .05))) for x in z]; f = rnd.uniform
        s = .6 if k % 7 else 8                                     # (every 7th: so much texture a pixel that the shader paints it pink)
        out.append((q, z, [f(1, 3) for _ in q], {(0, 0): [f(-1, 1) * s for _ in q], (0, 1): [f(-1, 1) * s for _ in q], (1, 0): [f(-.2, 1) for _ in q], (3, 0): [f(.05, .95) for _ in q], (3, 1): [f(.05, .95) for _ in q], (3, 2): [f(.2, .8) for _ in q]}, {(2, 0): rnd.randrange(4)}))
    return out


def depths(q, tl, mw, mh):
    """the least depth of the triangles tl over the corners q (0 .. 1 each) at the middle of each of mw x mh texels; 1: none"""
    zm = np.full((mh, mw), 1.)
    for idx, _, _ in tl:                                    # the map, at its texels' centres
        p = q[idx]; xy = p[:, :2] * (mw, mh) - .5; x0, y0 = np.floor(xy.min(0)).astype(int); x1, y1 = np.ceil(xy.max(0)).astype(int); X, Y = np.meshgrid(np.arange(max(x0, 0), min(x1, mw - 1) + 1), np.arange(max(y0, 0), min(y1, mh - 1) + 1)); d = (xy[1] - xy[0])[0] * (xy[2] - xy[0])[1] - (xy[1] - xy[0])[1] * (xy[2] - xy[0])[0]
        if d and X.size:
            u = ((X - xy[0, 0]) * (xy[2] - xy[0])[1] - (Y - xy[0, 1]) * (xy[2] - xy[0])[0]) / d; v = ((Y - xy[0, 1]) * (xy[1] - xy[0])[0] - (X - xy[0, 0]) * (xy[1] - xy[0])[1]) / d; k = (u >= 0) & (v >= 0) & (u + v <= 1); z = p[0, 2] + u * (p[1, 2] - p[0, 2]) + v * (p[2, 2] - p[0, 2]); zm[Y[k], X[k]] = np.minimum(zm[Y[k], X[k]], z[k])
    return zm


def mmd(env):
    """the model of run_frame.py with its own textures, a light, and a map of depths seen from the light -> (like scene(), texture 256 x 256 rgba8, map as floats)"""
    verts, tl, tex, _ = S.build_scene(dict(env, SCENE="mmd")); pts, _, _, _, _ = S.mmd_input; M = np.array(S.mmd_eff["cam"], float); nrm = np.array(S.mmd_eff["nrm"], float); P = np.array(pts, float)
    clip = np.c_[P, np.ones(len(P))] @ M.T; w = clip[:, 3]; L = np.array(S.LIGHT) / np.linalg.norm(S.LIGHT); lit = nrm @ L; mw = 128
    a = np.cross(L, [0, 1, 0]); a /= np.linalg.norm(a); q = P @ np.stack([a, np.cross(L, a), -L]).T; lo, hi = q.min(0), q.max(0); q = (q - lo) / (hi - lo) * [.96, .96, .9] + [.02, .02, .05]      # (0 .. 1; z grows away from the light)
    zm = depths(q, tl, mw, mw)
    s16 = lambda v: (int(v) + 32768 & 0xFFFF) - 32768; d = (1 / w.min() - 1 / w) / (1 / w.min() - 1 / w.max()) * .9 + .05; out = []      # (1 / w is a plane on the screen, so this depth is one too)
    for idx, us, vs in S.make_pairs(tl):
        xy = [(s16(verts[i][0]), s16(verts[i][1])) for i in idx]
        if len({idx[0], idx[1], idx[2]}) == 3 and (xy[1][0] - xy[0][0]) * (xy[2][1] - xy[0][1]) != (xy[1][1] - xy[0][1]) * (xy[2][0] - xy[0][0]):
            out.append((xy, [d[i] for i in idx], [w[i] for i in idx], {(0, 0): [u / 65536 for u in us], (0, 1): [v / 65536 for v in vs], (1, 0): [lit[i] for i in idx], (3, 0): [q[i][0] for i in idx], (3, 1): [q[i][1] for i in idx], (3, 2): [q[i][2] - .012 for i in idx]}, {(2, 0): 0}))
    t = np.array(tex, np.int64); ex = lambda v, k: v * 255 // k; t = 255 << 24 | ex(t & 31, 31) << 16 | ex(t >> 5 & 63, 63) << 8 | ex(t >> 11, 31)
    return out, t.astype(U), zm


def dump(path):
    """what $writememh left of the 8 MB -> words"""
    got = np.zeros(1 << 21, np.uint32); at = 0
    for x in open(path).read().split("\n"):
        if x[:2] == "//" or not x:
            continue
        if x[0] == "@":
            at = int(x[1:], 16); continue
        for y in x.split():
            got[at] = int(y, 16) if "x" not in y else 0xDEADBEEF; at += 1
    return got


def paint(sh, draws, const, store, unit=None):
    """the model: every quad of the triangles (S.draw_box, org: their first corner, tri: their numbers) through sim32.py, its threads all in one warp (the program sees no difference: a quad's four are together)
    -> depth, colour, where two were equally deep, the constants c[16] .., quads, the background's colour"""
    zb = np.full((240, 320), 0xFFFF); clear = RR.rgb565(168, 180, 196); cb = np.full((240, 320), clear); tie = np.zeros((240, 320), bool); uni = None; quads = 0
    parts = []
    for k, d in enumerate(draws):
        x0, x1, y0, y1 = d["box"]; X, Y = np.meshgrid(np.arange(x0, (x1 | 1) + 1), np.arange(y0, (y1 | 1) + 1))
        ins = np.logical_and.reduce([e + a * (X - x0) + b * (Y - y0) >= 0 for e, a, b in d["edges"]]) & (X <= 319) & (Y <= 239)
        g = lambda a: a.reshape(a.shape[0] // 2, 2, -1, 2).swapaxes(1, 2).reshape(-1, 4); X, Y, ins = g(X), g(Y), g(ins); on = ins.any(1); X, Y, ins = (a[on].ravel() for a in (X, Y, ins)); parts.append((X, Y, ins, np.full(len(X), k)))
    X, Y, ins, K = (np.concatenate(a) for a in zip(*parts)); quads = len(X) // 4; ox, oy = (np.array([d["org"][i] for d in draws]) for i in (0, 1)); tri = np.stack([d["tri"] for d in draws], 1); code = sim32.parse(sh.text)
    for a in range(0, len(X), 4096):
        c = slice(a, a + 4096); x, y, k = X[c], Y[c], K[c]; m = sim32.Machine(code, np.zeros(131072, U), const, (), frame=sh.info["frame"], fp18=True, k138=sh.info); m.far = store; m.unit = unit; m.tri = tri[:, k]      # (numbers of its own for each thread)
        got = m.run(len(x), dict(dx=(16 * x + 8 - ox[k]).astype(F), dy=(16 * y + 8 - oy[k]).astype(F), px=x, py=y), warp=len(x)); uni = m.uni
        for j in np.nonzero(ins[c])[0]:
            if got[j] is not None:
                z = round(got[j][1] * 65535); v, u = y[j], x[j]
                if z < zb[v, u]:
                    zb[v, u], cb[v, u], tie[v, u] = z, got[j][0], False
                elif z == zb[v, u]:
                    tie[v, u] = True
    return zb, cb, tie, uni, quads, clear


def main():
    env = os.environ; rnd = random.Random(int(env.get("SEED", "1"))); out = os.path.abspath(env.get("OUT", os.path.join(S.ROOT, "syn", "build", "spv"))); os.makedirs(out, exist_ok=True); S.W, S.H = 320, 240; RR.W, RR.H = 320, 240; RR.EW = 28
    st = {"images": {(1, 0): dict(filter="linear", wrap="repeat"), (1, 1): dict(filter="linear", wrap="clamp", format="r32f", size=(128, 128) if env.get("SCENE") == "mmd" else (64, 64))}, "color": "rgb565"}
    unit = env.get("UNIT") == "1"               # the colour texture in the raster unit (TEX.L), 5-6-5
    if unit:
        st["images"][1, 0].update(unit=True, format="rgb565", size=(256, 256) if env.get("SCENE") == "mmd" else (64, 64))
    sh, ws = program("toon.frag.spvasm", st); D = sh.info["descriptors"]; print(f"toon: {len(ws)} instructions, {sh.info['numbers']} numbers a triangle, {sh.info['frame']} bytes a thread")
    # the shader's data in SDRAM: colour texture, shadow map, the threads' own memory, the triangles' numbers
    tw, th, mw = 64, 64, 64; far = 4 * sim32.FAR; blob = lambda x, y: ((x >> 3) + (y >> 3)) % 5
    tex = np.array([(rnd.getrandbits(24) & 0x1F1F1F) + (0x80 << 8 * (blob(x, y) % 3)) | (0 if blob(x, y) == 4 and x < 32 else 255) << 24 for y in range(th) for x in range(tw)], U)
    dep = np.array([bits(.5 + .3 * np.sin(x / 7) * np.cos(y / 5)) for y in range(mw + 1) for x in range(mw)] + [0], U)
    if env.get("SCENE") == "mmd":
        ps, tex, zm = mmd(env); tw = th = 256; mw = len(zm); assert mw == 128; dep = np.concatenate([zm, zm[-1:]]).astype(F).view(U).ravel(); dep = np.append(dep, dep[-1])
    const = np.zeros(1024, U); const[:8] = [bits(x) for x in ((1, 1, 1, 1) * 2 if env.get("SCENE") == "mmd" else (1, .9, .8, 1, .7, .8, 1, 1))]; const[8] = bits(.4); at_map = len(tex); at_own = -(-(at_map + len(dep)) // 8) * 8; at_num = at_own + 64 * T
    const[D[1, 0] // 4: D[1, 0] // 4 + 3] = far, 4 * len(tex), tw | th << 16; const[D[1, 1] // 4: D[1, 1] // 4 + 3] = far + 4 * at_map, 4 * mw * mw, mw | mw << 16
    t5 = ((tex >> 3 & 31) << 11 | (tex >> 10 & 63) << 5 | tex >> 19 & 31).reshape(th, tw) if unit else None      # (rgba8: r is the lowest byte)
    ps = ps if env.get("SCENE") == "mmd" else scene(rnd, int(env.get("N", "24")), float(env.get("SIZE", "40")))
    if env.get("PART"):                         # PART=k/n: the k-th (from 0) of n parts of the pairs (32 at a time), a frame of its own (to run side by side)
        k, m = map(int, env["PART"].split("/")); ps = [p for j, p in enumerate(ps) if j // 32 % m == k]
    S.set_depth_classes([int(65535 * z) for p in ps for z in p[1]]); mem = {}; allnum = []; draws = []
    RW = 64 if TRI > 12 else 32; stride = -(-sh.info["numbers"] // 8) * 8
    for j, (q, z, w, at, flat) in enumerate(ps):
        rec = {13 + i: (x & 0xFFFF) | (y & 0xFFFF) << 16 for i, (x, y) in enumerate(q)}; sg = []
        for t, c in enumerate(((0, 1, 2), (0, 2, 3))):
            p = [q[i] for i in c]; area = (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0]); sg.append(area < 0)
            if area == 0:                           # (no second triangle)
                assert t, "no area"; allnum.append(np.zeros(stride, U)); continue
            n = numbers(sh, const, p, [z[i] for i in c], [w[i] for i in c], {**{k: [a[i] for i in c] for k, a in at.items()}, **flat}, 0); a = at_num + stride * len(allnum); allnum.append(np.concatenate([n, np.zeros(stride - len(n), U)]))
            tri = n[:TRI].copy()
            if sh.info["tri_pointer"]:
                tri[11] = 2 * (sim32.FAR + a)
            for k, x in enumerate(tri):
                rec[20 + 16 * t + k if k > 11 else k if t == 0 else 29 if k == 11 else 17 + k] = int(x)
            b = S.draw_box([x for x, _ in p], [y for _, y in p], sg[-1])
            if b:
                draws.append(dict(b, org=p[0], tri=tri))
        rec[12] = (int(65535 * min(z)) - 2 - 32768 & 0xFFFF) | sg[0] << 31 | sg[1] << 30; ys = [y for _, y in q]
        if q[3] != q[0] and sg[1] is False and (q[2][0] - q[0][0]) * (q[3][1] - q[0][1]) == (q[2][1] - q[0][1]) * (q[3][0] - q[0][0]):
            rec[16] = rec[13]
        for k, x in rec.items():
            mem[S.RBASE + RW * j + k] = x
        if RW == 64:
            mem[S.ABASE + 2 * j + 1] = S.NOLINES
        mem[S.ABASE + RW // 32 * j] = (min(ys) & 0xFFFF) | ((max(ys) - 8 & 0xFFF0) | S.depth_class(int(65535 * min(z)))) << 16
    store = np.concatenate([tex, dep, np.zeros(at_num - at_map - len(dep), U), *allnum])
    with open(f"{out}/frame.hex", "w") as f:
        f.write(f"@{FARW:x}\n" + "".join(f"{x:08x}\n" for x in store)); last = None
        for a in sorted(mem):
            f.write((f"@{a:x}\n" if a != (last or -2) + 1 else "") + f"{mem[a]:08x}\n"); last = a
    open(f"{out}/prog.hex", "w").write("".join(f"{w & 0xFFFFFFFF:08x}\n{w >> 32:08x}\n" for w in ws))
    if unit:                                    # tiles of 8 x 8 texels
        Y, X = np.mgrid[0:th, 0:tw]; q = np.zeros(tw * th, U); q[((Y >> 3) * (tw >> 3) + (X >> 3)) * 64 + (Y & 7) * 8 + (X & 7)] = t5
        with open(f"{out}/frame.hex", "a") as f:
            f.write("@180000\n" + "".join(f"{b << 16 | a:08x}\n" for a, b in q.reshape(-1, 2)))
        assert FARW + len(store) <= 0x180000 or FARW >= 0x188000
    zb, cb, tie, uni, quads, clear = paint(sh, draws, const, store, t5)
    cs = [2 * (sim32.FAR + at_own) if x[0] == "private" else int(u) for x, u in zip(sh.info["slots"], uni)]; n = len(ps)
    cmds = [f"00 {0x35 if RW == 64 else 5:x}", "1a 180000", f"1b {int(np.log2(th)) << 4 | int(np.log2(tw)):x}" if unit else "1b 88", "15 180000", "18 0", *(f"0c {x:x}" for x in cs), "1c 0", f"1d {S.RBASE:x}", "1e c0000", f"1f {S.ABASE:x}", f"17 {clear:x}", "i", "c 0", "01 4", "i", f"01 {(RW // 32 * n << 16) | 0x10:x}", "c 100", "01 8", "i", "c 1"]
    open(f"{out}/cmds.txt", "w").write("\n".join(cmds) + "\n"); print(f"{n} pairs, {quads} quads, {(cb != clear).sum()} pixels drawn")
    if env.get("NOSIM"):
        return 0
    if os.path.exists(f"{out}/fb.hex"):
        os.remove(f"{out}/fb.hex")
    r = subprocess.run([os.path.join(HERE, "..", "x138", "sim.sh") if X138 else os.path.join(HERE, "sim.sh"), out, out], env=dict(env, TEST="5", XP=env.get("XPX", "")), capture_output=True, text=True); print(r.stdout.strip()); print(r.stderr.strip()[-1500:])
    if not os.path.exists(f"{out}/fb.hex"):
        return 1
    fb = np.array([int(l, 16) if "x" not in l else -1 for l in open(f"{out}/fb.hex").read().split()]).reshape(240, 320); bad = (fb != cb) & ~tie
    print(f"CHECK pixels={fb.size} drawn={(fb != clear).sum()} colours={len(np.unique(fb))} mismatches={bad.sum()} ties={tie.sum()}")
    for y, x in np.argwhere(bad)[:6]:
        print(f"  {x}, {y}: got {fb[y, x]:04x} want {cb[y, x]:04x} z {zb[y, x]:04x}")
    c = lambda a: np.stack([(a >> 11) * 255 // 31, (a >> 5 & 63) * 255 // 63, (a & 31) * 255 // 31], -1).astype(np.uint8)
    try:
        from PIL import Image
        for nm, a in (("gpu.png", fb), ("model.png", cb)):
            Image.fromarray(c(a)).resize((640, 480), Image.NEAREST).save(f"{out}/{nm}")
    except ImportError:
        pass
    return int(bad.any())


if __name__ == "__main__":
    sys.exit(main())
