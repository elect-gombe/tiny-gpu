#!/usr/bin/env python3
"""A whole MMD frame on band_host_system: vertex kernel, setup kernel, band render, checked bit-exactly.

The geometry is a sequence of launches (vertex batches and triangle batches), each a descriptor of 8 SDRAM words:
  0 bit 0: the last one, 1 thread count, 2..5 base .. base3, 6 program base, 7 unused
LISTM=1: the GPU runs the list itself (CTRL A = 7), LISTM=0: the host sets and starts every launch over SPI.

VM=0: the vertex kernel writes x, y, depth to SDRAM and the setup kernel reads them back.
VM=1: they stay in dmem_sd's vertex memory (the texture cache's), a ring of 1024 vertices. A batch of vertices is followed by the
triangles that have all their vertices; the next batch stops short of the oldest vertex a later triangle needs.

Usage: python3 syn/host/run_frame.py [VM=1] [LISTM=1] [KONLY=1] [VB=1008] [CHUNK=512] [SHADER=gtexf] [OUT=dir] [STATS=1: how full the 2 x 2 quads are]
       [POSE=file [POSECAM=1] [GPUMIX=0: the host blends the BDEF2 pairs]: a frame of a motion with its bone matrices (run_setup.py read_pose)] [VSORT=128] [TRIS=96: few triangles, for NET=prj.vo]
"""
import os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_setup as S
import run_vtx as V
import asm, sbann, sched
RR = S.RR

PV, PS, PM = 0x0BF000, 0x0BF400, 0x0BE000          # programs (1024-aligned): vertices, setup, matrix pairs
HS = 0x0BFC00                        # the setup launches' headers (8 SDRAM words each)
MATS = 0x0A0000                      # region 0 of the vertex kernel: the matrix; VM = 0: then the vertices
MAT0 = 32                            # the matrix at region 0 word 32: not in the cache lines of region 1's header
VOUT0 = 64                           # VM = 0: vertex v's output at region 0 word 64 + 3 v
VL, TL = 0x100018, 0x120018          # vertex lists, triangle lists (region 1: 16 header words, 16 words an entry; the
                                     # entries 32-word aligned in SDRAM: the DMA then reads 4 at a time)
HB = 62 * 16                         # the setup kernel's header: region 0 word 992, cache line 62; the y table's lines are
                                     # 0 .. 61 (at most 496 triangles a launch), written without a fill (region 3's upper half)
LL = 0x0BF800                        # launch list


