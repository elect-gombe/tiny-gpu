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
       [SHADER=gtoon: light at the vertices (LIT)  [OUTLINE=1.0: a second pass, the back faces moved out by so many pixels]  [SHADOW=1: a third one, on the floor]
       [HANDS=0: neither for the hands]
       [SELF=1: with both, shadows on the model itself: a map of depths from the light, 52 x 56 texels in an unused part of the texture;
        EXT=1: the pixel's place in it as three planes more of each triangle, instead of worked out from X, Y and the depth]
       [UNION=0: with both, a pass each over the vertices instead of one program that works out all three]]

A pass is a run over the vertices and the triangles with its own two programs, matrices and colours; the records of all passes are drawn together.
"""
import os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_setup as S
import run_vtx as V
import asm, sbann, sched
RR = S.RR

PV, PS, PM = 0x0BF000, 0x0BF400, 0x0BE000          # programs (1024-aligned): vertices, setup, matrix pairs
PX = 0x0BC000                        # the other passes' vertex and setup programs, 0x400 each
HS = 0x0BFC00                        # the setup launches' headers (8 SDRAM words each)
MATS = 0x0A0000                      # region 0 of the vertex kernel: the matrix; VM = 0: then the vertices
X138 = bool(os.environ.get("X138"))
NL = int(os.environ.get("T", "4"))   # lanes of a warp
VQ = 4 * NL                          # vertices are made so many at a time (the last ones may pad)
MS = 32 if X138 else 16              # words a matrix. X138: a matrix is a line of the cache, 32 words, or its first store would not be the line's
MAT0 = 64 if X138 else 32            # the matrix at region 0 word 32: not in the cache lines of region 1's header
VOUT0 = 64                           # VM = 0: vertex v's output at region 0 word 64 + 3 v
VL, TL = 0x100018, 0x120018          # vertex lists, triangle lists (region 1: 16 header words, 16 words an entry; the
                                     # entries 32-word aligned in SDRAM: the DMA then reads 4 at a time)
HB = 62 * 16                         # the setup kernel's header: region 0 word 992, cache line 62; the y table's lines are
                                     # 0 .. 61 (at most 496 triangles a launch), written without a fill (region 3's upper half)
LL = 0x0BF800                        # launch list


def mesh_order(tl, nv):
    """an order of the vertices along the mesh (reverse Cuthill-McKee), so that a triangle's are close together and few have to be kept at a time.
    A host does it once a model."""
    nb = [set() for _ in range(nv)]
    for idx, _, _ in tl:
        for a in idx:
            nb[a].update(b for b in idx if b != a)
    def walk(s, seen):
        q = [s]; seen.add(s); i = 0
        while i < len(q):
            for b in sorted(nb[q[i]] - seen, key=lambda b: (len(nb[b]), b)):
                seen.add(b); q.append(b)
            i += 1
        return q
    out, done = [], set()
    for s in range(nv):
        if s in done:
            continue
        for _ in range(4):                   # start from one end of the piece
            s = walk(s, set())[-1]
        out.append(walk(s, done)[::-1])
    return [v for p in out for v in p]


PC = PX + 0x1800                      # SELF=1: kernel_copy, and its launch
LL2 = LL + 8 * 100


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
        m = min(nv, made + vb, (low[t] + ring) & ~(VQ - 1))      # batches of 16 (the last one may pad)
        if m == nv and -(-nv // VQ) * VQ > low[t] + ring:
            m = (nv - 1) & ~(VQ - 1)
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


def plan_union(lists, nv, ring, vb, chunk, need):
    """like plan for several triangle lists over the same vertices: ("u" or "v", first, count, 0): vertices with or without outline and shadow
    (need: a flag a vertex; runs of 16, short ones without are taken along), ("t", first, count, list)"""
    kind = [any(need[k: k + 16]) for k in range(0, nv, 16)]
    k = 0
    while k < len(kind):
        e = k
        while e < len(kind) and kind[e] == kind[k]:
            e += 1
        if not kind[k] and e - k < 8:
            kind[k:e] = [True] * (e - k)
        k = e
    low = []
    for l in lists:
        w = [0] * len(l) + [nv]
        for i in range(len(l) - 1, -1, -1):
            w[i] = min(w[i + 1], min(l[i]))
        low.append(w)
    out, made, t = [], 0, [0] * len(lists)
    while any(t[i] < len(l) for i, l in enumerate(lists)):
        old = min(low[i][t[i]] for i in range(len(lists)))
        m = min(nv, made + vb, (old + ring) & ~15)
        if m == nv and -(-nv // 16) * 16 > old + ring:
            m = (nv - 1) & ~15
        if ring & (ring - 1):
            m = min(m, (made // ring + 1) * ring)  # (the addresses of a launch go round only at the memory's end)
        e = made
        while e < m and kind[e // 16] == kind[made // 16]:
            e += 16
        whole = e < m                    # (the run of this kind ends here)
        m = min(m, e); whole = whole or (ring & (ring - 1) != 0 and m % ring == 0)
        if VQ > 16 and made - (made - m) // VQ * VQ > old + ring:      # (a batch pads up to VQ)
            m = max(made, made + (old + ring - made) // VQ * VQ); whole = False
        go = m > made and (whole or m - made >= 128 or m == nv)
        if not go and made:              # the triangles that have their vertices, then more vertices
            for i, l in enumerate(lists):
                e = t[i]
                while e < len(l) and max(l[e]) < made:
                    e += 1
                if e < len(l):
                    e &= ~(NL - 1) if X138 else ~7
                while t[i] < e:
                    c = min(chunk, e - t[i])
                    out.append(("t", t[i], c, i)); t[i] += c; go = None
            if go is None:
                continue
        assert m > made, "the vertices of one triangle are too far apart for the ring"
        out.append(("u" if kind[made // 16] else "v", made, m - made, 0)); made = m
    return out


def shape(n, mx=4):
    """threads, iterations (at most 4: dmem_sd's 128 slots) for n entries"""
    it = min(mx, 4 if n > 96 else 2 if n > 32 else 1)
    thr = 4 * -(-n // (4 * it))
    return (thr + 7) & ~7 if it == 1 else thr, it         # whole lines of the y table


def shape_x(n, blocks, exact=False, g=NL):
    """X138: every warp gets one block, a warp's next iteration takes the entries after all the blocks: threads, iterations, entries a step.
    g: entries a warp takes at a time"""
    if exact:                             # (the ring has no room for more than whole 4 warps)
        n = -(-n // VQ) * VQ
    it = -(-n // (g * blocks))
    while exact and n % (g * it):
        it += 1
    nb = -(-n // (g * it))
    return NL * nb, it, g * nb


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
    nid = list(range(len(verts)))
    tm = S.tri_mat or [0] * len(tl)      # each triangle's material
    few = int(env.get("TRIS", "0"))      # for the netlist: only so many of the triangles, two neighbours at a time from all over those with a blended matrix
    if few:
        nm = len(mats) - len(S.mmd_mix)
        c = [i for i in range(0, len(tl) - 1, 2) if any(vmat[v] >= nm for t in tl[i:i + 2] for v in t[0])]
        c = [j for k in range(few // 2) for i in (c[k * len(c) // (few // 2)],) for j in (i, i + 1)]
        tl, tm = [tl[j] for j in c], [tm[j] for j in c]
        keep = sorted({v for t in tl for v in t[0]}); new = {v: k for k, v in enumerate(keep)}
        nid = keep
        verts, pts, vmat = [verts[v] for v in keep], [pts[v] for v in keep], [vmat[v] for v in keep]
        tl = [([new[v] for v in idx], us, vs_) for (idx, us, vs_) in tl]
        print(f"TRIS {len(tl)} triangles, {len(keep)} vertices, {sum(m >= nm for m in vmat)} of them with {len({m for m in vmat if m >= nm})} different blended matrices")
    vs = int(env.get("VSORT", "64" if X138 else "0"))      # the host's order: every VSORT vertices sorted by matrix, so the 4 lanes of a warp share one more often
    mesh = env.get("MESH", "1" if env.get("OUTLINE") and env.get("SHADOW") == "1" else "0") == "1"      # the vertices along the mesh, the triangles after them
    if vs or mesh:
        at = mesh_order(tl, len(verts)) if mesh else list(range(len(verts)))
        o = [at[k] for k in sorted(range(len(at)), key=lambda k: (k // vs if vs else k, vmat[at[k]], k))]
        new = {i: k for k, i in enumerate(o)}
        nid = [nid[i] for i in o]
        verts, pts, vmat = [verts[i] for i in o], [pts[i] for i in o], [vmat[i] for i in o]
        tl = [([new[i] for i in idx], us, vs_) for (idx, us, vs_) in tl]
        if mesh:
            s = sorted(range(len(tl)), key=lambda t: min(tl[t][0]))
            tl, tm = [tl[t] for t in s], [tm[t] for t in s]
    v2 = X138 and env.get("V2", "0" if float(env.get("OUTLINE", "0")) or env.get("SHADOW") == "1" else "1") == "1"      # two vertices a thread (run_vtx.py kernel_f2): j and j + NL have the same matrix
    if v2:
        two, by, used, win, ahead = [], {}, set(), vs or len(verts), int(env.get("V2AHEAD", "256"))
        for i, m in enumerate(vmat):
            by.setdefault(m, []).append(i)
        for a in range(0, len(verts), win):
            for i in range(a, min(len(verts), a + win)):
                if i not in used:            # its partner: the next one with the same matrix, from the next windows too; none: itself again
                    j = next((k for k in by[vmat[i]] if k > i and k not in used and k < a + win + ahead), i)
                    used |= {i, j}; two.append((i, j))
        two += [two[-1]] * (-len(two) % NL)
        o = [p[h] for k in range(0, len(two), NL) for h in (0, 1) for p in two[k:k + NL]]
        print(f"V2 {len(verts)} vertices in {len(o)} places")
        new = {}
        for k, i in enumerate(o):
            new.setdefault(i, k)
        nid = [nid[i] for i in o]
        verts, pts, vmat = [verts[i] for i in o], [pts[i] for i in o], [vmat[i] for i in o]
        tl = [([new[i] for i in idx], us, vs_) for (idx, us, vs_) in tl]
    pairs = S.PAIRS
    nrm = None
    if S.LIT:                            # the normals in the vertices' new order (nid: of each vertex)
        nrm = [[V.f18(x) for x in S.mmd_eff["nrm"][i]] for i in nid]
    pairs_of = lambda l: sorted(S.make_pairs(l), key=lambda x: min(x[0])) if mesh else S.make_pairs(l)
    tri = tl                             # the triangles one by one
    if pairs:
        tl = pairs_of(tl); chunk = int(env.get("PCHUNK", "496"))       # (S.CHUNK is for run_setup.py's fixed 128 threads)
    nv = len(verts)
    rw = 32 if pairs else 16             # SDRAM words a record
    mix = S.mmd_mix
    nm = len(mats)                       # matrices a set; the last len(mix) of them are the pairs'
    nb = nm - len(mix)                   # the ones the host sends
    # passes: verts (x, y, depth, word 3), triangles, first matrix, the two programs' addresses and sources
    st = (8 if X138 else 4) if vm else 3
    K = S.kernel_p if pairs else S.kernel_f
    setup = lambda **a: K(0x4000, "#{}", HB, **a)
    sets = [mats]
    away = float(env.get("AWAY", "8"))   # the outline so far back in depth (of 65536), so what lies against the surface behind stays hidden
    skip = {*S.INNER, *([S.HANDS] if env.get("HANDS", "1") == "0" else [])}      # materials without outline and shadow (HANDS=0: the hands too)
    every = list(range(nv))
    def another(ms, m0, uv, k, width=None):      # pass k: the vertices again, with other matrices or moved out along their normals; the triangles seen from behind
        sel = [x for x, m in zip(tri, tm) if m not in skip]
        ids = sorted({v for x in sel for v in x[0]}); new = {v: i for i, v in enumerate(ids)}
        q = pairs_of([([new[v] for v in idx], us, vs) for idx, us, vs in sel])
        o = []
        for v in ids:
            m = ms[vmat[v]]
            acc, rwv = V.model_vertex(*(V.f18(x) for x in pts[v]), m)
            a = [V.fadd(V.fmul(acc[i], rwv), offs[i]) for i in range(3)]
            if width:
                a[:2] = [V.fadd(x, d) for x, d in zip(a, V.model_normal(nrm[v], m, width=width))]
                a[2] = V.fadd(a[2], V.hi16(away) << 16)
            o.append((V.f2i(a[0]), V.f2i(a[1]), (V.f2i(a[2]) + 32768) & 0xFFFF, 0))
        return dict(ids=ids, verts=o, tl=[(idx, [uv[0]] * 4, [uv[1]] * 4) for idx, _, _ in q], m0=m0, pv=PX + 0x800 * k, ps=PX + 0x800 * k + 0x400,
                    vsrc=V.kernel_f(st, width=width, away=away, plain=True), ssrc=setup(cull=front), cull=front)
    union = False
    if S.LIT:
        assert pairs and vm, "LIT: PAIRS=1 VM=1"
        cam = S.mmd_eff["cam"]; lc = S.light_consts(cam)
        verts = [(*v[:3], V.model_normal(q, mats[b], light=lc)) for v, q, b in zip(verts, nrm, vmat)]
        passes = [dict(ids=every, verts=verts, tl=tl, m0=0, pv=PV, ps=PS, vsrc=(V.kernel_f2 if v2 else V.kernel_f)(st, light=lc), ssrc=setup(), cull=None)]
        front = int(env.get("FRONT", "0"))                  # the sign of the area of a triangle seen from the front
        union = bool(float(env.get("OUTLINE", "0"))) and env.get("SHADOW") == "1" and env.get("UNION", "1") == "1"
        if union:                                           # one program for a vertex, its outline and its shadow: 8 words, 512 of them
            sx = env.get("SELF") == "1" and env.get("EXT") == "1"      # the light's view as three planes more of a triangle
            assert not (sx and X138)
            st, ring = (12, 336) if sx else (8, 1024 if X138 else 512)
            view = 32 if sx else None; chunk = min(chunk, 248) if sx else chunk
            w = tuple(16 * float(env["OUTLINE"]) / S.row_scale(cam, r) for r in (0, 1))
            passes[0]["vsrc"] = V.kernel_f(st, light=lc, view=view)
            sn = S.shadow_numbers(V, cam, offs)
            sel = pairs_of([(idx, us, vs) for (idx, us, vs), m in zip(tri, tm) if m not in skip])
            q, sel = sel, []                 # before a stretch of the mesh without outline empty records up to a multiple of 8, or the last few would hold on to old vertices
            for x in q:
                if sel and min(x[0]) - min(sel[-1][0]) > 32:
                    sel += [([sel[-1][0][0]] * 4, [0] * 4, [0] * 4)] * (-len(sel) % 8)
                sel.append(x)
            need = [False] * nv
            ol, sh = [None] * nv, [None] * nv
            for v in {v for x in sel for v in x[0]}:
                need[v] = True
                m = mats[vmat[v]]; x, y, d, _ = verts[v]
                dx, dy = ((V.f2i(a) ^ 0x8000) - 0x8000 for a in V.model_normal(nrm[v], m, width=w)[:2])
                assert -128 <= dx < 128 and -128 <= dy < 128, (v, dx, dy, nrm[v], w)
                ol[v] = ((x + dx) & 0xFFFF, (y + dy) & 0xFFFF, (d + S.OUT_AWAY) & 0xFFFF, 0)
                s = V.model_shadow(V.model_vertex(*(V.f18(a) for a in pts[v]), m)[0], sn, offs)
                sh[v] = (s[0], s[1], (s[2] + 32768) & 0xFFFF, 0)
            kinds = {"2": (3, 1), "3": (3, 2), "m": (3, -1)}.get(env.get("SHORT"), (0, 0))      # SHORT=2, 3: shorter records and lists (138K, SREC)
            for k, part, vv in ((0, "outline", ol), (1, "shadow", sh)):
                uv = S.plain_uv[k]
                passes.append(dict(ids=every, verts=vv, tl=[(idx, [uv[0]] * 4, [uv[1]] * 4) for idx, _, _ in sel], m0=0, pv=PX, ps=PX + 0x800 * k + 0x400,
                                   vsrc=V.kernel_f(st, light=lc, union=w, view=view), ssrc=setup(cull=front, flat=True, part=part, kind=kinds[k]), cull=front, flat=True, kind=kinds[k]))
            if env.get("SELF") == "1":                      # a map of depths seen from the light: drawn first, copied into the texture, looked up by the pixels
                global MAT0
                MAT0 = 64
                accs = [V.model_vertex(*(V.f18(a) for a in pts[v]), mats[vmat[v]])[0] for v in range(nv)]
                gn = S.self_numbers(V, cam, offs, [[V.val18(a[i]) for i in (0, 1, 3)] for a in accs], sx)
                lv = []; raw = [V.model_light(a, gn) for a in accs]
                for o in raw:
                    o = (o[0] >> 4, o[1] >> 4, o[2]) if sx else o; lv.append((o[0], o[1], (o[2] + 32768) & 0xFFFF, 0))
                if sx:
                    passes[0].update(ext=raw, ssrc=setup(ext=S.RR.SELF["margin"]))
                    passes.append(dict(ids=every, verts=[l if need[v] else None for v, l in enumerate(lv)], tl=[(idx, [0] * 4, [0] * 4) for idx, _, _ in sel], m0=0, pv=PX, ps=PX + 0x1400, lit=True,
                                       vsrc=passes[1]["vsrc"], ssrc=setup(flat=True, cull=1, part="light"), cull=1, flat=True))
                else:
                  ids = sorted({v for x in sel for v in x[0]}); at = {v: k for k, v in enumerate(ids)}
                  passes.append(dict(lit=True, ids=ids, verts=[lv[v] for v in ids], tl=[([at[v] for v in idx], [0] * 4, [0] * 4) for idx, _, _ in sel], m0=0, pv=PX + 0x1000, ps=PX + 0x1400, st=8 if X138 else 4, ring=1024,
                                   vsrc=V.kernel_l(8 if X138 else 4, 32), ssrc=setup(flat=True, cull=1), cull=1, flat=True))
        elif float(env.get("OUTLINE", "0")):
            w = tuple(16 * float(env["OUTLINE"]) / S.row_scale(cam, r) for r in (0, 1))
            passes.append(another(mats, 0, S.plain_uv[0], 0, w))
        if env.get("SHADOW") == "1" and not union:
            sm = S.shadow_matrices(V, cam, S.mmd_eff["skin"], mix)
            assert len(sm) == nm
            passes.append(another(sm, nm, S.plain_uv[1], 1))
            sets.append(sm)
    else:
        passes = [dict(ids=every, verts=verts, tl=tl, m0=0, pv=PV, ps=PS, vsrc=(V.kernel_f2 if v2 else V.kernel_f)(st), ssrc=setup(), cull=None)]
    S.set_depth_classes([v[2] for p in passes for v in p["verts"] if v])
    for p in passes[:-1]:                # the next pass's records start at a multiple of 8 (base3): empty ones in between
        v = p["tl"][-1][0][0]
        p["tl"] = p["tl"] + [([v] * 4, [0] * 4, [0] * 4)] * (-len(p["tl"]) % (NL if X138 else 8))
    recn = lambda p: len(p["tl"]) * (2 if "ext" in p else 1)
    lit = passes[-1] if "lit" in passes[-1] else None      # the light's view: records for a render of their own (32: the y table)
    if lit:
        k = sum(recn(p) for p in passes[:-1]); p = passes[-2]; v = p["tl"][-1][0][0]
        p["tl"] = p["tl"] + [([v] * 4, [0] * 4, [0] * 4)] * (-k % 32)
    n = sum(recn(p) for p in passes)               # records
    L, r0 = [], 0                        # launches: (kind, first, count, pass, first record of the pass)
    for p in passes:
        assert r0 % 8 == 0
        if mix and p["m0"] not in [q["m0"] for q in passes[: passes.index(p)]]:
            L.append(("m", 0, len(mix), p, r0))
        p["r0"] = r0
        if not union:
            L += [(k, a, c, p, r0) for k, a, c in plan([x[0] for x in p["tl"]], len(p["ids"]), ring, vb, chunk)]
        r0 += recn(p)
    if union:
        L += [(k, a, c, dict(passes[i], pv=PX if k == "u" else PV), passes[i]["r0"]) for k, a, c, i in plan_union([[x[0] for x in p["tl"]] for p in passes if p is not lit or "ring" not in p], nv, ring, min(vb, ring), chunk, need)]
    if lit and "ring" in lit:
        L += [(k, a, c, lit, lit["r0"]) for k, a, c in plan([x[0] for x in lit["tl"]], len(lit["ids"]), lit["ring"], vb, chunk)]
    if X138:                             # a list's last launch must not pad: the next list's first records are there already. So whole rounds of the warps, then the rest
        B = NL * int(env.get("CWARPS", env.get("WARPS", "4"))); L_, L = L, []
        for (k, a, c, p, r0) in L_:
            q = c // B * B if k == "t" and a + c == len(p["tl"]) and r0 + a + c < n else 0
            L += [(k, a, q, p, r0), (k, a + q, c - q, p, r0)] if 0 < q < c else [(k, a, c, p, r0)]
    assert S.RBASE + rw * n <= MATS and S.ABASE + n <= 0x100000
    mem = {}
    def put(sd, words):              # 16-bit words from SDRAM word address sd
        words = list(words) + [0] * (len(words) & 1)
        for i in range(len(words) // 2):
            mem[sd + i] = (words[2 * i] & 0xFFFF) | ((words[2 * i + 1] & 0xFFFF) << 16)
    half = lambda x: [x & 0xFFFF, x >> 16]
    if union:
        put(MATS, [h for x in sn for h in half(x)])
    if lit:
        put(MATS + 16, [h for x in gn for h in half(x)])
    for k, ms in enumerate(sets):
        put(MATS + MAT0 // 2 + MS * nm * k, [h for m in ms[:nb] for x in m + [0] * (MS - 16) for h in half(x)])
    assert MAT0 + 2 * MS * nm * len(sets) <= (0x8000 if vm else VOUT0) or len(mats) == 1, "too many matrices for region 0"
    if not vm:
        assert VOUT0 + 3 * (nv + 1008) <= 0x8000
    vaddr = lambda v, st=st, ring=ring: (0x8000 + st * (v % ring)) if vm else (VOUT0 + 3 * v)
    vl, tr, hs = VL, TL, HS
    desc, done = [], set()               # done: records written so far
    for (k, a, c, p, r0) in L:
        m0, ptl = MAT0 + 2 * MS * p["m0"], p["tl"]; vm_ = (p.get("st", st), p.get("ring", ring))
        ext = 2 if k == "t" and "ext" in p else 1           # (a pair takes twice the slots of dmem_sd's 128: one iteration, or a load waits for ever)
        thr, it = shape(c, int(env.get("PIT", "2")) // ext if pairs and k == "t" else 4)
        first, step, g = NL * it, NL, NL                     # entry of block b's first thread: b * first, then + step
        if X138:
            g = 2 * NL if v2 and k == "v" else NL
            thr, it, step = shape_x(c, int(env.get("CWARPS", env.get("WARPS", "4"))), k in ("v", "u"), g); first = g
        assert thr <= (1023 if X138 else 252)
        if k == "m":
            h = [0] * 16
            h[0], h[5], h[13] = it, first, step
            for j in range(thr * it):
                i = min(j, c - 1)
                h += [m0 + 2 * MS * x for x in (mix[i][0], mix[i][1], nb + i)] + [0] + half(mix[i][2]) + half(mix[i][3]) + [0] * 8
            put(vl, h)
            desc.append([0, thr | (thr * it) << 16, MATS, vl, 0, MATS if X138 else 0, PM, 0]); vl += (len(h) // 2 + 31) & ~31
        elif k in ("v", "u"):
            h = [0] * 16
            h[0], h[4], h[5], h[12], h[13] = it, vaddr(a, *vm_), first, step * vm_[0], step
            h[6:12] = [w for o in offs for w in half(o)]
            ne = thr * it * g // NL
            for j in range(ne):
                i = p["ids"][a + j] if j < c else p["ids"][-1]
                h += [w for x in pts[i] for w in half(V.f18(x))] + [m0 + 2 * MS * vmat[i], 0] + ([w for x in nrm[i] for w in half(x)] + [0, 0] if nrm else [0] * 8)
            put(vl, h)
            desc.append([0, thr | ne << 16, MATS, vl, 0, 0, p["pv"], 0]); vl += (len(h) // 2 + 31) & ~31
        else:
            end = r0 + a + thr * it * g // NL
            assert not X138 or not done.intersection(range(r0 + a, end)), f"launch of records {r0 + a} .. {r0 + a + c - 1} pads over records already written"
            done.update(range(r0 + a, r0 + a + c))
            if env.get("LAUNCHES"): print(f"TRI list at {r0}: records {r0 + a} .. {r0 + a + c - 1}, padded to {end - 1}")
            put(hs, [it, thr, first, step * ext, S.ZC[0], S.ZC[1]])
            h = [0] * 16
            for j in range(thr * it):
                idx, us, vs = ptl[a + j] if j < c else ([ptl[a][0][0]] * 4, [0] * 4, [0] * 4)
                if pairs:
                    ad = [vaddr(i, *vm_) for i in idx]
                    h += S.pair_entry(us, vs, ad)[: 16 if p.get("kind", 0) > 0 else 32] + ([0] * 12 + ad[:3] + [0, ad[3]] + [0] * 15 if ext == 2 else [])
                else:
                    h += S.uv_entry(us[:3], vs[:3]) + [vaddr(i) for i in idx[:3]] + [0]
            put(tr, h)
            desc.append([0, thr | (thr * it * (2 if pairs else 1) * ext) << 16 | (1 << 31 if p.get("kind", 0) > 0 else 0), hs - HB // 2, tr, S.RBASE + rw * (r0 + a * ext), S.ABASE + r0 + a * ext - 0x4000, p["ps"], 0]); hs += 8; tr += (len(h) // 2 + 31) & ~31
    assert vl <= TL and tr <= 0x180000 and hs <= 0xC0000 and LL + 8 * len(desc) <= HS
    desc[-1][0] = 1
    if lit:                              # the map into the texture: a list of one launch
        x0, y0, mw, mh = S.MAP
        mo = (x0, y0) if "ring" not in lit else (0, 0)             # where the map is in its frame
        KM = S.MAPFB + 256 * mo[1]
        for j, w in enumerate([1, mh // 4 * NL, KM + (mo[0] // 16) * 8, 0x180000, 0, 0, PC, 0]):
            mem[LL2 + j] = w
        assert LL + 8 * len(desc) <= LL2
    for i, d in enumerate(desc):
        for j, w in enumerate(d):
            mem[LL + 8 * i + j] = w
    iw = int(env.get("IW", "32"))        # instruction bits
    out = env.get("OUT", os.path.join(S.ROOT, "syn", "build", "host_frame"))
    os.makedirs(out, exist_ok=True)
    for base, src, lat, nm in ((PM, V.kernel_mix(), (6, 4, 20), "kmix.s"), *([(PC, V.kernel_copy(mw, mh, x0 // 4, y0 // 4, mo[0] % 16), (6, 4, 20), "kcopy.s")] if lit else []), *(x for k, p in enumerate(passes) for x in ((p["pv"], p["vsrc"], (6, 4, 20), f"kvtx{k or ''}.s"), (p["ps"], p["ssrc"], (9, 5, 34), f"kset{k or ''}.s")))):
        words, src, _ = sched.for_env(asm.assemble(src), src, env, lat)
        open(os.path.join(out, nm), "w").write(src)
        assert len(words) * iw // 32 + 16 <= 0x400
        for i, w in enumerate(sbann.for_env(words, env)):
            if iw == 64:
                mem[base + 2 * i], mem[base + 2 * i + 1] = w & 0xFFFFFFFF, w >> 32
            else:
                assert w >> 32 == 0
                mem[base + i] = w
        for i in range(len(words) * iw // 32, len(words) * iw // 32 + 16):
            mem[base + i] = 0
        print(f"PROGRAM {nm} {len(words)} instructions")
    with open(os.path.join(out, "frame.hex"), "w") as f:
        last = None
        for a in sorted(mem):
            if last is None or a != last + 1:
                f.write(f"@{a:x}\n")
            f.write(f"{mem[a]:08x}\n"); last = a
    print(f"FRAME vertices={nv} triangles={n} VM={vm} LISTM={listm} launches={len(L)} (vertices {sum(k in 'uv' for k, *_ in L)}, triangles {sum(k == 't' for k, *_ in L)})" + (f" passes={len(passes)}" if len(passes) > 1 else ""))
    recs, ytab, draws, ldraws = [], [], [], []
    for p, (idx, us, vs) in ((p, x) for p in passes for x in p["tl"]):
        vv = [p["verts"][i] for i in idx]
        a = [S.s16(v[0]) for v in vv], [S.s16(v[1]) for v in vv], [v[2] & 0xFFFF for v in vv], us, vs
        r, yw, d = S.model_pair(*a, [S.u16(v[3]) for v in vv] if S.LIT else None, p["cull"], p.get("flat"),
                                 (list(zip(*(p["ext"][i] for i in idx))), S.RR.SELF["margin"]) if "ext" in p else None, p.get("kind", 0)) if pairs else S.model_tri(*a)
        recs += r if "ext" in p else [r]; ytab += [yw, S.NOLINES] if "ext" in p else [yw]
        if d:
            (ldraws if p is lit else draws).extend(d if pairs else [d])
    renv = env
    if lit:
        RR.TEXLW = RR.TEXLH = tlog
        r0 = lit["r0"]; renv = dict(env, SHADER="gself" if "ring" in lit else "gselfx")
        S.render_files(out, dict(env, SHADER="gdepth"), tex, tlog, n - r0, first=r0, fb=S.MAPFB, clear=0x7FFF, more=[f"k {LL2:x}"], last=(mo[1] + mh - 1) // 12 if env.get("MAPB", "1") == "1" else 0, lines=mo[1] + mh)
        clear = S.render_files(out, renv, None, tlog, r0, name="2")
        mp = RR.model(ldraws, tex, "gdepth", 0x7FFF); tex = list(tex)
        for y in range(mh):
            for x in range(mw):
                tex[(y0 + y) * 256 + x0 + x] = mp[(mo[1] + y) * S.W + mo[0] + x]
    else:
        clear = S.render_files(out, env, tex, tlog, n)
    if env.get("NOSIM"):
        return 0
    konly = int(env.get("KONLY", "0"))
    xp = (f"-P tb.KREC={S.RBASE} -P tb.KRECN={n} -P tb.KRS={rw} -P tb.KY={S.ABASE} -P tb.KONLY={konly} -P tb.LISTM={listm} -P tb.LLIST={LL} -P tb.KMIX={MATS + MAT0 // 2 + MS * nb} -P tb.KMIXN={MS * len(mix)} -P tb.KMAP={KM if lit else 0} " + env.get("XPX", ""))
    for x in ("drec.txt", "fb.hex", "dmix.hex"):
        if os.path.exists(os.path.join(out, x)):
            os.remove(os.path.join(out, x))
    r = subprocess.run([os.path.join(HERE, "..", "x138", "sim.sh") if X138 else os.path.join(HERE, "sim.sh"), out, out], env=dict(env, TEST="4", ATTR="0", XP=xp, VM=str(vm)), capture_output=True, text=True)
    print(r.stdout.strip()); print(r.stderr.strip()[-2000:])
    bad = quad_report(r.stdout, draws) if env.get("STATS") and not konly else 0
    if mix:                              # the blended matrices themselves
        want = [f"{x:08x}" for m in mats[nb:] for x in m]; k16 = lambda l: [x for i, x in enumerate(l) if i % MS < 16]
        f = os.path.join(out, "dmix.hex"); got = k16(open(f).read().split()) if os.path.exists(f) else []
        wrong = sum(a != b for a, b in zip(got, want)) + abs(len(want) - len(got))
        print(f"CHECK blended matrices={len(mix)} numbers={len(want)} mismatches={wrong}")
        bad = bad or wrong > 0
    if lit and not konly:                # the map itself
        f = os.path.join(out, "map.hex"); got = [int(x, 16) if "x" not in x else -1 for x in open(f).read().split()] if os.path.exists(f) else [-1] * 16384
        wrong = sum((got[y * 256 + (mo[0] + x) // 2] >> (16 * (x & 1))) & 0xFFFF != mp[(mo[1] + y) * S.W + mo[0] + x] for y in range(mh) for x in range(mw))
        print(f"CHECK map={mw * mh} filled={sum(mp[(mo[1] + y) * S.W + mo[0] + x] != 0x7FFF for y in range(mh) for x in range(mw))} mismatches={wrong}"); bad = bad or wrong > 0
    return S.check(out, renv, recs, ytab, draws, tex, tlog, clear, konly) or bad


if __name__ == "__main__":
    sys.exit(main())
