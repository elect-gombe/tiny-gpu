#!/usr/bin/env python3
"""A whole frame of the MMD model by SPIR-V shaders on the 20K system with I32 = 1: launches of the vertex shader (skin.vert with the place in the shadow map) and of the
program that makes the triangles' numbers (spv_setup.py), then the pixel shader (toon.frag). The SDRAM the launches leave and every pixel are compared with sim32.py.
PS=cel3d: cel3d.frag instead, a shader for the raster unit's own texture (TEX, SHADE, EMITRZ): the nearest texel, the map of 52 x 56 texels of 15 bits in a part of the texture that the model does not use.
Usage: python3 syn/host/run_spvf.py [PS=cel3d] [PART=0/4: some of the pairs, and their vertices only] [ROTY=30] [NOSIM=1] [OUT=dir]"""
import os, subprocess, sys
import run_spv as R
from run_spv import S, RR, U, F, T, sim32, spv, k138, bits, np
import spirv, spv_setup
HERE = R.HERE; SLOTS = os.environ.get("SLOTS", "1") == "1"; LIST = os.environ.get("LIST", "1") == "1"; TMAX, TSET = (int(x) for x in os.environ.get("TMAX", "1008,512").split(",")); FAR = 0x140000; far = lambda w: 4 * (0x200000 + w)
STRIDE = 44; VST = {"vertex": {0: dict(binding=0, stride=STRIDE, offset=0, format="rgb32f"), 1: dict(binding=0, stride=STRIDE, offset=12, format="rgb32f"), 2: dict(binding=0, stride=STRIDE, offset=24, format="rg32f"), 3: dict(binding=0, stride=STRIDE, offset=32, format="rgba8ui"), 4: dict(binding=1, stride=16, offset=0, format="rgba32f")}}


def words(sh):
    w = k138.words(sh.text); no = [l for l, x in w if x is None and l[-1] != ":"]; assert not no, no[:5]
    return R.circuit.sbann.annotate(R.sched32.schedule([x for _, x in w if x is not None]), True)


