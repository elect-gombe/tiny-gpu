"""The 138K core's own form of core32.py's instructions: what it does not have is split up (legal), and what its first stage has becomes 64-bit words (encode, decode).

  [63:32] number   [31:28] 6   [27:23] rd   [22:18] rs   [17:13] rt   [12] the number instead of rt   [11:7] operation   [6] rs, [5] rt, [4] rd is an F register   [3:0] wait number (sim/sbann.py)
> The words follow what the session that builds the circuit wrote on 2026-12-25; not checked against a circuit yet."""
import collections
import math
import re
import struct

from spirv import Err

OP = {n: k for k, n in enumerate("ADD SUB AND OR XOR SHL SHR MUL MULHU CMP.eq CMP.lt CMP.ltu CMOV MOV CMPF.eq CMPF.lt CMPF.le LD ST LDK BNZ BZ JOIN".split())}
NAME = {k: n for n, k in OP.items()}
FP = {"FADD": 0xA0001000, "FSUB": 0xB0001000, "FMUL": 0xC0001000, "FRCP": 0xE0001C00, "FCVTU": 0xE0001200, "FCVTS": 0xE0001000, "FCVTI": 0xE0001400}      # (the words that the core has had: .32)
NREG = (29, 32)                                             # R29: block, R30: threads of a warp, R31: thread
SWAP = ("ADD", "AND", "OR", "XOR", "MUL", "MULHU", "CMP.eq", "CMPF.eq", "FADD", "FMUL")
S31 = 0x80000000
u32 = lambda x: x & 0xFFFFFFFF
s32 = lambda x: x - (1 << 32) if x >> 31 else x


REGION = 0x10000                                            # region 1 of the memory (16-bit words): the copy of the constant memory, shared memory, the threads' own
SPACE = "gsp"


