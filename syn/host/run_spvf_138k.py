#!/usr/bin/env python3
"""A whole frame of the MMD model by SPIR-V shaders on the 20K system with I32 = 1: launches of the vertex shader (skin.vert with the place in the shadow map) and of the
program that makes the triangles' numbers (spv_setup_138k.py), then the pixel shader (toon.frag). The SDRAM the launches leave and every pixel are compared with sim32.py.
X138=1: the 138K core (T, WARPS, ... as run_spv_138k.py); UNIT=1: its toon with TEX.L.
PS=cel3d: cel3d.frag instead, a shader for the raster unit's own texture (TEX, SHADE, EMITRZ): the nearest texel, the map of 52 x 56 texels of 15 bits in a part of the texture that the model does not use.
VS=skinned (default): the matrices once a bone or pair of bones (palette.comp, a launch before the others), then skinned.vert; VS=skin: skin.vert, everything once a vertex.
POSE=file (pose.sh): a frame of a motion, its bones and pairs of bones.
Usage: python3 syn/host/run_spvf.py [PS=cel3d] [VS=skin] [PART=0/4: some of the pairs, and their vertices only] [ROTY=30] [NOSIM=1] [OUT=dir]"""
import os, subprocess, sys
import run_spv_138k as R
from run_spv_138k import S, RR, U, F, T, sim32, spv, k138, bits, np
import spirv, spv_setup_138k
HERE = R.HERE; LANES = T if R.X138 else 0; NS_ = "1"; SLOTS = os.environ.get("SLOTS", NS_) == "1"; LIST = os.environ.get("LIST", NS_) == "1"; TMAX, TSET = (int(x) for x in os.environ.get("TMAX", "992,512" if R.X138 else "1008,512").split(",")); FAR = 0x140000; far = lambda w: 4 * (0x200000 + w)
STRIDE = 44; VST = {"vertex": {0: dict(binding=0, stride=STRIDE, offset=0, format="rgb32f"), 1: dict(binding=0, stride=STRIDE, offset=12, format="rgb32f"), 2: dict(binding=0, stride=STRIDE, offset=24, format="rg32f"), 3: dict(binding=0, stride=STRIDE, offset=32, format="rgba8ui"), 4: dict(binding=1, stride=16, offset=0, format="rgba32f")}}
NEW = os.environ.get("VS", "skinned") == "skinned"
if NEW:
    # a vertex: 8 words; VSM (default): they come into the shared memory by its DMA, the vertex's record is made in their place (slots of 16 words, word 12 last: finished) and goes back the same way
    # RING (default): the records stay in the vertex memory (4096 halfwords in the texture cache's block RAM, dmem_sd.sv; its addresses with bit 14: 32 bits at a time), a ring: vertex and setup launches in
    # turn, the vertices along the mesh, no more of them ahead than the ring holds. The setup reads them there, and nothing of them goes to the SDRAM.
    VSM = os.environ.get("VSM", NS_) == "1"; RING = VSM and not LANES and os.environ.get("RING", "1") == "1"; STRIDE = 64 if VSM else 32; VST = {"vertex": {0: dict(binding=0, stride=STRIDE, offset=0, format="rgb32f"), 1: dict(binding=0, stride=STRIDE, offset=12, format="rgb32f"), 2: dict(binding=0, stride=STRIDE, offset=24, format="rg16s"), 3: dict(binding=0, stride=STRIDE, offset=28, format="r32ui")}, **({"release": (0, 48, 1 << 17)} if RING else {"record": {"stride": 64, "done": (12, 1 << 16)}} if VSM else {})}
else:
    VSM = RING = False


def words(sh):
    w = k138.words(sh.text); no = [l for l, x in w if x is None and l[-1] != ":"]; assert not no, no[:5]
    return R.circuit.sbann.annotate(R.sched32.schedule([x for _, x in w if x is not None]), True)