def main():
    env = dict(os.environ, SCENE="mmd"); out = os.path.abspath(env.get("OUT", os.path.join(S.ROOT, "syn", "build", "spvf"))); os.makedirs(out, exist_ok=True); S.W, S.H = 320, 240; RR.W, RR.H = 320, 240; RR.EW = 28
    ps_ = env.get("PS", "toon"); X0, Y0, MW, MH = S.MAP; cel = ps_ != "toon"      # (u, v of the model: -1/2 .. 1/2)
    fs, fw = R.program(f"{ps_}.frag.spvasm", {"images": {(1, 0): dict(filter="nearest", wrap="inside", format="rgb565", at=(0, 0), size=(256, 256)), (1, 1): dict(filter="nearest", wrap="inside", format="d15", at=(X0, Y0), size=(MW, MH))}, "color": "rgb565"} if cel else {"images": {(1, 0): dict(filter="linear", wrap="repeat", size=(256, 256)), (1, 1): dict(filter="linear", wrap="clamp", format="r32f", size=(128, 128))}, "color": "rgb565"})
    vs = spv.compile(spirv.assemble(spv_setup.skin_place(open(f"{R.SPV}/shaders/skin.vert.spvasm").read())), dict(VST, screen=dict(size=(320, 240), perspective=[(v["location"], v["component"]) for v in fs.info["varyings"] if v["kind"] == "perspective"])), target="138k", threads=T, tri=28); ss = spv.compile(spirv.assemble(spv_setup.program(vs.info["outputs"], vs.info["record"], fs.info["varyings"], fs.info["derived"], fs.info.get("scaled", ()), slots=SLOTS)), target="138k", threads=T, tri=28)
    vw, sw = words(vs), words(ss); print(f"instructions: vertex {len(vw)}, setup {len(sw)}, pixel {len(fw)}")
    # the scene: run_spv.mmd's textures; the vertices as a model file has them
    _, tl, t565, _ = S.build_scene(env); pts, _, _, _, _ = S.mmd_input; M = np.array(S.mmd_eff["cam"], float); nrm = np.array(S.mmd_eff["nrm"], float); P = np.array(pts, float); ps, tex, zm = R.mmd(env); unit = None
    A = M.copy(); A[0] /= 16 * 320 / 1; A[1] /= 16 * 240 / 1      # (cam: 12.4 of the screen without its middle: x / w * 16 * W)
    A[0] *= 2; A[1] *= 2; w = (np.c_[P, np.ones(len(P))] @ M.T)[:, 3]; lo, hi = w.min(), w.max(); A[2] = 0      # z / w = a + b / w: 0.05 at the nearest, 0.95 at the farthest
    b_ = -.9 / (1 / lo - 1 / hi); a_ = .05 - b_ / lo; A[2] = a_ * M[3]; A[2][3] += b_
    L = np.array(S.LIGHT) / np.linalg.norm(S.LIGHT); a = np.cross(L, [0, 1, 0]); a /= np.linalg.norm(a); Q = np.stack([a, np.cross(L, a), -L]); q = P @ Q.T; ql, qh = q.min(0), q.max(0); k = np.array([.96, .96, .9]) / (qh - ql); LM = np.zeros((4, 4)); LM[:3, :3] = Q * k[:, None]; LM[:3, 3] = [.02, .02, .05 - (float(env.get("BIAS", ".03")) if cel else .012)] - ql * k
    if cel:
        unit = np.array(t565, U).reshape(256, 256).copy(); unit[Y0: Y0 + MH, X0: X0 + MW] = np.minimum(R.depths((q - ql) * k + [.02, .02, .05], tl, MW, MH) * 32767, 32767).astype(U)
    pairs = [(i, us, vs_) for i, us, vs_ in S.make_pairs(tl) if len({i[0], i[1], i[2]}) == 3]
    if env.get("PART"):
        k, m = map(int, env["PART"].split("/")); pairs = [p for j, p in enumerate(pairs) if j // 32 % m == k]
    vert = {}; index = []                                   # a vertex is a place and its u, v
    for i, us, vs_ in pairs:
        index += [vert.setdefault((x, u, v), len(vert)) for x, u, v in zip(i, us, vs_)]
    nv, npair = len(vert), len(pairs); vb = np.zeros((nv, STRIDE // 4), U); wb = np.zeros((nv, 4), F); wb[:, 0] = 1
    for (x, u, v), k in vert.items():
        vb[k, :8] = np.array([*P[x], *nrm[x], u / 65536, v / 65536], F).view(U)
    # SDRAM (words): the frame 0 .., records, y table, then from FAR on what the shaders reach by themselves
    store = []; top = [FAR]
    def place(x, align=8):
        x = np.asarray(x); x = x.view(U) if x.dtype == F else x.astype(U); top[0] = -(-top[0] // align) * align; at = top[0]; store.append((at, x.ravel())); top[0] += x.size; return at
    mw = len(zm); assert mw == 128 and tex.size == 65536; mw = 1 if cel else mw; at_unit = place(np.array(RR.tile_order([int(x) for x in unit.ravel()], 8, 8, 3), U), 32768) if cel else 0x180000; tex, zm = (np.zeros(65536, U)[:1 if cel else None], zm[:1, :1]) if cel else (tex, zm); at_tex = place(tex); at_map = place(np.append(np.concatenate([zm, zm[-1:]]).astype(F).view(U).ravel(), 0x3F800000)); at_vb, at_wb, at_ix = place(vb), place(wb), place(index); at_bone = place(np.eye(4, dtype=F)); at_u = place(np.concatenate([A.T.ravel(), np.eye(4).ravel(), L, [1.], LM.ravel()]).astype(F))
    rec = vs.info["record"] // 4; pad = -(-nv // T) * T; at_vo = place(np.zeros(pad * rec, U)); at_own = place(np.zeros(1024 * T // 4, U), 1024); prog = [place(x, 2048) for x in ([y for w in ws for y in (w & 0xFFFFFFFF, w >> 32)] for ws in (fw, vw, sw))]; regs = [place(np.zeros(32768, U), 32768) for _ in range(2)] + [place(np.zeros(1024, U))]; launch = place(np.zeros(24 * 64, U)); assert top[0] <= 0x1F0000, hex(top[0])
    P2 = -(-npair // T) * T; ytab = np.full(2 * P2, S.NOLINES, U); cv, cs, cf = (np.zeros(1024, U) for _ in range(3)); D = vs.info["descriptors"]; cv[D[0, 0] // 4: D[0, 0] // 4 + 2] = far(at_u), 208; cv[D[0, 1] // 4: D[0, 1] // 4 + 2] = far(at_bone), 64; cv[160 // 4], cv[164 // 4] = far(at_vb), far(at_wb)
    # (the driver knows how deep the scene is)
    dz = [int(65535 * (a_ + b_ / x)) for x in (lo, hi)]; S.set_depth_classes([max(0, dz[0] - 3), min(65535, dz[1] + 3)]); D = ss.info["descriptors"]
    for j, (a0, n) in enumerate(((at_vo, pad * rec), (at_ix, len(index)), (S.RBASE, 64 * P2), (S.ABASE, 2 * P2), (regs[2], 1024))):
        cs[D[0, j] // 4: D[0, j] // 4 + 2] = far(a0), 4 * n
    cs[0], cs[1] = (S.ZC[0] + 32768) & 0xFFFFFFFF, S.ZC[1]; ix = np.concatenate([index, [index[0]] * (4 * (P2 - npair))]); store.append((at_ix, ix.astype(U))) if P2 == npair else None
    if P2 != npair:                                         # (pairs that fill the last warp: a triangle without an area)
        at_ix = top[0]; store.append((at_ix, ix.astype(U))); top[0] += len(ix); cs[D[0, 1] // 4] = far(at_ix)
    # SLOTS: the setup's records are made in the shared memory (dmem_sd.sv, rec4). The model has them in the SDRAM in the same order of words, the indices where the records will be; for the
    # circuit a launch's list has 32 words a pair (8 .. 11 of them the indices), region 1, and the programs' constants give the addresses of region 2
    if SLOTS:
        assert "LDC" not in ss.text and not ss.info["frame"], "the setup program needs region 1"
        cs[D[0, 1] // 4] = far(S.RBASE); cs[D[0, 5] // 4: D[0, 5] // 4 + 2] = far(S.RBASE + 12), 4 * (64 * P2 - 12); at_li = -(-top[0] // 8) * 8; top[0] = at_li + 32 * P2 + 8 * (P2 // TSET + 1); assert top[0] <= 0x1F0000, hex(top[0])
    D = fs.info["descriptors"]; cf[:8] = bits(1); cf[8] = bits(.4); 
    if not cel:
        cf[D[1, 0] // 4: D[1, 0] // 4 + 3] = far(at_tex), 4 * tex.size, 256 | 256 << 16; cf[D[1, 1] // 4: D[1, 1] // 4 + 3] = far(at_map), 4 * mw * mw, mw | mw << 16
    store.append((regs[2], cf.copy()))
    ram = np.zeros(1 << 21, U)
    for a0, x in store:
        ram[a0: a0 + len(x)] = x
    ram[S.ABASE: S.ABASE + 2 * P2] = ytab; first = ram.copy(); lau = []
    if SLOTS:
        ram[S.RBASE + (np.arange(P2)[:, None] * 64 + np.arange(4)).ravel()] = ix
    for kind, sh, c, n, reg, most in (("vertex", vs, cv, pad, regs[0], TMAX), ("setup", ss, cs, P2, regs[1], TSET)):      # (region 2 has 512 records)
        for a0 in range(0, n, most):
            c_ = min(most, n - a0); m = sim32.Machine(sh.text, np.zeros(16384, U), c, (), frame=sh.info["frame"], fp18=True, k138=sh.info); sim32.FAR = 0x200000; m.far = ram; k = a0 + np.arange(c_)
            m.run(c_, dict(vertex=k, instance=0, vout=far(at_vo) + k * 4 * rec) if kind == "vertex" else dict(wgx=k, wgy=0, wgz=0, lidx=0), warp=T); first[reg: reg + 1024] = c; ent, b1, b2, uni = 1, reg, 0x1F0000, m.uni
            if SLOTS and kind == "setup":
                D = sh.info["descriptors"]; hc = c.copy(); r2 = 0x40000 - 256 * a0; hc[D[0, 1] // 4], hc[D[0, 2] // 4], hc[D[0, 5] // 4] = (x & 0xFFFFFFFF for x in (r2, r2, r2 + 48)); h = sim32.Machine(sh.text, np.zeros(16384, U), hc, (), frame=0, fp18=True, k138=sh.info); h.far = ram
                h.launch(c_, dict(wgx=k, wgy=0, wgz=0, lidx=0)); ent, b1, b2, uni = 4 * c_ | 1 << 13, at_li + 32 * a0 + 8 * (a0 // TSET), S.RBASE + 64 * a0, h.uni; first[b1 + 8 + (np.arange(c_)[:, None] * 32 + np.arange(4)).ravel()] = ix[4 * a0: 4 * (a0 + c_)]
            d = launch + 24 * len(lau); first[d: d + 24] = [0, c_ | ent << 16, 0x1F0000, b1, b2, 0x1F0000, prog[1 if kind == "vertex" else 2], 0, *uni]; lau.append((kind, d))
    first[[d for _, d in lau]] = [2 | (k + 1 == len(lau) or lau[k + 1][0] != kind) for k, (kind, _) in enumerate(lau)]      # (a list for each kind; their constants come along)
    ram[launch: launch + 24 * 64] = first[launch: launch + 24 * 64]
    for reg, c in zip(regs, (cv, cs)):
        ram[reg: reg + 1024] = c
    if SLOTS:                                               # the records as they are drawn: the halves in order; nothing where a pair has none
        r = ram[S.RBASE: S.RBASE + 64 * P2].reshape(P2, 2, 32); r[1::2] = r[1::2, ::-1].copy(); r[r[:, 0, 12] == 1 << 17] = 0
    # what the rasterizer has of the records
    draws = []; s16 = lambda v: (int(v) + 32768 & 0xFFFF) - 32768; word = lambda t, n: 20 + 16 * t + n if n > 11 else n if t == 0 else 29 if n == 11 else 17 + n; area0 = 0
    for j in range(npair):
        r = ram[S.RBASE + 64 * j: S.RBASE + 64 * j + 64]; v = [(s16(r[13 + i] & 0xFFFF), s16(r[13 + i] >> 16)) for i in range(4)]
        for t, c in enumerate(((0, 1, 2), (0, 2, 3))):
            p = [v[i] for i in c]; area = (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0]); assert (area < 0) == bool(r[12] >> 31 - t & 1); area0 += area == 0
            if t and v[3] == v[0]:
                continue
            d = S.draw_box([x for x, _ in p], [y for _, y in p], area < 0)
            if d and area:
                draws.append(dict(d, org=p[0], tri=np.append(r[[word(t, n) for n in range(28)]], [])))
    print(f"{nv} vertices, {npair} pairs, {len(lau)} launches, {len(draws)} triangles with pixels ({area0} without an area)"); sim32.FAR = 0x200000 + FAR
    zb, cb, tie, uni, quads, clear = R.paint(fs, draws, cf, ram[FAR:], unit); con = [2 * (0x200000 + at_own) if x[0] == "private" else int(u) for x, u in zip(fs.info["slots"], uni)]; print(f"{quads} quads, {(cb != clear).sum()} pixels drawn")
    with open(f"{out}/frame.hex", "w") as f:
        nz = np.nonzero(first)[0]; cut = np.split(nz, np.nonzero(np.diff(nz) > 1)[0] + 1)
        f.write("".join(f"@{c[0]:x}\n" + "\n".join(f"{x:08x}" for x in first[c[0]: c[-1] + 1]) + "\n" for c in cut))
    open(f"{out}/prog.hex", "w").write("".join(f"{w & 0xFFFFFFFF:08x}\n{w >> 32:08x}\n" for w in fw))
    cmds = ["c 200", *(x for k, (kind, d) in enumerate(lau) for x in ([f"c {201}"] if k and kind != lau[k - 1][0] else []) + ([f"g {d:x}"] if not LIST else [f"l {d:x}"] if not k or kind != lau[k - 1][0] else [])), "c 202", f"p {prog[0]:x}", "00 35", f"1a {at_unit:x}", "1b 88", f"15 {at_unit:x}", "18 0", *(f"0c {x:x}" for x in con), "1c 0", f"1d {S.RBASE:x}", "1e c0000", f"1f {S.ABASE:x}", f"17 {clear:x}", "i", "c 0", "01 4", "i", f"01 {(2 * npair << 16) | 0x10:x}", "c 100", "01 8", "i", "c 1"]
    open(f"{out}/cmds.txt", "w").write("\n".join(cmds) + "\n")
    c = lambda a: np.stack([(a >> 11) * 255 // 31, (a >> 5 & 63) * 255 // 63, (a & 31) * 255 // 31], -1).astype(np.uint8)
    try:
        from PIL import Image; save = lambda a, n: Image.fromarray(c(a)).resize((640, 480), Image.NEAREST).save(f"{out}/{n}.png")
    except ImportError:
        save = lambda a, n: np.save(f"{out}/{n}.npy", c(a))
    save(cb, "model")
    if env.get("NOSIM"):
        return 0
    for x in ("fb.hex", "mem.hex"):
        if os.path.exists(f"{out}/{x}"):
            os.remove(f"{out}/{x}")
    r = subprocess.run([os.path.join(HERE, "sim.sh"), out, out], env=dict(os.environ, TEST="5", XP="-P tb.DUMP=1 " + env.get("XPX", "-P tb.SIMT=600000000")), capture_output=True, text=True); print("\n".join(l for l in r.stdout.split("\n") if "launch" not in l))
    if not os.path.exists(f"{out}/fb.hex"):
        print(r.stderr[-1500:]); return 1
    got = R.dump(f"{out}/mem.hex"); bad = 0
    for name, a0, n in (("vertices", at_vo, pad * rec), ("records", S.RBASE, 64 * P2), ("y table", S.ABASE, 2 * P2)):
        ne = got[a0: a0 + n] != ram[a0: a0 + n]
        if name == "records":
            ne &= ~np.isin(np.arange(n) % 64, (28, 30, 31))   # (no number is there)
        d = np.nonzero(ne)[0]; bad += len(d); print(f"{name}: {n} words, mismatches={len(d)}" + "".join(f"  word {x}: {got[a0 + x]:08x}, model {ram[a0 + x]:08x}" for x in d[:3]))
    fb = np.array([int(l, 16) if "x" not in l else -1 for l in open(f"{out}/fb.hex").read().split()]).reshape(240, 320); e = (fb != cb) & ~tie; print(f"CHECK pixels={fb.size} drawn={(fb != clear).sum()} colours={len(np.unique(fb))} mismatches={e.sum()} ties={tie.sum()}"); save(fb, "gpu")
    return int(bad > 0 or e.any())


if __name__ == "__main__":
    sys.exit(main())
