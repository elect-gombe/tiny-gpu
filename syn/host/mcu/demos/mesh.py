#!/usr/bin/env python3
"""A PMD (MikuMikuDance) model -> what model.c draws: quads (two triangles each), vertices, a 256 x 256 texture atlas. The model is not part of this repository.
  mesh.py MODEL.pmd OUT      -> OUT/model_data.h (the sizes), OUT/model.blob (what the PC sends to the program)"""
import os, struct, sys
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


def build(path, out):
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
        edges = {}
        for t, (a, b, c) in enumerate(tris):
            for e in ((a, b), (b, c), (c, a)):
                edges.setdefault(e, []).append(t)
        used = [False] * len(tris)
        double = alpha < 1                      # (PMD: a see-through material is drawn from both sides)
        for t, tri in enumerate(tris):
            if used[t]:
                continue
            used[t] = True; q = (*tri, tri[0])
            for r in range(3):                  # a neighbour across the edge v2 -> v0: the quad (v0, v1, v2, v3)
                v0, v1, v2 = tri[r], tri[(r + 1) % 3], tri[(r + 2) % 3]
                u = next((u for u in edges.get((v0, v2), []) if not used[u]), None)
                if u is not None:
                    used[u] = True; v3 = next(x for x in tris[u] if x not in (v0, v2)); q = (v0, v1, v2, v3)
                    break
            quads.append((*q, double))
    nv, nq = len(verts), len(quads); assert nv <= 0x8000 and nq <= 12288, (nv, nq)
    p = np.array([x[:3] for x in verts]); lo, hi = p.min(0), p.max(0)
    p = (p - (lo + hi) / 2) * (1600.0 / (hi[1] - lo[1]))             # (units of 1/256: 6.25 high, the middle at 0)
    pad = lambda a: np.concatenate([a, np.zeros((-len(a)) % 8, np.uint32)]).astype(np.uint32)
    vw = np.zeros((nv, 4), np.uint32); vw[:, :3] = p.astype(np.float32).view(np.uint32); vw[:, 3] = [x[3] | x[4] << 16 for x in verts]
    qw = np.array([(a | b << 16 | int(dbl) << 15, c | d << 16) for a, b, c, d, dbl in quads], np.uint32)
    # the pixel shader hands the texture cache signed 16-bit places (FMAI saturates): a vertex says u - 128 texels, and since places wrap, the picture is moved by 128 to match
    a = np.roll(rgb565(atlas), (128, 128), (0, 1))  # as the texture cache reads it: tiles of 8 x 8, 32 words, a word two texels
    tw = a.reshape(32, 8, 32, 8).transpose(0, 2, 1, 3).reshape(1024, 32, 2, ).astype(np.uint32)
    tw = (tw[..., 0] | tw[..., 1] << 16).ravel()
    os.makedirs(out, exist_ok=True)
    open(f"{out}/model_data.h", "w").write(f"#define NVERT {nv}\n#define NQUAD {nq}\n")
    words = np.concatenate([pad(vw.ravel()), pad(qw.ravel()), tw])
    open(f"{out}/model.blob", "wb").write(words.astype(">u4").tobytes())
    print(f"{os.path.basename(path)}: {nv} vertices, {nq} quads ({sum(2 if q[3] != q[0] else 1 for q in quads)} triangles), {len(cell)} pictures, {len(swatch)} colours; {len(words) * 4} bytes to send")


if __name__ == "__main__":
    build(os.path.abspath(sys.argv[1]), sys.argv[2])
