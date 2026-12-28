#!/usr/bin/env python3
"""An MMD model (.pmd or .pmx) -> what toon.cpp draws: vertices (place, normal), pairs of triangles with their places in a texture, a 256 x 256 atlas, the launches. The model is not part of this repository.
  toonmesh.py MODEL OUT      -> OUT/toon_data.h (the sizes), OUT/model.blob (what the PC sends to the program)
env: SPLIT=1, LEAST=n, KEEP=1, SHADOW=1, SREC=1, VMD=, FIRST=, COUNT=: docs/toon-20k.md"""
import os, struct, subprocess, sys
import numpy as np
from PIL import Image
RING = 512                                      # vertices the vertex memory holds
MAXV, MAXQ, MAXR = 20480, 14016, 16380          # the memory's layout (toon.cpp); records: band_ctl.sv looks for each tile's quickly up to 16383
W4 = 4
MARGIN = .03                                    # added to a vertex's limit for the outline: normals are bytes, the outline has a width
CAP = float(os.environ.get('CAP', 1))         # the highest limit: 1: the whole outline; .5: what is seldom seen (inside sharp folds, at rims far from the edge) is left out
DIST = 9.0                                      # the eye's distance (toon.cpp)


def pmd(path):
    d = open(path, "rb").read(); assert d[:3] == b"Pmd", "not a PMD file"; o = 3 + 4 + 20 + 256
    nv, = struct.unpack_from("<I", d, o); o += 4; v = np.array([struct.unpack_from("<8f", d, o + 38 * i) for i in range(nv)]); edge = np.array([d[o + 38 * i + 37] == 0 for i in range(nv)]); o += 38 * nv
    ni, = struct.unpack_from("<I", d, o); o += 4; idx = np.array(struct.unpack_from(f"<{ni}H", d, o)).reshape(-1, 3); o += 2 * ni
    nm, = struct.unpack_from("<I", d, o); o += 4; mats = []
    for _ in range(nm):
        r = struct.unpack_from("<3ffffff3fBBI20s", d, o); o += 70; tex = r[14].split(b"\0")[0].decode("cp932", "replace")
        tex = [t for t in tex.split("*") if t and not t.lower().endswith((".sph", ".spa"))]
        mats.append(dict(diffuse=r[:3], alpha=r[3], ambient=r[8:11], edge=r[12] != 0, both=r[3] < 1, toon=r[11] != 255, n=r[13] // 3, tex=tex[0] if tex else None))
    return v[:, :3], v[:, 3:6], v[:, 6:8], edge.astype(float), idx, mats


def pmx(path):
    d = open(path, "rb").read(); assert d[:4] == b"PMX ", "not a PMX file"; o = 9
    g = d[o: o + 8]; o += 8; enc = "utf-8" if g[0] else "utf-16-le"; nuv, sv, st, sm, sb = g[1], g[2], g[3], g[4], g[5]
    def text():
        nonlocal o; n, = struct.unpack_from("<i", d, o); o += 4 + n; return d[o - n: o].decode(enc, "replace")
    for _ in range(4): text()
    nv, = struct.unpack_from("<i", d, o); o += 4; v = []; edge = []
    for _ in range(nv):
        v.append(struct.unpack_from("<8f", d, o)); o += 32 + 16 * nuv; k = d[o]; o += 1; o += [sb, 2 * sb + 4, 4 * sb + 16, 2 * sb + 40, 4 * sb + 16][k]; edge.append(struct.unpack_from("<f", d, o)[0]); o += 4
    ni, = struct.unpack_from("<i", d, o); o += 4; idx = np.frombuffer(d, {1: "<u1", 2: "<u2", 4: "<i4"}[sv], ni, o).astype(int).reshape(-1, 3); o += ni * sv
    n, = struct.unpack_from("<i", d, o); o += 4; texs = [text() for _ in range(n)]
    n, = struct.unpack_from("<i", d, o); o += 4; mats = []; ti = lambda: struct.unpack_from({1: "<b", 2: "<h", 4: "<i"}[st], d, o)[0]
    for _ in range(n):
        text(); text(); c = struct.unpack_from("<4f3ff3f", d, o); o += 44; fl = d[o]; o += 1 + 20; t = ti(); o += st; o += st + 1; sh = d[o]; o += 1; toon = sh == 1 or struct.unpack_from({1: "<b", 2: "<h", 4: "<i"}[st], d, o)[0] >= 0; o += 1 if sh else st; text(); k, = struct.unpack_from("<i", d, o); o += 4
        mats.append(dict(diffuse=c[:3], alpha=c[3], ambient=c[8:11], edge=bool(fl & 16), both=bool(fl & 1), toon=toon, n=k // 3, tex=texs[t].replace("\\", "/") if t >= 0 else None))
    v = np.array(v); return v[:, :3], v[:, 3:6], v[:, 6:8], np.array(edge), idx, mats


def split(p, n, uv, edge, idx, mats):
    """every triangle into four, the new corners in the middles of the edges, moved a little along the normals (a rounder surface)"""
    p, n, uv, edge = list(p), list(n), list(uv), list(edge); mid = {}; out = []
    def m(a, b):
        k = (min(a, b), max(a, b))
        if k not in mid:
            x = n[a] + n[b]; x = x / (np.linalg.norm(x) or 1); q = (p[a] + p[b]) / 2; q = q + ((p[a] - q) @ n[a] * n[a] + (p[b] - q) @ n[b] * n[b]) * .25; mid[k] = len(p); p.append(q); n.append(x); uv.append((uv[a] + uv[b]) / 2); edge.append((edge[a] + edge[b]) / 2)
        return mid[k]
    for a, b, c in idx: x, y, z = m(a, b), m(b, c), m(c, a); out += [(a, x, z), (x, b, y), (z, y, c), (x, y, z)]
    return np.array(p), np.array(n), np.array(uv), np.array(edge), np.array(out), [dict(q, n=4 * q["n"]) for q in mats]


def picture(folder, name):
    """a material's picture; the file's name may be written in another case"""
    path = folder
    for part in name.replace("\\", "/").split("/"):
        path = os.path.join(path, next((f for f in os.listdir(path) if f.lower() == part.lower()), part))
    return Image.open(path).convert("RGBA")


class Atlas:
    """pictures of 128, 64 or 32 texels a side in 256 x 256; the largest for what covers most of the model"""
    def __init__(self, folder, area, colours):
        self.img = np.zeros((256, 256, 3), np.uint8); self.at = {}; names = sorted(area, key=lambda t: -area[t]); size = {t: 128 for t in names}
        self.ncol = len(colours); cs = 32 if self.ncol <= 63 else 64
        while sum(s * s for s in size.values()) + cs * cs > 65536:      # (the one with most texels for its area on the model gets fewer)
            t = max((t for t in names if size[t] > 16), key=lambda t: size[t] ** 2 / (area[t] + 1e-9)); size[t] //= 2
        blocks = sorted([(size[t], t) for t in names] + [(cs, None)], key=lambda x: -x[0]); free = [(256, 0, 0)]
        for s, t in blocks:                     # (squares of powers of two, the largest first: always fits)
            f = min((x for x in free if x[0] >= s)); free.remove(f)
            while f[0] > s:
                h = f[0] // 2; free += [(h, f[1] + h, f[2]), (h, f[1], f[2] + h), (h, f[1] + h, f[2] + h)]; f = (h, f[1], f[2])
            self.at[t] = f
            if t is not None:
                im = picture(folder, t); self.img[f[2]:][:s, f[1]:][:, :s] = np.array(im.convert("RGB").resize((s, s), Image.LANCZOS))
        s, x, y = self.at[None]; self.sw = {}; n = cs // 4
        for k, c in enumerate(colours): self.sw[c] = (x + k % n * 4 + 2., y + k // n * 4 + 2.); self.img[y + k // n * 4:][:4, x + k % n * 4:][:, :4] = np.clip(np.array(c) * 255, 0, 255)

    def place(self, t, uv):
        s, x, y = self.at[t]; return np.stack([x + .5 + uv[:, 0] * (s - 1), y + .5 + uv[:, 1] * (s - 1)], 1)


def mesh_order(nb):
    """the vertices along the mesh (reverse Cuthill-McKee), so that few have to be kept at a time"""
    def walk(s, seen):
        q = [s]; seen.add(s); i = 0
        while i < len(q):
            for b in sorted(nb[q[i]] - seen, key=lambda b: (len(nb[b]), b)): seen.add(b); q.append(b)
            i += 1
        return q
    out, done = [], set()
    for s in range(len(nb)):
        if s not in done:
            for _ in range(4): s = walk(s, set())[-1]
            out += walk(s, done)[::-1]
    return out


def visible(p, n, t, kind, near, far, poses=None):
    """toonseen.c: pixels of each triangle, of its outline; each vertex's limit for the outline"""
    import ctypes, tempfile
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-o", d + "/seen.so", os.path.join(os.path.dirname(os.path.abspath(__file__)), "toonseen.c"), "-lm"], check=True); f = ctypes.CDLL(d + "/seen.so").seen
    c = lambda a, ty: np.ascontiguousarray(a, ty).ctypes.data_as(ctypes.c_void_p); P, N, T, K = np.ascontiguousarray(p, float), np.ascontiguousarray(n, float), np.ascontiguousarray(t, np.int32), np.ascontiguousarray(kind, np.int32)
    body, line, limit = np.zeros(len(t), int), np.zeros(len(t), int), np.full(len(p), -2.); D = ctypes.c_double
    f(len(p), c(P, float), c(N, float), len(t), c(T, np.int32), c(K, np.int32), D(DIST), D(22 / 16), D(1 / near), D(1 / far), D(48 / 65536), 256 if poses is None else len(poses), c(body, int), c(line, int), c(limit, float), None if poses is None else c(poses, np.float32))
    return body, line, limit


def seen(p, n, limit, ix, flags, views=32, poses=None):
    """what the setup program does with each pair in so many turns of the model: (pairs, views) x {the pair itself is drawn, its outline} as 0 or 1, as in shaders/toon.cpp"""
    body, line = [], []
    for k in range(views):
        a = 2 * np.pi * (k + .5) / views if poses is None else 0; c, s = np.cos(a), np.sin(a)
        if poses is not None: q = poses[(2 * k + 1) * len(poses) // (2 * views)].astype(float); p, n = q[:, :3], q[:, 3:]
        x, y, z = p[:, 0] * c + p[:, 2] * s, p[:, 1], p[:, 2] * c - p[:, 0] * s + DIST; sx, sy = 320 + 560 * x / z, 240 - 560 * y / z
        nx, nz = n[:, 0] * c + n[:, 2] * s, n[:, 2] * c - n[:, 0] * s; see = (nz + nx * x / z + n[:, 1] * y / z < np.minimum(limit, CAP) + MARGIN)[ix].any(1); X, Y = sx[ix], sy[ix]; dx, dy = X - X[:, :1], Y - Y[:, :1]
        ar = np.stack([dx[:, i] * dy[:, i + 1] - dy[:, i] * dx[:, i + 1] for i in (1, 2)], 1); empty = (np.ceil(X.min(1) - .5) > np.floor(X.max(1) - .5)) | (np.ceil(Y.min(1) - .5) > np.floor(Y.max(1) - .5))
        both = (flags & 1)[:, None] == 1; body.append(((ar > 0) | both).any(1) & ~empty); line.append(((ar < 0) & ~both & ((flags & 2)[:, None] == 2)).any(1) & see)
    return np.stack(body, 1), np.stack(line, 1)


def warps(b, l):
    """the pairs of a launch four at a time: a warp runs through what one of its four needs, so those that need the same in most views go together -> an order"""
    B, L, n = 110., 150., len(b); left = list(range(n)); w = np.concatenate([b * B, l * L], 1); f = np.concatenate([b, l], 1); u = np.r_[np.full(b.shape[1], B), np.full(l.shape[1], L)]; g = []
    while left:                                 # the one that needs least of those left, and three that add least to it
        i = min(left, key=lambda j: w[j].sum()); left.remove(i); now = f[i].copy(); q = [i]
        while len(q) < W4 and left:
            c = np.array(left); add = ((f[c] & ~now) * u).sum(1) - .3 * w[c].sum(1); j = left.pop(int(add.argmin())); q.append(j); now |= f[j]
        g.append(q)
    cost = lambda q: (f[q].any(0) * u).sum(); c = [cost(q) for q in g]; rnd = np.random.default_rng(1); full = [k for k in range(len(g)) if len(g[k]) == W4]
    for _ in range(40 * n if len(full) > 1 else 0):         # two change places where that helps
        p, q = rnd.choice(full, 2, replace=False); i, j = rnd.integers(0, W4, 2); g[p][i], g[q][j] = g[q][j], g[p][i]; cp, cq = cost(g[p]), cost(g[q])
        if cp + cq <= c[p] + c[q]: c[p], c[q] = cp, cq
        else: g[p][i], g[q][j] = g[q][j], g[p][i]
    g.sort(key=len, reverse=True); return [x for q in g for x in q], sum(c)


CELL = float(os.environ.get("CELL", ".15"))    # the size of what the coarse model keeps (the model is 6.25 high)
LRING, LW = 512, 504


def coarse(p, t):
    """a coarse model for the shadow map, whose texels are about CELL / 2: in each cube of a grid the vertices of one connected part become the one of them nearest to their middle (a vertex of the model, so that it can be moved as the
    model is, whatever the pose) -> places, triangles"""
    p, i = np.unique(np.round(p, 4), axis=0, return_inverse=True); t = i.ravel()[t]; root = np.arange(len(p))
    def find(a):
        while root[a] != a: root[a] = root[root[a]]; a = root[a]
        return a
    for a, b, c in t: root[find(a)] = find(b); root[find(b)] = find(c)
    if not CELL: return p, t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]     # (all of it)
    key = np.concatenate([np.floor(p / CELL).astype(int), [[find(k)] for k in range(len(p))]], 1); _, g = np.unique(key, axis=0, return_inverse=True); g = g.ravel(); n = g.max() + 1
    mean = np.stack([np.bincount(g, p[:, k], n) for k in range(3)], 1) / np.bincount(g, minlength=n)[:, None]; o = np.lexsort((((p - mean[g]) ** 2).sum(1), g)); near = o[np.r_[True, g[o][1:] != g[o][:-1]]]
    t = near[g[t]]; t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]; m = t.argmin(1); t = np.unique(np.stack([t[np.arange(len(t)), (m + k) % 3] for k in range(3)], 1), axis=0)
    u, j = np.unique(t, return_inverse=True); return p[u], j.reshape(-1, 3)


def light_mesh(p, t):
    """the coarse model in the order of its launches -> places, pairs (corners; None: no pair), launches as build() has them"""
    n = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]); n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]; edges = {}; cand = []; pairs = []; used = np.zeros(len(t), bool)
    for k, c in enumerate(t):
        for i in range(3): edges.setdefault((c[i], c[(i + 1) % 3]), []).append(k)
    for k, c in enumerate(t):
        for i in range(3): cand += [(-round(float(n[k] @ n[u]), 3), k, u, i) for u in edges.get((c[(i + 1) % 3], c[i]), []) if k < u]
    for _, k, u, i in sorted(cand):
        rest = [x for x in t[u] if x not in (t[k][i], t[k][(i + 1) % 3])]
        if not used[k] and not used[u] and len(rest) == 1: used[k] = used[u] = True; pairs.append(([t[k][(i + 1) % 3], t[k][(i + 2) % 3], t[k][i], rest[0]], n[k], n[u]))
    pairs += [([*t[k], t[k][0]], n[k], n[k]) for k in np.nonzero(~used)[0]]; nb = [set() for _ in p]
    for q, *_ in pairs:
        for a in q: nb[a].update(b for b in q if b != a)
    order = mesh_order(nb); new = np.empty(len(p), int); new[order] = np.arange(len(p)); p = p[order]; ix = np.array([[new[x] for x in q] for q, *_ in pairs]); o = np.lexsort((ix.min(1), ix.max(1))); ix = ix[o]
    d = np.random.default_rng(1).normal(size=(32, 3)); face = np.array([((pairs[j][1] @ d.T > 0) | (pairs[j][2] @ d.T > 0)) for j in o]).astype(int); none = np.zeros_like(face)     # (warps of pairs that look the same way)
    nv, nq = len(p), len(ix); pad = -(-nv // W4) * W4; low = np.append(np.minimum.accumulate(ix[::-1].min(1))[::-1], pad); high = np.maximum.accumulate(ix.max(1)); launches = []; seq = []; v = q0 = 0
    while q0 < nq:
        e = min(pad, (int(low[q0]) + LRING) // W4 * W4); end = nq if e == pad else int(np.searchsorted(high, e)) // W4 * W4; assert end > q0 and (e > v or e == pad), "the ring is too small for this order"
        if e > v: launches.append((0, v, e - v))
        for a in range(q0, end, LW):
            left = np.arange(a, min(end, a + LW)); launches.append((1, len(seq), -(-len(left) // W4) * W4)); seq += [int(x) for x in left[warps(face[left], none[left])[0]]]
            while len(seq) % W4: seq.append(None)
        v, q0 = e, end
    return np.concatenate([p, np.repeat(p[-1:], pad - nv, 0)]), [None if j is None else ix[j] for j in seq], launches


def load(path):
    p, n, uv, edge, idx, mats = (pmd if path.lower().endswith(".pmd") else pmx)(path)
    if os.environ.get("SPLIT") == "1": p, n, uv, edge, idx, mats = split(p, n, uv, edge, idx, mats)
    return p, n / np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None], uv, edge, idx, mats


class Dance:
    """the motion VMD=, COUNT= frames from FIRST= on, that go round (toonpose.py): where vertices are in each of them"""
    def __init__(self, path, middle, scale):
        import toonpose
        frames, pose = toonpose.loop(path, os.environ["VMD"], int(os.environ.get("FIRST", 600)), int(os.environ.get("COUNT", 300))); vb = pose.vb
        one = lambda a, b, w: (a, a, 0) if w >= 100 or a == b else (b, b, 0) if w == 0 else (a, b, min(127, max(1, round((100 - w) * 1.28)))); vb = np.array([one(*map(int, x)) for x in vb]); used = np.unique(vb[:, :2])
        self.vb = np.stack([np.searchsorted(used, vb[:, 0]), np.searchsorted(used, vb[:, 1]), vb[:, 2]], 1); self.words, self.m = toonpose.bake(frames, pose, used, middle, scale)

    def at(self, p, n, vb):
        """-> (frames, vertices, 6): places and normals"""
        w = vb[:, 2] / 128.; out = np.zeros((len(self.m), len(p), 6), np.float32); h = np.concatenate([p, np.ones((len(p), 1))], 1)
        for k, m in enumerate(self.m): a = m[vb[:, 0]]; a = a + (m[vb[:, 1]] - a) * w[:, None, None]; out[k, :, :3] = np.einsum("nij,nj->ni", a, h); out[k, :, 3:] = np.einsum("nij,nj->ni", a[..., :3], n)
        return out


def word(vb): return (vb[:, 0] * 32 | vb[:, 1] * 32 << 12 | vb[:, 2] << 24).astype(np.uint32)     # (shaders/toon.cpp: Bones)


def build(path, out):
    p, n, uv, edge, idx, mats = load(path); lo, hi = p[np.unique(idx)].min(0), p[np.unique(idx)].max(0); p = (p - (lo + hi) / 2) * (6.25 / (hi[1] - lo[1]))      # (6.25 high, the middle at 0; z away from the eye, as MMD has it)
    dance = Dance(path, (lo + hi) / 2, 6.25 / (hi[1] - lo[1])) if os.environ.get("VMD") else None; vb = []
    assert not dance or os.environ.get('SHADOW') == '1' and os.environ.get('SREC') == '2' and os.environ.get('SPLIT') != '1', 'VMD: with SHADOW=1 SREC=2'
    face = np.cross(p[idx[:, 1]] - p[idx[:, 0]], p[idx[:, 2]] - p[idx[:, 0]]); size = np.linalg.norm(face, axis=1); mat = np.repeat(np.arange(len(mats)), [m["n"] for m in mats]); assert len(mat) == len(idx)
    area = {}; colours = {(.12, .10, .16): 0}    # (the first one: the outline's ink)
    for k, m in enumerate(mats):
        if m["alpha"] < .5: continue
        if m["tex"]: area[m["tex"]] = area.get(m["tex"], 0) + size[mat == k].sum()
        else: m["col"] = tuple(np.round(np.minimum(np.array(m["diffuse"]) * .6 + np.array(m["ambient"]), 1), 3)); colours.setdefault(m["col"], len(colours))
    atlas = Atlas(os.path.dirname(path), area, list(colours)); key, vp, vn = {}, [], []; tris = []
    for k, m in enumerate(mats):
        if m["alpha"] < .5: continue            # (no blending here: what is nearly see-through is left out)
        for t in np.nonzero(mat == k)[0]:
            if size[t] < 1e-9: continue
            c = []
            for i in idx[t]:
                ni = n[i] if m["toon"] or m["edge"] else 0 * n[i]       # (a material without a toon texture, like a face, is never dark: without a normal the light is 0)
                q = (*np.round(p[i], 5), *np.round(ni, 3), round(float(edge[i]), 2) if m["edge"] else 0, *(dance.vb[i] if dance else ()))
                if q not in key: key[q] = len(vp); vp.append(p[i]); vn.append(ni); vb.append(dance.vb[i] if dance else 0)
                c.append(key[q])
            if len(set(c)) < 3: continue
            if m["tex"]: a = uv[idx[t]]; a = a - np.floor(a.min(0) + 1e-6); a = atlas.place(m["tex"], np.clip(a, 0, 1))
            else: a = np.array([atlas.sw[m["col"]]] * 3)
            tris.append((c, np.round(a * 256).astype(int), m["both"] | (m["edge"] and edge[idx[t]].max() > 0) << 1, face[t] / size[t], size[t]))
    # triangles that never have a pixel of the picture in the whole turn are left out (KEEP=1: all stay; LEAST=n: also those with fewer than n pixels in its 256 places), and the outline where it is never seen
    vp, vn = np.array(vp), np.array(vn); t = np.array([x[0] for x in tris]); kind = np.array([x[2] for x in tris]); rad = np.hypot(vp[:, 0], vp[:, 2]).max() + .05; near, far = DIST - rad, DIST + rad; vb = np.array(vb); poses = None
    if dance: poses = dance.at(vp, vn, vb); near, far = DIST + poses[..., 2].min() - .05, DIST + poses[..., 2].max() + .05
    body, line, limit = visible(vp, vn, t, kind, near, far, poses)
    whole = vp.copy(), t, vb.copy(), poses; had = len(tris); least = int(os.environ.get("LEAST", 1))
    if os.environ.get("KEEP") == "1": limit[:] = 1.
    else: tris = [(c, a, (f & 1) | 2 * int(line[k] >= least), nn, z) for k, (c, a, f, nn, z) in enumerate(tris) if body[k] >= least or line[k] >= least]
    print(f"{had} triangles, {len(tris)} of them seen in the turn; the outline is seen at {sum(x[2] >> 1 for x in tris)}")
    # pairs: of the neighbours across an edge, with the same places in the texture there, the one that looks most the same way
    edges = {}
    for t, (c, a, f, *_) in enumerate(tris):
        for i in range(3): j = (i + 1) % 3; edges.setdefault((c[i], c[j], *a[i], *a[j], f), []).append(t)
    cand = []
    for t, (c, a, f, nn, _) in enumerate(tris):
        for i in range(3):
            j = (i + 1) % 3
            for u in edges.get((c[j], c[i], *a[j], *a[i], f), []):
                if t < u: cand.append((-round(float(nn @ tris[u][3]), 3), t, u, i))
    deg = np.zeros(len(tris), int)
    for _, t, u, _ in cand: deg[t] += 1; deg[u] += 1
    cand.sort(key=lambda x: (x[0] > -.5, min(deg[x[1]], deg[x[2]]), x[0])); used = np.zeros(len(tris), bool); pairs = []; size_ = lambda t: tris[t][4]
    for _, t, u, i in cand:
        if not used[t] and not used[u]:          # t: v1 v2 -> v0 across the edge i -> i + 1
            c, a = tris[t][:2]; j = [(i + 1) % 3, (i + 2) % 3, i]; q = [c[x] for x in j]; b = [a[x] for x in j]; d = next(x for x in range(3) if tris[u][0][x] not in (q[0], q[2])) if len(set(tris[u][0]) - {q[0], q[2]}) else None
            if d is None: continue
            used[t] = used[u] = True; pairs.append((q + [tris[u][0][d]], b + [tris[u][1][d]], tris[t][2], tris[t][3] + tris[u][3], (size_(t) + size_(u)) * (1.01 - float(tris[t][3] @ tris[u][3]))))
    for t, (c, a, f, nn, _) in enumerate(tris):
        if not used[t]: pairs.append((c + [c[0]], list(a) + [a[0]], f, nn, 0.))
    # the vertices along the mesh, the pairs in the order in which their last vertex comes; a turn: as many vertices as the ring holds beside those still wanted, then all pairs that have theirs
    used = sorted({x for q in pairs for x in q[0]}); new = {x: i for i, x in enumerate(used)}; vp, vn, limit, vb = vp[used], vn[used], limit[used], vb[used]; pairs = [([new[x] for x in q[0]], *q[1:]) for q in pairs]; nb = [set() for _ in vp]
    for q, *_ in pairs:
        for a in q: nb[a].update(b for b in q if b != a)
    order = mesh_order(nb); new = np.empty(len(order), int); new[order] = np.arange(len(order)); vp, vn, limit, vb = vp[order], vn[order], limit[order], vb[order]
    if dance: poses = dance.at(vp, vn, vb)
    ix = np.array([[new[x] for x in q[0]] for q in pairs]); o = np.lexsort((ix.min(1), ix.max(1))); ix = ix[o]; pairs = [pairs[j] for j in o]; nv, nq = len(vp), len(pairs); assert nv <= MAXV - 4 and nq <= MAXQ - 4, (nv, nq)
    pad = -(-nv // W4) * W4; low = np.append(np.minimum.accumulate(ix[::-1].min(1))[::-1], pad); high = np.maximum.accumulate(ix.max(1)); launches = []; v = q0 = 0; seq = []; total = 0; body, line = seen(vp, vn, limit, ix, np.array([x[2] for x in pairs]), poses=poses)
    while q0 < nq:
        t = min(pad, (int(low[q0]) + RING) // W4 * W4); e = nq if t == pad else int(np.searchsorted(high, t)) // W4 * W4; assert e > q0 and (t > v or t == pad), "the ring is too small for this order"
        if t > v: launches.append((0, v, t - v))
        for a in range(q0, e, 504):
            left = np.arange(a, min(e, a + 504)); launches.append((1, len(seq), -(-len(left) // W4) * W4)); o, c = warps(body[left], line[left]); seq += [int(x) for x in left[o]]; total += c
            while len(seq) % W4: seq.append(None)
        v, q0 = t, e
    if dance:                                   # inside a launch: those of one bone, those of two, neighbours with the same bones: a warp's threads do the same, and the matrices are in the cache
        order = np.arange(nv)
        cut = sorted({nv} | {x for k, a, m in launches if not k for x in (a, a + m - RING) if 0 <= x < nv})      # (a later launch overwrites what comes before its end - RING: that has to stay the same vertices)
        for a, b in zip(cut, cut[1:]): q = np.arange(a, b); order[a: b] = q[np.lexsort((q, vb[q, 1], vb[q, 0], vb[q, 2] > 0))]
        new = np.empty(nv, int); new[order] = np.arange(nv); vp, vn, limit, vb, poses, ix = vp[order], vn[order], limit[order], vb[order], poses[:, order], new[ix]
    n2 = len(seq); r0 = -(-n2 // 32) * 32
    # a second record for the pairs with an outline that lie across the model's edge in many views: the large ones with the sharpest bend
    want = [k for k, j in enumerate(seq) if j is not None and pairs[j][2] & 2 and pairs[j][4] > 0]; want = sorted(sorted(want, key=lambda k: -pairs[seq[k]][4])[:MAXR - r0]); two = {k: r0 + i for i, k in enumerate(want)}
    vw = np.zeros((pad, 4), np.uint32); vw[:nv, :3] = vp.astype(np.float32).view(np.uint32); b = np.clip(np.round(vn * 127) + 128, 0, 255).astype(np.uint32); vw[:nv, 3] = b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16 | np.clip(np.ceil((np.minimum(limit, CAP) + MARGIN) * 127), 0, 255).astype(np.uint32) << 24
    vw[nv:] = vw[nv - 1]; qw = np.zeros((n2, 7), np.uint32)      # corners' places in the vertex memory, their places in the texture (- 128 texels: the pixel shader has 16 bits with a sign), what it is
    for k, j in enumerate(seq):
        i, a, f = (np.full(4, ix[-1][0]), np.zeros((4, 2), int), 0) if j is None else (ix[j], np.array(pairs[j][1]), pairs[j][2]); r = 0xC000 + i % RING * 8; a = a - 32768 & 0xFFFF
        qw[k] = [r[0] | r[1] << 16, r[2] | r[3] << 16, *(a[:, 0] | a[:, 1] << 16), f | two.get(k, 0) << 2]
    img = atlas.img.astype(np.uint32); t = ((img[..., 0] >> 3) << 11 | (img[..., 1] >> 2) << 5 | img[..., 2] >> 3); t = np.roll(t, (128, 128), (0, 1)).reshape(32, 8, 32, 8).transpose(0, 2, 1, 3).reshape(1024, 32, 2); tw = (t[..., 0] | t[..., 1] << 16).ravel()
    za, zb = 1 / near, 1 / far; fac = 64000 / (zb - za); f32 = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]; assert near > DIST * .2      # (depth: -32000 at the nearest, 32000 at the farthest)
    # the part of the screen that the model needs in the turn: whole tiles of 64 x 64, from a multiple of 64 pixels in x on (toon.cpp: WX, WY, WCOLS, WROWS)
    turn = np.arange(256) * 2 * np.pi / 256; c, s_ = np.cos(turn)[:, None], np.sin(turn)[:, None]; r = 560 / (vp[:, 2] * c - vp[:, 0] * s_ + DIST); x = 320 + (vp[:, 0] * c + vp[:, 2] * s_) * r; y = 240 - vp[:, 1] * r
    if dance: r = 560 / (poses[..., 2] + DIST); x = 320 + poses[..., 0] * r; y = 240 - poses[..., 1] * r
    print(f'on the screen: x {x.min():.0f} .. {x.max():.0f}, y {y.min():.0f} .. {y.max():.0f}')
    x0, x1, y0, y1 = max(0, x.min() - 4), min(639, x.max() + 4), max(0, y.min() - 4), min(479, y.max() + 4); assert x.min() > 0 and y.min() > 0 and x.max() < 639 and y.max() < 479, "the model does not fit the screen"
    wx = int(x0) // 64; cols = int(x1) // 64 + 1 - wx; rows = -(-(int(y1) + 1 - int(y0)) // 64); wy = min(int(y0), 480 - 64 * rows) if 64 * rows <= 480 else 0; rows = min(rows, 8)
    lw = np.array([(k << 31 | n_ << 16 | a) for k, a, n_ in launches], np.uint32); os.makedirs(out, exist_ok=True); ink = atlas.sw[(.12, .10, .16)]
    SREC = f"#define SREC {os.environ.get('SREC')}\n" * (os.environ.get("SREC", "0") != "0")       # the circuit takes shorter records (src/band_ctl.sv)
    open(f"{out}/toon_data.h", "w").write(f"#define NVERT {pad}\n#define NQUAD {n2}\n#define NREC {r0 + len(two)}\n#define NLAUNCH {len(launches)}\n#define INK_U {int(ink[0] * 256) - 32768}\n#define INK_V {int(ink[1] * 256) - 32768}\n{SREC}#define ZOFF 0x{f32(-32000 - fac * za):08x}\n#define ZFAC 0x{f32(fac):08x}\n#define WX {wx * 64}\n#define WY {wy}\n#define WCOLS {cols}\n#define WROWS {rows}\n")
    p8 = lambda a: np.concatenate([a.ravel(), np.zeros(-a.size % 8, np.uint32)]); more = []
    if os.environ.get("SHADOW") == "1":         # the model's shadow on itself (docs/toon-20k.md): a coarse model of all its triangles, for the map of depths that is drawn from the light in every frame
        lp, lt = coarse(*whole[:2]); lp, lq, ll = light_mesh(lp, lt); reach = (np.abs(whole[0][:, 1]) + np.hypot(whole[0][:, 0], whole[0][:, 2])).max(), np.hypot(whole[0][:, 0], whole[0][:, 2]).max()
        lb = None
        if dance:                               # (the coarse model's vertices are the model's own: their bones)
            own = {}; [own.setdefault(tuple(a), b) for a, b in zip(np.round(whole[0], 4).tolist(), whole[2])]; lb = np.array([own[tuple(a)] for a in np.round(lp, 4).tolist()]); q = whole[3][..., :3]; e = (q[..., 0] * -115 + q[..., 2] * -141) / 182; reach = abs(q[..., 1] - e).max() + .06, abs(q[..., 2] * -115 + q[..., 0] * 141).max() / 182 + .06
        size = min(62.5 / reach[0], 30.5 / reach[1]) / 182; size = int(size * 4096) / 4096; assert len(lp) <= 12284 and len(lq) <= 12284, "the coarse model is too large: CELL"      # (texels of the map a unit times the light's length: it is 128 x 64)
        more = [p8(np.array([(k << 31 | n_ << 16 | a) for k, a, n_ in ll], np.uint32)), p8(lp.astype(np.float32).view(np.uint32) if lb is None else np.concatenate([lp.astype(np.float32).view(np.uint32), word(lb)[:, None]], 1)), p8(np.array([[0xC000C000, 0xC000C000] if q is None else [0xC000C000 + int(q[0]) % RING * 8 + (int(q[1]) % RING << 19), 0xC000C000 + int(q[2]) % RING * 8 + (int(q[3]) % RING << 19)] for q in lq], np.uint32))]
        open(f"{out}/toon_data.h", "a").write(f"#define LNVERT {len(lp)}\n#define LNQUAD {len(lq)}\n#define LNLAUNCH {len(ll)}\n#define LSCALE {round(size * 4096)}\n"); print(f"shadow: {len(lt)} triangles, {len(lp)} vertices, {len(lq)} pairs, {len(ll)} launches; a texel of the map is {1 / size / 182:.3f}")
    if dance: assert dance.words.size <= 0x20000, "too many frames: COUNT"; open(f"{out}/toon_data.h", "a").write(f"#define NBONE {dance.words.shape[1]}\n#define NPOSE {len(dance.words)}\n")
    words = np.concatenate([p8(lw), p8(vw), p8(qw), tw, *([p8(np.append(word(vb), np.repeat(word(vb[-1:]), pad - nv)))] if dance else []), *more, *([p8(dance.words)] if dance else [])]).astype(np.uint32); open(f"{out}/model.blob", "wb").write(words.astype(">u4").tobytes()); Image.fromarray(atlas.img).save(f"{out}/atlas.png")
    print(f'instructions a pair on the turn: {(body * 110 + line * 150).sum() / nq / 32 + 57:.0f} by itself, {total * W4 / nq / 32 + 57:.0f} in warps')
    print(f"{os.path.basename(path)}: {len(tris)} triangles, {nv} vertices, {nq} pairs ({len(pairs) * 2 - len(tris)} of one triangle; {len(two)} of {sum(1 for x in pairs if x[2] & 2 and x[4] > 0)} with a second record), {len(launches)} launches, {len(area)} pictures, {len(colours)} colours; {len(words) * 4} bytes to send; {cols} x {rows} tiles are drawn, from {wx * 64}, {wy}")


if __name__ == "__main__":
    build(os.path.abspath(sys.argv[1]), sys.argv[2])