def main():
    env = dict(os.environ, SCENE="mmd"); out = os.path.abspath(env.get("OUT", os.path.join(S.ROOT, "syn", "build", "spvf"))); os.makedirs(out, exist_ok=True); S.W, S.H = 320, 240; RR.W, RR.H = 320, 240; RR.EW = 28
    ps_ = env.get("PS", "toon"); X0, Y0, MW, MH = S.MAP; cel = ps_ != "toon"; tl_ = env.get("UNIT") == "1" and not cel      # (u, v of the model: -1/2 .. 1/2)
    fs, fw = R.program(f"{ps_}.frag.spvasm", {"images": {(1, 0): dict(filter="nearest", wrap="inside", format="rgb565", at=(0, 0), size=(256, 256)), (1, 1): dict(filter="nearest", wrap="inside", format="d15", at=(X0, Y0), size=(MW, MH))}, "color": "rgb565"} if cel else {"images": {(1, 0): dict(filter="linear", wrap="repeat", size=(256, 256), **(dict(unit=True, format="rgb565") if tl_ else {})), (1, 1): dict(filter="linear", wrap="clamp", format="r32f", size=(128, 128))}, "color": "rgb565"})
    AFF = [(3, j) for j in range(3)] if NEW else []      # (the place in the shadow map: a matrix times the place in the world)
    V8 = LANES and VSM        # (the 138K: of a vertex's slot the first 8 words are written out, so a line of the data cache has four vertices)
    lk = spv.link(fs, (320, 240), NEW, AFF); vs = spv.compile(spv.load(f"{R.SPV}/shaders/skinned64.vert.spvasm") if NEW else spirv.assemble(spv_setup_138k.skin_place(open(f"{R.SPV}/shaders/skin.vert.spvasm").read())), dict(VST, **lk, **({"launch": [160]} if VSM else {})), target="138k", threads=T, tri=28); ss = spv.compile(spirv.assemble(spv_setup_138k.program(vs.info["outputs"], 32 if V8 else vs.info["record"], fs.info["varyings"], fs.info["derived"], fs.info.get("scaled", ()), slots=SLOTS, affine=AFF, direct=RING, lanes=LANES if SLOTS else 0)), {"launch": [(0, j) for j in (0, 1, 2, 5)]} if SLOTS else {}, target="138k", threads=T, tri=28)
    vw, sw = words(vs), words(ss); pl = spv.compile(spv.load(f"{R.SPV}/shaders/palette64.comp.spvasm"), {}, target="138k", threads=T, tri=28) if NEW else None; lw = words(pl) if NEW else np.zeros(1, np.uint64); print(f"instructions: {f'matrices {len(lw)}, ' * NEW}vertex {len(vw)}, setup {len(sw)}, pixel {len(fw)}")
    # the scene: run_spv_138k.mmd's textures; the vertices as a model file has them
    _, tl, t565, _ = S.build_scene(env); pts, _, _, _, _ = S.mmd_input; M = np.array(S.mmd_eff["cam"], float); nrm = np.array(S.mmd_eff["nrm"], float); P = np.array(pts, float); ps, tex, zm = R.mmd(env); unit = None
    # the bones' matrices (model space), the pairs of them that vertices use (a bone alone: with weight 0), each vertex's pair; REST: the vertices as the file has them, P: where the matrices put them
    REST = P; bones = np.array(S.mmd_eff["skin"], float); use = [(j, j, 1., 0.) for j in range(len(bones))]; of = S.mmd_input[3]
    if env.get("POSE"):
        use += [(a, b, S.V18(x), S.V18(y)) for a, b, x, y in S.mmd_mix]; mats = np.stack([bones[a] * x + bones[b] * y for a, b, x, y in use]); P = np.einsum("nij,nj->ni", mats[of], np.c_[REST, np.ones(len(REST))])[:, :3]
    A = M.copy(); A[0] /= 16 * 320 / 1; A[1] /= 16 * 240 / 1      # (cam: 12.4 of the screen without its middle: x / w * 16 * W)
    A[0] *= 2; A[1] *= 2; w = (np.c_[P, np.ones(len(P))] @ M.T)[:, 3]; lo, hi = w.min(), w.max(); A[2] = 0      # z / w = a + b / w: 0.05 at the nearest, 0.95 at the farthest
    b_ = -.9 / (1 / lo - 1 / hi); a_ = .05 - b_ / lo; A[2] = a_ * M[3]; A[2][3] += b_
    L = np.array(S.LIGHT) / np.linalg.norm(S.LIGHT); a = np.cross(L, [0, 1, 0]); a /= np.linalg.norm(a); Q = np.stack([a, np.cross(L, a), -L]); q = P @ Q.T; ql, qh = q.min(0), q.max(0); k = np.array([.96, .96, .9]) / (qh - ql); LM = np.zeros((4, 4)); LM[:3, :3] = Q * k[:, None]; LM[:3, 3] = [.02, .02, .05 - (float(env.get("BIAS", ".03")) if cel else .012)] - ql * k
    if cel:
        unit = np.array(t565, U).reshape(256, 256).copy(); unit[Y0: Y0 + MH, X0: X0 + MW] = np.minimum(R.depths((q - ql) * k + [.02, .02, .05], tl, MW, MH) * 32767, 32767).astype(U)
    if tl_:                                                 # UNIT=1 (138K): the colour texture in the raster unit, TEX.L
        unit = ((tex >> 3 & 31) << 11 | (tex >> 10 & 63) << 5 | tex >> 19 & 31).reshape(256, 256).astype(U)
    pairs = [(i, us, vs_) for i, us, vs_ in S.make_pairs(tl) if len({i[0], i[1], i[2]}) == 3]
    if env.get("PART"):
        k, m = map(int, env["PART"].split("/")); pairs = [p for j, p in enumerate(pairs) if j // 32 % m == k]
    vert = {}; index = []                                   # a vertex is a place and its u, v
    for i, us, vs_ in pairs:
        index += [vert.setdefault((x, u, v), len(vert)) for x, u, v in zip(i, us, vs_)]
    MESH = NEW and env.get("MESH", "1") == "1"
    if RING or MESH:                                        # along the mesh
        import run_frame; at = run_frame.mesh_order([(list(dict.fromkeys(index[j: j + 4])), 0, 0) for j in range(0, len(index), 4)], len(vert)); ks = list(vert); new = {j: k for k, j in enumerate(at)}; index = [new[j] for j in index]; vert = {ks[j]: k for k, j in enumerate(at)}
    near = int(env.get("NEAR", "32" if RING or MESH else "64"))                      # vertices with the same matrix side by side, within so many: the lanes of a warp then read one matrix, not four
    if near:
        ks = list(vert); order = [k for j in range(0, len(ks), near) for k in sorted(ks[j: j + near], key=lambda k: of[k[0]])]; new = {vert[k]: j for j, k in enumerate(order)}; index = [new[j] for j in index]; vert = {k: j for j, k in enumerate(order)}
    if RING or MESH:                                        # the pairs in the order in which their last vertex comes
        o = sorted(range(len(pairs)), key=lambda j: (max(index[4 * j: 4 * j + 4]), min(index[4 * j: 4 * j + 4]))); pairs = [pairs[j] for j in o]; index = [index[4 * j + i] for j in o for i in range(4)]
    nv, npair = len(vert), len(pairs); vb = np.zeros((nv, 8 if NEW else STRIDE // 4), U); wb = np.zeros((1 if NEW else nv, 4), F)
    for (x, u, v), k in vert.items():
        vb[k, :6] = np.array([*REST[x], *nrm[x]], F).view(U); a, b, wa, wb_ = use[of[x]]
        if NEW:
            vb[k, 6] = sum((round(max(-1, min(1, c / 65536)) * 32767) & 0xFFFF) << 16 * j for j, c in enumerate((u, v))); vb[k, 7] = of[x]
        else:
            vb[k, 6: 8] = np.array([u / 65536, v / 65536], F).view(U); vb[k, 8] = a | b << 8
        if not NEW:
            wb[k, :2] = wa, wb_
    # SDRAM (words): the frame 0 .., records, y table, then from FAR on what the shaders reach by themselves
    store = []; top = [FAR]
    def place(x, align=8):
        x = np.asarray(x); x = x.view(U) if x.dtype == F else x.astype(U); top[0] = -(-top[0] // align) * align; at = top[0]; store.append((at, x.ravel())); top[0] += x.size; return at
    mw = len(zm); assert mw == 128 and tex.size == 65536; mw = 1 if cel else mw; at_unit = place(np.array(RR.tile_order([int(x) for x in unit.ravel()], 8, 8, 3), U), 32768) if unit is not None else 0x180000; tex, zm = (np.zeros(65536, U)[:1 if cel else None], zm[:1, :1]) if cel else (tex, zm); at_tex = place(tex); at_map = place(np.append(np.concatenate([zm, zm[-1:]]).astype(F).view(U).ravel(), 0x3F800000)); vb = np.concatenate([vb, np.repeat(vb[-1:], -nv % T, 0)]); at_vb, at_wb, at_ix = place(vb, 32), place(wb), place(index); at_bone = place((bones[:, :3] if NEW else bones.transpose(0, 2, 1)).astype(F)); at_u = place(np.concatenate([A.T.ravel(), LM[:3].ravel(), L, [1.]] if NEW else [A.T.ravel(), np.eye(4).ravel(), L, [1.], LM.ravel()]).astype(F))
    nl = -(-len(use) // T) * T; at_use = place(np.array([[a, b, bits(x), bits(y)] for a, b, x, y in use + use[-1:] * (nl - len(use))], U)); at_pal = place(np.zeros(16 * nl, U)); print(f"{len(bones)} bones, {len(use)} matrices")
    rec = vs.info["record"] // 4; pad = -(-nv // T) * T; at_vo = place(np.zeros(pad * rec, U), 32); at_vt = place(np.zeros(pad * 16, U), 32) if RING else at_vo; at_v8 = place(np.zeros(pad * 8, U), 32) if V8 else 0; at_own = place(np.zeros(1024 * T // 4, U), 1024); prog = [place(x, 2048) for x in ([y for w in ws for y in (w & 0xFFFFFFFF, w >> 32)] for ws in (fw, vw, sw, lw))]; regs = [place(np.zeros(32768, U), 32768) for _ in range(2)] + [place(np.zeros(1024, U)) for _ in range(2)]; launch = place(np.zeros(24 * 64, U)); assert top[0] <= 0x1F0000, hex(top[0])
    P2 = -(-npair // T) * T; ytab = np.full(2 * P2, S.NOLINES, U); cv, cs, cf, cl_ = (np.zeros(1024, U) for _ in range(4)); cv[160 // 4], cv[164 // 4] = far(at_vb), far(at_wb)
    for c, sh, l in ((cl_, pl, ((at_u, 32), (at_bone, 12 * len(bones)), (at_use, 4 * nl), (at_pal, 16 * nl))), (cv, vs, ((at_pal, 16 * nl),))) if NEW else ((cv, vs, ((at_u, 52), (at_bone, 16 * len(bones)))),):
        for j, (a0, n) in enumerate(l):
            d = sh.info["descriptors"][0, j] // 4; c[d: d + 2] = far(a0), 4 * n
    # (the driver knows how deep the scene is)
    dz = [int(65535 * (a_ + b_ / x)) for x in (lo, hi)]; S.set_depth_classes([max(0, dz[0] - 3), min(65535, dz[1] + 3)]); D = ss.info["descriptors"]
    for j, (a0, n) in enumerate(((at_v8, pad * 8) if V8 else (at_vo, pad * rec), (at_ix, len(index)), (S.RBASE, 64 * P2), (S.ABASE, 2 * P2), (regs[2], 1024))):
        cs[D[0, j] // 4: D[0, j] // 4 + 2] = far(a0), 4 * n
    cs[0], cs[1] = (S.ZC[0] + 32768) & 0xFFFFFFFF, S.ZC[1]; zm, zs = next((np.array([m, s], U).view(F).astype(float) for k, m, s, *_ in fs.info["scaled"] if k == 0), (1., 0.)); cs[2], cs[3] = bits(b_ * zm), bits(a_ * zm + zs); assert b_ * zm < 0
    G = LM @ np.linalg.inv(np.stack([A[0], A[1], A[3], [0, 0, 0, 1]])); did = {(v["location"], v["component"]): np.array([m, s], U).view(F).astype(float) for k, m, s, *_ in fs.info["scaled"] for v in fs.info["varyings"] if k == v["tri"] and (v["location"], v["component"]) in AFF}
    for i, k_ in enumerate(AFF):                            # place / w * m + s / w = c + cx x + cy y + cw / w (x, y in 1/16 pixel, + 2^15)
        m_, s_ = did.get(k_, (1., 0.)); g = G[k_[1]]; gx, gy = m_ * g[0] / (8 * 320), m_ * g[1] / (8 * 240); cs[4 + 4 * i: 8 + 4 * i] = [bits(x) for x in (gx, gy, m_ * g[3] + s_, m_ * g[2] - gx * (32768 + 8 * 320) - gy * (32768 + 8 * 240))]
    for (l_, j), a in lk["screen"]["clip"].items() if NEW else ():      # (without perspective: the vertex shader does it, from x, y, w and 1)
        (m_, s_), g = did.get((l_, j), (1., 0.)), G[j]; cv[a // 4: a // 4 + 4] = [bits(x) for x in (m_ * g[0], m_ * g[1], m_ * g[2], m_ * g[3] + s_)]
    ix = np.concatenate([index, [index[0]] * (4 * (P2 - npair))]); store.append((at_ix, ix.astype(U))) if P2 == npair else None
    if P2 != npair:                                         # (pairs that fill the last warp: a triangle without an area)
        at_ix = top[0]; store.append((at_ix, ix.astype(U))); top[0] += len(ix); cs[D[0, 1] // 4] = far(at_ix)
    # SLOTS: the setup's records are made in the shared memory (dmem_sd.sv, rec4). The model has them in the SDRAM in the same order of words, the indices where the records will be; for the
    # circuit a launch's list has 32 words a pair (8 .. 11 of them the indices), region 1, and the programs' constants give the addresses of region 2
    if SLOTS:
        assert "LDC" not in ss.text and not ss.info["frame"], "the setup program needs region 1"
        if not LANES:
            cs[D[0, 1] // 4] = far(S.RBASE)
        cs[D[0, 5] // 4: D[0, 5] // 4 + 2] = far(S.RBASE + 12), 4 * (64 * P2 - 12); at_li = -(-top[0] // 8) * 8; top[0] = at_li + 32 * P2 + 8 * (P2 // TSET + 1); assert top[0] <= 0x1F0000, hex(top[0])
    D = fs.info["descriptors"]; cf[:8] = bits(1); cf[8] = bits(.4); 
    if not cel:
        cf[D[1, 0] // 4: D[1, 0] // 4 + 3] = far(at_tex), 4 * tex.size, 256 | 256 << 16; cf[D[1, 1] // 4: D[1, 1] // 4 + 3] = far(at_map), 4 * mw * mw, mw | mw << 16
    store.append((regs[2], cf.copy()))
    ram = np.zeros(1 << 21, U)
    for a0, x in store:
        ram[a0: a0 + len(x)] = x
    ram[S.ABASE: S.ABASE + 2 * P2] = ytab; first = ram.copy(); lau = []
    if VSM:                                                 # (the model: the DMA's work done before)
        assert "LDC" not in vs.text and not vs.info["frame"], "the vertex program needs region 1"
        ls = [l.split() for l in vs.text.split("\n") if l.strip()]; st = [j for j, l in enumerate(ls) if l[0][:2] == "ST"]; assert ls[st[-1]][0] == "ST" and ls[st[-1]][3] == "#24]," and (RING or all(l[0][:2] != "LD" or l[0] == "LDK" for l in ls[st[0]:])), "a vertex is read after its record was begun, or the last store is another"
        ram[(at_vt + np.arange(pad)[:, None] * 16 + np.arange(8)).ravel()] = vb.ravel(); cv[160 // 4] = far(at_vt)
    if SLOTS and not LANES:
        ram[S.RBASE + (np.arange(P2)[:, None] * 64 + np.arange(4)).ravel()] = ix * (2 * rec if RING else 1)      # (RING: a record's place, in halfwords)
    RW = 0xC000; seq = [("matrices", a, min(TMAX, nl - a)) for a in range(0, nl if NEW else 0, TMAX)]; turns = 1 if not RING else 0
    if RING:                                                # as many vertices as the ring holds beside those that pairs still want, then all pairs that have theirs
        i4 = ix.reshape(-1, 4).astype(int); low = np.append(np.minimum.accumulate(i4[::-1].min(1))[::-1], pad); high = np.maximum.accumulate(i4.max(1)); size = 4096 // (2 * rec); v = p = 0
        while p < P2:
            t = min(pad, (int(low[p]) + size) // T * T); q = P2 if t == pad else int(np.searchsorted(high, t)) // T * T; assert q > p and (t > v or t == pad), "the ring is too small for this order"
            seq += [("vertex", a, min(TMAX, t - a)) for a in range(v, t, TMAX)] + [("setup", a, min(TSET, q - a)) for a in range(p, q, TSET)]; v, p, turns = t, q, turns + 1
    else:
        seq += [("vertex", a, min(TMAX, pad - a)) for a in range(0, pad, TMAX)] + [("setup", a, min(TSET, P2 - a)) for a in range(0, P2, TSET)]
    kinds = {"matrices": (pl, cl_, regs[3]), "vertex": (vs, cv, regs[0]), "setup": (ss, cs, regs[1])}
    for kind, a0, c_ in seq:                                # (region 2 has 512 records)
        (sh, c, reg) = kinds[kind]
        if 1:
            if V8 and kind == "setup":
                v_ = ram[at_vo: at_vo + 16 * pad].reshape(-1, 16); assert all(x["word"] < 8 for x in vs.info["outputs"]); ram[at_v8: at_v8 + 8 * pad] = v_[:, :8].ravel()
            m = sim32.Machine(sh.text, np.zeros(16384, U), c, (), frame=sh.info["frame"], fp18=True, k138=sh.info); sim32.FAR = 0x200000; m.far = ram; k = a0 + np.arange(c_)
            m.run(c_, dict(vertex=k, instance=0, vout=far(at_vo) + k * 4 * rec) if kind == "vertex" else dict(wgx=k, wgy=0, wgz=0, lidx=0), warp=T); first[reg: reg + 1024] = c; ent, b1, b2, uni = 1, reg, 0x1F0000, m.uni
            if LANES:                                       # (no list: no entries, nothing written out)
                ent, b2 = 0, 0
            if VSM and kind == "vertex":                    # (slot j is vertex a0 + j; region 2 at byte 0x40000)
                hc = c.copy(); r2 = 0x40000 - 64 * a0; hc[160 // 4] = r2 & 0xFFFFFFFF; h = sim32.Machine(sh.text, np.zeros(16384, U), hc, (), frame=0, fp18=True, k138=sh.info); h.far = ram
                h.launch(c_, dict(vertex=k, instance=0, vout=2 * (RW + 2 * rec * a0 % 4096) if RING else 0x40000)); ent, b1, b2, uni = c_ | (1 << 14 if LANES else 0), at_vb + 8 * a0 - 8, at_v8 + 8 * a0 if V8 else at_vo + 16 * a0, [far(reg) // 2 if k_ == ("const",) else x for k_, x in zip(sh.info["slots"], h.uni)] + list(h.uni[len(sh.info["slots"]):])
            if SLOTS and kind == "setup":
                D = sh.info["descriptors"]; hc = c.copy(); r2 = 0x40000 - 256 * a0; hc[D[0, 1] // 4], hc[D[0, 2] // 4], hc[D[0, 5] // 4] = (x & 0xFFFFFFFF for x in (int(c[D[0, 1] // 4]) if LANES else r2, r2, r2 + 48)); hc[D[0, 0] // 4] = 2 * RW if RING else c[D[0, 0] // 4]; h = sim32.Machine(sh.text, np.zeros(16384, U), hc, (), frame=0, fp18=True, k138=sh.info); h.far = ram
                h.launch(c_, dict(wgx=k, wgy=0, wgz=0, lidx=0)); ent, b1, b2, uni = 4 * c_ | 1 << 13, at_li + 32 * a0, S.RBASE + 64 * a0, [far(reg) // 2 if k_ == ("const",) else x for k_, x in zip(sh.info["slots"], h.uni)] + list(h.uni[len(sh.info["slots"]):])
                if not LANES:
                    first[b1 + 8 + (np.arange(c_)[:, None] * 32 + np.arange(4)).ravel()] = ix[4 * a0: 4 * (a0 + c_)] * (2 * rec) % 4096 if RING else ix[4 * a0: 4 * (a0 + c_)]
            d = launch + 24 * len(lau); first[d: d + 24] = [0, c_ | ent << 16, 0x1F0000, b1, b2, 0x1F0000, prog[dict(vertex=1, setup=2, matrices=3)[kind]], 0, *uni]; lau.append((kind, d))
    first[[d for _, d in lau]] = [2 | (k + 1 == len(lau) or not RING and lau[k + 1][0] == "setup" != kind) for k, (kind, _) in enumerate(lau)]      # (two lists, for the marks: up to the vertices, the setup; their constants come along)
    ram[launch: launch + 24 * 64] = first[launch: launch + 24 * 64]
    for reg, c in zip((*regs[:2], regs[3]), (cv, cs, cl_)):
        ram[reg: reg + 1024] = c
    if SLOTS:                                               # the records as they are drawn: the halves in order; nothing where a pair has none
        if LANES:                                           # (a warp's first halves, its second ones: put side by side by the circuit)
            r = ram[S.RBASE: S.RBASE + 64 * P2].reshape(-1, 2, T, 32); r[:] = r.transpose(0, 2, 1, 3).copy().reshape(r.shape); r = r.reshape(P2, 2, 32); none = r[:, 0, 12] >> 17 & 1 == 1; r[none] = 0
        else:
            r = ram[S.RBASE: S.RBASE + 64 * P2].reshape(P2, 2, 32); r[1::2] = r[1::2, ::-1].copy(); r[r[:, 0, 12] == 1 << 17] = 0
    used = {*range(6), *(k for v in fs.info["varyings"] for k in range(v["tri"], v["tri"] + (1 if v["kind"] == "flat" else 3))), *(k for k, _ in fs.info["derived"])}
    used = {*range(3), *(range(3, 6) if any(v["kind"] == "perspective" for v in fs.info["varyings"]) else ()), *(k for v in fs.info["varyings"] for k in range(v["tri"], v["tri"] + (1 if v["kind"] == "flat" else 3))), *(k for k, _ in fs.info["derived"])}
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
    print(f"{nv} vertices, {npair} pairs, {len(lau)} launches ({turns} times vertices, setup), {len(draws)} triangles with pixels ({area0} without an area)"); sim32.FAR = 0x200000 + FAR
    zb, cb, tie, uni, quads, clear = R.paint(fs, draws, cf, ram[FAR:], unit); con = [2 * (0x200000 + at_own) if x[0] == "private" else int(u) for x, u in zip(fs.info["slots"], uni)]; print(f"{quads} quads, {(cb != clear).sum()} pixels drawn")
    with open(f"{out}/frame.hex", "w") as f:
        nz = np.nonzero(first)[0]; cut = np.split(nz, np.nonzero(np.diff(nz) > 1)[0] + 1)
        f.write("".join(f"@{c[0]:x}\n" + "\n".join(f"{x:08x}" for x in first[c[0]: c[-1] + 1]) + "\n" for c in cut))
    open(f"{out}/prog.hex", "w").write("".join(f"{w & 0xFFFFFFFF:08x}\n{w >> 32:08x}\n" for w in fw))
    cmds = ["c 200", *(x for k, (kind, d) in enumerate(lau) for x in ([f"c {201}"] if k and kind == "setup" != lau[k - 1][0] and not RING else []) + ([f"g {d:x}"] if not LIST else [f"l {d:x}"] if not k or not RING and kind == "setup" != lau[k - 1][0] else [])), "c 202", f"p {prog[0]:x}", "00 35", f"1a {at_unit:x}", "1b 88", f"15 {at_unit:x}", "18 0", *(f"0c {x:x}" for x in con), "1c 0", f"1d {S.RBASE:x}", "1e c0000", f"1f {S.ABASE:x}", f"17 {clear:x}", "i", "c 0", "01 4", "i", f"01 {(2 * npair << 16) | 0x10:x}", "c 100", "01 8", "i", "c 1"]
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
    r = subprocess.run([os.path.join(HERE, "..", "x138", "sim.sh") if R.X138 else os.path.join(HERE, "sim.sh"), out, out], env=dict(os.environ, TEST="5", XP="-P tb.DUMP=1 " + env.get("XPX", "-P tb.SIMT=600000000")), capture_output=True, text=True); print("\n".join(l for l in r.stdout.split("\n") if "launch" not in l))
    if not os.path.exists(f"{out}/fb.hex"):
        print(r.stderr[-1500:]); return 1
    got = R.dump(f"{out}/mem.hex"); bad = 0
    for name, a0, n in ((("matrices", at_pal, 16 * nl),) if NEW else ()) + ((() if RING else (("vertices", at_v8, pad * 8) if V8 else ("vertices", at_vo, pad * rec),)) + (("records", S.RBASE, 64 * P2), ("y table", S.ABASE, 2 * P2))):
        ne = got[a0: a0 + n] != ram[a0: a0 + n]
        if name == "vertices" and VSM:
            ne &= np.isin(np.arange(n) % (8 if V8 else 16), [o["word"] for o in vs.info["outputs"]])
        if name == "records":
            ne &= ~np.isin(np.arange(n) % 64, (28, 30, 31, *(word(t, q) for t in (0, 1) for q in range(28) if q not in used)))      # (no number is there: what was in the shared memory before)
        if name == "records" and SLOTS and LANES:
            ne &= ~np.repeat(none, 64)                      # (pairs that nothing is drawn of)
        d = np.nonzero(ne)[0]; bad += len(d); print(f"{name}: {n} words, mismatches={len(d)}" + "".join(f"  word {x}: {got[a0 + x]:08x}, model {ram[a0 + x]:08x}" for x in d[:3]))
    fb = np.array([int(l, 16) if "x" not in l else -1 for l in open(f"{out}/fb.hex").read().split()]).reshape(240, 320); e = (fb != cb) & ~tie; print(f"CHECK pixels={fb.size} drawn={(fb != clear).sum()} colours={len(np.unique(fb))} mismatches={e.sum()} ties={tie.sum()}"); save(fb, "gpu")
    return int(bad > 0 or e.any())


if __name__ == "__main__":
    sys.exit(main())
