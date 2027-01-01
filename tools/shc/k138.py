"""The 138K core's own form of core32.py's instructions: what it does not have is split up (legal), and what its first stage has becomes 64-bit words (encode, decode).

  [63:32] number   [31:28] 6   [27:23] rd   [22:18] rs   [17:13] rt   [12] the number instead of rt   [11:7] operation   [6] rs, [5] rt, [4] rd is an F register   [3:0] wait number (sim/sbann.py)
> The words follow what the session that builds the circuit wrote on 2026-12-25; not checked against a circuit yet."""
import collections
import math
import os
import re
import struct

import bits
from spirv import Err

OP = {n: k for k, n in enumerate("ADD SUB AND OR XOR SHL SHR MUL MULHU CMP.eq CMP.lt CMP.ltu CMOV MOV CMPF.eq CMPF.lt CMPF.le LD ST LDK BNZ BZ JOIN".split())}
NAME = {k: n for n, k in OP.items()}
FP = {"FADD": 0xA0001000, "FSUB": 0xB0001000, "FMUL": 0xC0001000, "FRCP": 0xE0001C00, "FCVTU": 0xE0001200, "FCVTS": 0xE0001000, "FCVTI": 0xE0001400, "FMULI": 0xC0001020}      # (the words that the core has had: .32)
FMA = {"FMA": 0xC0001800, "FMAC": 0xC0001840, "FMAI": 0xC0001820}      # rd = rs * C[k] + rt; rs * C[k] + C[k - 1]; the first as a 16-bit integer. C: t[0] .. t[15], c[16] .. c[31]; 32 .. 47: t[16] .. t[31], in a core that has them (info["tri"], its number of t: 28)
NOMULHU = os.environ.get("LEAN") == "1"                       # the core has no IMULHU (core_pipe_wide DSP1): made of products of 16-bit halves
NREG = (29, 32)                                             # R29: block, R30: threads of a warp, R31: thread
FMULI = os.environ.get("FMULI") == "1"                       # the core has FMULI: FMUL whose result is cut to a 16-bit integer, as FMAI's is
BITS = os.environ.get("BITS", "1") == "1"                    # bits.py
SKIP = os.environ.get("SKIPDARK", "1") == "1"               # unneeded()
SWAP = ("ADD", "AND", "OR", "XOR", "MUL", "MULHU", "CMP.eq", "CMPF.eq", "FADD", "FMUL")
S31 = 0x80000000
u32 = lambda x: x & 0xFFFFFFFF
s32 = lambda x: x - (1 << 32) if x >> 31 else x


REGION = 0x10000                                            # region 1 of the memory (16-bit words): the copy of the constant memory, shared memory, the threads' own
SPACE = "gsp"


def derive(sel, M, V, info):
    """words of the constant memory whose place is the same for a whole triangle (an array indexed by a flat input): more numbers of the triangle, which its setup looks up -> how many there are now
    info["derived"]: [(number, its byte in the constant memory: ("expr", ..) of ("t", number), ("c", byte), ("i", n))]; info["scaled"]: planes that the setup multiplies (scaled())"""
    total = max([v["tri"] + (1 if v["kind"] in ("flat", "draw") else 3) for v in info.get("varyings", ())] or [0]); defs = singles(sel, V); found = {}
    def tree(x, n=0):
        if not isinstance(x, V):
            return x[:2] if x[0] in "cit" else None
        m = defs.get(x)
        if m is None or n > 8 or m.op not in PURE | {"MOV"} or m.op in ("BITS", "FRCP") or m.op[0] == "F":
            return None
        s = [tree(y, n + 1) for y in m.s]; return None if None in s else s[0] if m.op == "MOV" else ("expr", m.op, *s)
    l = [(m, tree(m.s[0])) for _, l in sel.code for m in l if m.op in ("LDC", "LDC.F") and m.s]; l = [(m, ("expr", "ADD", t, ("i", u32(m.q[0])))) for m, t in l if t and "'t'" in repr(t)]
    if total <= 12 < total + len({t for _, t in l}):
        l = []
    for m, t in l:
        k = found.setdefault(t, total + len(found)); m.op, m.s, m.q = "MOV.F" if m.d.k == "F" else "MOV", [("t", k, m.d.k)], None
    info["derived"] = [(k, t) for t, k in found.items()]; return total + len(found)


def reserved(sel, V):
    """the slots that a program cannot do without"""
    more = {("private",)}
    for _, l in sel.code:
        for m in l:
            if m.op.startswith("LDC") or any(not isinstance(x, V) and x[0] == "c" for x in m.s):
                more.add(("const",))
            if m.op == "SR" and m.q in ("wgx", "wgy", "wgz", "vertex", "instance", "vout"):
                more.add(("sr", m.q)); more |= {("srhalf", "vout")} if m.q == "vout" else set()
            if isinstance(m.q, tuple) and m.q[1] == "s":
                more.add(("shared",))
    return more


