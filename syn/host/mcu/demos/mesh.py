#!/usr/bin/env python3
"""A PMD (MikuMikuDance) model, or an ASCII PLY mesh (cut down to TRIS triangles, 48000 unless said) -> what model.cpp draws: quads (two triangles each), vertices, a 256 x 256 texture atlas. The model is not part of this repository.
  mesh.py MODEL.pmd|MESH.ply OUT      -> OUT/model_data.h (the sizes), OUT/model.blob (what the PC sends to the program)"""
import heapq, os, struct, sys
import numpy as np
from PIL import Image
CELLS = 4; CELL = 256 // CELLS                  # the atlas: CELLS x CELLS pictures


def pmd(path):
    d = open(path, "rb").read(); assert d[:3] == b"Pmd", "not a PMD file"; o = 3 + 4 + 20 + 256
    nv = struct.unpack_from("<I", d, o)[0]; o += 4
    v = [struct.unpack_from("<8f", d, o + 38 * i) for i in range(nv)]; o += 38 * nv
    ni = struct.unpack_from("<I", d, o)[0]; o += 4
    idx = struct.unpack_from(f"<{ni}H", d, o); o += 2 * ni
    nm = struct.unpack_from("<I", d, o)[0]; o += 4
    mats = []
    for _ in range(nm):
        r = struct.unpack_from("<3ffffff3fBBI20s", d, o); o += 70
        diffuse, alpha, n, tex = r[:3], r[3], r[13], r[14].split(b"\0")[0].decode("cp932", "replace")
        tex = [t for t in tex.split("*") if t and not t.lower().endswith((".sph", ".spa"))]
        mats.append((diffuse, alpha, n, tex[0] if tex else None))
    return np.array(v), idx, mats


def rgb565(a):                                  # (h, w, 3) bytes -> 16 bits
    a = a.astype(np.uint32); return ((a[..., 0] >> 3) << 11 | (a[..., 1] >> 2) << 5 | a[..., 2] >> 3).astype(np.uint16)


def pair(tris, double=False):
    """triangles -> quads (v0, v1, v2, v3, seen from both sides): two neighbours as (v0, v1, v2) and (v0, v2, v3); a triangle left alone ends with v0 again"""
    edges, quads, used = {}, [], [False] * len(tris)
    for t, (a, b, c) in enumerate(tris):
        for e in ((a, b), (b, c), (c, a)):
            edges.setdefault(e, []).append(t)
    for t, tri in enumerate(tris):
        if used[t]:
            continue
        used[t] = True; q = (*tri, tri[0])
        for r in range(3):                      # a neighbour across the edge v2 -> v0
            v0, v1, v2 = tri[r], tri[(r + 1) % 3], tri[(r + 2) % 3]
            u = next((u for u in edges.get((v0, v2), []) if not used[u]), None)
            if u is not None:
                used[u] = True; v3 = next(x for x in tris[u] if x not in (v0, v2)); q = (v0, v1, v2, v3)
                break
        quads.append((*q, double))
    return quads


