"""A motion (.vmd) on a .pmd model's bones: the matrices that move its vertices, frame by frame. Keys with their curves, parents, IK, bones that turn with another one; no physics (hair and skirt move if the motion has keys for them) and no morphs."""
import struct
import numpy as np


def skeleton(path):
    """.pmd -> per vertex (bone, bone, weight of the first), bones [name, parent, place, kind, other], IK chains"""
    d = open(path, "rb").read(); assert d[:3] == b"Pmd"; o = 283; nv, = struct.unpack_from("<I", d, o); o += 4
    vb = np.array([struct.unpack_from("<HHB", d, o + 38 * i + 32) for i in range(nv)]); o += 38 * nv; n, = struct.unpack_from("<I", d, o); o += 4 + 2 * n; n, = struct.unpack_from("<I", d, o); o += 4 + 70 * n
    n, = struct.unpack_from("<H", d, o); o += 2; bones = []
    for _ in range(n):
        p, _, kind, ik = struct.unpack_from("<HHBH", d, o + 20); bones.append([d[o: o + 20].split(b"\0")[0].decode("cp932", "replace"), -1 if p == 0xFFFF else p, np.array(struct.unpack_from("<3f", d, o + 27)), kind, ik]); o += 39
    n, = struct.unpack_from("<H", d, o); o += 2; iks = []
    for _ in range(n):
        b, t, c, it, lim = struct.unpack_from("<HHBHf", d, o); o += 11; iks.append((b, t, it, lim * np.pi, struct.unpack_from(f"<{c}H", d, o))); o += 2 * c
    return vb, bones, iks


def motion(path):
    """.vmd -> {bone: (frames, places, rotations, curves)}"""
    d = open(path, "rb").read(); n, = struct.unpack_from("<I", d, 50); k = {}
    for i in range(n):
        o = 54 + 111 * i; f, *v = struct.unpack_from("<I7f", d, o + 15); k.setdefault(d[o: o + 15].split(b"\0")[0].decode("cp932", "replace"), {})[f] = (v[:3], v[3:], np.frombuffer(d, np.uint8, 16, o + 47).reshape(4, 4).T / 127.)
    return {b: (sorted(q), [q[f] for f in sorted(q)]) for b, q in k.items()}


def curve(c, x):
    """the key's curve (x1, y1, x2, y2) at x"""
    a, b = 0., 1.
    for _ in range(16):
        t = (a + b) / 2; u = 1 - t
        if 3 * u * u * t * c[0] + 3 * u * t * t * c[2] + t ** 3 < x: a = t
        else: b = t
    return 3 * u * u * t * c[1] + 3 * u * t * t * c[3] + t ** 3


def mul(a, b): x, y, z, w = a; p, q, r, s = b; return np.array([w * p + x * s + y * r - z * q, w * q - x * r + y * s + z * p, w * r + x * q - y * p + z * s, w * s - x * p - y * q - z * r])
def slerp(a, b, t):
    c = float(np.dot(a, b)); b = -b if c < 0 else b; c = min(abs(c), 1.)
    if c > .9995: q = a + (b - a) * t; return q / np.linalg.norm(q)
    h = np.arccos(c); return (a * np.sin((1 - t) * h) + b * np.sin(t * h)) / np.sin(h)
def rot(q): x, y, z, w = q; return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
def axis(a, h): return np.append(a * np.sin(h / 2), np.cos(h / 2))