def plan(tris, nv, ring, vb, chunk):
    """-> launches ("v", first, count) / ("t", first, count) in order"""
    n = len(tris)
    if not ring:
        return [("v", a, min(vb, nv - a)) for a in range(0, nv, vb)] + [("t", a, min(chunk, n - a)) for a in range(0, n, chunk)]
    low = [0] * n + [nv]             # the oldest vertex triangles i.. need
    for i in range(n - 1, -1, -1):
        low[i] = min(low[i + 1], min(tris[i]))
    out, made, t = [], 0, 0
    while t < n:
        m = min(nv, made + vb, (low[t] + ring) & ~15)      # batches of 16 (the last one may pad)
        if m == nv and -(-nv // 16) * 16 > low[t] + ring:
            m = (nv - 1) & ~15
        assert m > made or made == nv, "the vertices of one triangle are too far apart for the ring"
        if m > made:
            out.append(("v", made, m - made)); made = m
        e = t
        while e < n and max(tris[e]) < made:
            e += 1
        if e < n:
            e &= ~7                  # base3 (the y table) steps by 8 words
        assert e > t or made < nv
        while t < e:
            c = min(chunk, e - t)
            out.append(("t", t, c)); t += c
    return out


def shape(n, mx=4):
    """threads, iterations (at most 4: dmem_sd's 128 slots) for n entries"""
    it = mx if n > 96 else 2 if n > 32 else 1
    thr = 4 * -(-n // (4 * it))
    return (thr + 7) & ~7 if it == 1 else thr, it         # whole lines of the y table


def quad_model(draws):
    """covered quads of all triangles by covered pixels, from the edge functions alone (a band's border does not cut a quad)"""
    h = [0] * 5
    for d in draws:
        bx0, bx1, by0, by1 = d["box"]
        for y in range(by0, by1 + 1, 2):
            for x in range(bx0, bx1 + 1, 2):
                h[sum(all(e + a * (px - bx0) + b * (py - by0) >= 0 for (e, a, b) in d["edges"])
                      for py in (y, y + 1) if py <= by1 for px in (x, x + 1) if px <= bx1)] += 1
    return h


def quad_report(log, draws, mhz=63):
    """STATS=1: the raster unit's quad counters; 1 if they contradict each other or the model"""
    q = {l.split()[1]: [int(x) for x in l.split()[2:]] for l in log.split("\n") if l.startswith("QUAD ")}
    cyc, run, full = q["cycles"]
    hid, wp = [0] + q["hidden"], [0] + q["warp"]
    z = [[0] * 5] + [q[f"z{c}"] + [0] * (4 - c) for c in (1, 2, 3, 4)]        # [covered][passed]
    ps = [sum(z[c][p] for c in range(5)) for p in range(5)]
    al = [a + b for a, b in zip(hid, wp)]
    px = lambda h: sum(i * n for i, n in enumerate(h))
    nq, cov, pas = sum(wp), px(wp), px(ps)
    print(f"QUADS {'':28}" + "".join(f"{i:>12} px" for i in range(5)) + f"{'quads':>10}{'pixels':>10}")
    for nm, h, lo in (("covered, all", al, 1), ("  dropped by early Z", hid, 1), ("  to a warp: covered", wp, 1), ("  to a warp: pass the Z test", ps, 0)):
        print(f"  {nm:32}" + "".join(f"{h[i]:8,} {100 * h[i] / max(1, sum(h)):5.1f}%" if i >= lo else " " * 15 for i in range(5)) + f"{sum(h):10,}{px(h):10,}")
    print(f"  lanes of the {nq:,} quads: {4 * nq:,}; not covered {100 - 25 * cov / nq:.1f}%, covered but behind {25 * (cov - pas) / nq:.1f}%, written {25 * pas / nq:.1f}%")
    for nm, c in (("whole drawing", cyc), ("a warp runs", run)):
        print(f"  {nm:14}{c:8,} cycles: quads {nq / c:.4f}, lanes {4 * nq / c:.3f}, covered {cov / c:.3f}, written {pas / c:.3f} a cycle"
              f" = lanes {4 * nq / c * mhz:.1f}, covered {cov / c * mhz:.1f}, written {pas / c * mhz:.1f} M/s at {mhz} MHz")
    print(f"  all warps run {full:8,} cycles")
    m = quad_model(draws)
    bad = al[1:] != m[1:] or [sum(z[c]) for c in range(5)] != wp
    print(f"  against the edge functions' own count {m[1:]}, and quads in = quads out: {'ERROR differ' if bad else 'same'}")
    return int(bad)


def main():
    env = os.environ
    vm = int(env.get("VM", "1")); listm = int(env.get("LISTM", "1")); ring = 1024 if vm else 0
    vb = int(env.get("VB", "1008")); chunk = min(496, S.CHUNK)
    verts, tl, tex, tlog = S.build_scene(dict(env, SCENE="mmd"))
    pts, uvs, mats, vmat, offs = S.mmd_input
    few = int(env.get("TRIS", "0"))      # for the netlist: only so many of the triangles, two neighbours at a time from all over those with a blended matrix
    if few:
        nm = len(mats) - len(S.mmd_mix)
        c = [i for i in range(0, len(tl) - 1, 2) if any(vmat[v] >= nm for t in tl[i:i + 2] for v in t[0])]
        tl = [t for k in range(few // 2) for t in tl[c[k * len(c) // (few // 2)]:][:2]]
        keep = sorted({v for t in tl for v in t[0]}); new = {v: k for k, v in enumerate(keep)}
        verts, pts, vmat = [verts[v] for v in keep], [pts[v] for v in keep], [vmat[v] for v in keep]
        tl = [([new[v] for v in idx], us, vs_) for (idx, us, vs_) in tl]
        print(f"TRIS {len(tl)} triangles, {len(keep)} vertices, {sum(m >= nm for m in vmat)} of them with {len({m for m in vmat if m >= nm})} different blended matrices")
    vs = int(env.get("VSORT", "0"))      # the host's order: every VSORT vertices sorted by matrix, so the 4 lanes of a warp share one more often
    if vs:
        o = sorted(range(len(verts)), key=lambda i: (i // vs, vmat[i], i))
        new = {i: k for k, i in enumerate(o)}
        verts, pts, vmat = [verts[i] for i in o], [pts[i] for i in o], [vmat[i] for i in o]
        tl = [([new[i] for i in idx], us, vs_) for (idx, us, vs_) in tl]
    S.set_depth_classes([d for (_, _, d) in verts])
    pairs = S.PAIRS
    if pairs:
        tl = S.make_pairs(tl); chunk = int(env.get("PCHUNK", "496"))       # (S.CHUNK is for run_setup.py's fixed 128 threads)
    nv, n = len(verts), len(tl)          # n: records
    rw = 32 if pairs else 16             # SDRAM words a record
    L = plan([t[0] for t in tl], nv, ring, vb, chunk)
    mix = S.mmd_mix
    if mix:
        L.insert(0, ("m", 0, len(mix)))
    nb = len(mats) - len(mix)            # the matrices the host sends; the pairs' come after them
    mem = {}
    def put(sd, words):              # 16-bit words from SDRAM word address sd
        words = list(words) + [0] * (len(words) & 1)
        for i in range(len(words) // 2):
            mem[sd + i] = (words[2 * i] & 0xFFFF) | ((words[2 * i + 1] & 0xFFFF) << 16)
    half = lambda x: [x & 0xFFFF, x >> 16]
    put(MATS + MAT0 // 2, [h for m in mats[:nb] for x in m for h in half(x)])
    assert MAT0 + 32 * len(mats) <= (0x8000 if vm else VOUT0) or len(mats) == 1, "too many matrices for region 0"
    if not vm:
        assert VOUT0 + 3 * (nv + 1008) <= 0x8000
    vaddr = lambda v: (0x8000 + 4 * (v % ring)) if vm else (VOUT0 + 3 * v)
    st = 4 if vm else 3
    vl, tr, hs = VL, TL, HS
    desc = []
    for (k, a, c) in L:
        thr, it = shape(c, int(env.get("PIT", "2")) if pairs and k == "t" else 4)
        assert thr <= 252
        if k == "m":
            h = [0] * 16
            h[0], h[5] = it, 4 * it
            for j in range(thr * it):
                i = min(j, c - 1)
                h += [MAT0 + 32 * x for x in (mix[i][0], mix[i][1], nb + i)] + [0] + half(mix[i][2]) + half(mix[i][3]) + [0] * 8
            put(vl, h)
            desc.append([0, thr | (thr * it) << 16, MATS, vl, 0, 0, PM, 0]); vl += (len(h) // 2 + 31) & ~31
        elif k == "v":
            h = [0] * 16
            h[0], h[4], h[5], h[12] = it, vaddr(a), 4 * it, 4 * st
            h[6:12] = [w for o in offs for w in half(o)]
            for j in range(thr * it):
                i = a + j if j < c else nv - 1
                h += [w for x in pts[i] for w in half(V.f18(x))] + [MAT0 + 32 * vmat[i]] + [0] * 9
            put(vl, h)
            desc.append([0, thr | (thr * it) << 16, MATS, vl, 0, 0, PV, 0]); vl += (len(h) // 2 + 31) & ~31
        else:
            put(hs, [it, thr, 4 * it, 4, S.ZC[0], S.ZC[1]])
            h = [0] * 16
            for j in range(thr * it):
                idx, us, vs = tl[a + j] if j < c else ([tl[a][0][0]] * 4, [0] * 4, [0] * 4)
                if pairs:
                    h += S.pair_entry(us, vs, [vaddr(i) for i in idx])
                else:
                    h += S.uv_entry(us[:3], vs[:3]) + [vaddr(i) for i in idx[:3]] + [0]
            put(tr, h)
            desc.append([0, thr | (thr * it * (2 if pairs else 1)) << 16, hs - HB // 2, tr, S.RBASE + rw * a, S.ABASE + a - 0x4000, PS, 0]); hs += 8; tr += (len(h) // 2 + 31) & ~31
    assert vl <= TL and tr <= 0x180000
    desc[-1][0] = 1
    for i, d in enumerate(desc):
        for j, w in enumerate(d):
            mem[LL + 8 * i + j] = w
    out = env.get("OUT", os.path.join(S.ROOT, "syn", "build", "host_frame"))
    os.makedirs(out, exist_ok=True)
    for base, src, lat, nm in ((PM, V.kernel_mix(), (6, 4, 20), "kmix.s"), (PV, V.kernel_f(st), (6, 4, 20), "kvtx.s"), (PS, (S.kernel_p if pairs else S.kernel_f)(0x4000, "#{}", HB), (9, 5, 34), "kset.s")):
        words, src, _ = sched.for_env(asm.assemble(src), src, env, lat)
        open(os.path.join(out, nm), "w").write(src)
        for i, w in enumerate(sbann.for_env(words, env)):
            mem[base + i] = w
        for i in range(len(words), len(words) + 8):
            mem[base + i] = 0
    with open(os.path.join(out, "frame.hex"), "w") as f:
        last = None
        for a in sorted(mem):
            if last is None or a != last + 1:
                f.write(f"@{a:x}\n")
            f.write(f"{mem[a]:08x}\n"); last = a
    print(f"FRAME vertices={nv} triangles={n} VM={vm} LISTM={listm} launches={len(L)} (vertices {sum(k == 'v' for k, _, _ in L)}, triangles {sum(k == 't' for k, _, _ in L)})")
    recs, ytab, draws = [], [], []
    for (idx, us, vs) in tl:
        r, yw, d = (S.model_pair if pairs else S.model_tri)([S.s16(verts[i][0]) for i in idx], [S.s16(verts[i][1]) for i in idx], [verts[i][2] & 0xFFFF for i in idx], us, vs)
        recs.append(r); ytab.append(yw)
        if d:
            draws += d if pairs else [d]
    clear = S.render_files(out, env, tex, tlog, n)
    if env.get("NOSIM"):
        return 0
    konly = int(env.get("KONLY", "0"))
    xp = (f"-P tb.KREC={S.RBASE} -P tb.KRECN={n} -P tb.KRS={rw} -P tb.KY={S.ABASE} -P tb.KONLY={konly} -P tb.LISTM={listm} -P tb.LLIST={LL} -P tb.KMIX={MATS + MAT0 // 2 + 16 * nb} -P tb.KMIXN={16 * len(mix)} " + env.get("XPX", ""))
    for x in ("drec.txt", "fb.hex", "dmix.hex"):
        if os.path.exists(os.path.join(out, x)):
            os.remove(os.path.join(out, x))
    r = subprocess.run([os.path.join(HERE, "sim.sh"), out, out], env=dict(env, TEST="4", ATTR="0", XP=xp, VM=str(vm)), capture_output=True, text=True)
    print(r.stdout.strip()); print(r.stderr.strip()[-2000:])
    bad = quad_report(r.stdout, draws) if env.get("STATS") and not konly else 0
    if mix:                              # the blended matrices themselves
        want = [f"{x:08x}" for m in mats[nb:] for x in m]
        f = os.path.join(out, "dmix.hex"); got = open(f).read().split() if os.path.exists(f) else []
        wrong = sum(a != b for a, b in zip(got, want)) + abs(len(want) - len(got))
        print(f"CHECK blended matrices={len(mix)} numbers={len(want)} mismatches={wrong}")
        bad = bad or wrong > 0
    return S.check(out, env, recs, ytab, draws, tex, tlog, clear, konly) or bad


if __name__ == "__main__":
    sys.exit(main())
