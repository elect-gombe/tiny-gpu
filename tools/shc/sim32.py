"""Runs core32.py's assembly: warps of threads, each with 32-bit registers; a branch may split a warp, its threads meet again where the branch says. Not a model of time.
Here: the program is read and a run set up; sim32.cpp runs it."""
import ctypes
import hashlib
import math
import os
import re
import struct
import subprocess

import numpy as np

U, FL = np.uint32, np.float32
HERE = os.path.dirname(os.path.abspath(__file__))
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


class Machine:
    """mem: global memory (words, by byte address); const: the constant memory's words; tri: words; sr(name) -> a number or an array for each thread of all warps"""
    def __init__(self, text, mem, const=(), tri=(), shared=0, frame=0, fp18=False, texel=None, limit=2_000_000, nreg=(64, 64), k138=None, flat=False):
        """k138: a Shader.info: the 138K core's rules: addresses of global memory in 16-bit words (18 bits), CMOV and branches look at bit 0, comparisons of F registers by order(); with fp18 its FPU, bit by bit; addresses from REGION on: what the driver sets up (launch)"""
        self.far = np.zeros(0, U); self.k138 = k138; self.flat = flat; self.window = (0, 0, 0, 0)      # (flat: every address is one of mem, or of far from FAR on: no other memories; window: (lo, hi, base, mask): words lo .. hi - 1 are mem[base | w & mask])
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
        each = {a: np.broadcast_to(np.asarray(b), (n,)) for a, b in sr.items()}
        R = np.zeros((self.nreg[0], n), U); F = np.full((self.nreg[1], n), 0x7FC00000, U); priv = np.zeros((self.frame // 4 + 1, n), U)      # (nothing is 0 at the start; F: no number)
        for k in range(0, n, warp):
            r = np.random.default_rng(k); m = min(warp, n - k); R[:, k: k + m] = r.integers(0, 2 ** 32, (self.nreg[0], m), U); priv[:, k: k + m] = r.integers(0, 2 ** 32, (self.frame // 4 + 1, m), U)
            if self.k138:                                   # (what the core fills before the start)
                R[29:32, k: k + m] = np.array([k // warp & 255, warp | k << 16 & 0xFFFFFFFF, 0], U)[:, None]; R[31, k: k + m] = np.arange(m)
        for kind, x, q in (("R", 2, "px"), ("R", 3, "py"), ("F", 0, "dx"), ("F", 1, "dy")) if self.k138 else ():
            if q in each:
                if kind == "F":
                    F[x] = cut(each[q].astype(FL)).view(U)
                else:
                    R[x] = each[q].astype(np.int64).astype(U)
        names = list(each); values = np.array([each[a].astype(np.float64) for a in names], np.float64).reshape(len(names), n)
        emitted = np.zeros(n, np.uint8); colour = np.zeros(n, U); z = np.zeros(n); alive = np.zeros(n, np.uint8)
        for a in (self.mem, self.far, self.shared, getattr(self, "r1", None)):
            assert a is None or a.dtype == U and a.flags.c_contiguous, "a memory has to be an array of 32-bit words in one piece"
        unit = getattr(self, "unit", None); unit = None if unit is None else np.ascontiguousarray(unit, U)
        failed = []

        def fetch(x, y, t):
            try:
                return int(self.texel(x, y, t)) & 0xFFFFFFFF
            except BaseException as e:                      # (an exception does not pass through C++)
                failed.append(e); return 0
        at = lambda a: None if a is None else a.ctypes.data; size = lambda a: 0 if a is None else a.size; r1 = getattr(self, "r1", None); uni = getattr(self, "uni", None); uni = np.zeros(16, U) if uni is None else uni
        run = Run(code=lines(self.code), n=n, warp=warp, k138=bool(self.k138), fp18=bool(self.fp18), flat=bool(self.flat), R=at(R), F=at(F), priv=at(priv), nr=len(R), nf=len(F), np=len(priv),
                  mem=at(self.mem), far=at(self.far), r1=at(r1), shared=at(self.shared), nmem=size(self.mem), nfar=size(self.far), nr1=size(r1), nshared=size(self.shared), FAR=FAR,
                  cst=at(self.const), tri=at(self.tri), uni=at(uni), unit=at(unit), unit_h=0 if unit is None else unit.shape[0] if unit.ndim == 2 else 1, unit_w=0 if unit is None else unit.shape[-1],
                  texel=TEXEL(fetch) if self.texel else TEXEL(), sr=at(values), names=" ".join(names).encode(), steps=self.steps, ran=self.ran, limit=self.limit, depth=self.depth,
                  emitted=at(emitted), colour=at(colour), z=at(z), alive=at(alive))
        run.lo, run.hi, run.base, run.mask = self.window
        library().sim_run(ctypes.byref(run)); self.steps, self.ran, self.depth = run.steps, run.ran, run.depth
        if failed:
            raise failed[0]
        if run.error:
            raise (AssertionError, RuntimeError, ValueError, IndexError, KeyError)[run.error - 1](run.message.decode())
        self.emitted = [(int(colour[k]), float(z[k]), bool(alive[k])) if emitted[k] else None for k in range(n)]
        return self.emitted


TEXEL = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_int, ctypes.c_int, ctypes.c_int)
P, I, L = ctypes.c_void_p, ctypes.c_int, ctypes.c_int64


class Run(ctypes.Structure):                                # (sim32.cpp's Run: the same fields)
    _fields_ = [("code", ctypes.c_char_p), ("n", I), ("warp", I), ("k138", I), ("fp18", I), ("flat", I), ("R", P), ("F", P), ("priv", P), ("nr", I), ("nf", I), ("np", I),
                ("mem", P), ("far", P), ("r1", P), ("shared", P), ("nmem", L), ("nfar", L), ("nr1", L), ("nshared", L), ("FAR", L), ("cst", P), ("tri", P), ("uni", P), ("unit", P), ("unit_h", I), ("unit_w", I),
                ("texel", TEXEL), ("sr", P), ("names", ctypes.c_char_p), ("steps", L), ("ran", L), ("limit", L), ("depth", I), ("emitted", P), ("colour", P), ("z", P), ("alive", P),
                ("lo", L), ("hi", L), ("base", L), ("mask", L), ("error", I), ("message", ctypes.c_char * 200)]


def lines(code):
    """parse()'s program as sim32.cpp reads it"""
    out = []
    for op, a in code:
        w = [op]
        for x in a:
            if x[0] == "m":
                w.append(f"m {-1 if x[1] is None else x[1]} {x[2]}")
            elif x[0] == "x":
                w.append(f"x {-1 if x[1] is None else x[1]}")
            else:
                w.append(f"{x[0]} {x[1]}")
        out.append(" ".join(w))
    return "\n".join(out).encode()


LIBRARY = []


def library():
    """sim32.cpp, built when it is not yet (as order.py does with order.cpp)"""
    if not LIBRARY:
        src = os.path.join(HERE, "sim32.cpp"); so = os.path.join(HERE, "..", "..", "syn", "build", "shc", "sim32-" + hashlib.sha256(open(src, "rb").read()).hexdigest()[:16] + ".so")
        if not os.path.exists(so):
            os.makedirs(os.path.dirname(so), exist_ok=True); tmp = f"{so}.{os.getpid()}"
            subprocess.run([os.environ.get("CXX", "clang++"), "-O2", "-std=c++17", "-ffp-contract=off", "-shared", "-fPIC", "-o", tmp, src], check=True); os.replace(tmp, so)
        LIBRARY.append(ctypes.CDLL(so)); LIBRARY[0].sim_run.restype = None; LIBRARY[0].sim_run.argtypes = [ctypes.POINTER(Run)]
    return LIBRARY[0]