class Pose:
    def __init__(self, pmd, vmd):
        self.vb, self.bones, self.iks = skeleton(pmd); self.keys = motion(vmd); self.last = max(k[0][-1] for k in self.keys.values()); n = len(self.bones); self.order = []; done = set()
        def add(i):
            if i in done or i < 0: return
            done.add(i); add(self.bones[i][1]); self.order.append(i)
        for i in range(n): add(i)
        self.off = [b[2] - (self.bones[b[1]][2] if b[1] >= 0 else 0) for b in self.bones]

    def key(self, name, f):
        if name not in self.keys: return np.zeros(3), np.array([0, 0, 0, 1.])
        fs, k = self.keys[name]; j = int(np.searchsorted(fs, f, "right"))
        if j == 0 or j == len(fs): p, q, _ = k[0 if j == 0 else -1]; return np.array(p), np.array(q)
        (p0, q0, _), (p1, q1, c) = k[j - 1], k[j]; x = (f - fs[j - 1]) / (fs[j] - fs[j - 1]); t = [curve(c[i], x) for i in range(4)]
        return np.array([a + (b - a) * u for a, b, u in zip(p0, p1, t)]), slerp(np.array(q0), np.array(q1), t[3])

    def at(self, f, g=None, t=0.):
        """-> the bones' rotations (n, 3, 3) and places (n, 3) at frame f, or at a mixture of f and g (t: the share of g)"""
        n = len(self.bones); T, Q = zip(*(self.key(b[0], f) for b in self.bones)); Q = list(Q); R = [None] * n; P = [None] * n
        if g is not None:
            U, V = zip(*(self.key(b[0], g) for b in self.bones)); T = [a + (b - a) * t for a, b in zip(T, U)]; Q = [slerp(a, b, t) for a, b in zip(Q, V)]
        def world(i):
            p = self.bones[i][1]; v = self.off[i] + T[i]; r = rot(Q[i]); R[i], P[i] = (r, v) if p < 0 else (R[p] @ r, P[p] + R[p] @ v)
        for i in self.order: world(i)
        for b, t, it, lim, chain in self.iks:
            if self.bones[b][0] not in self.keys or "髪" in self.bones[b][0]: continue      # (hair: swing())
            goal = P[b].copy(); below = [None] * len(chain)
            between = [set() for _ in chain]
            for m, c in enumerate(chain):         # all bones from the target up to the joint
                j = t
                while j != c and j >= 0: between[m].add(j); j = self.bones[j][1]
                below[m] = [j for j in self.order if j == c or j in between[m]]
            for k in range(it):
                for m, c in enumerate(chain):
                    a, e = R[c].T @ (P[t] - P[c]), R[c].T @ (goal - P[c]); la, le = np.linalg.norm(a), np.linalg.norm(e)
                    if la < 1e-6 or le < 1e-6: continue
                    a, e = a / la, e / le; h = np.arccos(np.clip(a @ e, -1, 1))
                    if h < 1e-5: continue
                    h = min(h, lim * (m + 1)); x = np.cross(a, e); l = np.linalg.norm(x)
                    if l < 1e-9: continue
                    x /= l
                    if "ひざ" in self.bones[c][0]:      # a knee bends one way
                        q = axis(np.array([1., 0, 0]), h if k == 0 else h * np.sign(x[0])); q = mul(Q[c], q); g = 2 * np.arctan2(q[0], q[3]); g = (g + np.pi) % (2 * np.pi) - np.pi; Q[c] = axis(np.array([1., 0, 0]), np.clip(abs(g) if k == 0 else g, .002, np.pi)* 1.)
                    else: q = mul(Q[c], axis(x, h)); Q[c] = q / np.linalg.norm(q)
                    for j in below[m]: world(j)
                if np.linalg.norm(P[t] - goal) < 1e-3: break
            for i in self.order: world(i)
        again = False                             # 5: turns as another bone does; 9: by a share of it
        for i, b in enumerate(self.bones):
            if b[3] == 5 and 0 <= b[4] < n: Q[i] = mul(Q[i], Q[b[4]]); again = True
            elif b[3] == 9: Q[i] = slerp(np.array([0, 0, 0, 1.]), Q[b[1]] if b[1] >= 0 else Q[i], b[4] / 100); again = True
        if again:
            for i in self.order: world(i)
        return np.stack(R), np.stack(P)

    def chains(self):
        """strands of hair: bones named 髪 that hang on one another, two at least below the first"""
        hair = [i for i, b in enumerate(self.bones) if "髪" in b[0] and "ＩＫ" not in b[0] and "先" not in b[0]]; out = []
        for i in hair:
            if self.bones[i][1] not in hair:
                c = [i]
                while k := [j for j in hair if self.bones[j][1] == c[-1]]: c.append(k[0])
                if len(c) > 2: out.append(c)
        return out

    def swing(self, frames, stiff=.02, damp=.06, gravity=.012, sub=4):
        """the strands as points with weight, held at their length, pulled a little to where the pose has them, kept out of the body: [(R, P)] of a motion that goes round, changed in place. (model's lengths a step; a model is about 20 high)"""
        name = {b[0]: i for i, b in enumerate(self.bones)}; body = [(name[a], name[b], r) for a, b, r in (("上半身", "首", 1.15), ("下半身", "上半身", 1.25), ("右足", "右ひざ", .95), ("左足", "左ひざ", .95), ("右ひざ", "右足首", .7), ("左ひざ", "左足首", .7)) if a in name and b in name]
        rest = [b[2] for b in self.bones]
        for c in self.chains():
            x = frames[0][1][c].copy(); old = x.copy(); L = [np.linalg.norm(rest[b] - rest[a]) for a, b in zip(c, c[1:])]; n = len(frames)
            for step in range(2 * n * sub):       # (twice round: the second time it starts as it ended)
                k = -(-(step + 1) // sub); u = (step % sub + 1) / sub; P0, P1 = frames[(k - 1) % n][1], frames[k % n][1]
                want = P0[c] * (1 - u) + P1[c] * u; v = (x - old) * (1 - damp); old = x.copy(); x = x + v + (want - x) * stiff / (1 + np.arange(len(c)))[:, None]; x[:, 1] -= gravity; x[0] = want[0]
                for a, b, r in body:
                    p = P0[a] * (1 - u) + P1[a] * u; d = P0[b] * (1 - u) + P1[b] * u - p; h = np.clip((x - p) @ d / (d @ d + 1e-9), 0, 1)[:, None]; w = x - (p + d * h); l = np.linalg.norm(w, axis=1); e = (l < r) & (l > 1e-6); e[:1] = False; x[e] += w[e] * (r / l[e] - 1)[:, None]
                for i, l in enumerate(L): d = x[i + 1] - x[i]; x[i + 1] = x[i] + d * (l / (np.linalg.norm(d) + 1e-9))
                if u == 1 and step >= n * sub:
                    R, P = frames[k % n][2], frames[k % n][3]
                    for i, b in enumerate(c):     # each turns the shortest way from where the pose has the next one
                        if i + 1 < len(c):
                            a = R[c[i - 1]] @ (rest[c[i + 1]] - rest[b]) if i else frames[k % n][0][b] @ (rest[c[i + 1]] - rest[b]); a = a / np.linalg.norm(a); e = x[i + 1] - x[i]; e = e / np.linalg.norm(e); v_ = np.cross(a, e); K = np.array([[0, -v_[2], v_[1]], [v_[2], 0, -v_[0]], [-v_[1], v_[0], 0]])
                            R[b] = (np.eye(3) + K + K @ K / (1 + max(a @ e, -.99))) @ (R[c[i - 1]] if i else frames[k % n][0][b])
                        else: R[b] = R[c[i - 1]]
                        P[b] = x[i]


POSE = None
def start(pmd, vmd):
    global POSE; POSE = Pose(pmd, vmd)
def one(a): return POSE.at(*a)
def quat(m):
    """rotation matrices -> quaternions x y z w"""
    t = [m[0, 0] - m[1, 1] - m[2, 2], m[1, 1] - m[0, 0] - m[2, 2], m[2, 2] - m[0, 0] - m[1, 1], m[0, 0] + m[1, 1] + m[2, 2]]; i = int(np.argmax(t)); a = np.array([[1 + t[0], m[0, 1] + m[1, 0], m[0, 2] + m[2, 0], m[2, 1] - m[1, 2]], [0, 1 + t[1], m[1, 2] + m[2, 1], m[0, 2] - m[2, 0]], [0, 0, 1 + t[2], m[1, 0] - m[0, 1]], [0, 0, 0, 1 + t[3]]])
    a = np.triu(a) + np.triu(a, 1).T; return a[i] / np.linalg.norm(a[i])


def loop(pmd, vmd, first, count, mix=20):
    """count frames of the motion from first on that go round: the last ones go over into those before the first -> (R, P) for each, with the hair; the skeleton"""
    import multiprocessing
    jobs = [(first + k, first + k - count, (k - (count - mix)) / mix) if k >= count - mix else (first + k,) for k in range(count)]; assert first >= mix
    with multiprocessing.get_context("spawn").Pool(4, start, (pmd, vmd)) as pool: got = pool.map(one, jobs, 4)
    start(pmd, vmd); frames = [(R, P, R.copy(), P.copy()) for R, P in got]; POSE.swing(frames); return [(R, P) for _, _, R, P in frames], POSE


def bake(frames, pose, used, middle, scale):
    """what moves the vertices of a model that toonmesh.py has put to its middle and made larger -> words for toon.cpp (count, bones, 4): quaternion (1 / 16384) and place (1 / 2048) of each used bone; the same as matrices"""
    rest = np.stack([b[2] for b in pose.bones]); h = np.zeros((len(frames), len(used), 8), np.int16)
    for k, (R, P) in enumerate(frames):
        for j, i in enumerate(used): t = (P[i] - R[i] @ rest[i] + R[i] @ middle - middle) * scale; assert abs(t).max() < 15.9; h[k, j, :4] = np.round(quat(R[i]) * 16384).clip(-32767, 32767); h[k, j, 4:7] = np.round(t * 2048)
    x, y, z, w = np.moveaxis(h[..., :4] / 16384., 2, 0); m = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), h[..., 4] / 2048., 2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x), h[..., 5] / 2048.,
        2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y), h[..., 6] / 2048.], 2).reshape(len(frames), len(used), 3, 4)
    u = h.astype(np.uint16).astype(np.uint32); return u[..., ::2] | u[..., 1::2] << 16, m