class Launch:
    """what a launch gives the program: slots (c[16] .. c[31]), registers that are filled at the start, the threads' own memory"""
    def __init__(self, sel, M, V, info):
        self.sel, self.M, self.V, self.info = sel, M, V, info; self.slots = []; self.pins = {}; self.entry = []; self.made = {}; self.quad = None; take = info.pop("take"); more = reserved(sel, V)
        self.fixed = {k[1] for k in take if k[0] == "c"}; self.spare = info.get("spare", 0); self.most = 16 + info.get("extra", 0) - self.spare; self.room = self.most - len(more) - len(take); self.hold = set(info.get("launch", ())); self.lits = {k for k in take if k[0] == "num"}
        self.threads = info.get("threads", 16)

    def slot(self, *k):
        if k not in self.slots:
            self.slots.append(k); assert len(self.slots) <= self.most + self.spare * (k == ("private",)), "slots"
        n = self.slots.index(k); return ("i", 16 + n + 1000 * (n > 15))      # (those above 16 get a number in used() or it does not work out)

    def used(self, code):
        """slots that nothing reads any more are given up -> do the others fit?"""
        l = [m for _, l in code for m in l if m.op in ("LDK", "FMA", "FMAC", "FMAI")]; at = lambda m: m.s[0][1] if m.op == "LDK" else m.q; no = lambda k: k - 16 - 1000 * (k > 1000)
        is_slot = lambda k: 16 <= k < 32 or k > 1000; u = {no(k) for m in l for k in (at(m), at(m) - (m.op == "FMAC")) if is_slot(k)}
        keep = [n for n, k in enumerate(self.slots) if n in u or k == ("private",)]; new = {n: j for j, n in enumerate(keep)}
        if len(keep) > 16 - (self.spare and ("private",) not in self.slots):
            return False
        for m in l:
            k = at(m)
            if is_slot(k) and m.op == "LDK":
                m.s[0] = ("i", 16 + new[no(k)])
            elif is_slot(k):
                m.q = 16 + new[no(k)]
        self.slots = [self.slots[n] for n in keep]; return True

    def pin(self, k, n):
        """the register n, filled before the program starts"""
        v = next((v for v, c in self.pins.items() if (v.k, c) == (k, n)), None)
        if v is None:
            v = self.sel.new(k); self.pins[v] = n
        return v

    def at_entry(self, name, f):
        """a value that f(put) makes at the start"""
        if name not in self.made:
            l = []
            def put(op, s, q=None):
                d = self.sel.new("R"); l.append(self.M(op, d, s, q)); return d
            v = f(put); self.made[name] = v; self.entry += l
        return self.made[name]

    def tid(self):
        return self.at_entry("tid", lambda p: p("ADD", [p("MUL", [self.pin("R", 29), ("i", self.threads)]), self.pin("R", 31)]))

    def group(self):
        n = math.prod(self.info.get("local") or (1,)); t = self.tid()
        if n == 1:
            return t
        if n & n - 1 == 0:
            return self.at_entry("group", lambda p: p("SHR", [t, ("i", n.bit_length() - 1)]))
        if n > 256:
            raise Err("a work group of more than 256 threads, not a power of two")
        return self.at_entry("group", lambda p: p("SHR", [p("MUL", [t, ("i", -(-(1 << 20) // n))]), ("i", 20)]))      # (right below 4096 threads)

    def lidx(self):
        n = math.prod(self.info.get("local") or (1,)); g = self.group()
        return self.at_entry("lidx", lambda p: p("AND", [self.tid(), ("i", n - 1)]) if n & n - 1 == 0 else p("SUB", [self.tid(), p("MUL", [g, ("i", n)])]))

    def own(self, which="private"):
        """the thread's own memory, or that of a neighbour in its 2 x 2 pixels. (R30: threads of a warp, above them the number of the warp's place times that: what runs at the same time has places of its own)"""
        place = self.at_entry("place", lambda p: p("SHR", [self.pin("R", 30), ("i", 16)])); base = self.at_entry("base", lambda p: p("LDK", [self.slot("private")])); me = self.pin("R", 31)
        side = {"left": ("AND", 0xFFFFFFFE), "right": ("OR", 1), "upper": ("AND", 0xFFFFFFFD), "lower": ("OR", 2)}.get(which)
        if which == "quad":                                 # (the first of the four: the driver keeps to 4 of the threads' memories)
            return self.at_entry(which, lambda p: p("AND", [self.own(), ("quad", 0)]))
        return self.at_entry(which, lambda p: p("ADD", [p("MUL", [p("ADD", [place, p(side[0], [me, ("i", side[1])]) if side else me]), ("stride", 0)]), base]))

    def private(self):
        return self.own()

    def shared(self):
        g = self.group(); return self.at_entry("shared", lambda p: p("ADD", [p("MUL", [g, ("i", (self.info["shared"] + 3 & ~3) // 2)]), p("LDK", [self.slot("shared")])]))

    def spilled(self, code):
        """the pointer to the threads' own memory, for Alloc.spill"""
        self.entry = []; v = self.private(); v.temp = True; code[0][1][:0] = self.entry; self.entry = []; return v


class Fixed(Launch):
    """a C++ shader's launch: the source says what c[16] .. c[31] are; free: those that numbers of the source may take that something is multiplied by"""
    def __init__(self, sel, M, V, info):
        self.sel, self.M, self.V, self.info = sel, M, V, info; self.slots = []; self.pins = {v: n for (_, n), v in sel.given.items()}; self.entry = []; self.made = {}; self.quad = None; self.free = list(info.get("free", ()))
        self.fixed = set(); self.spare = 0; self.room = 0; self.hold = set()
        n = collections.Counter(x[1] for _, l in sel.code for m in l if m.op == "FMUL" for x in m.s if not isinstance(x, V)); self.lits = {("num", x) for x, _ in n.most_common(len(self.free))}; self.most = len(self.lits); self.threads = info.get("threads", 16)

    def slot(self, *k):
        if k not in self.slots:
            assert len(self.slots) < self.most; self.slots.append(k)
        return "i", 16 + self.free[self.slots.index(k)]

    def used(self, code):
        return True

    def spilled(self, code):
        raise Err("not enough registers")


INF = float("inf")


def aligned(b):
    """does this word of the constant memory hold the address of something? (the driver keeps to 4 bytes)"""
    return b == 148 or 160 <= b < 192 or b >= 192 and b % 16 == 0


class Range:
    """what a register's number can be at most, where that is easy to see: (least, greatest) or None"""
    def __init__(self, defs, V, local):
        self.defs, self.V, self.local, self.memo, self.u = defs, V, local, {}, {}

    def __call__(self, x):
        if not isinstance(x, self.V):
            return (s32(x[1]),) * 2 if x[0] == "i" else (struct.unpack("<f", struct.pack("<I", x[1]))[0],) * 2 if x[0] == "f" else self.u.get(x[1])
        if x not in self.memo:
            self.memo[x] = None; r = [self.of(m) for m in self.defs.get(x, ())]
            self.memo[x] = None if not r or None in r else (min(a for a, _ in r), max(b for _, b in r))
        return self.memo[x]

    def of(self, m):
        op, s = m.op, m.s; f = lambda k: self(s[k]); fit = lambda a, b: (a, b) if -2 ** 31 <= a and b < 2 ** 31 else None
        if op[:3] == "CMP":
            return 0, 1
        if op in ("MOV", "MOV.F"):
            return f(0)
        if op in ("CMOV", "CMOV.F"):
            return f(1)
        if op == "AND":
            r = [q[1] for q in (f(0), f(1)) if q and q[0] >= 0]; return (0, min(r)) if r else None
        if op == "SHR" and not isinstance(s[1], self.V) and s[1][1] & 31:
            a, n = f(0), s[1][1] & 31; return (0, a[1] >> n if a and a[0] >= 0 else (1 << 32 - n) - 1)
        if op == "SR":
            return (0, 65535) if m.q in ("px", "py") else (0, self.local - 1) if m.q == "lidx" else (0, 1) if m.q == "helper" else None
        if op in ("MINU", "MIN"):
            a, b = f(0), f(1); r = [q for q in (a, b) if q]
            return (0, min(q[1] for q in r if q[0] >= 0)) if op == "MINU" and any(q[0] >= 0 for q in r) else (min(a[0], b[0]), min(a[1], b[1])) if a and b else None
        if op == "SHORT":
            return 0, 32767
        if op in ("SAT", "FCVTI", "TEX", "TEX.L", "TEX.LF"):
            return 0, 65535
        if op == "SAR" and not isinstance(s[1], self.V) and s[1][1] & 31 and not f(0):
            n = s[1][1] & 31; return -1 << 31 - n, (1 << 31 - n) - 1
        a = f(0) if s else None
        if op in ("FMIN", "FMAX"):
            a, b = a or (-INF, INF), f(1) or (-INF, INF); g = min if op == "FMIN" else max; return g(a[0], b[0]), g(a[1], b[1])
        if op == "FABS":
            return (0, max(map(abs, a))) if a else (0, INF)
        if not a:
            return None
        if op in ("ITOF", "UTOF"):
            return a if op == "ITOF" or a[0] >= 0 else None
        if op in ("FLOOR", "FTOI", "FTOU"):
            return fit(math.floor(a[0]), math.floor(a[1])) if max(map(abs, a)) < 1e9 and (op != "FTOU" or a[0] >= 0) else None
        if op == "FNEG":
            return -a[1], -a[0]
        b = f(1) if len(s) > 1 else None
        if not b:
            return None
        if op in ("SAR", "SHL") and b[0] == b[1]:
            n = int(b[0]) & 31; return (a[0] >> n, a[1] >> n) if op == "SAR" else fit(a[0] << n, a[1] << n)
        if op in ("OR", "XOR") and a[0] >= 0 <= b[0]:
            return 0, (1 << max(a[1], b[1]).bit_length()) - 1
        if op == "MAX":
            return max(a[0], b[0]), max(a[1], b[1])
        if op in ("ADD", "FADD"):
            r = a[0] + b[0], a[1] + b[1]
        elif op in ("SUB", "FSUB"):
            r = a[0] - b[1], a[1] - b[0]
        elif op in ("MUL", "FMUL", "FMA"):
            r = [x * y for x in a for y in b]; c = f(2) if op == "FMA" else (0, 0); r = (min(r) + c[0], max(r) + c[1]) if c and not any(x != x for x in r) else (math.nan,) * 2
        else:
            return None
        if op[0] != "F":
            return fit(*r)
        return None if r[0] != r[0] or r[1] != r[1] else (r[0] - abs(r[0]) * 1e-4, r[1] + abs(r[1]) * 1e-4)      # (rounding)


def ratio(sel, V):
    """x * k < n, both numbers: x < n / k"""
    one = singles(sel, V); uses = collections.Counter(x for _, l in sel.code for m in l for x in m.reads()); val = lambda x: struct.unpack("<f", struct.pack("<I", x[1]))[0]; lit = lambda x: not isinstance(x, V) and x[0] == "f"
    for _, l in sel.code:
        for m in l:
            if m.op[:5] == "CMPF." and len(m.s) == 2 and sum(map(lit, m.s)) == 1:
                j = int(lit(m.s[0])); q = one.get(m.s[j]); k = next((i for i in (0, 1) if q and q.op == "FMUL" and lit(q.s[i])), None)
                if k is None or uses[q.d] > 1 or not isinstance(q.s[1 - k], V) or q.s[1 - k] not in one or not 1e-18 < val(q.s[k]) < 1e18 or not (val(m.s[1 - j]) == 0 or 1e-18 < abs(val(m.s[1 - j])) < 1e18):
                    continue
                m.s[1 - j] = ("f", struct.unpack("<I", struct.pack("<f", val(m.s[1 - j]) / val(q.s[k])))[0], *m.s[1 - j][2:]); m.s[j] = q.s[1 - k]


def factors(sel, V):
    """max(x * a, b) * p with p a power of 2 -> max(x * (a p), b p): the same bits (a 16-bit u, v with its lower end, then the pixel shader's factor)"""
    one = singles(sel, V); use = collections.Counter(x for _, l in sel.code for m in l for x in m.reads()); val = lambda x: struct.unpack("<f", struct.pack("<I", x[1]))[0] if not isinstance(x, V) and x[0] == "f" else None
    def split(m):
        """-> (x, number)"""
        return next(((m.s[j], val(m.s[1 - j])) for j in (0, 1) if isinstance(m.s[j], V) and val(m.s[1 - j]) is not None), None) if m is not None and len(m.s) == 2 else None
    for _, l in sel.code:
        for m in l:
            if m.op != "FMUL" or not split(m) or m.d not in one:
                continue
            x, p = split(m); a = one.get(x); f = math.frexp(p)[0]
            if f != 0.5 or a is None or a.op not in ("FMAX", "FMIN") or use[x] != 1 or not split(a):
                continue
            y, b = split(a); c = one.get(y)
            if c is None or c.op != "FMUL" or use[y] != 1 or not split(c):
                continue
            z, k = split(c); n = lambda v: ("f", struct.unpack("<I", struct.pack("<f", v))[0])
            if all(v == 0 or 2 ** -100 < abs(v) < 2 ** 100 for v in (b * p, k * p)):
                c.s = [z, n(k * p)]; a.s = [y, n(b * p)]; m.op, m.s = "MOV.F", [x]


def pixels(sel, M, ways):
    """one EMIT, at the end, where all threads have met; what is not to be written gets the depth 0xFFFF (nothing is nearer than that to anything)"""
    kill = [(l, m) for _, l in sel.code for m in l if m.op in ("KILL", "KILLIF")]; first = sel.code[0][1]
    known = kill[0][1].s[0] if len(kill) == 1 and kill[0][1].op == "KILLIF" and kill[0][0] is first and kill[0][1].s[0] in singles(sel, type(kill[0][1].s[0])) else None      # (decided in the first block, once: the condition itself)
    c, z, dead = sel.new("R"), sel.new("R"), known; start = [M("MOV", c, [("i", 0)]), M("MOV", z, [("i", 0xFFFF)])] if ways else []
    for _, l in sel.code:
        for k, m in enumerate(l):
            if m.op.split(".")[0] in ("ST", "ATOM", "CAS") and m.q[1] != "p":
                raise Err("a pixel shader that writes to memory (138K: pixels outside the triangle would write too)")
            if m.op == "KILL" and not (l[k + 1].op == "EXIT" or l[k + 1].op == "BR" and l[k + 1].to == ["exit"]):
                dead = dead or sel.new("R"); l[k] = M("MOV", dead, [("i", 1)])
            if m.op == "KILLIF" and known:
                l[k] = M("KILL")                            # (goes, below)
            elif m.op == "KILLIF":
                dead = dead or sel.new("R"); l[k] = M("CMOV", dead, [m.s[0], ("i", 1)], tied=True)
        l[:] = [m for m in l if m.op != "KILL"]
    for _, l in sel.code:
        k = next((k for k, m in enumerate(l) if m.op == "EMIT"), None)
        if k is not None:
            l[k: k + 1] = [M("MOV", c, [l[k].s[0]]), M("DEPTH", z, [l[k].s[1]])] + ([M("CMOV", z, [dead, ("i", 0xFFFF)], tied=True)] if dead else [])
        if l[-1].op == "EXIT":
            l[-1] = M("EMITR", None, [c, z])
    sel.code[0][1][:0] = start + ([M("MOV", dead, [("i", 0)])] if dead and not known else [])


PURE = {"MIN16", "MAX16", "ADD", "SUB", "MUL", "MULHU", "AND", "OR", "XOR", "SHL", "SHR", "SAR", "MIN", "MAX", "MINU", "MAXU", "FADD", "FSUB", "FMUL", "FMIN", "FMAX", "FABS", "FNEG", "FRCP", "ITOF", "UTOF", "BITS", "BITS.F"}


def singles(sel, V):
    """the registers that one instruction writes, whole -> that instruction"""
    n = collections.Counter(m.d for _, l in sel.code for m in l if isinstance(m.d, V)); return {m.d: m for _, l in sel.code for m in l if isinstance(m.d, V) and n[m.d] == 1 and not m.tied}


def hoist(sel, M, V, info):
    """what is the same for all threads of a launch and takes instructions becomes one number that the driver works out: ("u", ("expr", ..), kind) -> their ranges"""
    defs = singles(sel, V); memo = {}; every = {}
    for _, l in sel.code:
        for m in l:
            if isinstance(m.d, V):
                every.setdefault(m.d, []).append(m)
    rng = Range(every, V, 1)
    def tree(x):
        """-> (the number as a tuple, its operations) or None"""
        if not isinstance(x, V):
            return (x[:2], 0) if x[0] in "cif" else None
        if x not in memo:
            memo[x] = None; m = defs.get(x)
            if m and m.op in ("MOV", "MOV.F"):
                memo[x] = tree(m.s[0])
            elif m and m.op in ("LD", "LD.F") and m.d in sel.fixed and m.s:      # (a uniform buffer's word at a place that is known: the driver reads it)
                q = tree(m.s[0]); memo[x] = (("m", q[0][1], m.q[0]), 0) if q and q[0][0] == "c" and aligned(q[0][1]) else None
            elif m and m.op == "FMA":                       # (rounded twice, as in the core)
                s = [tree(y) for y in m.s]
                if None not in s and sum(n for _, n in s) < 11:
                    memo[x] = ("expr", "FADD", ("expr", "FMUL", s[0][0], s[1][0]), s[2][0]), sum(n for _, n in s) + 2
            elif m and (m.op in PURE or m.op[:3] == "CMP"):
                s = [tree(y) for y in m.s]
                if None not in s and sum(n for _, n in s) < 12:
                    memo[x] = ("expr", m.op, *(t for t, _ in s)), sum(n for _, n in s) + 1
        return memo[x]
    def leaves(t):
        return {t} if t[0] in "cm" else set() if t[0] != "expr" else set().union(*map(leaves, t[2:]))
    for _, l in sel.code:
        for m in l:
            if isinstance(m.d, V):
                tree(m.d)
    val = {}; need = []; raw = set(); lits = []             # need: what each block takes from outside; lits: what a factor in C saves there
    for _, l in sel.code:
        w = set(); n = collections.Counter(); mul = {m.d: m.s[k][1] for m in l if m.op == "FMUL" and m.d in defs for k in (0, 1) if not isinstance(m.s[k], V) and m.s[k][0] == "f"}
        times = {}; summed = collections.Counter(); k = {m.s[0] for m in l if m.op in ("FADD", "FSUB")} | {m.s[1] for m in l if m.op == "FADD"}      # words that a register is multiplied by, the product a summand: a place in C saves the sum
        for m in l:
            for x in m.s:
                q = tree(x) if isinstance(x, V) else None if x[0] != "c" else (x[:2], 0)
                if q and q[0][0] in "cm" and not (q[0][0] == "c" and aligned(q[0][1])):
                    times.setdefault(q[0], []).append(m.op == "FMUL" and m.d in k)
        for x, y in times.items():
            summed[x] = sum(y) + all(y)
        for m in l:
            if m.op == "FIX":
                n[m.q[0][1]] += 2
            if m.op == "PLACE":
                n[struct.unpack("<I", struct.pack("<f", 16 * struct.unpack("<f", struct.pack("<I", m.q[1]))[0]))[0]] += 2
            if m.op == "DEPTH" or m.op == "SAT" and m.q[0]:
                n[m.q[0][1] if m.op == "SAT" else 0x477FFF00] += 2
            if m.op in ("FADD", "FSUB") and isinstance(m.s[0], V) and m.s[0] in mul:
                n[mul[m.s[0]]] += 1
            if isinstance(m.d, V) and memo.get(m.d):
                raw |= {memo[m.d][0][1]} if memo[m.d][0][0] == "m" else set()      # (not all of its words will find a place)
                continue
            for x in m.s:
                q = tree(x) if isinstance(x, V) else None
                if q and q[0][0] == "c" and aligned(q[0][1]):
                    raw.add(q[0][1])
                elif q and leaves(q[0]):
                    w.add(q[0]); val[q[0]] = rng(x)
                elif not isinstance(x, V) and x[0] == "c":
                    w.add(x[:2]) if not aligned(x[1]) else raw.add(x[1])
        need.append(w); lits.append({**{("num", k): v + 1 for k, v in n.items()}, **summed})
    def cost(take):
        c = 0
        for w, n in zip(need, lits):
            seen = set(); todo = list(w)
            while todo:
                x = todo.pop()
                if x in seen or x[0] == "i":
                    continue
                if x[0] == "f":                             # (a number in floating point needs a register: here all but those that a taken one multiplies)
                    seen.add(x); c += ("num", x[1]) not in take; continue
                seen.add(x); c += 1 if x in take else 2 if x[0] == "c" else 1 if x[0] == "m" else 5 if x[1] in ("ITOF", "UTOF") and x[2][:2] not in (("expr", "AND"), ("expr", "SHR")) else 1; todo += [] if x in take or x[0] in "cm" else x[2:]
            c -= sum(v for k, v in n.items() if k in take)
        return c
    def parts(x):
        return {x} | (set().union(*map(parts, x[2:])) if x[0] == "expr" else set())
    every = {p for w in need for x in w for p in parts(x) if p[0] in ("c", "m", "expr") and leaves(p)} | {k for n in lits for k in n if k[0] == "num"}; every = sorted(every, key=repr); take = set(); now = cost(take)
    for _ in range(min(max(4, 16 + info.get("extra", 0) - info["reserved"] - len(raw)), 16 + info.get("extra", 0) - info["reserved"] - len(info.get("launch", ())))):
        best = min(((cost(take | {x}), not any(x in w for w in need), j) for j, x in enumerate(every) if x not in take), default=None)
        if best is None or best[0] > now:                   # (one that saves nothing alone may do so with the next)
            break
        now = best[0]; take.add(every[best[2]])
    for x in sorted(take, key=repr):
        if cost(take - {x}) <= now:
            take.discard(x)
    info["take"] = take
    for _, l in sel.code:
        for m in l:
            if isinstance(m.d, V) and memo.get(m.d) and memo[m.d][0] in take and m.op not in ("MOV", "MOV.F"):
                m.op, m.s, m.q = "MOV.F" if m.d.k == "F" else "MOV", [("u", memo[m.d][0], m.d.k)], None
            else:
                m.s = [("u", memo[x][0], x.k) if isinstance(x, V) and memo.get(x) and memo[x][0] in take else x for x in m.s]
    while True:                                             # (what only they needed)
        used = {x for _, l in sel.code for m in l for x in m.reads()}; n = 0
        for _, l in sel.code:
            k = [m for m in l if m.effect() or m.d in used]; n += len(l) - len(k); l[:] = k
        if not n:
            return val


def packed(sel, M, V):
    """CHAN, PACK: a texel's three channels, each times the same number in 0 .. 1, stay packed: 32nds of the number, all channels in one product; else in floating point"""
    one = singles(sel, V); defs = collections.defaultdict(list)
    for _, l in sel.code:
        for m in l:
            if isinstance(m.d, V):
                defs[m.d].append(m)
    rng = Range(defs, V, 1); f = lambda x: ("f", struct.unpack("<I", struct.pack("<f", x))[0])
    def leaves(x):
        m = one.get(x) if isinstance(x, V) else None
        return leaves(m.s[0]) + leaves(m.s[1]) if m and m.op == "FMUL" else leaves(m.s[0]) if m and m.op == "MOV.F" else [x]
    def texel(s):
        """-> (the texel, the numbers that all channels are multiplied by) or None"""
        q = [leaves(x) for x in s]; t = set(); r = []
        for i, l in enumerate(q):
            c = [x for x in l if isinstance(x, V) and x in one and one[x].op == "CHAN" and one[x].q == i]
            if len(c) != 1:
                return None
            t.add(one[c[0]].s[0]); r.append(sorted((x for x in l if x is not c[0] and x != f(1.)), key=repr))
        return (t.pop(), r[0]) if len(t) == 1 and r[0] == r[1] == r[2] and all((g := rng(x)) and g[0] >= 0 and g[1] <= 1.001 for x in r[0]) else None
    def chosen(x):
        """c ? k : 1 or c ? 1 : k -> (c, k, is it the first?)"""
        m = defs.get(x, ()) if isinstance(x, V) else ()
        if [q.op for q in m] == ["MOV.F", "CMOV.F"] and m[1].s[0] in one and all(not isinstance(q.s[-1], V) and q.s[-1][0] == "f" for q in m):
            a, b = (struct.unpack("<f", struct.pack("<I", q.s[-1][1]))[0] for q in m); return (m[1].s[0], b, True) if a == 1 else (m[1].s[0], a, False) if b == 1 else None
    def shade(s):
        """the texel, or 3/4, 5/8, 5/8 of it where a condition says so: SHADE -> (texel, condition, is it dark where that is 1?)"""
        q = [leaves(x) for x in s]; t = {one[x].s[0] for i, l in enumerate(q) for x in l if isinstance(x, V) and x in one and one[x].op == "CHAN" and one[x].q == i}; k = [[chosen(x) for x in l if not (isinstance(x, V) and x in one and one[x].op == "CHAN")] for l in q]
        if len(t) == 1 and all(len(l) == 2 and len(c) == 1 and c[0] for l, c in zip(q, k)) and [c[0][1] for c in k] == [.75, .625, .625] and len({(c[0][0], c[0][2]) for c in k}) == 1:
            return t.pop(), k[0][0][0], k[0][0][2]
    val = lambda x: struct.unpack("<f", struct.pack("<I", x[1]))[0]; lit = lambda x: not isinstance(x, V) and x[0] == "f"
    def late(s):
        """three channels, each c ? number : x with the same c -> ((c, the numbers packed), the x), else (None, s)"""
        d = [defs.get(x, ()) if isinstance(x, V) else () for x in s]
        if all([q.op for q in m] == ["MOV.F", "CMOV.F"] and isinstance(m[0].s[0], V) and m[0].s[0] in one and lit(m[1].s[-1]) and isinstance(m[1].s[0], V) and m[1].s[0] in one for m in d) and len({m[1].s[0] for m in d}) == 1:
            return (d[0][1].s[0], sum(int(min(max(val(m[1].s[-1]), 0), 1) * k + .5) << w for m, (w, k) in zip(d, ((11, 31), (5, 63), (0, 31))))), [m[0].s[0] for m in d]
        return None, s
    def channel(put, i, x):
        """one channel's bits at the top of 16, half of one added, its sign turned: the numbers among the factors go into the last one; a texel's channel stays where that one is 1, so a word of C can be the last factor"""
        l = leaves(x); a = (63488., 64512., 63488.)[i]; k = a; c = next((y for y in l if isinstance(y, V) and y in one and one[y].op == "CHAN" and one[y].q == i), None); n = [y for y in l if y is not c and not lit(y)]
        for y in l:
            k *= val(y) if lit(y) else 1
        if not n and c is None or not 0 < abs(k) < 1e30:
            return put("SAT", [x], q=(f(a), f(-a / 2)))
        if c is not None:
            t = one[c].s[0]; t = put("AND", [t, ("i", 0xF800)]) if i == 0 else put("AND", [put("SHL", [t, ("i", 5)]), ("i", 0xFC00)]) if i == 1 else put("SHL", [t, ("i", 11)]); n.insert(0, put("FCVTU", [t], k="F")); k /= a
        n.sort(key=lambda y: not isinstance(y, V) or y in one and one[y].op[:3] == "LDC"); x = n[0]
        for y in n[1:]:
            x = put("FMUL", [x, y], k="F")
        return put("SAT", [x], q=(None if k == 1 and len(n) > 1 and (not isinstance(n[-1], V) or one.get(n[-1]) and one[n[-1]].op[:3] == "LDC") else f(k), f(-a / 2)))
    part = {}
    for _, l in sel.code:                                   # (found before anything is changed)
        for m in l:
            if m.op == "PACK":
                if shade(m.s):
                    m.op, m.q = "SHADE", shade(m.s); continue
                t = texel(m.s); c = chosen(t[1][0]) if t and len(t[1]) == 1 else None; k = c and round(c[1] * 32)
                if c and c[1] * 32 == k and 0 < k < 32 and bin(k).count("1") <= 2:      # one or two shifts
                    m.op, m.q = "PARTS", (t[0], c[0], c[2], k); continue
                if t and len(t[1]) == 1 and isinstance(t[1][0], V) and all(q.op in ("MOV.F", "CMOV.F") and not isinstance(q.s[-1], V) and q.s[-1][0] == "f" for q in defs[t[1][0]]):
                    part.setdefault(t[1][0], sel.new("R"))  # numbers chosen by conditions: chosen as integers
                m.q = t
    for _, l in sel.code:
        n = []
        def put(op, s, d=None, q=None, k="R", tied=False):
            d = d or sel.new(k); n.append(M(op, d, s, q, tied)); return d
        for m in l:
            if m.op == "SHADE":
                t, c, dark = m.q; put("SHADE", [t, put("SHL", [c, ("i", 15)]) if dark else put("SUB", [c, ("i", 1)])], m.d)
            elif m.op == "PARTS":
                t, c, dark, k = m.q; x = None
                for j in range(1, 6):
                    if k >> 5 - j & 1:
                        y = put("AND", [put("SHR", [t, ("i", j)]), ("i", (31 >> j) << 11 | (63 >> j) << 5 | 31 >> j)]); x = y if x is None else put("ADD", [x, y])
                a, b = (x, t) if dark else (t, x); put("MOV", [b], m.d); put("CMOV", [c, a], m.d, tied=True)
            elif m.op == "PACK" and m.q:
                (t, s), m.q = m.q, None
                if not s:
                    put("MOV", [t], m.d); continue
                if len(s) == 1 and s[0] in part:
                    k = part[s[0]]
                else:
                    x = s[0]
                    for y in s[1:]:
                        x = put("FMUL", [x, y], k="F")
                    k = put("SAT", [x], q=(f(32.), f(.5)))
                x = put("AND", [put("OR", [put("SHL", [t, ("i", 16)]), t]), ("i", 0x07E0F81F)]); x = put("AND", [put("SHR", [put("MUL", [x, k]), ("i", 5)]), ("i", 0x07E0F81F)]); put("OR", [x, put("SHR", [x, ("i", 16)])], m.d)      # (above the low 16 bits: nothing that EMITR takes)
            elif m.op == "PACK":                            # 5 or 6 bits before the point of 16, half of one added: where SAT stops is where the number is clamped
                end, x = late(m.s); r, g, b = (channel(put, i, y) for i, y in enumerate(x)); p = put("XOR", [put("OR", [put("OR", [put("AND", [r, ("i", 0xF800)]), put("AND", [put("SHR", [g, ("i", 5)]), ("i", 0x7E0)])]), put("SHR", [b, ("i", 11)])]), ("i", 0x8410)], None if end else m.d)
                if end:                                     # (a colour that a condition puts in its place: packed too)
                    put("MOV", [p], m.d); put("CMOV", [end[0], ("i", end[1])], m.d, tied=True)
            elif m.op == "CHAN":
                w, a = ((11, 31), (5, 63), (0, 31))[m.q]; x = put("SHR", [m.s[0], ("i", w)]) if w else m.s[0]; put("FMUL", [put("UTOF", [put("AND", [x, ("i", a)])], k="F"), f(1 / a)], m.d)
            else:
                n.append(m)
                if m.d in part:
                    put("MOV" if m.op == "MOV.F" else "CMOV", m.s[:-1] + [("i", round(32 * struct.unpack("<f", struct.pack("<I", m.s[-1][1]))[0]))], part[m.d], tied=m.op != "MOV.F")
        l[:] = n
    while True:
        used = {x for _, l in sel.code for m in l for x in m.reads()}; k = 0
        for _, l in sel.code:
            n = [m for m in l if m.effect() or m.d in used]; k += len(l) - len(n); l[:] = n
        if not k:
            return


def scaled(sel, V, L):
    """int(plane * number + number), the plane needed for nothing else: the driver gives the plane's three numbers so (info["scaled"]: (its first number, factor, summand), 32 bits each).
    int(plane / plane of 1 / w * number + number): the same, the summand times 1 / w: (.., "w"). plane / plane of 1 / w < c: 1 / w is positive, so the sign of plane - c / w says it: no division,
    and the plane of that difference is the setup's: (.., -2^30 c, "w"), where c may be a number of the constant memory: ("expr", ..), as in info["derived"]"""
    one = singles(sel, V); uses = {}; out = []; made = lambda x, op: one[x] if isinstance(x, V) and x in one and one[x].op == op else None
    for _, l in sel.code:
        for m in l:
            for x in m.s:
                if isinstance(x, V):
                    uses.setdefault(x, []).append(m)
    alone = lambda x: len(uses.get(x, ())) == 1
    def pin(x):
        while isinstance(x, V) and x in one and one[x].op == "MOV.F" and isinstance(one[x].s[0], V):
            x = one[x].s[0]
        return L.pins.get(x)
    many = collections.Counter(m.s[0][1] for _, l in sel.code for m in l if m.op == "LDK")
    def lit(x):
        m = made(x, "MOV.F"); return m.s[0][1] if m and not isinstance(m.s[0], V) and m.s[0][0] == "f" else None
    def product(x, f):
        """x = y * z -> (y, f(z))"""
        m = made(x, "FMUL"); return next(((m.s[1 - j], f(m.s[j])) for j in (0, 1) if f(m.s[j]) is not None), None) if m and alone(x) else None
    def number(x):
        m = made(x, "LDK"); return m.s[0][1] if m and alone(x) and many[m.s[0][1]] == 1 and (m.s[0][1] < 16 or m.s[0][1] >= 32) else None
    def split(x, f):
        """x = y + z, f(z) known -> (y, f(z))"""
        m = made(x, "FADD"); return next(((m.s[1 - j], f(m.s[j])) for j in (0, 1) if f(m.s[j]) is not None), None) if m and alone(x) else None
    at = lambda k: k if k < 16 else k - 16; word = lambda x: x[1] if x and x[0] == "f" else None
    def plane(p, num=number):
        """-> the first of its three numbers"""
        y = made(p, "FADD") if num is not number or p is not None and alone(p) else None
        for j in (0, 1) if y else ():
            f = lambda x, g: next(((x.s[1 - i], g(x.s[i])) for i in (0, 1) if g(x.s[i]) is not None), None) if x else None; free = num is not number
            dy = f(made(y.s[j], "FMUL"), num) if free else product(y.s[j], num); r = (f(made(y.s[1 - j], "FADD"), num) if free else split(y.s[1 - j], num)) if dy else None; dx = (f(made(r[0], "FMUL"), num) if free else product(r[0], num)) if r else None
            if dx and all(pin(q) == n for q, n in ((dx[0], 0), (dy[0], 1))) and at(dx[1]) == at(r[1]) + 1 and at(dy[1]) == at(r[1]) + 2:
                return at(r[1])
    def any_(x):
        m = made(x, "LDK"); return m.s[0][1] if m and (m.s[0][1] < 16 or m.s[0][1] >= 32) else None
    def over(x):
        """x = plane / plane of 1 / w -> (the first of its numbers, the plane)"""
        m = made(x, "FMUL")
        for j in (0, 1) if m and alone(x) else ():
            q = made(m.s[j], "FRCP")
            if q and plane(q.s[0], any_) == 3:
                k = plane(m.s[1 - j]); return None if k is None else (k, m.s[1 - j])
    def known(x):
        """a number that the setup knows: 32 bits, or the constant memory's: ("c", byte) .."""
        m = made(x, "LDK") if isinstance(x, V) else None
        if m and 16 <= m.s[0][1] < 32:
            k = L.slots[m.s[0][1] - 16]; return k[1] if k[0] == "num" else k if k[0] == "c" or k[0] == "expr" and "('m'" not in repr(k) else None
        return lit(x)
    for _, l in sel.code:
        n = []
        for m in l:
            n.append(m)
            if m.op == "CMPF.lt" and m.d in one:            # a < c: the sign of (a - c) * 2^30, which stops at the ends of 16 bits
                for j in (0, 1):
                    c = known(m.s[1 - j]); q = (over(m.s[j]) or (plane(m.s[j]), m.s[j], 0)) if c is not None else (None,)
                    if q[0] is not None and not any(o[0] == q[0] for o in out):
                        s = ((0xCE800000, 0x4E800000), (0x4E800000, 0xCE800000))[j]; f = lambda x: struct.unpack("<f", struct.pack("<I", x))[0]
                        k = ("expr", "FMUL", c, ("f", s[0])) if isinstance(c, tuple) else struct.unpack("<I", struct.pack("<f", f(c) * f(s[0])))[0] if abs(f(c)) < 1e18 else None
                        if k is None:
                            continue
                        out.append((q[0], s[1], k) + (("w",) if len(q) == 2 else ())); v = sel.new("R"); n[-1:] = [type(m)("FCVTI", v, [q[1]]), m]; m.op, m.s = "SHR", [v, ("i", 15)]; break
            if m.op != "FCVTI" or m.d not in one or m is not n[-1]:
                continue
            a = split(m.s[0], lit); b = product(a[0], lit) if a else None; p = b[0] if b else None
            if p is None:
                continue
            k = plane(p); q = over(p) if k is None else None
            if k is not None:
                m.s = [p]; out.append((k, b[1], a[1]))
            elif q:
                m.s = [p]; out.append((q[0], b[1], a[1], "w"))
        l[:] = n
    L.info["scaled"] = out


def signs(sel, M, V):
    """SHADE looks at bit 15 only: a condition made for it stays the sign of a 16-bit number, through "and", "or" and "not", and never becomes 0 or 1"""
    one = singles(sel, V); uses = collections.Counter(x for _, l in sel.code for m in l for x in m.reads()); num = lambda x, n: not isinstance(x, V) and x == ("i", n)
    def look(x, top=False):
        """-> (new instructions, how to make it) or None where it has to be shifted"""
        m = one.get(x)
        if m is None or uses[x] > 1:
            return None
        if m.op == "SHR" and num(m.s[1], 15) and isinstance(m.s[0], V) and m.s[0] in one and one[m.s[0]].op == "FCVTI":
            return 0, lambda put: m.s[0]
        if m.op == "CMP.lt" and x in sel.shorts and all(isinstance(y, V) and y in one for y in m.s):
            return 1, lambda put: put("SUB", list(m.s))
        if m.op in ("AND", "OR") and all(isinstance(y, V) and y in one for y in m.s):
            q = [look(y) or (1, lambda put, y=y: put("SHL", [y, ("i", 15)])) for y in m.s]; return 1 + q[0][0] + q[1][0], lambda put: put(m.op, [f(put) for _, f in q])
        if m.op == "XOR" and num(m.s[1], 1):
            q = look(m.s[0]); return q and (1 + q[0], lambda put: put("XOR", [q[1](put), ("i", 0x8000)]))
    def cost(x):
        """what making x as 0 or 1 takes, of the same instructions"""
        m = one.get(x); return 0 if m is None or uses[x] > 1 else 1 if m.op == "SHR" or m.op == "CMP.lt" and x in sel.shorts else 1 + sum(cost(y) for y in m.s if isinstance(y, V)) if m.op in ("AND", "OR", "XOR") else 0
    for _, l in sel.code:
        n = []
        def put(op, s):
            d = sel.new("R"); n.append(M(op, d, s)); return d
        for m in l:
            c = one.get(m.s[1]) if m.op == "SHADE" else None
            if c and uses[c.d] == 1 and (c.op == "SHL" and num(c.s[1], 15) or c.op in ("ADD", "SUB") and num(c.s[1], 1 if c.op == "SUB" else 0xFFFFFFFF)):
                q = look(c.s[0]); no = c.op != "SHL"
                if q and q[0] + no <= cost(c.s[0]) + 1:
                    v = q[1](put); m.s[1] = put("XOR", [v, ("i", 0x8000)]) if no else v
            n.append(m)
        l[:] = n


def dominators(code):
    """block -> the nearest one before it that every way to it goes through"""
    names = [b for b, _ in code]; to = {}; flow = {b: [t for m in l for t in m.to or ()] for b, l in code}
    order = []; seen = set()
    def go(b):
        seen.add(b)
        for t in flow[b]:
            if t not in seen:
                go(t)
        order.append(b)
    go(names[0]); order.reverse(); at = {b: k for k, b in enumerate(order)}; pred = {b: [p for p in order if b in flow[p]] for b in order}; up = {names[0]: names[0]}; change = True
    while change:
        change = False
        for b in order[1:]:
            n = None
            for p in pred[b]:
                if p in up:
                    q = p
                    while n is not None and n != q:
                        if at[n] > at[q]:
                            n = up[n]
                        else:
                            q = up[q]
                    n = q
            if up.get(b) != n:
                up[b] = n; change = True
    del up[names[0]]; return up


def fuse(sel, M, V, L):
    """after legal: the same thing once (in a block and in those that come after it on every way), numbers folded into addresses, products and sums in one instruction where a factor is one of C's 32 numbers (it rounds twice too: the same bits)"""
    pure = {"MIN16", "MAX16", "ADD", "SUB", "AND", "OR", "XOR", "SHL", "SHR", "MUL", "MULHU", "LDK", "FADD", "FSUB", "FMUL", "FCVTU", "FCVTS", "FCVTI", "FRCP", "BITS", "BITS.F"}; num = lambda x: not isinstance(x, V) and x[0] == "i"
    def plus(m):
        """x + number -> (x, number)"""
        return (m.s[0], m.s[1][1] if m.op == "ADD" else u32(-m.s[1][1])) if m and m.op in ("ADD", "SUB") and isinstance(m.s[0], V) and num(m.s[1]) else None
    up = dominators(sel.code)
    def once():
      while True:
        change = False; one = singles(sel, V); same = {}; had = {}
        for name, l in sel.code:
            seen = {k: d for k, d in had.get(up.get(name), {}).items() if all(not isinstance(x[0], V) or x[0] in one for x in k[2:])}; had[name] = seen; ver = collections.Counter()      # (what a block that every way here goes through has already)
            for m in l:
                m.s = [same.get(x, x) if isinstance(x, V) else x for x in m.s]
                if m.op in ("MOV", "MOV.F", "BITS") and m.d in one and isinstance(m.s[0], V) and m.s[0] in one and m.s[0].k == m.d.k:
                    same[m.d] = m.s[0]; change = True; continue
                if (m.op in pure or m.op[:3] == "CMP") and m.d in one:
                    k = (m.op, m.d.k, *((x, ver[x]) for x in (sorted(m.s, key=lambda x: x.n) if m.op in SWAP and all(isinstance(x, V) for x in m.s) else m.s)))
                    if k in seen:
                        same[m.d] = seen[k]; change = True
                    seen.setdefault(k, m.d)
                ver[m.d] += m.d not in one                  # (one that is written once is the same in the blocks after it)
        for _, l in sel.code:
            n = []
            for m in l:
                m.s = [same.get(x, x) if isinstance(x, V) else x for x in m.s]
                if m.d in same:
                    continue
                a = one.get(m.s[0]) if m.s and isinstance(m.s[0], V) else None; p = plus(a)
                if plus(m) and p and p[0] in one:
                    m.op, m.s, change = "ADD", [p[0], ("i", u32(p[1] + plus(m)[1]))], True
                elif m.op == "SHL" and num(m.s[1]) and p and p[0] in one and one[p[0]].op == "SHR" and one[p[0]].s[0].k == "F" and num(one[p[0]].s[1]) and 0 < m.s[1][1] < one[p[0]].s[1][1] <= 6:      # (the low 6 bits of an F register are 0)
                    s = one[p[0]].s; v = sel.new("R"); n.append(M("SHR", v, [s[0], ("i", s[1][1] - m.s[1][1])])); m.op, m.s, change = "ADD", [v, ("i", u32(p[1] << m.s[1][1]))], True
                elif m.op in ("SHR", "SHL") and num(m.s[1]) and a and a.op == "SHR" and a.s[0] in one and num(a.s[1]) and (m.op == "SHR" and m.s[1][1] + a.s[1][1] < 32 or a.s[0].k == "F" and m.op == "SHL" and m.s[1][1] < a.s[1][1] <= 6):
                    n_ = a.s[1][1] + (m.s[1][1] if m.op == "SHR" else -m.s[1][1]); m.op, m.s, change = "SHR", [a.s[0], ("i", n_)], True
                elif m.op == "FCVTU" and a and a.op == "AND" and a.s[1] == ("i", 0xFFFF) and a.s[0] in one:
                    m.s, change = [a.s[0]], True
                elif m.op in ("LD", "LD.F", "ST", "ST.F") and (m.q[1] == "g" or sel.raw) and p and p[0] in one:
                    m.s[0], m.q, change = p[0], ((m.q[0] + p[1] + S31 & 0xFFFFFFFF) - S31, m.q[1]), True
                elif m.op in ("LD", "LD.F", "ST", "ST.F") and (m.q[1] == "g" or sel.raw) and a and a.op == "ADD" and all(isinstance(x, V) and x in one for x in a.s):
                    for j in (0, 1):
                        q = plus(one[a.s[j]])
                        if q and q[0] in one:
                            v = sel.new("R"); n.append(M("ADD", v, [a.s[1 - j], q[0]])); m.s[0], m.q, change = v, ((m.q[0] + q[1] + S31 & 0xFFFFFFFF) - S31, m.q[1]), True; break
                n.append(m)
            l[:] = n
        used = {x for _, l in sel.code for m in l for x in m.reads()} | set(L.pins) | set(L.made.values())
        for _, l in sel.code:
            l[:] = [m for m in l if m.effect() or m.d in used]
        if not change:
            break
    once()
    def sweep():
        while True:
            used = {x for _, l in sel.code for m in l for x in m.reads() if x is not m.d or m.effect()} | set(L.pins) | set(L.made.values()); n = 0      # (a CMOV reads what it writes: no use)
            for _, l in sel.code:
                k = [m for m in l if m.effect() or m.d in used]; n += len(l) - len(k); l[:] = k
            if not n:
                return
    if not sel.raw:
        sweep(); scaled(sel, V, L); sweep(); signs(sel, M, V)
    sweep()
    while BITS and bits.run(sel.code, sel.new, L.pins, 0x7FFFFF if sel.raw else bits.ALL):
        once(); sweep()
    one = singles(sel, V); uses = {}; lit = {}
    for b, l in sel.code:
        for m in l:
            for x in m.reads():
                uses.setdefault(x, []).append((b, m))
    for b, l in sel.code:                                   # a word that is only used as a float: loaded as one
        for m in l:
            u = uses.get(m.d, ())
            if m.op == "LD" and m.d in one and u and all(q.op == "BITS.F" for _, q in u):
                m.op = "LD.F"; m.d = V("F", m.d.n)
                for _, q in u:
                    q.op, q.s = "MOV.F", [m.d]
    def constant(x, room=True):
        """-> the number of a word of C, or None"""
        m = one.get(x)
        if m and m.op == "LDK":
            return m.s[0][1]
        if m and m.op == "MOV.F" and not isinstance(m.s[0], V) and m.s[0][0] == "f" and (room and (("num", m.s[0][1]) in L.lits or len(L.slots) + len(L.lits - set(L.slots)) < L.most) or ("num", m.s[0][1]) in L.slots):
            return ("num", m.s[0][1])
    index = lambda k: L.slot(*k)[1] if isinstance(k, tuple) else k
    for b, l in sel.code:
        for m in list(l):
            if m.op != "FMUL" or m.d not in one:
                continue
            def still(x, a, b):
                """is x between a and b not written to?"""
                if x in one:
                    return True
                i, j = (next(j for j, r in enumerate(l) if r is q) for q in (a, b)); return i < j and all(r.d is not x for r in l[i: j])
            u = uses.get(m.d, ()); f = [(constant(m.s[j]), m.s[1 - j]) for j in (1, 0)]; f = sorted((x for x in f if x[0] is not None), key=lambda x: isinstance(x[0], tuple))
            def sum_(q):
                """the other summand, or its number"""
                if q.op == "FADD" and q.s.count(m.d) == 1:
                    return q.s[1 - q.s.index(m.d)]
                o = one.get(q.s[1]) if q.op == "FSUB" and q.s[0] is m.d and q.s[1] is not m.d else None
                return ("f", o.s[0][1] ^ S31) if o and o.op == "MOV.F" and not isinstance(o.s[0], V) and o.s[0][0] == "f" else None
            if not f or not u or any(c != b or sum_(q) is None or not still(f[0][1], m, q) for c, q in u) or isinstance(f[0][0], tuple) and len(l) and all(x in one and one[x].op == "MOV.F" for x in m.s):
                continue
            k, x = index(f[0][0]), f[0][1]
            for _, q in u:
                y = sum_(q); j = next(j for j, r in enumerate(l) if r is q)
                if not isinstance(y, V):
                    if (b, y) not in lit:
                        lit[b, y] = sel.new("F"); l.insert(0, M("MOV.F", lit[b, y], [y])); j += 1; one[lit[b, y]] = l[0]
                    y = lit[b, y]
                c = constant(y, False)
                if c is not None and index(c) == k - 1 and k % 16:
                    q.op, q.s, q.q = "FMAC", [x], k
                else:
                    q.op, q.s, q.q = "FMA", [x, y], k
                    v = uses.get(q.d, ())
                    if len(v) == 1 and v[0][0] == b and v[0][1].op == "FCVTI" and q.d in one and all(still(z, q, v[0][1]) for z in q.s):
                        r = v[0][1]; r.op, r.s, r.q = "FMAI", q.s, k; q.op, q.s, q.q = "MOV.F", [("f", 0)], None
            for q in [m]:
                l.remove(q)
    products(sel, M, V)
    one = singles(sel, V); uses = collections.Counter(x for _, l in sel.code for m in l for x in m.reads())
    for _, l in sel.code if FMULI or sel.raw else ():
        for m in list(l):
            p = one.get(m.s[0]) if m.op == "FCVTI" else None
            if p and p.op == "FMUL" and uses[p.d] == 1 and any(q is p for q in l) and all(isinstance(x, V) and x in one for x in p.s):
                m.op, m.s = "FMULI", list(p.s); l[:] = [q for q in l if q is not p]
    for _, l in sel.code:                                   # the depth's top bit: EMITRZ turns it
        z = one.get(l[-1].s[1]) if l[-1].op == "EMITR" else None
        if z and z.op == "XOR" and z.s[1] == ("i", 0x8000) and uses[z.d] == 1 and z in l:
            l[-1].op, l[-1].s[1] = "EMITRZ", z.s[0]; l.remove(z); continue
        if l[-1].op == "EMITR" and isinstance(l[-1].s[1], V) and uses[l[-1].s[1]] == 1 + sum(m.d is l[-1].s[1] and m.tied for _, q in sel.code for m in q):      # (or a number in its place: turned too)
            d = [m for _, q in sel.code for m in q if m.d is l[-1].s[1]]; top = lambda x: ("i", x[1] ^ 0x8000)
            if any(m.op == "XOR" for m in d) and all(m.op == "XOR" and m.s[1] == ("i", 0x8000) or m.op in ("MOV", "CMOV") and not isinstance(m.s[-1], V) and m.s[-1][0] == "i" for m in d):
                for m in d:
                    m.op, m.s = ("MOV", m.s[:1]) if m.op == "XOR" else (m.op, m.s[:-1] + [top(m.s[-1])])
                l[-1].op = "EMITRZ"


def products(sel, M, V):
    """x * C[k] alone: FMA with -0, where that frees more registers' LDK than the -0 costs"""
    one = singles(sel, V); use = collections.defaultdict(list); neg = ("f", S31)
    for b, l in sel.code:
        for m in l:
            for j, x in enumerate(m.s):
                if isinstance(x, V):
                    use[x].append((b, m, j))
    ldk = [v for v, m in one.items() if m.op == "LDK" and v.k == "F" and all(q.op == "FMUL" and q.d in one and not (isinstance(q.s[1 - j], V) and q.s[1 - j] in one and one[q.s[1 - j]].op == "LDK") for _, q, j in use[v]) and use[v]]
    if len(ldk) < 2:
        return
    z = {}
    for v in ldk:
        for b, m, j in use[v]:
            if b not in z:
                z[b] = sel.new("F"); next(l for n, l in sel.code if n == b).insert(0, M("MOV.F", z[b], [neg]))
            m.op, m.s, m.q = "FMA", [m.s[1 - j], z[b]], one[v].s[0][1]
    for _, l in sel.code:
        l[:] = [m for m in l if m.d not in ldk]


def once_for_all(sel, V):
    """a number that more than one block puts into a register: made once, at the start"""
    one = singles(sel, V); at = collections.defaultdict(list)
    for _, l in sel.code:
        for m in l:
            if m.op in ("MOV", "MOV.F", "LDK") and m.d in one and not isinstance(m.s[0], V):
                at[m.op, m.d.k, m.s[0]].append(m)          # (the kind too: an F register has fewer bits than an integer wants)
    same = {m.d: l[0].d for l in at.values() for m in l[1:]}; first = [l[0] for l in at.values() if len(l) > 1]; gone = {id(m) for l in at.values() if len(l) > 1 for m in l}
    for _, l in sel.code:
        l[:] = [m for m in l if id(m) not in gone]
        for m in l:
            m.s = [same.get(x, x) if isinstance(x, V) else x for x in m.s]
    sel.code[0][1][:0] = first; return bool(first)


def apart(sel, M, V, rng):
    """float(a - b), a and b of 16 bits: 4 instructions, as the difference has 17; float(a) - float(b) is the same number, and a float of each is made once for all differences"""
    one = singles(sel, V); short = lambda x: isinstance(x, V) and x in one and (lambda r: r and r[0] >= 0 and r[1] < 1 << 16)(rng(x))
    l = [(m, one[m.s[0]].s) for _, l in sel.code for m in l if m.op == "ITOF" and m.s[0] in one and one[m.s[0]].op == "SUB" and all(map(short, one[m.s[0]].s))]; l = [(m, s) for m, s in l if not (lambda r: r and r[0] >= -32768 and r[1] < 32768)(rng(m.s[0]))]
    to = {x: sel.new("F") for _, s in l for x in s}
    if 3 * len(l) <= len(to):
        return
    for _, b in sel.code:
        b[:] = [q for m in b for q in ([m] if m.d not in to else [m, M("UTOF", to[m.d], [m.d])])]
    for m, s in l:
        m.op, m.s = "FSUB", [to[x] for x in s]


def legal(sel, M, V, info):
    """rewrites the selected blocks: numbers only in place of rt, constant memory by a MOV of its own, addresses of @g in 16-bit words, conditions 0 or 1, conversions in parts -> Launch"""
    ends = [l for _, l in sel.code if l and l[-1].op == "EXIT"]          # one way out, where all threads meet
    if len(ends) > 1:
        for l in ends:
            l[-1] = M("BR", to=["exit"])
        sel.code.append(("exit", [M("EXIT")]))
    ratio(sel, V); factors(sel, V)
    if info.get("stage") == "Fragment" and not sel.raw:
        pixels(sel, M, len(ends) > 1)
    if not sel.raw:
        packed(sel, M, V)
    warps = info.get("threads", 16) % math.prod(info.get("local") or (1,)) == 0          # (a work group is in one warp: its threads have met where a barrier is)
    for _, l in sel.code:
        l[:] = [m for m in l if not (m.op == "BARRIER" and warps)]
    info["numbers"] = derive(sel, M, V, info); tn = info.get("tri", 12); tri = info["numbers"] > tn; info["tri_pointer"] = tri; info["reserved"] = len(reserved(sel, V)); ranges = hoist(sel, M, V, info)
    inv = {}; defs = {}; L = (Fixed if sel.raw else Launch)(sel, M, V, info); rng = Range(defs, V, math.prod(info.get("local") or (1,))); rng.u = ranges
    rng.memo.update({v: {2: (0, 65535), 3: (0, 65535), 29: (0, 255), 31: (0, 15)}.get(n) for v, n in L.pins.items()} if sel.raw else {})
    for _, l in sel.code:
        for m in l:
            if isinstance(m.d, V):
                defs.setdefault(m.d, []).append(m)
    readers = collections.defaultdict(list)
    for _, l in sel.code:
        for m in l:
            for x in m.reads():
                readers[x].append(m)
    truth = set(defs)                                       # registers that are always 0 or 1: all, less those that something else is written to
    ok = lambda x: x in truth if isinstance(x, V) else x in (("i", 0), ("i", 1))
    def bit(m):
        return m.op[:4] == "CMP." or m.op[:5] == "CMPF." or m.op in ("MOV", "XOR", "OR", "MIN", "MAX", "MINU", "MAXU", "MUL") and all(ok(x) for x in m.s) or m.op == "AND" and any(ok(x) for x in m.s) or m.op == "CMOV" and ok(m.s[1])
    while True:
        no = {d for d in truth if not all(bit(m) for m in defs[d])}
        if not no:
            break
        truth -= no
    apart(sel, M, V, rng)
    size = {id(m): rng(m.s[0]) for _, l in sel.code for m in l if m.op in ("ITOF", "UTOF", "FTOI", "FTOU", "FLOOR")}; short_ = {id(m): [rng(x) for x in m.s] for _, l in sel.code for m in l if m.op in ("MIN", "MAX") and (all(isinstance(x, V) for x in m.s) or sel.raw and any(isinstance(x, V) for x in m.s))}
    same = {}                                               # a register that holds what another one has already
    one_ = lambda x: defs[x][0] if isinstance(x, V) and len(defs.get(x, ())) == 1 else None; by16 = lambda m, op: m is not None and m.op == op and m.s[1] == ("i", 16) and isinstance(m.s[0], V) and len(defs.get(m.s[0], ())) == 1; src = {}
    for d in defs:                                          # d: the lower or upper 16 bits of another register, with their sign
        m = one_(d)
        if by16(m, "SAR"):
            q = one_(m.s[0]); src[d] = ("low", q.s[0]) if by16(q, "SHL") else ("high", m.s[0])
    for _, l in sel.code:
        out = []; near = {}; half = {}; whole = {}; stored = None; low16 = {}; upper0 = set()
        def new(k="R"):
            return sel.new(k)
        def put(op, d, s, q=None, tied=False):
            half.pop(d, None)
            if op in ("MOV", "MOV.F") and not isinstance(s[0], V) and s[0][0] in "ctu":
                k = s[0]
                if k[0] == "u":
                    op, s = "LDK", [L.slot(*k[1])]
                elif k[0] == "t" and k[1] < (11 if tri else max(tn, 16)):
                    op, s = "LDK", [("i", k[1] if k[1] < 16 else k[1] + 16)]
                elif k[0] == "t":                           # (t[11]: where all of the triangle's numbers are in memory)
                    if "tri" not in near:
                        near["tri"] = put("LDK", new(), [("i", 11)])
                    op, s, q = "LD.F" if d.k == "F" else "LD", [near["tri"]], (2 * k[1], "g")
                elif k[0] == "c" and k[1] in L.fixed:
                    op, s = "LDK", [L.slot("c", k[1])]
                elif k[0] == "c":
                    op, s, q = "LD.F" if d.k == "F" else "LD", [put("LDK", new(), [L.slot("const")])], (k[1] // 2, "g")
            out.append(M(op, d, s, q, tied)); return d
        def reg(x, k=None):
            """an operand in a register; a number once a block"""
            if isinstance(x, V):
                return x
            k = "F" if x[0] == "f" or x[-1] == "F" else "R"
            if x not in near:
                near[x] = put("MOV.F" if k == "F" else "MOV", new(k), [x])
            return near[x]
        num = lambda x: not isinstance(x, V) and x[0] in "if"
        def mulhu(d, a, b):
            """the upper half of a * b, from products of 16-bit halves"""
            hi = lambda x: put("SHR", new(), [x, ("i", 16)]); lo = lambda x: put("AND", new(), [x, ("i", 0xFFFF)]); mul = lambda x, y: put("MUL", new(), [x, y]); add = lambda x, y: put("ADD", new(), [x, y])
            al, ah, bl, bh = lo(a), hi(a), lo(b), hi(b); u = add(mul(ah, bl), hi(mul(al, bl))); v = add(mul(al, bh), lo(u))
            return put("ADD", d, [add(mul(ah, bh), hi(u)), hi(v)])
        def two(op, d, a, b):
            """rs a register, rt a register or a number"""
            if not isinstance(a, V) and isinstance(b, V) and op in SWAP:
                a, b = b, a
            return put(op, d, [reg(a), b if num(b) and op[0] != "F" else reg(b)])
        def flip(d, x):
            """d = not x"""
            inv[d] = x; return put("XOR", d, [x, ("i", 1)])
        def less(d, a, b, u):
            """d = a < b -> (register, is it the opposite?)"""
            top = 0xFFFFFFFF if u else 0x7FFFFFFF
            if num(a) and a[1] != top:                      # n < b: not b < n + 1
                return two("CMP.lt" + u, new(), b, ("i", u32(a[1] + 1))), True
            return two("CMP.lt" + u, d, a, b), False
        def cmov(d, c, a, b):
            put("MOV.F" if d.k == "F" else "MOV", d, [b if num(b) else reg(b)]); put("CMOV.F" if d.k == "F" else "CMOV", d, [c, a if num(a) else reg(a)], tied=True)
        def address(b, q):
            """a byte address -> (register, number) in 16-bit words"""
            if q % 2:
                b, q = put("ADD", new(), [b, ("i", u32(q))]), 0
            return reg(halved(b)), q // 2
        def look(x):
            """what makes x, if that is one instruction"""
            m = defs.get(x, ()); return m[0] if len(m) == 1 else None
        def even(x):
            if not isinstance(x, V):
                return x[0] == "i" and x[1] % 2 == 0 or x[0] == "c" and aligned(x[1])
            m = look(x)
            if m is None:
                return False
            k = [y[1] for y in m.s if not isinstance(y, V) and y[0] == "i"]
            return m.op == "SHL" and not isinstance(m.s[1], V) and m.s[1][1] & 31 > 0 or m.op in ("MUL", "AND") and any(y % 2 == 0 for y in k) or m.op == "SR" and m.q == "vout" or m.op in ("ADD", "SUB", "MOV") and all(even(y) for y in m.s)
        def halved(x):
            """x / 2 for an even x: made from halves of its parts where that saves the shift (numbers, multiples, addresses that the driver can give halved)"""
            if not isinstance(x, V):
                if x[0] == "i":
                    return ("i", u32(s32(x[1]) >> 1))
                k = ("half", x[1])
                if x[0] == "c" and aligned(x[1]) and (k in near or k in L.slots or L.room > (0 if x[1] in L.hold else len(L.hold))):
                    if k not in near:
                        L.hold.discard(x[1])
                        L.room -= k not in L.slots; near[k] = put("LDK", new(), [L.slot(*k)])
                    return near[k]
                x = reg(x)                                  # (no slot is left for the half)
                if x not in half:
                    half[x] = put("SHR", new(), [x, ("i", 1)])
            if x in half:
                return half[x]
            m = look(x); s = [same.get(y, y) if isinstance(y, V) else y for y in m.s] if m else (); k = s[1][1] if len(s) == 2 and not isinstance(s[1], V) and s[1][0] == "i" else None; r = None
            if m is None:
                pass
            elif m.op == "MOV" and even(s[0]):
                r = halved(s[0])
            elif m.op == "ADD" and (even(s[0]) or even(s[1])):
                r = two("ADD", new(), halved(s[0]), halved(s[1]))
            elif m.op == "SHL" and k and isinstance(s[0], V):
                r = s[0] if k & 31 == 1 else put("SHL", new(), [s[0], ("i", (k & 31) - 1)]) if k & 31 else None
            elif m.op == "MUL" and k and k % 2 == 0 and isinstance(s[0], V):
                r = s[0] if k == 2 else put("MUL", new(), [s[0], ("i", k // 2)])
            elif m.op == "SR" and m.q == "vout":
                r = put("ADD", new(), [put("LDK", new(), [L.slot("srhalf", "vout")]), put("MUL", new(), [L.tid(), ("i", info["record"] // 2)])])
            if r is None:
                r = put("SHR", new(), [x, ("i", 1)])
            half[x] = r; return r
        def cond(c):
            """only bit 0 counts"""
            c = reg(c)
            return c if ok(c) or c in inv else put("XOR", new(), [put("CMP.eq", new(), [c, ("i", 0)]), ("i", 1)])
        def itof(d, x, r, signed):
            """an integer as a float: 1 instruction where 16 bits hold it, else in two halves (the product is exact: rounded once)"""
            x = reg(x)
            if r and 0 <= r[0] and r[1] < 65536:
                return put("FCVTU", d, [x])
            if signed and r and -32768 <= r[0] and r[1] < 32768:
                m = src.get(x)                              # (it takes the lower 16 bits: what only spreads the sign of those is of no use)
                return put("FCVTS", d, [same.get(m[1], m[1]) if m and m[0] == "low" else put("SHR", new(), [same.get(m[1], m[1]), ("i", 16)]) if m else x])
            lo = put("FCVTU", new("F"), [x]); hi = put("FCVTS" if signed else "FCVTU", new("F"), [put("SHR", new(), [x, ("i", 16)])])
            return put("FADD", d, [put("FMUL", new("F"), [hi, reg(("f", 0x47800000))]), lo])
        def ftou(d, x):
            """|x| cut to an integer, below 2^32: the fraction shifted by what the exponent says"""
            e = put("SHR", new(), [put("SHL", new(), [x, ("i", 1)]), ("i", 24)]); a = put("OR", new(), [put("SHL", new(), [x, ("i", 8)]), ("i", S31)]); n = put("SUB", new(), [reg(("i", 158)), e])
            v = put("SHR", new(), [a, put("AND", new(), [n, ("i", 31)])]); c = put("CMP.ltu", new(), [n, ("i", 32)]); put("MOV", d, [("i", 0)]); return put("CMOV", d, [c, v], tied=True)
        def ftoi(d, x, r, signed):
            x = reg(x)
            if r and -32767 <= r[0] and r[1] < 32768:
                if r[0] >= 0:
                    return put("FCVTI", d, [x])
                return put("SUB", d, [put("XOR", new(), [put("FCVTI", new(), [x]), ("i", 0x8000)]), ("i", 0x8000)])
            if not signed or r and r[0] >= 0:
                return ftou(d, x)
            v = ftou(new(), x); put("MOV", d, [v]); return put("CMOV", d, [put("SHR", new(), [x, ("i", 31)]), put("SUB", new(), [reg(("i", 0)), v])], tied=True)
        for m in l:
            m.s = [same.get(x, x) if isinstance(x, V) else x for x in m.s]; op, d, s = m.op, m.d, m.s
            if op in ("MOV", "MOV.F") and not isinstance(s[0], V) and s[0][0] in "if" and len(defs.get(d, ())) == 1 and (s[0][0] == "f") == (d.k == "F"):
                same[d] = s[0]; continue
            if op in ("MOV", "MOV.F") and not isinstance(s[0], V) and s[0][0] in "ctu" and len(defs[d]) == 1 and s[0][-1] == d.k:
                if s[0] in near:
                    same[d] = near[s[0]]
                else:
                    near[s[0]] = put(op, d, s)
                continue
            if op == "SR" and m.q in ("wgx", "vertex", "vout"):
                b = put("LDK", new(), [L.slot("sr", m.q)]); t = L.group() if m.q == "wgx" else L.tid(); put("ADD", d, [b, t if m.q != "vout" else put("MUL", new(), [t, ("i", info["record"])])]); continue
            if op == "SR" and m.q in ("wgy", "wgz", "instance"):
                put("LDK", d, [L.slot("sr", m.q)]); continue
            if op == "SR" and m.q in ("lidx", "px", "py") or op == "SR.F" and m.q in ("dx", "dy"):
                put(op.replace("SR", "MOV"), d, [L.lidx() if m.q == "lidx" else L.pin(d.k, {"px": 2, "py": 3, "dx": 0, "dy": 1}[m.q])]); continue
            if op == "QUAD":                                # through the threads' own memory: each writes its number, then reads its neighbour's
                if L.quad is None:
                    L.quad = sel.frame; sel.frame += 4
                x = reg(s[0]); a = (L.quad // 2, "p"); f = ".F" if x.k == "F" else ""
                if stored is not x:
                    put("ST" + f, None, [L.private(), x], a); stored = x
                if m.q[0] == "q":
                    put("LD" + (".F" if d.k == "F" else ""), d, [L.own("quad")], a + (int(m.q[1]),)); continue
                put("LD" + (".F" if d.k == "F" else ""), d, [L.own(m.q)], a); continue
            if op == "DEPTH":                               # 0 .. 1 -> 0 .. 65535, the nearest; what is outside goes to the end it is at
                t = put("FADD", new("F"), [put("FMUL", new("F"), [reg(s[0]), reg(("f", 0x477FFF00))]), reg(("f", 0xC7000000))]); put("XOR", d, [put("FCVTI", new(), [t]), ("i", 0x8000)]); continue      # (-32768 .. 32767: FCVTI stops there)
            if op in ("ITOF", "UTOF"):
                if s[0] in whole and op == "ITOF":          # (of a floor: it is there already, but for the 1)
                    f, c = whole[s[0]]; put("FSUB", d, [f, put("FCVTU", new("F"), [c])])
                else:
                    itof(d, s[0], size[id(m)], op == "ITOF")
                continue
            if op in ("FTOI", "FTOU"):
                ftoi(d, s[0], size[id(m)], op == "FTOI"); continue
            if op in ("NEAR", "NEAR.F"):                    # a + 3 * 2^16 has no bits left for a fraction
                x = put("FADD", new("F"), [reg(s[0]), reg(("f", 0x48400000))])
                put("FSUB", d, [x, reg(("f", 0x48400000))]) if d.k == "F" else put("SUB", d, [put("SHR", new(), [x, ("i", 6 - m.q)]), ("i", 0x48400000 >> 6 - m.q)]); continue
            if op == "WRAP":
                x = reg(s[0]); cmov(d, put("CMP.lt", new(), [x, ("i", 0)]), two("ADD", new(), x, s[1]), x); continue
            if op == "SAT":
                put("FCVTI", d, [put("FADD", new("F"), [put("FMUL", new("F"), [reg(s[0]), reg(m.q[0])]) if m.q[0] else reg(s[0]), reg(m.q[1])])]); continue
            if op == "FIX":                                 # + 3 * 2^16: no bits left for a fraction
                x = put("FADD", new("F"), [put("FMUL", new("F"), [reg(s[0]), reg(m.q[0])]), reg(("f", struct.unpack("<I", struct.pack("<f", 196608 + struct.unpack("<f", struct.pack("<I", m.q[1][1]))[0]))[0]))])
                put("SHR", d, [x, ("i", 6)]); continue
            if op == "PLACE":                               # a * 16 k + 3 * 2^16 has no bits left for less than a 16th; the bits above the texture's side do not count
                x = put("FADD", new("F"), [put("FMUL", new("F"), [reg(s[0]), reg(("f", struct.unpack("<I", struct.pack("<f", 16 * struct.unpack("<f", struct.pack("<I", m.q[1]))[0]))[0]))]), reg(("f", 0x483FFE00))])
                put("SHR", d, [x, ("i", 2)]); continue
            if op == "SHORT":
                put("FCVTI", d, [reg(s[0])]); continue
            if op == "TX":
                put("LD", d, [reg(s[0])], (0, "g")); continue
            if op == "FLOOR":
                x, r = reg(s[0]), size[id(m)]
                if r and 0 <= r[0] and r[1] < 32768:
                    put("FCVTI", d, [x]); continue
                if m.q == "small" or r and max(map(abs, r)) < 65536:   # x + 3 * 2^16 has no bits left for a fraction: the nearest whole number, 1 less if that is above x
                    k = reg(("f", 0x48400000)); t = put("FADD", new("F"), [x, k]); f = put("FSUB", new("F"), [t, k]); c = put("CMPF.lt", new(), [x, f])
                    put("SUB", d, [put("SUB", new(), [put("SHR", new(), [t, ("i", 6)]), ("i", (0x48400000 >> 6))]), c]); whole[d] = f, c; continue
                i = ftoi(new(), x, None, True); f = itof(new("F"), i, None, True); put("SUB", d, [i, put("CMPF.lt", new(), [x, f])]); continue
            if op.startswith("LDC"):
                x, n = address(reg(s[0]), m.q[0]) if s else (None, m.q[0] // 2); b = put("LDK", new(), [L.slot("const")]); put(op.replace("LDC", "LD"), d, [b if x is None else put("ADD", new(), [b, x])], (n, "g")); continue
            if op in ("CMPF.eq", "CMPF.ne") and s[0] is s[1]:  # is it a number? (the core's comparisons do not know NaN)
                a = put("AND", new(), [s[0], ("i", 0x7FFFFFFF)]); lo = put("CMP.ltu", d if op == "CMPF.eq" else new(), [a, ("i", 0x7F800001)])
                if op == "CMPF.ne":
                    flip(d, lo)
            elif op == "CMPF.lt" and not isinstance(s[0], V) and isinstance(s[1], V) and all(x.op == "BNZ" for x in readers[d]):      # (a number only in place of rt)
                flip(d, two("CMPF.le", new(), s[1], s[0]))
            elif op in ("ADD", "SUB", "AND", "OR", "XOR", "SHL", "SHR", "MUL", "MULHU", "CMP.eq", "CMPF.eq", "CMPF.lt", "CMPF.le"):
                mulhu(d, *map(reg, s)) if op == "MULHU" and NOMULHU else two(op, d, *s)
            elif op in ("CMP.lt", "CMP.ltu"):
                r, no = less(d, s[0], s[1], op[6:])
                if no:
                    flip(d, r)
            elif op in ("CMP.le", "CMP.leu"):               # a <= b: a < b + 1 with a number, else not b < a
                a, b = s; u = op[6:]
                if num(b) and b[1] != (0xFFFFFFFF if u else 0x7FFFFFFF):
                    two("CMP.lt" + u, d, a, ("i", u32(b[1] + 1)))
                else:
                    t = new(); r, no = less(t, b, a, u); put("MOV", d, [r]) if no else flip(d, r)
            elif op == "CMP.ne":
                flip(d, two("CMP.eq", new(), *s))
            elif op in ("CMPF.ne", "CMPF.nlt", "CMPF.nle"):
                flip(d, two("CMPF." + {"ne": "eq", "nlt": "lt", "nle": "le"}[op[5:]], new(), *s))
            elif id(m) in short_ and all(r and -32768 <= r[0] and r[1] < 32768 for r in short_[id(m)]):      # (one instruction, of the lower 16 bits; the upper ones of the result are those that both have there)
                def clean(x):
                    upper0.add(x); return x
                def low(x):
                    if not isinstance(x, V):                # (a number)
                        return reg(("i", x[1] & 0xFFFF))
                    q = src.get(x)
                    if sel.raw:                             # (bits.py sees whether the upper half matters)
                        return low16[x] if x in low16 else same.get(q[1], q[1]) if q and q[0] == "low" else put("SHR", new(), [same.get(q[1], q[1]), ("i", 16)]) if q else x
                    return low16[x] if x in low16 else same.get(q[1], q[1]) if q and q[0] == "low" else clean(put("SHR", new(), [same.get(q[1], q[1]), ("i", 16)])) if q else x
                pos = all(r[0] >= 0 for r in short_[id(m)]); y = [low(x) for x in s]; t = put(op + "16", d if pos else new(), y)
                if not pos:
                    if any(x in upper0 for x in y) and not sel.raw:
                        clean(t)
                    low16[d] = t; put("SUB", d, [put("XOR", new(), [t if t in upper0 else put("AND", new(), [t, ("i", 0xFFFF)]), ("i", 0x8000)]), ("i", 0x8000)])
            elif op in ("MIN", "MAX", "MINU", "MAXU"):
                a, b = s if isinstance(s[0], V) else s[::-1]; u = "u" if op[-1] == "U" else ""
                if num(b):                                  # (a stays where it is, which is often its last use)
                    c = two("CMP.lt" + u, new(), reg(b), a) if op[:3] == "MIN" else two("CMP.lt" + u, new(), a, b); cmov(d, c, b, a)
                elif op[:3] == "MIN":
                    cmov(d, two("CMP.lt" + u, new(), a, b), a, b)
                else:                                       # a < b: b, else a
                    cmov(d, two("CMP.lt" + u, new(), a, b), b, a)
            elif op in ("FMIN", "FMAX"):                    # (the number if a is no number)
                a, b = s if isinstance(s[0], V) else s[::-1]
                c = two("CMPF.lt", new(), reg(b), a) if op == "FMIN" else two("CMPF.lt", new(), a, b); cmov(d, c, b, a)
            elif op == "SAR":                               # x + 2^31 is not negative: shifted, less the shifted 2^31
                x, n = s
                if num(n) and sel.raw:                      # (the same with the sign turned after the shift: bits.py sees more of it)
                    put("SUB", d, [put("XOR", new(), [put("SHR", new(), [reg(x), n]), ("i", S31 >> (n[1] & 31))]), ("i", S31 >> (n[1] & 31))]); continue
                y = put("XOR", new(), [reg(x), ("i", S31)])
                if num(n):
                    put("SUB", d, [put("SHR", new(), [y, n]), ("i", S31 >> (n[1] & 31))])
                else:
                    put("SUB", d, [put("SHR", new(), [y, reg(n)]), put("SHR", new(), [reg(("i", S31)), reg(n)])])
            elif op == "MULHS":                             # less b where a < 0, less a where b < 0
                a, b = reg(s[0]), reg(s[1]); h = mulhu(new(), a, b) if NOMULHU else put("MULHU", new(), [a, b])
                for x, y in ((a, b), (b, a)):
                    h = put("SUB", d if x is b else new(), [h, put("MUL", new(), [put("SHR", new(), [x, ("i", 31)]), y])])
            elif op == "FABS":
                put("AND", d, [reg(s[0]), ("i", 0x7FFFFFFF)])
            elif op == "FNEG":
                put("XOR", d, [reg(s[0]), ("i", S31)])
            elif op == "FMA":                               # (rounds twice as FMA does)
                put("FADD", d, [put("FMUL", new("F"), [reg(s[0]), reg(s[1])]), reg(s[2])])
            elif op == "LDK":
                out.append(m)
            elif sel.raw and op.split(".")[0] in ("LD", "ST"):  # (a C++ shader's: places in 16-bit words already)
                out.append(M(op, d, [reg(x) for x in s], m.q))
            elif op.split(".")[0] in ("LD", "ST", "ATOM", "CAS"):
                k = {"L": 0, "S": 1, "A": 1, "C": 2}[op[0]]; b = [reg(x) for x in s[: len(s) - k]]; v = [reg(x) for x in s[len(s) - k:]]; q = m.q
                if q[1] in "sp":
                    p = L.private() if q[1] == "p" else L.shared()
                    if b:
                        x, n = address(b[0], q[0]); b, q = [put("ADD", new(), [p, x])], (n, q[1])
                    else:
                        b, q = [p], (q[0] // 2, q[1])
                else:
                    if b:
                        x, n = address(b[0], q[0])
                    else:                                   # (an address below 128 KB)
                        assert q[0] % 2 == 0; x, n = reg(("i", 0)), q[0] // 2
                    b, q = [x], (n, "g")
                half.pop(d, None); out.append(M(op, d, b + v, q, m.tied))
            elif op in ("CMOV", "CMOV.F"):
                put(op, d, [cond(s[0]), s[1] if num(s[1]) else reg(s[1])], tied=True)
            elif op in ("MOV", "MOV.F"):
                put(op, d, s)
            elif op in ("BNZ", "BZ") and s[0] in inv:
                out.append(M("BZ" if op == "BNZ" else "BNZ", None, [inv[s[0]]], to=m.to))
            elif op in ("BNZ", "BZ"):
                out.append(M(op, None, [cond(s[0])], to=m.to))
            else:
                m.s = [reg(x) for x in s]; out.append(m)
        l[:] = out
    sel.code[0][1][:0] = L.entry; L.entry = []; fuse(sel, M, V, L)
    if info.get("stage") == "Fragment" and info.get("threads", 16) == 4 and SKIP and not sel.raw:
        unneeded(sel, M, V)
    return L if L.used(sel.code) else None


def unneeded(sel, M, V):
    """a warp of one quad: where a colour is dark for any of several reasons and one of them holds in all four threads, the others are not worked out (a shadow where the light does not reach):
    a vote and a branch of the whole warp, then the rest of the program twice, so nobody waits for anybody"""
    name, l = sel.code[-1]; one = singles(sel, V); use = collections.defaultdict(list); at = {m.d: k for k, m in enumerate(l) if m.d in one}
    if not l or l[-1].op not in ("EMITR", "EMITRZ"):
        return
    for _, b in sel.code:
        for m in b:
            for x in m.reads():
                use[x].append(m)
    best = None
    for sh in (m for m in l if m.op == "SHADE"):
        ors = []; leaves = []; todo = [sh.s[1]]
        while todo:
            x = todo.pop(); m = one.get(x)
            if m is not None and m.op == "OR" and x in at and len(use[x]) == 1 and all(isinstance(y, V) for y in m.s):
                ors.append(m); todo += m.s
            else:
                leaves.append(x)
        for v in leaves if ors else ():
            gone = {id(m) for m in ors}
            for m in reversed(l):                           # (what only they need)
                if m.d in at and use[m.d] and not m.effect() and not m.tied and m.d is not v and all(id(u) in gone for u in use[m.d]):
                    gone.add(id(m))
            if best is None or len(gone) > len(best[0]):
                best = gone, v, sh
    if best is None or len(best[0]) < 6:
        return
    gone, v, sh = best; c = sh.s[1]; late = {c}; tail = []
    for m in l:
        if id(m) not in gone and (m is l[-1] or any(x in late for x in m.reads())):
            tail.append(m); late |= {m.d} - {None}
    if any(m.effect() and m is not l[-1] or m.d is not None and m.d not in at for m in tail):
        return
    new = {m.d: sel.new(m.d.k) for m in tail if m.d is not None}; new[c] = v; t = {id(m) for m in tail}
    dark = [M(m.op, new.get(m.d), [new.get(x, x) if isinstance(x, V) else x for x in m.s], m.q, m.tied, m.to) for m in tail]
    sel.code[-1:] = [(name, [m for m in l if id(m) not in gone | t] + [M("BRALL", None, [v], to=["dark", "lit"])]), ("lit", [m for m in l if id(m) in gone] + tail), ("dark", dark)]


# ---- words
def _imm(x):
    if re.fullmatch(r"#-?\d+", x):
        return u32(int(x[1:]))
    return int(x[3:-1], 16) if x.startswith("#0x") else struct.unpack("<I", struct.pack("<f", float(x[1:])))[0]


def _reg(x):
    return int(x[1:]), int(x[0] == "F")


def encode(line, at=None, pc=None):
    """one line of assembly -> its word, or None: it has none; at: the labels' places, pc: its own (for branches)"""
    op, _, r = line.strip().partition(" "); a = [x.strip() for x in r.split(",")] if r else []; base = op.replace(".F", "") if op not in OP else op
    if op in FP and all(re.fullmatch(r"[RF]\d+", x) for x in a):
        return FP[op] | sum(_reg(x)[0] << k for x, k in zip(a, (23, 18, 13)))
    if op in FMA:
        k = int(a[-1][1:]); return FMA[op] | (k & 15) << 7 | (k >> 4 & 1) << 4 | (k >> 5) << 37 | sum(_reg(x)[0] << k for x, k in zip(a[:-1], (23, 18, 13)))
    if op == "EXIT":
        return 0xF0000000
    if op in ("EMITR", "EMITRZ"):
        return 0x1200 | (op[-1] == "Z") << 4 | _reg(a[0])[0] << 18 | _reg(a[1])[0] << 13
    if op in ("TEX", "SHADE", "MIN16", "MAX16"):
        return {"TEX": 0x100, "SHADE": 0xC00, "MIN16": 0xA00, "MAX16": 0xB00}[op] | sum(_reg(x)[0] << k for x, k in zip(a, (23, 18, 13)))
    if op in ("TEX.L", "TEX.LF"):                           # (bit 6: u, v are F registers)
        return 0x1100 | (op[-1] == "F") << 6 | sum(_reg(x)[0] << k for x, k in zip(a, (23, 18, 13)))
    if op == "VOTE":                                        # CMP rs, R31 (the thread: not the same as a negative number in thread 0)
        return 2 << 28 | _reg(a[0])[0] << 18 | 31 << 13
    if op == "BRALL":                                       # BRp
        return 0x12000000 | (at[a[0]] >> 8) << 12 | at[a[0]] & 255
    if op == "BRV":                                         # BR without a condition, with bit 24: if bit 15 of rs is set in every thread that runs
        return 0x11000000 | _reg(a[0])[0] << 18 | (at[a[1]] >> 8) << 12 | at[a[1]] & 255
    if op == "JOIN":
        return 6 << 28 | 1 << 12 | OP[op] << 7
    if op == "BR":
        return 0x1E000000 | (at[a[0]] >> 8) << 12 | at[a[0]] & 255
    if op in ("BNZ", "BZ"):
        if a[2] == "-":
            return None
        l, j = at[a[1]], at[a[2]]; return (l | (l == j) << 10 | j << 16 | (pc + 1 == j) << 26) << 32 | 6 << 28 | _reg(a[0])[0] << 18 | 1 << 12 | OP[op] << 7
    base = {"BITS": "MOV"}.get(base, base)
    if base not in (*OP, "LD2", "ST2") or any(x[0] in "ct" and "[" in x for x in a):
        return None
    if base in ("LD2", "ST2"):                              # two words of the same 8 bytes, the one at the address into (from) the even register
        r = _reg(a[base == "ST2"])[0]; assert r % 2 == 0 and a[-1] == "@g", line; return encode(line.replace(base, base[:2], 1)) | 1 << (17 if base == "LD2" else 27)
    d = s = t = (0, 0); n = None
    if base in ("LD", "ST"):
        kind = SPACE.index(a[-1][1])
        ad = a[0 if base == "ST" else 1][1:-1].split(" + "); s = _reg(ad[0]); n = u32(int(ad[1][1:])) if len(ad) > 1 else 0
        if base == "ST":
            t = _reg(a[1]); d = (kind, 0)
        else:
            d = _reg(a[0]); t = (kind, 0)
        return n << 32 | 6 << 28 | d[0] << 23 | s[0] << 18 | t[0] << 13 | (base == "LD") << 12 | OP[base] << 7 | t[1] << 5 | d[1] << 4
    d = _reg(a[0]); x = a[-1]
    if x[0] == "#":
        n = _imm(x)
    else:
        t = _reg(x)
    if base not in ("MOV", "LDK"):
        s = _reg(a[1])
    return (n or 0) << 32 | 6 << 28 | d[0] << 23 | s[0] << 18 | t[0] << 13 | (n is not None) << 12 | OP[base] << 7 | s[1] << 6 | t[1] << 5 | d[1] << 4


def decode(w, name=None):
    """a word -> the line that core32.py would write; name: labels by place"""
    if w >> 28 & 15 == 0 and w & 0x1FEF == 0x1200:
        return f"EMITR{'Z' * (w >> 4 & 1)} R{w >> 18 & 31}, R{w >> 13 & 31}"
    if w >> 28 & 15 == 0 and w & 0x1FFF in (0x100, 0x1100, 0x1140, 0xC00, 0xA00, 0xB00):
        k = 'F' if w & 0x1FFF == 0x1140 else 'R'; return f"{({0x100: 'TEX', 0x1100: 'TEX.L', 0x1140: 'TEX.LF', 0xC00: 'SHADE', 0xA00: 'MIN16', 0xB00: 'MAX16'})[w & 0x1FFF]} R{w >> 23 & 31}, {k}{w >> 18 & 31}, {k}{w >> 13 & 31}"
    if w >> 28 & 15 == 2 and w & 0xF83FFFF == 31 << 13:
        return f"VOTE R{w >> 18 & 31}"
    if w >> 24 & 255 == 0x11:
        return f"BRV R{w >> 18 & 31}, {name[(w >> 12 & 3) << 8 | w & 255]}"
    if w >> 28 & 15 == 1:
        return f"{'BRALL' if w >> 25 & 7 == 1 else 'BR'} {name[(w >> 12 & 3) << 8 | w & 255]}"
    if w == 0xF0000000:
        return "EXIT"
    for op, k in FMA.items():
        if w >> 32 in (0, 32) and w & 0xF0001860 == k:
            return f"{op} " + ", ".join(f"{q}{w >> x & 31}" for q, x in zip({"FMAC": "FF", "FMAI": "RFF"}.get(op, "FFF"), (23, 18, 13))) + f", #{w >> 7 & 15 | (w >> 4 & 1) << 4 | w >> 32}"
    for op, k in FP.items():
        if w & 0xF0001FFF == k and w >> 32 == 0:
            return f"{op} " + ", ".join(f"{q}{w >> x & 31}" for q, x in zip({"FCVTU": "FR", "FCVTS": "FR", "FCVTI": "RF", "FMULI": "RFF"}.get(op, "FFF"), (23, 18) if k >> 28 == 14 else (23, 18, 13)))
    if w >> 28 & 15 != 6 or w >> 7 & 31 not in NAME:
        raise Err(f"no word of the first stage: {w:016x}")
    if NAME[w >> 7 & 31] == "JOIN":
        return "JOIN"
    n, op = w >> 32, NAME[w >> 7 & 31]; reg = lambda at, f: f"{'RF'[w >> f & 1]}{w >> at & 31}"; d, s, t = reg(23, 4), reg(18, 6), reg(13, 5); i = n - 2 ** 32 if n >> 31 else n
    if op in ("LD", "ST"):
        two = "2" * (w >> (17 if op == "LD" else 27) & 1)
        ad = f"[{s} + #{i}]" if i else f"[{s}]"
        return f"ST{two}{'.F' if t[0] == 'F' else ''} {ad}, {t}, @{SPACE[w >> 23 & 3]}" if op == "ST" else f"LD{two}{'.F' if d[0] == 'F' else ''} {d}, {ad}, @{SPACE[w >> 13 & 3]}"
    fnum = op in ("MOV", "CMOV") and d[0] == "F" or op.startswith("CMPF")
    x = (f"#0x{n:08x}f" if fnum else f"#{i}") if w >> 12 & 1 else t
    if op in ("BNZ", "BZ"):
        assert (n >> 10 & 1) == ((n & 1023) == (n >> 16 & 1023)); return f"{op} {s}, {name[n & 1023]}, {name[n >> 16 & 1023]}"
    if op == "LDK":
        return f"LDK {d}, {x}"
    if op == "MOV":
        return f"{'MOV' + ('.F' if d[0] == 'F' else '') if w >> 12 & 1 or d[0] == t[0] else 'BITS' + ('.F' if d[0] == 'F' else '')} {d}, {x}"
    return f"{op}{'.F' if op == 'CMOV' and d[0] == 'F' else ''} {d}, {s}, {x}"


def words(text, base=0):
    """-> [(line, its word or None)]; labels: (line, None) too; base: where the program starts (branches are absolute)"""
    at, pc, out = {}, 0, []; lines = [l for l in text.split("\n") if l.strip()]
    for l in lines:
        if l.endswith(":"):
            at[l[:-1]] = pc + base
        else:
            pc += 1
    assert base + pc <= 1024, "more than 1024 instructions"; pc = base
    for l in lines:
        if l.endswith(":"):
            out.append((l, None))
        else:
            out.append((l, encode(l, at, pc))); pc += 1
    return out


def through_words(text):
    """the assembly with every line that has a word read back from it -> (text, lines with a word, the operations without one)"""
    out, n, rest, pc, name = [], 0, {}, 0, {}; w = words(text)
    for l, _ in w:
        if l.endswith(":"):
            name[pc] = l[:-1]
        else:
            pc += 1
    for l, x in w:
        if l.endswith(":"):
            out.append(l)
        elif x is None:
            k = l.split()[0]; rest[k] = rest.get(k, 0) + 1; out.append(l)
        else:
            assert x >> 64 == 0; out.append("    " + decode(x, name)); n += 1
    return "\n".join(out), n, rest