class Launch:
    """what a launch gives the program: slots (c[16] .. c[31]), registers that are filled at the start, the threads' own memory"""
    def __init__(self, sel, M, V, info):
        self.sel, self.M, self.V, self.info = sel, M, V, info; self.slots = []; self.pins = {}; self.entry = []; self.made = {}; uses = collections.Counter(); more = {("private",)}
        for _, l in sel.code:
            for m in l:
                uses.update(x[1] for x in m.s if not isinstance(x, V) and x[0] == "c")
                if m.op.startswith("LDC"):
                    more.add(("const",))
                if m.op == "TEXEL":
                    uses.update((("half", m.q), ("pitch", m.q)))
                if m.op == "SR" and m.q in ("wgx", "wgy", "wgz", "vertex", "instance", "vout"):
                    more.add(("sr", m.q)); more |= {("srhalf", "vout")} if m.q == "vout" else set()
                if isinstance(m.q, tuple) and m.q[1] == "s":
                    more.add(("shared",))
        if len(uses) + len(more) > 16:
            more.add(("const",))
        self.fixed = {b for b, _ in uses.most_common(16 - len(more))}; self.room = 16 - len(more) - len(self.fixed); self.threads = info.get("threads", 16); self.tri = info.get("tri", 0)
        # where a thread's value for its quad is kept until its neighbour has read it (after the arrays, before what Alloc spills)
        self.quad = sel.frame; most = 0
        for _, l in sel.code:
            last = {m.s[0]: k for k, m in enumerate(l) if m.op == "QUAD"}; now = set()
            for k, m in enumerate(l):
                if m.op == "QUAD":
                    now.add(m.s[0]); most = max(most, len(now)); now -= {x for x in now if last[x] <= k}
        sel.frame += 4 * most

    def slot(self, *k):
        if k not in self.slots:
            self.slots.append(k); assert len(self.slots) <= 16
        return ("i", 16 + self.slots.index(k))

    def given(self, k):
        """can the driver give this one too?"""
        if k not in self.slots and k not in self.fixed:
            if self.room <= 0:
                return False
            self.fixed.add(k); self.room -= 1
        return True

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

    def private(self, other=0):
        """(R30: threads of a warp, above them the number of the warp's place times that: what runs at the same time has places of its own). other: 1, 2: of the quad's other thread in x, y"""
        own = self.at_entry("own", lambda p: p("ADD", [p("SHR", [self.pin("R", 30), ("i", 16)]), self.pin("R", 31)])); base = self.at_entry("base", lambda p: p("LDK", [self.slot("private")]))
        return self.at_entry(f"private{other}", lambda p: p("ADD", [p("MUL", [p("XOR", [own, ("i", other)]) if other else own, ("stride", 0)]), base]))

    def side(self, k):
        """the sign bit where a thread is the right (0) or the lower (1) one of its pair: threads 0 1 above 2 3"""
        return self.at_entry(f"side{k}", lambda p: p("SHL", [self.pin("R", 31), ("i", 31)]) if k == 0 else p("SHL", [p("SHR", [self.pin("R", 31), ("i", 1)]), ("i", 31)]))

    def shared(self):
        g = self.group(); return self.at_entry("shared", lambda p: p("ADD", [p("MUL", [g, ("i", (self.info["shared"] + 3 & ~3) // 2)]), p("LDK", [self.slot("shared")])]))

    def spilled(self, code):
        """the pointer to the threads' own memory, for Alloc.spill"""
        self.entry = []; v = self.private(); v.temp = True; code[0][1][:0] = self.entry; self.entry = []; return v


INF = float("inf")


def aligned(b):
    """does this word of the constant memory hold the address of something? (the driver keeps to 4 bytes)"""
    return b == 148 or 160 <= b < 192 or b >= 192 and b % 16 == 0


class Range:
    """what a register's number can be at most, where that is easy to see: (least, greatest) or None"""
    def __init__(self, defs, V, local):
        self.defs, self.V, self.local, self.memo = defs, V, local, {}

    def __call__(self, x):
        if not isinstance(x, self.V):
            return (s32(x[1]),) * 2 if x[0] == "i" else (struct.unpack("<f", struct.pack("<I", x[1]))[0],) * 2 if x[0] == "f" else None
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


def legal(sel, M, V, info):
    """rewrites the selected blocks: numbers only in place of rt, constant memory by a MOV of its own, addresses of @g in 16-bit words, conditions 0 or 1, conversions in parts -> Launch"""
    ends = [l for _, l in sel.code if l and l[-1].op == "EXIT"]          # one way out, where all threads meet
    if len(ends) > 1:
        for l in ends:
            l[-1] = M("BR", to=["exit"])
        sel.code.append(("exit", [M("EXIT")]))
    inv = {}; defs = {}; L = Launch(sel, M, V, info); rng = Range(defs, V, math.prod(info.get("local") or (1,)))
    for _, l in sel.code:
        for m in l:
            if isinstance(m.d, V):
                defs.setdefault(m.d, []).append(m)
    truth = set(defs)                                       # registers that are always 0 or 1: all, less those that something else is written to
    ok = lambda x: x in truth if isinstance(x, V) else x in (("i", 0), ("i", 1))
    def bit(m):
        return m.op[:4] == "CMP." or m.op[:5] == "CMPF." or m.op in ("MOV", "XOR", "OR", "MIN", "MAX", "MINU", "MAXU", "MUL") and all(ok(x) for x in m.s) or m.op == "AND" and any(ok(x) for x in m.s) or m.op == "CMOV" and ok(m.s[1])
    while True:
        no = {d for d in truth if not all(bit(m) for m in defs[d])}
        if not no:
            break
        truth -= no
    lone = lambda x: defs[x][0].s[0] if isinstance(x, V) and len(defs.get(x, ())) == 1 and defs[x][0].op == "MOV" and not isinstance(defs[x][0].s[0], V) and defs[x][0].s[0][0] == "i" else None
    for _, l in sel.code:                                   # a number that got a register because the other operand is none either: here that one needs the register
        for m in l:
            if len(m.s) == 2 and m.op in ("ADD", "SUB", "AND", "OR", "XOR", "SHL", "SHR", "SAR", "MUL", "MULHU") or m.op[:4] == "CMP." and len(m.s) == 2:
                a, b = m.s
                if lone(b) and (isinstance(a, V) or a[0] in "ct"):
                    m.s = [a, lone(b)]
                elif lone(a) and m.op in SWAP and (isinstance(b, V) or b[0] in "ct"):
                    m.s = [b, lone(a)]
    use = collections.Counter(x for _, l in sel.code for m in l for x in m.reads())
    size = {id(m): rng(m.s[0]) for _, l in sel.code for m in l if m.op in ("ITOF", "UTOF", "FTOI", "FTOU", "FLOOR")}
    same = {}                                               # a register that holds what another one has already
    for _, l in sel.code:
        out = []; near = {}; half = {}; whole = {}; part = {}; free = list(range(sel.frame - 4, L.quad - 4, -4)); place = {}; last = {m.s[0]: k for k, m in enumerate(l) if m.op == "QUAD"}
        def new(k="R"):
            return sel.new(k)
        def put(op, d, s, q=None, tied=False):
            half.pop(d, None)
            for k in [k for k in part if d in k]:
                del part[k]
            if op in ("MOV", "MOV.F") and not isinstance(s[0], V) and s[0][0] in "ct":
                k = s[0]
                if k[0] == "t" and (k[1] < 15 or L.tri <= 16):
                    op, s = "LDK", [("i", k[1])]
                elif k[0] == "t":                           # (a triangle has 16 numbers: the last is the address of the rest, in 16-bit words)
                    near["rest"] = near.get("rest") or put("LDK", new(), [("i", 15)]); op, s, q = "LD.F" if d.k == "F" else "LD", [near["rest"]], (2 * (k[1] - 15), "g")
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
                if x[0] == "c" and aligned(x[1]) and (k in near or L.given(k)):
                    if k not in near:
                        near[k] = put("LDK", new(), [L.slot(*k)])
                    return near[k]
                x = reg(x)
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
        def times2(x):
            """a texel's x or y: (register, number) of a sum"""
            m = look(x) if isinstance(x, V) else None
            if num(x):
                return None, s32(x[1])
            return (same.get(m.s[0], m.s[0]), s32(m.s[1][1])) if m and m.op == "ADD" and isinstance(m.s[0], V) and num(m.s[1]) else (reg(x), 0)
        def texel(d, x, y, k):
            """a texel's address, in 16-bit words: (y * width + x) * 2 + the image's; rows and columns are made once for the block"""
            y = y if num(y) else reg(y); p = near.get(("pitch", k))
            if p is None:
                if L.given(("pitch", k)):
                    p = put("LDK", new(), [L.slot("pitch", k)])
                else:
                    p = put("SHL", new(), [put("AND", new(), [reg(("c", k + 8, "R")), ("i", 65535)]), ("i", 1)])
                near[("pitch", k)] = p
            if (y, k) not in part:
                part[y, k] = put("ADD", new(), [two("MUL", new(), y, p), halved(("c", k, "R"))])
            x, n = times2(x); r = part[y, k]
            if x is not None and ("x", x) not in part:
                part["x", x] = put("SHL", new(), [x, ("i", 1)])
            return put("LD", d, [r if x is None else put("ADD", new(), [r, part["x", x]])], (2 * n, "g"))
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
                return put("FCVTS", d, [x])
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
        for at, m in enumerate(l):
            was = m.s; m.s = [same.get(x, x) if isinstance(x, V) else x for x in m.s]; op, d, s = m.op, m.d, m.s
            if op == "TEXEL":
                texel(d, s[0], s[1], m.q); continue
            if op == "QUAD":                                # the thread's own value into its own memory, then the neighbour's from there: a warp's loads and stores keep their order
                if was[0] not in place:
                    place[was[0]] = free.pop(); put("ST.F", None, [L.private(), reg(s[0])], (place[was[0]] // 2, "p"))
                put("LD.F", d, [L.private({"x": 1, "y": 2}[m.q])], (place[was[0]] // 2, "p"))
                if last[was[0]] == at:
                    free.append(place[was[0]])
                continue
            if op == "SR" and m.q in ("qsx", "qsy"):
                put("MOV", d, [L.side(m.q == "qsy")]); continue
            if op == "BARRIER" and L.threads % math.prod(info.get("local") or (1,)) == 0:
                continue                                    # (a work group is in one warp, whose threads have met here)
            if op in ("MOV", "MOV.F") and not isinstance(s[0], V) and s[0][0] in "ct" and len(defs[d]) == 1 and s[0][-1] == d.k:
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
            if op in ("ITOF", "UTOF"):
                if s[0] in whole and op == "ITOF":          # (of a floor: it is there already, but for the 1)
                    f, c = whole[s[0]]; put("FSUB", d, [f, put("FCVTU", new("F"), [c])])
                else:
                    itof(d, s[0], size[id(m)], op == "ITOF")
                continue
            if op in ("FTOI", "FTOU"):
                ftoi(d, s[0], size[id(m)], op == "FTOI"); continue
            if op == "FLOOR":
                x, r = reg(s[0]), size[id(m)]
                if r and 0 <= r[0] and r[1] < 32768:
                    put("FCVTI", d, [x]); continue
                if m.q == "small" or r and max(map(abs, r)) < 65536:   # x + 3 * 2^16 has no bits left for a fraction: the nearest whole number, 1 less if that is above x
                    k = reg(("f", 0x48400000)); t = put("FADD", new("F"), [x, k]); f = put("FSUB", new("F"), [t, k]); c = put("CMPF.lt", new(), [x, f])
                    put("SUB", d, [put("SUB", new(), [put("SHR", new(), [t, ("i", 6)]), ("i", (0x48400000 >> 6))]), c]); whole[d] = f, c; continue
                i = ftoi(new(), x, None, True); f = itof(new("F"), i, None, True); put("SUB", d, [i, put("CMPF.lt", new(), [x, f])]); continue
            if op.startswith("LDC"):
                x, n = address(reg(s[0]), m.q[0]) if s else (None, m.q[0] // 2); b = near["const"] = near.get("const") or put("LDK", new(), [L.slot("const")])
                if x is not None:
                    b = part["const", x] = part.get(("const", x)) or put("ADD", new(), [b, x])
                put(op.replace("LDC", "LD"), d, [b], (n, "g")); continue
            if op in ("CMPF.eq", "CMPF.ne") and s[0] is s[1]:  # is it a number? (the core's comparisons do not know NaN)
                a = put("AND", new(), [s[0], ("i", 0x7FFFFFFF)]); lo = put("CMP.ltu", d if op == "CMPF.eq" else new(), [a, ("i", 0x7F800001)])
                if op == "CMPF.ne":
                    flip(d, lo)
            elif op in ("ADD", "SUB", "AND", "OR", "XOR", "SHL", "SHR", "MUL", "MULHU", "CMP.eq", "CMPF.eq", "CMPF.lt", "CMPF.le"):
                two(op, d, *s)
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
            elif op in ("MIN", "MAX", "MINU", "MAXU"):
                a, b = s if isinstance(s[0], V) else s[::-1]; u = "u" if op[-1] == "U" else ""
                if isinstance(b, V) and use[a] > 1 and use[b] == 1:
                    a, b = b, a
                if isinstance(b, V) and use[a] == 1:        # (what nobody needs any more is changed where it is: no MOV)
                    cmov(d, two("CMP.lt" + u, new(), b, a) if op[:3] == "MIN" else two("CMP.lt" + u, new(), a, b), b, a)
                elif op[:3] == "MIN":
                    cmov(d, two("CMP.lt" + u, new(), a, b), a, b)
                else:                                       # a < b: b, else a
                    cmov(d, two("CMP.lt" + u, new(), a, b), b, a)
            elif op in ("FMIN", "FMAX"):                    # (the number if a is no number)
                a, b = s if isinstance(s[0], V) else s[::-1]
                if num(b):                                  # (changed where it is, too)
                    cmov(d, two("CMPF.lt", new(), reg(b), a) if op == "FMIN" else two("CMPF.lt", new(), a, b), b, a); continue
                c = two("CMPF.lt", new(), a, b) if op == "FMIN" else two("CMPF.lt", new(), reg(b), a); cmov(d, c, a, b)
            elif op == "SAR":                               # x + 2^31 is not negative: shifted, less the shifted 2^31
                x, n = s; y = put("XOR", new(), [reg(x), ("i", S31)])
                if num(n):
                    put("SUB", d, [put("SHR", new(), [y, n]), ("i", S31 >> (n[1] & 31))])
                else:
                    put("SUB", d, [put("SHR", new(), [y, reg(n)]), put("SHR", new(), [reg(("i", S31)), reg(n)])])
            elif op == "MULHS":                             # less b where a < 0, less a where b < 0
                a, b = reg(s[0]), reg(s[1]); h = put("MULHU", new(), [a, b])
                for x, y in ((a, b), (b, a)):
                    h = put("SUB", d if x is b else new(), [h, put("MUL", new(), [put("SHR", new(), [x, ("i", 31)]), y])])
            elif op == "FABS":
                put("AND", d, [reg(s[0]), ("i", 0x7FFFFFFF)])
            elif op == "FNEG":
                put("XOR", d, [reg(s[0]), ("i", S31)])
            elif op == "FMA":                               # (rounds twice as FMA does)
                put("FADD", d, [put("FMUL", new("F"), [reg(s[0]), reg(s[1])]), reg(s[2])])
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
    sel.code[0][1][:0] = L.entry; L.entry = []; return L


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
    if op == "EXIT":
        return 0xF0000000
    if op in ("EMIT", "EMITR"):
        return _reg(a[0])[0] << 18 | _reg(a[1])[0] << 13 | (op == "EMITR") << 12 | 2 << 8
    if op == "JOIN":
        return 6 << 28 | 1 << 12 | OP[op] << 7
    if op == "BR":
        return 0x1E000000 | (at[a[0]] >> 8) << 12 | at[a[0]] & 255
    if op in ("BNZ", "BZ"):
        if a[2] == "-":
            return None
        l, j = at[a[1]], at[a[2]]; return (l | (l == j) << 10 | j << 16 | (pc + 1 == j) << 26) << 32 | 6 << 28 | _reg(a[0])[0] << 18 | 1 << 12 | OP[op] << 7
    base = {"BITS": "MOV"}.get(base, base)
    if base not in OP or any(x[0] in "ct" and "[" in x for x in a):
        return None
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
    if w >> 28 & 15 == 1:
        return f"BR {name[(w >> 12 & 3) << 8 | w & 255]}"
    if w == 0xF0000000:
        return "EXIT"
    if w & ~0x7FF000 == 0x200 and w >> 12 << 12 == w & 0x7FF000:
        return f"EMIT{'R' if w >> 12 & 1 else ''} R{w >> 18 & 31}, R{w >> 13 & 31}"
    for op, k in FP.items():
        if w & 0xF0001FFF == k and w >> 32 == 0:
            return f"{op} " + ", ".join(f"{q}{w >> x & 31}" for q, x in zip({"FCVTU": "FR", "FCVTS": "FR", "FCVTI": "RF"}.get(op, "FFF"), (23, 18) if k >> 28 == 14 else (23, 18, 13)))
    if w >> 28 & 15 != 6 or w >> 7 & 31 not in NAME:
        raise Err(f"no word of the first stage: {w:016x}")
    if NAME[w >> 7 & 31] == "JOIN":
        return "JOIN"
    n, op = w >> 32, NAME[w >> 7 & 31]; reg = lambda at, f: f"{'RF'[w >> f & 1]}{w >> at & 31}"; d, s, t = reg(23, 4), reg(18, 6), reg(13, 5); i = n - 2 ** 32 if n >> 31 else n
    if op in ("LD", "ST"):
        ad = f"[{s} + #{i}]" if i else f"[{s}]"
        return f"ST{'.F' if t[0] == 'F' else ''} {ad}, {t}, @{SPACE[w >> 23 & 3]}" if op == "ST" else f"LD{'.F' if d[0] == 'F' else ''} {d}, {ad}, @{SPACE[w >> 13 & 3]}"
    fnum = op in ("MOV", "CMOV") and d[0] == "F" or op.startswith("CMPF")
    x = (f"#0x{n:08x}f" if fnum else f"#{i}") if w >> 12 & 1 else t
    if op in ("BNZ", "BZ"):
        assert (n >> 10 & 1) == ((n & 1023) == (n >> 16 & 1023)); return f"{op} {s}, {name[n & 1023]}, {name[n >> 16 & 1023]}"
    if op == "LDK":
        return f"LDK {d}, {x}"
    if op == "MOV":
        return f"{'MOV' + ('.F' if d[0] == 'F' else '') if w >> 12 & 1 or d[0] == t[0] else 'BITS' + ('.F' if d[0] == 'F' else '')} {d}, {x}"
    return f"{op}{'.F' if op == 'CMOV' and d[0] == 'F' else ''} {d}, {s}, {x}"


def words(text):
    """-> [(line, its word or None)]; labels: (line, None) too"""
    at, pc, out = {}, 0, []; lines = [l for l in text.split("\n") if l.strip()]
    for l in lines:
        if l.endswith(":"):
            at[l[:-1]] = pc
        else:
            pc += 1
    if pc > 1024:
        raise Err(f"{pc} instructions: the 138K core's programs have at most 1024")
    pc = 0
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
