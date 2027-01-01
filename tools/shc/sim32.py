"""Runs core32.py's assembly: warps of threads, each with 32-bit registers; a branch may split a warp, its threads meet again where the branch says. Not a model of time."""
import math
import re
import struct

import numpy as np

U, FL = np.uint32, np.float32
FAR = 0x340000                                              # the word where Machine.far is (tb_i32.sv: 0x680000 in 16-bit words)
np.seterr(all="ignore")


def f18(x):
    """what the F registers of today's core keep: 18 bits of a number's 24"""
    b = x.view(U); return ((b + U(31) + (b >> U(6) & U(1))) & U(0xFFFFFFC0)).view(FL)


def cut(x):
    """a move into an F register of the 138K core: the low 6 bits get lost"""
    return (x.view(U) & U(0xFFFFFFC0)).view(FL)


def once(x):
    """an exact (float64) result rounded once to 18 bits, to the nearest, even at a tie"""
    m, e = np.frexp(x); return np.where(np.isfinite(x), np.ldexp(np.rint(m * 2 ** 18), e - 18), x).astype(FL)


RCP = np.array([round(1024 / (1 + (i + .5) / 128)) for i in range(128)], np.int64)


def frcp(x):
    """the 138K core's FRCP, bit by bit (src/frcp.sv: a table and one step of Newton's; up to 4.6 units of the 18 bits off)"""
    b = x.view(U).astype(np.int64); s = b & 0x80000000; e = b >> 23 & 255; f = b >> 6 & 0x1FFFF; m = 1 << 17 | f; r = RCP[f >> 10]
    v = (r << 24) + r * ((1 << 27) - m * r >> 3); g = (v >> 16) + (v >> 15 & 1); o = g >> 18; g >>= o; q = 253 - e + o
    y = np.where(q <= 0, 0, np.where(q >= 255, 0x7F800000, q << 23 | (g & 0x1FFFF) << 6)); y = np.where(e == 0, 0x7F800000, np.where(e == 255, 0, y)) | s
    return np.where((e == 255) & (f != 0), 0x7FC00000, y).astype(U).view(FL)


def flush(x):
    """the 138K core's FPU knows no subnormal numbers"""
    b = x.view(U); return np.where(b & U(0x7F800000), b, b & U(0x80000000)).astype(U).view(FL)


def order(x):
    """what the 138K core compares F registers by: sign and size, nothing special about NaN; -0 is 0"""
    b = x.view(U); m = (b & U(0x7FFFFFFF)).astype(np.int64); return np.where(b >> U(31), -m, m)


def ftoi(x, lo, hi):
    y = np.nan_to_num(np.trunc(x.astype(np.float64)), nan=0.0, posinf=hi, neginf=lo); return np.clip(y, lo, hi).astype(np.int64).astype(U)


I32 = lambda x: x.view(np.int32)
INT = {"ADD": lambda a, b: a + b, "SUB": lambda a, b: a - b, "MUL": lambda a, b: a * b, "MULHU": lambda a, b: (a.astype(np.uint64) * b >> np.uint64(32)).astype(U), "AND": lambda a, b: a & b, "OR": lambda a, b: a | b,
       "MULHS": lambda a, b: (I32(a).astype(np.int64) * I32(b) >> 32).astype(U), "XOR": lambda a, b: a ^ b, "SHL": lambda a, b: a << (b & U(31)), "SHR": lambda a, b: a >> (b & U(31)), "SAR": lambda a, b: (I32(a) >> I32(b & U(31))).view(U),
       "MIN": lambda a, b: np.minimum(I32(a), I32(b)).view(U), "MAX": lambda a, b: np.maximum(I32(a), I32(b)).view(U), "MINU": np.minimum, "MAXU": np.maximum, "MOV": lambda a: a,
       "CMP.eq": lambda a, b: a == b, "CMP.ne": lambda a, b: a != b, "CMP.lt": lambda a, b: I32(a) < I32(b), "CMP.le": lambda a, b: I32(a) <= I32(b), "CMP.ltu": lambda a, b: a < b, "CMP.leu": lambda a, b: a <= b}