def pmd_mesh(path):
    """a PMD model: points, each vertex's fourth word, quads, the atlas, what it holds"""
    v, idx, mats = pmd(path); here = os.path.dirname(path)
    atlas = np.zeros((256, 256, 3), np.uint8); cell = {}; swatch = {}
    verts, key, quads = [], {}, []
    def place(i, m):                            # vertex i as material m sees it: place, texel in the atlas (1/256)
        diffuse, alpha, _, tex = mats[m]; k = (i, tex if tex else ("colour", diffuse))
        if k not in key:
            if tex:
                if tex not in cell:
                    c = len(cell) + 1; assert c < CELLS * CELLS, "too many pictures"; cell[tex] = c
                    im = Image.open(os.path.join(here, tex)).convert("RGB").resize((CELL, CELL), Image.LANCZOS)
                    atlas[c // CELLS * CELL:][:CELL, c % CELLS * CELL:][:, :CELL] = np.array(im)
                c = cell[tex]; uv = v[i][6:8]; uv = np.where((uv < 0) | (uv > 1), uv % 1.0, uv)
                tu, tv = c % CELLS * CELL + .5 + uv[0] * (CELL - 1), c // CELLS * CELL + .5 + uv[1] * (CELL - 1)
            else:                               # (cell 0: 8 x 8 squares of one colour each)
                if diffuse not in swatch:
                    s = len(swatch); assert s < 64, "too many colours"; swatch[diffuse] = s
                    atlas[s // 8 * 8:][:8, s % 8 * 8:][:, :8] = np.clip(np.array(diffuse) * 255, 0, 255)
                s = swatch[diffuse]; tu, tv = s % 8 * 8 + 4.0, s // 8 * 8 + 4.0
            key[k] = len(verts); verts.append((v[i][0], v[i][1], v[i][2], min(int(tu * 256), 65535), min(int(tv * 256), 65535)))
        return key[k]

    first = 0
    for m, (diffuse, alpha, n, tex) in enumerate(mats):
        if alpha < .5:                          # (no blending here: what is nearly see-through is left out)
            first += n; continue
        tris = [tuple(place(i, m) for i in idx[first + 3 * t: first + 3 * t + 3]) for t in range(n // 3)]; first += n
        tris = [t for t in tris if len(set(t)) == 3]
        quads += pair(tris, alpha < 1)      # (PMD: a see-through material is drawn from both sides)
    p = np.array([x[:3] for x in verts]); lo, hi = p.min(0), p.max(0)
    p = (p - (lo + hi) / 2) * (1600.0 / (hi[1] - lo[1]))             # (units of 1/256: 6.25 high, the middle at 0)
    last = [x[3] | x[4] << 16 for x in verts]                        # the vertex's fourth word: its place in the texture
    return p, last, quads, atlas, f"{len(cell)} pictures, {len(swatch)} colours"


def ply(path):
    """an ASCII PLY file of triangles (as the Stanford models are) -> points, triangles"""
    f = open(path); nv = nf = 0
    for l in f:
        if l.startswith("element vertex"):
            nv = int(l.split()[2])
        if l.startswith("element face"):
            nf = int(l.split()[2])
        if l.strip() == "end_header":
            break
    p = np.array([f.readline().split()[:3] for _ in range(nv)], float)
    t = np.array([f.readline().split()[1:4] for _ in range(nf)], int)
    return p, t


def decimate(p, tris, want):
    """fewer triangles: edges are collapsed, the one that changes the surface least first (the quadric error of Garland and Heckbert); none that turns a triangle over"""
    p = p.copy(); tris = [list(map(int, t)) for t in tris]
    Q = np.zeros((len(p), 4, 4)); faces = [set() for _ in p]
    for i, t in enumerate(tris):
        a, b, c = p[t]; n = np.cross(b - a, c - a); l = np.linalg.norm(n)
        if l:
            h = np.append(n / l, -np.dot(n / l, a))
            Q[t] += np.outer(h, h) * l
        for v in t:
            faces[v].add(i)
    version = [0] * len(p); alive = len(tris); heap = []

    def push(a, b):
        q = Q[a] + Q[b]; best = None
        for x in ((p[a] + p[b]) / 2, p[a], p[b]):
            h = np.append(x, 1.0); e = h @ q @ h
            if best is None or e < best[0]:
                best = (e, x)
        heapq.heappush(heap, (best[0], a, b, version[a], version[b], tuple(best[1])))
    for a, b in {tuple(sorted((t[i], t[(i + 1) % 3]))) for t in tris for i in range(3)}:
        push(a, b)
    while alive > want and heap:
        _, a, b, va, vb, x = heapq.heappop(heap)
        if version[a] != va or version[b] != vb:
            continue
        x = np.array(x); both = faces[a] & faces[b]
        near = lambda v: {u for i in faces[v] for u in tris[i]} - {v}
        if len(near(a) & near(b)) != len(both):              # (the surface would fold onto itself)
            continue
        turned = False
        for i in (faces[a] | faces[b]) - both:
            old = p[tris[i]]; new = np.array([x if v in (a, b) else p[v] for v in tris[i]])
            n0 = np.cross(old[1] - old[0], old[2] - old[0]); n1 = np.cross(new[1] - new[0], new[2] - new[0])
            if np.dot(n0, n1) <= 0:
                turned = True
                break
        if turned:
            continue
        for i in both:
            for v in tris[i]:
                faces[v].discard(i)
            tris[i] = None; alive -= 1
        for i in faces[b]:
            tris[i] = [a if v == b else v for v in tris[i]]; faces[a].add(i)
        faces[b] = set(); p[a] = x; Q[a] = Q[a] + Q[b]; version[a] += 1; version[b] += 1
        for u in near(a):
            push(a, u)
    left = [t for t in tris if t]
    used = sorted({v for t in left for v in t}); new = {v: i for i, v in enumerate(used)}
    return p[used], np.array([[new[v] for v in t] for t in left])


def ball():
    """the picture for a model without one: a lit ball of jade, by the direction a surface faces (nx: -1 .. 1 is 120 texels from the middle)"""
    y, x = np.mgrid[0: 256, 0: 256]; nx, ny = (x - 127.5) / 120, (127.5 - y) / 120
    r = np.maximum(np.hypot(nx, ny), 1.0); nx, ny = nx / r, ny / r; nz = np.sqrt(np.maximum(1 - nx * nx - ny * ny, 0))
    dif = np.maximum(-.52 * nx + .64 * ny + .57 * nz, 0); high = np.maximum(-.32 * nx + .39 * ny + .86 * nz, 0) ** 32; rim = (1 - nz) ** 3
    c = np.array([14, 28, 26]) + np.outer(dif, [60, 180, 120]).reshape(256, 256, 3) + np.outer(high, [255, 255, 240]).reshape(256, 256, 3) + np.outer(rim, [40, 90, 140]).reshape(256, 256, 3)
    return np.clip(c, 0, 255).astype(np.uint8)


def ply_mesh(path):
    want = int(os.environ.get("TRIS", 48000))
    p, tris = ply(path)
    if len(tris) > want:
        p, tris = decimate(p, tris, want)
    n = np.zeros_like(p)
    face = np.cross(p[tris[:, 1]] - p[tris[:, 0]], p[tris[:, 2]] - p[tris[:, 0]])     # (outwards: counter-clockwise from outside)
    for k in range(3):
        np.add.at(n, tris[:, k], face)
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    p, n = p * [1, 1, -1], n * [1, 1, -1]           # the file's z comes towards the eye, the demos' goes away
    lo, hi = p.min(0), p.max(0)
    p = (p - (lo + hi) / 2) * (1900.0 / max(hi[0] - lo[0], hi[1] - lo[1]))
    b = np.clip(np.round(n * 127) + 128, 1, 255).astype(np.uint32)
    last = b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16       # the fourth word: the normal, a byte each
    return p, last, pair([(int(a), int(c), int(b)) for a, b, c in tris]), ball(), "normals"      # (the demos' front faces go round the other way)


def knot_mesh(nu=80, nv=32):
    """a (2, 3) torus knot with a texture laid along and around it (nu x nv quads: 5120 triangles), made here: no file"""
    t = np.linspace(0, 2 * np.pi, nu + 1); a = np.linspace(0, 2 * np.pi, nv + 1)
    curve = lambda t: np.stack([(2 + np.cos(3 * t)) * np.cos(2 * t), (2 + np.cos(3 * t)) * np.sin(2 * t), 1.25 * np.sin(3 * t)], -1)
    c = curve(t); d = curve(t + 1e-4) - curve(t - 1e-4); d /= np.linalg.norm(d, axis=1)[:, None]
    b = np.cross(d, c); b /= np.linalg.norm(b, axis=1)[:, None]; n = np.cross(b, d)
    p = c[:, None] + .55 * (np.cos(a)[None, :, None] * n[:, None] + np.sin(a)[None, :, None] * b[:, None])
    p = p.reshape(-1, 3) * [1, 1, -1]; lo, hi = p.min(0), p.max(0)
    p = (p - (lo + hi) / 2) * (1600.0 / max(hi[0] - lo[0], hi[1] - lo[1]))
    u, v = np.meshgrid(np.arange(nu + 1) / nu, np.arange(nv + 1) / nv, indexing="ij")          # (the seam's vertices twice: u, v from 0 to 1)
    last = ((.5 + u * 255) * 256).astype(np.uint32) | ((.5 + v * 255) * 256).astype(np.uint32) << 16
    at = lambda i, j: i * (nv + 1) + j
    quads = [(at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1), False) for i in range(nu) for j in range(nv)]
    y, x = np.mgrid[0: 256, 0: 256]; i, j = x // 8, y // 32                    # 32 tiles along, 8 around
    hue = np.array([[230, 80, 60], [240, 180, 50], [70, 170, 90], [50, 130, 210]])[(i // 2 + j) % 4]
    img = np.where(((i + j) % 2 == 0)[..., None], hue, 235)
    img = np.where(((x % 8 == 0) | (y % 32 == 0))[..., None], 40, img)
    return p, last.ravel(), quads, img.astype(np.uint8), "texture along and around"


def obj_mesh(path):
    """a Wavefront OBJ file with places in a texture (triangles or quads); the picture: NAME_texture.png beside it, NAME being the file's name up to the first _"""
    pos, uv, faces = [], [], []
    for l in open(path):
        w = l.split()
        if not w:
            continue
        if w[0] == "v":
            pos.append([float(x) for x in w[1:4]])
        elif w[0] == "vt":
            uv.append([float(x) for x in w[1:3]])
        elif w[0] == "f":
            faces.append([tuple(int(x) - 1 for x in c.split("/")[:2]) for c in w[1:]])
    key, verts, quads, tris = {}, [], [], []
    for f in faces:
        q = []
        for c in f:                             # (a vertex: a place and a place in the texture)
            if c not in key:
                key[c] = len(verts); verts.append(c)
            q.append(key[c])
        q.reverse()                             # (the demos' front faces go round the other way than OBJ's)
        if len(q) == 4:
            quads.append((*q, False))
        else:
            tris += [(q[0], q[i], q[i + 1]) for i in range(1, len(q) - 1)]
    quads += pair(tris)
    p = np.array([pos[v] for v, _ in verts]) * [-1, 1, 1]; lo, hi = p.min(0), p.max(0)     # (z turned as the demos have it, then half a turn: the face first)
    p = (p - (lo + hi) / 2) * (1400.0 / (hi - lo).max())
    t = np.array([uv[t] for _, t in verts]); t[:, 1] = 1 - t[:, 1]     # (OBJ: v from the bottom)
    texel = ((.5 + np.clip(t, 0, 1) * 255) * 256).astype(np.uint32)
    name = os.path.basename(path).split("_")[0].split(".")[0]
    atlas = np.array(Image.open(os.path.join(os.path.dirname(path), name + "_texture.png")).convert("RGB").resize((256, 256), Image.LANCZOS))
    return p, texel[:, 0] | texel[:, 1] << 16, quads, atlas, "a texture"


def build(path, out):
    if os.path.basename(path) == "knot":
        p, last, quads, atlas, what = knot_mesh()
    else:
        read = {".ply": ply_mesh, ".obj": obj_mesh}.get(os.path.splitext(path)[1].lower(), pmd_mesh)
        p, last, quads, atlas, what = read(path)
    nv, nq = len(p), len(quads); assert nv <= 24576 and nq <= 28000, (nv, nq)         # (the memory's layout, model.cpp)
    pad = lambda a: np.concatenate([a, np.zeros((-len(a)) % 8, np.uint32)]).astype(np.uint32)
    vw = np.zeros((nv, 4), np.uint32); vw[:, :3] = p.astype(np.float32).view(np.uint32); vw[:, 3] = last
    qw = np.array([(a | b << 16 | int(dbl) << 15, c | d << 16) for a, b, c, d, dbl in quads], np.uint32)
    # the pixel shader hands the texture cache signed 16-bit places (FMAI saturates): a vertex says u - 128 texels, and since places wrap, the picture is moved by 128 to match
    a = np.roll(rgb565(atlas), (128, 128), (0, 1))  # as the texture cache reads it: tiles of 8 x 8, 32 words, a word two texels
    tw = a.reshape(32, 8, 32, 8).transpose(0, 2, 1, 3).reshape(1024, 32, 2, ).astype(np.uint32)
    tw = (tw[..., 0] | tw[..., 1] << 16).ravel()
    os.makedirs(out, exist_ok=True)
    open(f"{out}/model_data.h", "w").write(f"#define NVERT {nv}\n#define NQUAD {nq}\n")
    words = np.concatenate([pad(vw.ravel()), pad(qw.ravel()), tw])
    open(f"{out}/model.blob", "wb").write(words.astype(">u4").tobytes())
    print(f"{os.path.basename(path)}: {nv} vertices, {nq} quads ({sum(2 if q[3] != q[0] else 1 for q in quads)} triangles), {what}; {len(words) * 4} bytes to send")


if __name__ == "__main__":
    build(os.path.abspath(sys.argv[1]), sys.argv[2])