FLT = {"FADD": lambda a, b: a + b, "FSUB": lambda a, b: a - b, "FMUL": lambda a, b: a * b, "FMIN": np.fmin, "FMAX": np.fmax, "FABS": np.abs, "FNEG": lambda a: -a, "FRCP": lambda a: a.dtype.type(1) / a, "MOV.F": lambda a: a}
CMPF = {"eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "lt": lambda a, b: a < b, "le": lambda a, b: a <= b, "nlt": lambda a, b: ~(a < b), "nle": lambda a, b: ~(a <= b)}


def tree(x, const, tri=(), word=None):
    """a number that the driver works out for a launch: ("expr", operation, operands ..) of ("c", byte), ("i" or "f", 32 bits); a triangle's setup: ("t", number) too; ("m", byte, offset): the word of the memory at the address in that word of const, plus the offset: word(byte)"""
    if x[0] == "m":
        return int(word(int(const[x[1] // 4]) + x[2]))
    if x[0] != "expr":
        return int(tri[x[1]]) if x[0] == "t" else int(const[x[1] // 4]) if x[0] == "c" else x[1]
    op = x[1]; h = op.split(".")[0]; s = [np.array([tree(y, const, tri, word)], U) for y in x[2:]]; f = [y.view(FL) for y in s]
    r = INT[op](*s) if op in INT else FLT[op](*f) if op in FLT else CMPF[op[5:]](*f) if h == "CMPF" else (I32(s[0]) if h == "ITOF" else s[0]).astype(FL) if h in ("ITOF", "UTOF") else s[0]
    return int((r.view(U) if r.dtype == FL else r.astype(U))[0])


def scaled(info, n, const=()):
    """a triangle's numbers as the shader wants them: the planes in info["scaled"] times a number, plus a number (a driver's setup does that once)"""
    f = lambda x: struct.unpack("<f", struct.pack("<I", int(x)))[0]
    for k, m, a, *w in info.get("scaled", ()):              # (a: a number, or what makes it of the constant memory; w: the summand is times 1 / w, whose plane is 3 .. 5)
        a = f(tree(a, const) if isinstance(a, tuple) else a)
        for j in range(3):
            n[k + j] = struct.unpack("<I", struct.pack("<f", f(n[k + j]) * f(m) + (a * f(n[3 + j]) if w else a if j == 0 else 0)))[0]
    return n


def parse(text):
    lab, code = {}, []
    for l in text.split("\n"):
        l = l.split(";")[0].strip()
        if not l:
            continue
        if l.endswith(":"):
            lab[l[:-1]] = len(code); continue
        op, _, r = l.partition(" "); a = [x.strip() for x in r.split(",")] if r else []; code.append([op, a])
    def opnd(x):
        m = re.fullmatch(r"([RF])(\d+)", x)
        if m:
            return (m[1], int(m[2]))
        if x[0] == "[":
            q = x[1:-1].split(" + "); return ("m", next((int(y[1:]) for y in q if y[0] == "R"), None), next((int(y[1:]) for y in q if y[0] == "#"), 0))
        m = re.fullmatch(r"([ct])\[(\d+)\]", x)
        if m:
            return (m[1], int(m[2]))
        if x[0] == "#":
            if x.endswith("f") and x.startswith("#0x"):
                return ("n", int(x[3:-1], 16))
            if re.fullmatch(r"#-?\d+", x):
                return ("i", int(x[1:]))
            return ("n", struct.unpack("<I", struct.pack("<f", float(x[1:])))[0])
        return ("x", lab[x]) if x in lab else ("x", None) if x == "-" else ("s", x.lstrip("@"))
    return [(op, [opnd(x) for x in a]) for op, a in code]


def uvfix(x, n):
    """TEX.LF: 1.0 is the side of n texels -> 1/256 texels as TEX.L has them, 16ths count (tex_cache_w.sv, uv_fix)"""
    x = np.asarray(x, np.float64); x = np.where(np.isfinite(x), x, 0); r = np.rint(x * (16 * n)); return (np.fmod(r, 16384).astype(np.int64) - 8 & 16383) << 4


def chip(q):
    """byte addresses of the 138K core: in the shared memory (half words from 0x20000 on) or the vertex memory (0x8000 .. 0xFFFF)?"""
    return ((q >> U(23)) & U(1) == 0) & ((q >> U(17) & U(3) == 2) | (q >> U(16) & U(7) == 1))


class Machine:
    """mem: global memory (words, by byte address); const: the constant memory's words; tri: words; sr(name) -> a number or an array for each thread of all warps"""
    def __init__(self, text, mem, const=(), tri=(), shared=0, frame=0, fp18=False, texel=None, limit=2_000_000, nreg=(64, 64), k138=None):
        """k138: a Shader.info: the 138K core's rules: addresses of global memory in 16-bit words (18 bits), CMOV and branches look at bit 0, comparisons of F registers by order(); with fp18 its FPU, bit by bit; addresses from REGION on: what the driver sets up (launch)"""
        self.far = np.zeros(0, U); self.k138 = k138
        self.code = parse(text) if isinstance(text, str) else text; self.mem = mem; self.const = np.zeros(1024, U); self.const[: len(const)] = np.asarray(const, U); self.tri = np.zeros(256, U); self.tri[: len(tri)] = np.asarray(tri, U)
        self.shared, self.frame, self.fp18, self.texel, self.limit, self.nreg = np.zeros(max(shared // 4, 1), U), frame, fp18, texel, limit, nreg; self.steps = 0; self.ran = 0; self.depth = 0

    def launch(self, n, sr):
        """region 1 of the memory (128 KB): the constant memory's copy, the shared memory of each work group, each thread's own; then c[16] .. c[31]"""
        k = self.k138; self.uni = np.zeros(16, U); groups = n // math.prod(k.get("local") or (1,)) + 1; at = {"const": 0, "shared": 1024}; at["private"] = 1024 + groups * (k["shared"] + 3 & ~3) // 4; at["private"] = -(-at["private"] // max(self.frame, 1)) * max(self.frame, 1); self.own = at["private"]; end = at["private"] + n * self.frame // 4; assert end <= 32768, "region 1 is too small"
        self.r1 = np.random.default_rng(n).integers(0, 2 ** 32, 32768, U); self.r1[:1024] = self.const; self.r1[1024: at["private"]] = 0
        for j, (w, *a) in enumerate(k["slots"]):
            self.uni[j] = a[0] if w == "num" else tree((w, *a), self.const, (), self.word) if w in ("expr", "m") else self.const[a[0] // 4] >> int(w == "half") if w in ("c", "half") else int(np.broadcast_to(np.asarray(sr[a[0]]), (n,))[0]) >> int(w == "srhalf") if w in ("sr", "srhalf") else 0x10000 + 2 * at[w]

    def word(self, b):
        """what the driver reads at a byte address when the launch starts"""
        return self.far[(b >> 2) - FAR] if b >> 2 >= FAR else self.mem[b >> 2]

    def run(self, n, sr, warp=4):
        """n threads that share the shared memory and meet at barriers, `warp` together -> what they emitted: [(colour, depth, alive)]"""
        self.emitted = [None] * n; self.shared[:] = 0
        if self.k138:
            self.launch(n, sr)
        W = [Warp(self, k, min(k + warp, n), {a: np.broadcast_to(np.asarray(b), (n,))[k: k + warp] for a, b in sr.items()}) for k in range(0, n, warp)]
        for w in W if self.k138 else ():                    # (what the core fills before the start)
            w.R[29:32] = np.array([w.lo // warp & 255, warp | w.lo << 16 & 0xFFFFFFFF, 0], U)[:, None]; w.R[31] = np.arange(w.n)
            for k, x, q in (("R", 2, "px"), ("R", 3, "py"), ("F", 0, "dx"), ("F", 1, "dy")):
                if q in w.sr:
                    getattr(w, k)[x] = cut(w.sr[q].astype(FL)) if k == "F" else w.sr[q].astype(np.int64).astype(U)
        while any(w.stack for w in W):
            for w in W:
                w.wait = False
            while any(w.stack and not w.wait for w in W):   # (a slice each, so that atomic operations of several warps mix)
                for w in W:
                    for _ in range(7):
                        if w.stack and not w.wait:
                            w.step()
        return self.emitted


class Warp:
    def __init__(self, m, lo, hi, sr):
        self.m, self.lo, self.n, self.sr = m, lo, hi - lo, sr; n = self.n; r = np.random.default_rng(lo)
        self.R = r.integers(0, 2 ** 32, (m.nreg[0], n), U); self.F = np.full((m.nreg[1], n), np.nan, FL)      # (nothing is 0 at the start)
        self.priv = r.integers(0, 2 ** 32, (m.frame // 4 + 1, n), U); self.stack = [[0, None, np.ones(n, bool)]]; self.helper = np.zeros(n, bool); self.wait = False; self.cj = None; self.cw = False; self.lv = []

    def branch(self, h, a, top, pc):
        """BNZ, BZ and JOIN of the 138K core as its circuit does them: am (top[2]) runs up to cj, cw: others wait to do so; a level: [cw, am, cj before, who waits, where]"""
        am = top[2]
        if h == "JOIN":
            if self.cj != pc:
                return
            if self.cw:
                top[2], top[0] = self.lv[-1][3:]; self.cw = False
            else:
                self.cw, top[2], self.cj = self.lv.pop()[:3]; top[0] = pc if self.cj == pc else pc + 1
            return
        y = (self.R[a[0][1]] & U(1) != 0) == (h == "BNZ"); t, n = am & y, am & ~y; l, j = a[1][1], a[2][1]; two = t.any() and n.any(); keep = l != j and pc + 1 != j; more = two and (self.cj != j or keep and self.cw)
        if t.any() and not (two and l == j):
            top[0] = l
        if two:
            if more:
                self.lv.append([self.cw, am, self.cj, None, None]); assert len(self.lv) <= 16, "more than 16 levels"; self.m.depth = max(self.m.depth, len(self.lv))
            if keep:
                self.lv[-1][3:] = [n, pc + 1]
            top[2] = n if l == j else t; self.cj = j; self.cw = keep or self.cw and not more

    def step(self):
        m = self.m; top = self.stack[-1]; pc, meet, on = top
        if pc == meet or not on.any():
            self.stack.pop(); return
        m.steps += 1; m.ran += int(on.sum()); m.depth = max(m.depth, len(self.stack))
        if m.steps > m.limit:
            raise RuntimeError("does not end")
        op, a = m.code[pc]; top[0] = pc + 1; h = op.split(".")[0]
        if m.k138 and h in ("BNZ", "BZ", "JOIN"):
            return self.branch(h, a, top, pc)
        if h in ("BNZ", "BZ"):
            y = self.true(self.R[a[0][1]]) == (h == "BNZ"); t, e = on & y, on & ~y; j = a[2][1]
            if not e.any():
                top[0] = a[1][1]
            elif t.any():
                if meet == j:
                    self.stack.pop()
                else:
                    top[0] = j if j is not None else len(m.code)
                if j is None and meet != j:                 # (they never meet: nothing is left for this entry)
                    self.stack.pop()
                self.stack += [[pc + 1, j, e], [a[1][1], j, t]]
            return
        if h == "VOTE":                                     # is the number (its lower 16 bits, with their sign) negative in all threads of the warp?
            assert on.all(), "a vote while threads are elsewhere"; self.all = bool((self.R[a[0][1]] & U(0x8000) != 0).all()); return
        if h == "BRV":                                      # the same and the branch in one; threads that wait elsewhere have no vote
            if bool(((self.R[a[0][1]] & U(0x8000) != 0) | ~on).all()):
                top[0] = a[1][1]
            return
        if h == "BRALL":
            if self.all:
                top[0] = a[0][1]
            return
        if h == "BR":
            top[0] = a[0][1]; return
        if h == "EXIT":
            assert self.cj is None, "EXIT while threads wait"
            for s in self.stack:
                s[2] = s[2] & ~on
            return
        if h == "BARRIER":
            alive = np.logical_or.reduce([s[2] for s in self.stack])
            assert (on == alive).all(), "a barrier that not all threads reach"
            self.wait = True; return
        if h in ("EMITR", "EMITRZ"):
            assert self.cj is None and not any(m.emitted[self.lo + k] for k in range(self.n)), "EMITR while threads wait, or twice"; top[2] = on & False
            for k in range(self.n):
                z = (int(self.R[a[1][1]][k]) ^ (0x8000 if h[-1] == "Z" else 0)) & 0xFFFF; m.emitted[self.lo + k] = None if z == 0xFFFF else (int(self.R[a[0][1]][k]) & 0xFFFF, z / 65535, True)
            return
        if h == "KILL":
            self.helper |= on; return
        if h == "EMIT":
            c, z = self.get(a[0]), self.get(a[1])
            for k in np.nonzero(on)[0]:
                m.emitted[self.lo + k] = (int(c[k]), float(z[k]), not self.helper[k])
            return
        if h == "ST2":
            x = (a[0][0], a[0][1], a[0][2] ^ 2)             # (the base is a multiple of 8 bytes)
            assert a[1][1] % 2 == 0 and not (self.addr(a[0])[on] - U(a[0][2] * 2 & 0xFFFFFFFF) & 7).any(), "ST2: an odd register or a base that is no multiple of 8 bytes"; assert not chip(self.addr(a[0])[on]).any(), "ST2: not in the SDRAM"; self.memory("ST", "ST", a, on); return self.memory("ST", "ST", [x, (a[1][0], a[1][1] + 1), *a[2:]], on)
        if h in ("ST", "ATOM", "CAS"):
            return self.memory(op, h, a, on)
        d = a[0]
        if op == "LDK":
            k = a[1][1]; r = np.full(self.n, m.tri[k] if k < 16 else m.uni[k - 16] if k < 32 else m.tri[k - 16], U)
        elif op in ("FCVTU", "FCVTS"):
            x = self.R[a[1][1]] & U(0xFFFF); r = (x if op == "FCVTU" else I32(x << U(16)) >> 16).astype(FL)
        elif op == "FCVTI":
            r = np.clip(ftoi(self.F[a[1][1]], -2 ** 31, 2 ** 31 - 1).view(np.int32), -32768, 32767).astype(U) & U(0xFFFF)
        elif op == "FMULI":                                 # FMUL and FCVTI in one
            r = once(FLT["FMUL"](*(flush(self.F[a[k][1]]).astype(np.float64) for k in (1, 2)))) if m.fp18 else self.F[a[1][1]] * self.F[a[2][1]]; r = np.clip(ftoi(flush(r) if m.fp18 else r, -2 ** 31, 2 ** 31 - 1).view(np.int32), -32768, 32767).astype(U) & U(0xFFFF)
        elif h == "SR":
            n = a[1][1]; v = self.helper.astype(U) if n == "helper" else self.sr[n]; r = v.astype(FL) if op == "SR.F" else v.astype(np.int64).astype(U)
        elif h == "LD2":                                    # the word at the address and the other one of the same 8 bytes
            q = self.addr(a[1], a[2][1]); assert d[1] % 2 == 0 and not (q[on] - U(a[1][2] * 2 & 0xFFFFFFFF) & 7).any(), "LD2: an odd register or a base that is no multiple of 8 bytes"; assert not chip(q[on]).any(), "LD2: not in the SDRAM"; op = op.replace("2", ""); v = [np.zeros(self.n, U) for _ in "ab"]
            for k in np.nonzero(on)[0]:
                for j in (0, 1):
                    b, w = self.space("g", (q[k] >> 2) ^ j, k); v[j][k] = b[w]
            self.put((d[0], d[1] + 1), v[1], on); r = v[0]
        elif h == "LD":
            q = self.addr(a[1], a[2][1]); assert not (q[on] & 3).any(), "an address that is no word's"; w = q >> 2; s = a[2][1]; r = np.zeros(self.n, U)
            for k in np.nonzero(on)[0]:
                r[k] = self.space(s, w[k], k)[0][self.space(s, w[k], k)[1]]
        elif h == "LDC":
            r = m.const[(self.addr(a[1]) >> 2) % 1024]
        elif op in ("TEX.L", "TEX.LF"):                                 # m.unit: the raster unit's texture (h x w of 5-6-5); places in 1/256 texel, of which 16ths count
            t = m.unit; u, v = (self.R[a[k][1]].astype(np.int64) & 0xFFFF for k in (1, 2)) if op == "TEX.L" else (uvfix(self.F[a[k][1]], n) for k, n in ((1, t.shape[1]), (2, t.shape[0]))); x, y, fx, fy = u >> 8, v >> 8, u >> 4 & 15, v >> 4 & 15; H, W = t.shape
            q = [(t[(y + j) % H, (x + i) % W].astype(np.int64), (fx if i else 16 - fx) * (fy if j else 16 - fy)) for j in (0, 1) for i in (0, 1)]
            r = sum((sum((c >> k & n) * w for c, w in q) + 128 >> 8) << k for k, n in ((11, 31), (5, 63), (0, 31))).astype(U)
        elif h == "TEX":                                    # m.unit: the raster unit's texture, 256 x 256 texels of 16 bits
            r = m.unit.reshape(-1)[(self.R[a[2][1]] >> U(8) & U(255)) << U(8) | self.R[a[1][1]] >> U(8) & U(255)].astype(U)
        elif h in ("MIN16", "MAX16"):                       # signed, of the lower halves; the upper one: what both have there (the circuit's)
            x, y = (self.R[a[k][1]] for k in (1, 2)); r = (np.minimum if h == "MIN16" else np.maximum)(*(q.astype(np.uint16).view(np.int16) for q in (x, y))).view(np.uint16).astype(U) | x & y & U(0xFFFF0000)
        elif h == "SHADE":                                  # where rt < 0 (16 bits): 1/4 less, 1/4 + 1/8 of green and blue
            x = self.R[a[1][1]]; c = x & U(0xFFFF); r = np.where(self.R[a[2][1]] & U(0x8000), x - ((c >> U(2) & U(0x39E7)) + (c >> U(3) & U(0x00E3))), x)
        elif h == "TEXEL":
            x, y = self.get(a[1]), self.get(a[2]); r = np.array([m.texel(int(I32(x)[k]), int(I32(y)[k]), a[3][1]) if on[k] else 0 for k in range(self.n)], U)
        elif h == "QUAD":
            x = self.get(a[1]); k = np.arange(self.n); r = x[{"left": k & ~1, "right": k | 1, "upper": k & ~2, "lower": k | 2}[a[2][1]]]
        else:
            s = [self.get(x) for x in a[1:] if x[0] != "s"]
            if h == "CMOV":
                on = on & self.true(s[0]); r = s[1]
            elif op in INT:
                r = INT[op](*(x.view(U) for x in s))       # (the 138K core takes F registers here too)
            elif op in FLT:
                f = m.k138 and m.fp18 and op != "MOV.F"; r = frcp(s[0]) if f and op == "FRCP" else flush(once(FLT[op](*(flush(x).astype(np.float64) for x in s)))) if f else FLT[op](*s)
            elif h == "CMPF":
                r = CMPF[op[5:]](*(order(x) if m.k138 else x for x in s))
            elif h in ("FMA", "FMAC", "FMAI") and m.k138:   # rs * C[k] + rt, or + C[k - 1]; C: t[0] .. t[15], c[16] .. c[31]
                k = a[-1][1]; C = lambda k: cut(np.full(self.n, m.tri[k] if k < 16 else m.uni[k - 16] if k < 32 else m.tri[k - 16], U).view(FL)); x, y = self.F[a[1][1]], C(k - 1) if h == "FMAC" else self.F[a[2][1]]; assert h != "FMAC" or k % 16
                g = lambda f, *s: flush(once(f(*(flush(z).astype(np.float64) for z in s)))) if m.fp18 else f(*s)
                r = g(np.add, g(np.multiply, x, C(k)), y); r = np.clip(ftoi(r, -2 ** 31, 2 ** 31 - 1).view(np.int32), -32768, 32767).astype(U) & U(0xFFFF) if h == "FMAI" else r
            elif h == "FMA":                                # (rounds twice, like the core's)
                r = self.rnd(s[0] * s[1]) + s[2]
            elif h in ("ITOF", "UTOF"):
                r = (I32(s[0]) if h == "ITOF" else s[0]).astype(FL)
            elif h == "FTOI":
                r = ftoi(s[0], -2 ** 31, 2 ** 31 - 1)
            elif h == "FTOU":
                r = ftoi(s[0], 0, 2 ** 32 - 1)
            elif h == "FLOOR":
                r = ftoi(np.floor(s[0]), -2 ** 31, 2 ** 31 - 1)
            elif h == "BITS":
                r = s[0].view(FL if op == "BITS.F" else U)
            else:
                raise ValueError(op)
        self.put(d, r, on)

    def rnd(self, x):
        x = x.astype(FL); return f18(x) if self.m.fp18 else x

    def put(self, d, r, on):
        if d[0] == "F":
            r = r if r.dtype == FL else r.astype(U).view(FL); op = self.m.code[self.stack[-1][0] - 1][0]
            r = cut(r) if self.m.k138 and self.m.fp18 and (op in INT or op.split(".")[0] in ("MOV", "CMOV", "BITS", "LD", "LD2", "LDK")) else self.rnd(r); self.F[d[1]][on] = r[on]
        else:
            self.R[d[1]][on] = r.astype(U)[on]

    def get(self, x):
        k, v = x
        if k == "R":
            return self.R[v]
        if k == "F":
            return self.F[v]
        w = v & 0xFFFFFFFF if k in "in" else int(self.m.const[v // 4]) if k == "c" else int(self.m.tri[v]); r = np.full(self.n, w, U)
        return r if k == "i" or self.want == "R" else r.view(FL)

    @property
    def want(self):
        """is a word of the constant memory an integer here? By the instruction"""
        op = self.m.code[self.stack[-1][0] - 1][0]; h = op.split(".")[0]
        return "R" if op in INT or h in ("ITOF", "UTOF") or op in ("CMOV", "BITS.F") else "F"

    def true(self, x):
        return (x & U(1) if self.m.k138 else x) != 0

    def addr(self, x, space=""):
        q = (self.R[x[1]] if x[1] is not None else np.zeros(self.n, U)) + U(x[2] & 0xFFFFFFFF); return (np.where(q & U(0x400000), q & U(0x7FFFFF), q & U(0x3FFFF)) << U(1)).astype(U) if self.m.k138 else q

    def space(self, s, w, k):
        if self.m.k138 and w >= 0x200000:                  # (bit 22 of the address: a place in the whole memory)
            assert 0 <= w - FAR < len(self.m.far), "an address outside the memory"; return self.m.far, w - FAR
        return (self.m.r1, w - 32768) if self.m.k138 and w >= 32768 else (self.m.mem, w) if s == "g" or self.m.k138 else (self.m.shared, w) if s == "s" else (self.priv[:, k], w)

    def memory(self, op, h, a, on):
        i = 0 if h == "ST" else 1; s = a[i + 2][1]; q = self.addr(a[i], s); v = self.get(a[i + 1]); on = on & ~self.helper if s != "p" else on; v = v.view(U); d = None if h == "ST" else self.R[a[0][1]]
        assert not (q[on] & 3).any(), "an address that is no word's"
        for k in np.nonzero(on)[0]:
            b, w = self.space(s, q[k] >> 2, k); x = v[k]; o = b[w]; g = lambda y: int(np.int32(np.uint32(y).view(np.int32)))
            if h == "ST":
                b[w] = x
            elif h == "CAS":
                if o == d[k]:
                    b[w] = x
                d[k] = o
            else:
                y = {"add": lambda: o + x, "and": lambda: o & x, "or": lambda: o | x, "xor": lambda: o ^ x, "min": lambda: o if g(o) < g(x) else x, "max": lambda: o if g(o) > g(x) else x, "umin": lambda: min(o, x), "umax": lambda: max(o, x),
                     "swap": lambda: x}[op[5:]](); b[w] = y; d[k] = o
