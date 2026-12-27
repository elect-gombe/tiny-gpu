#!/usr/bin/env python3
"""Shader compiler for the core with 32-bit integers (I32 = 1, the Tang Nano 20K build): C++ (tgpu.h) -> clang -O2 (LLVM IR, armv7) -> the core's 64-bit instructions.

  python3 tools/shc32/shc32.py FILE.cpp [-f NAME] [-D X=1] [-o out.s] [-v]     assembly for syn/host/mcu/gpuasm.py, in its final order; -v: counts to stderr
  compile_shader(path, name, defs) -> Program: text, words (without wait fields), info

> clang: inlining, constant folding, common subexpressions, loops. This file: which instructions. tools/spv (used as it is): the reader of the IR (llir.py), registers and
  branches (core32.Alloc), the words (k138.py). order.py: the order.
> Results are bit-exact to the source: no contraction or reassociation of floating point (FMA rounds twice, like a product and a sum).
> What saves instructions here: only the bits of a number that somebody reads are made right (demand); FCVTI's and TEX's upper halves are known to be 0; a condition may be kept as
  its opposite or as bit 0 of a number; a shift that only brings a sign down goes; numbers added to an address go into the instruction."""
import argparse
import collections
import math
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
sys.path[:0] = [HERE, os.path.join(ROOT, "tools", "spv"), os.path.join(ROOT, "sim")]
import core32                                               # noqa: E402
import k138                                                 # noqa: E402
from core32 import F, I, M, V                               # noqa: E402
from irread import Ins                                      # noqa: E402  (tools/shc: llir.py puts it on the path)
from llir import Reader                                     # noqa: E402
from spirv import Err                                       # noqa: E402

CLANG = os.environ.get("SHC_CLANG", "clang")
FLAGS = ["--target=armv7-none-eabi", "-std=c++20", "-O2", "-ffreestanding", "-fno-exceptions", "-fno-rtti", "-fwrapv", "-ffp-contract=off", "-fno-math-errno", "-fno-vectorize", "-fno-slp-vectorize", "-fno-strict-aliasing",
         "-fno-jump-tables", "-fno-finite-loops", "-fno-discard-value-names", "-mllvm", "-unroll-runtime=false", "-mllvm", "-replexitval=never", "-Wall", "-Wno-unknown-attributes", "-Wno-builtin-requires-header"]
LOOSE = ["-fassociative-math", "-freciprocal-math", "-fno-signed-zeros", "-fno-trapping-math"]          # --fast
ALL, S31 = 0xFFFFFFFF, 0x80000000
u32 = lambda x: x & ALL
s32 = lambda x: x - (1 << 32) if x >> 31 else x
low = lambda n: (1 << n) - 1
bits = lambda f: struct.unpack("<I", struct.pack("<f", f))[0]
NEGZERO = ("f", S31)                                        # x + (-0) is x, whatever x is
SPACE = "gsp"
NREG = {I: 29, F: 32}
S16 = (-32768, 32767)


def seen_back(flow, t):
    """the blocks that can be reached from t"""
    seen, todo = set(), list(flow[t])
    while todo:
        x = todo.pop()
        if x not in seen:
            seen.add(x); todo += flow[x]
    return seen


class Launch:
    """what core32.Alloc wants to know of a launch: registers that are filled at the start; there is no memory for registers that do not fit"""
    def __init__(self):
        self.pins, self.slots, self.made = {}, [], {}

    def spilled(self, code):
        raise Err("not enough registers")


class Select(core32.Select):
    def __init__(self, r, fn, slots=(), each=False, ahead=0):
        """slots: places in C[16 ..] that are free for numbers of the source that something is multiplied by; each: numbers get a register in every block that wants them, not one for the whole program;
        ahead: so many copies that one way out of a branch needs are made before it, by all threads: that way needs no block of its own then"""
        self.ahead, self.early = ahead, set()
        self.fn, self.pixel = fn, fn.startswith("px_"); self.nv = 0; self.launch = Launch(); self.each = each
        self.blocks = self.sorted(r.function(fn)); self.code = []; self.out = []; self.val = {}; self.words = []; self.frame = 0; self.preds = {}
        self.ir = {i.name: i for _, l in self.blocks for i in l if i.name}; self.ty = {k: i.ty for k, i in self.ir.items()}
        self.user = collections.defaultdict(list); self.rng_, self.zero = {}, {}; self.near = {}; self.lits = {}; self.conds = {}; self.quick = {}
        for _, l in self.blocks:
            for i in l:
                for a in i.a:
                    if isinstance(a, str):
                        self.user[a].append(i)
        self.arguments(r); self.clean(); self.widen(); self.place(slots); self.demand()
        for _, l in self.blocks:
            for i in l:
                if i.op == "phi":
                    self.val[i.name] = self.new(F if i.ty == "float" else I)
        for b, l in self.blocks:
            self.out = []; self.code.append((b, self.out)); self.near = {}
            for i in l:
                if i.op not in ("br", "switch", "ret"):
                    self.ins(i)
            self.end(b, l[-1])
        self.literals(); self.numbering(); self.finish()

    # ---- what is known of the program before instructions are chosen
    def arguments(self, r):
        import re
        m = re.search(r"^define [^\n]*@" + self.fn + r"\(([^\n]*)\)[^\n]*\{$", r.text, re.M); a = [x for x in m[1].split(", ") if x]
        if not self.pixel and a:
            raise Err("a kernel has no arguments")
        t = [x.split()[0] for x in a]
        if self.pixel and t not in (["float"] * 2, ["float"] * 2 + ["i32"] * 2):
            raise Err("a pixel shader has (float x, float y) or (float x, float y, int px, int py)")
        for x, (k, n) in zip(a, ((F, 0), (F, 1), (I, 2), (I, 3))):
            name = x.split()[-1][1:]; self.val[name] = self.pin(k, n); self.ty[name] = "float" if k == F else "i32"; self.rng_[name] = (0, 65535) if k == I else None

    def pin(self, k, n):
        v = next((v for v, c in self.launch.pins.items() if (v.k, c) == (k, n)), None)
        if v is None:
            v = self.new(k); self.launch.pins[v] = n; self.zero[v] = 0xFFFFFF00 if (k, n) == (I, 29) else 0xFFFFFFF0 if (k, n) == (I, 31) else 0
        return v

    def clean(self):
        """calls that are operations: freeze goes"""
        for _, l in self.blocks:
            for i in l:
                if i.op in ("load", "store", "alloca", "gep", "atomicrmw", "cmpxchg"):
                    raise Err("an array or a variable in memory: only mem and ring are there (an array whose index is known when the shader is compiled is fine: UNROLL)")
                if i.op == "call" and i.x.startswith("llvm.") and i.x.split(".")[1] not in ("smin", "smax", "umin", "umax", "abs", "fabs", "fshl", "fshr"):
                    raise Err(f"not supported: {i.x}")
                if i.op in ("sdiv", "udiv", "srem", "urem", "frem"):
                    raise Err(f"not supported: {i.op} (the core divides floats only)")

    def widen(self):
        """a comparison of i16 or i8, which some versions of clang leave: of the numbers shifted up to bit 31, so that signs and carries are where the others have them"""
        for _, l in self.blocks:
            for i in [i for i in l if i.op == "icmp" and i.ta[0] in ("i16", "i8")]:
                k = 32 - int(i.ta[0][1:]); s = []
                for a in i.a:
                    if isinstance(a, tuple):
                        s.append(("i", u32(a[1] << k))); continue
                    j = Ins("shl", "i32", [a, ("i", k)], None, f"{i.name}.up{len(s)}"); l.insert(l.index(i), j); self.ir[j.name] = j; self.ty[j.name] = "i32"
                    self.user[a] = [u for u in self.user[a] if u is not i] + [j]; self.user[j.name].append(i); s.append(j.name)
                i.a, i.ta = s, ("i32",) * len(i.ta)

    def factor_of(self, a):
        """a number of C as an operand: its place, or None"""
        if isinstance(a, tuple):
            return self.lits.get(a) if a[0] == "f" else None
        i = self.ir.get(a); return i.a[0][1] if i is not None and i.op == "call" and i.x == "__tg_cf" and isinstance(i.a[0], tuple) else None

    def place(self, slots):
        n = collections.Counter(a for i in self.ir.values() if i.op == "fmul" for a in i.a if isinstance(a, tuple)); free = list(slots)
        for a, _ in n.most_common(len(free)):
            self.lits[a] = 16 + free.pop(0)

    def range(self, a):
        """the least and the greatest number (signed) an integer can be, where that is easy to see, else None"""
        if isinstance(a, tuple):
            return (s32(a[1]),) * 2 if a[0] == "i" else None
        if a not in self.rng_:
            self.rng_[a] = None; self.rng_[a] = self.range_(self.ir[a])
        return self.rng_[a]

    def range_(self, i):
        op, R = i.op, self.range; fit = lambda a, b: (a, b) if -2 ** 31 <= a and b < 2 ** 31 else None
        if i.ty == "i1":
            return 0, 1
        k = i.a[1][1] if len(i.a) > 1 and isinstance(i.a[1], tuple) else None
        if op == "call":
            f = i.x.split(".")
            if i.x in ("__tg_fcvti", "__tg_tex"):
                return 0, 65535
            if i.x == "__tg_block":
                return 0, 255
            if i.x == "__tg_thread":
                return 0, 15
            if i.x == "__tg_keep":
                return R(i.a[0])
            if f[0] == "llvm" and f[1] in ("smin", "smax", "umin", "umax"):
                a, b = R(i.a[0]), R(i.a[1])
                if f[1][0] == "u" and not (a and b and a[0] >= 0 <= b[0]):
                    return next(((0, q[1]) for q in (a, b) if f[1] == "umin" and q and q[0] >= 0), None)
                g = min if f[1][1:] == "min" else max
                return (g(a[0], b[0]), g(a[1], b[1])) if a and b else None
            return None
        if op in ("zext", "freeze", "trunc") :
            return R(i.a[0])
        if op == "sext":
            return -1, 0
        if op == "select":
            a, b = R(i.a[1]), R(i.a[2]); return (min(a[0], b[0]), max(a[1], b[1])) if a and b else None
        if op == "and":
            r = [q[1] for q in map(R, i.a) if q and q[0] >= 0]; return (0, min(r)) if r else None
        if op == "lshr" and k:
            a = R(i.a[0]); return (0, a[1] >> k if a and a[0] >= 0 else low(32 - k))
        if op == "ashr" and k is not None:
            a = R(i.a[0]); j = self.ir.get(i.a[0]) if isinstance(i.a[0], str) else None
            if j is not None and j.op == "shl" and j.a[1] == ("i", k):
                q = R(j.a[0]); n = 32 - k
                if q and -(1 << n - 1) <= q[0] and q[1] < 1 << n - 1:
                    return q
            return (a[0] >> k, a[1] >> k) if a else (-1 << 31 - k, low(31 - k))
        if op not in ("add", "sub", "mul", "shl", "or", "xor"):
            return None
        a, b = R(i.a[0]), R(i.a[1])
        if not a or not b:
            return None
        if op == "add":
            return fit(a[0] + b[0], a[1] + b[1])
        if op == "sub":
            return fit(a[0] - b[1], a[1] - b[0])
        if op == "mul":
            q = [x * y for x in a for y in b]; return fit(min(q), max(q))
        if op == "shl":
            return fit(a[0] << k, a[1] << k) if k is not None else None
        return (0, low(max(a[1], b[1]).bit_length())) if a[0] >= 0 <= b[0] else None

    short = lambda self, a: (lambda r: r is not None and S16[0] <= r[0] and r[1] <= S16[1])(self.range(a))

    def min16(self, i):
        """can this minimum or maximum be MIN16 / MAX16 (of the lower halves, signed)?"""
        f = i.x.split(".")[1]; return all(map(self.short, i.a)) and (f[0] == "s" or all(self.range(a)[0] >= 0 for a in i.a))

    def loose(self, a):
        """a number of 16 bits whose upper half would have to be made: a sign brought down, a MIN16"""
        i = self.ir.get(a) if isinstance(a, str) else None
        return i is not None and (self.half(i) is not None or i.op == "ashr" and i.a[1] == ("i", 16) or i.op == "call" and i.x.startswith("llvm.") and i.x[6:9] in ("min", "max") and self.min16(i))

    def half(self, i):
        """(x << 16) >> 16, signed -> x"""
        j = self.ir.get(i.a[0]) if i.op == "ashr" and i.a[1] == ("i", 16) and isinstance(i.a[0], str) else None
        return j.a[0] if j is not None and j.op == "shl" and j.a[1] == ("i", 16) else None

    def high(self, i):
        """a comparison of two 16-bit numbers made of their halves shifted up: cheaper than their signs brought down?"""
        return i.op == "icmp" and i.ta[0] == "i32" and i.x[0] != "u" and all(map(self.short, i.a)) and any(map(self.loose, i.a)) and all(self.loose(a) or isinstance(a, tuple) for a in i.a)

    def flag(self, i):
        """0 or 1 compared with 0: bit 0 of the number says it"""
        return i.x in ("eq", "ne") and i.a[1] == ("i", 0) and i.ta[0] == "i32" and isinstance(i.a[0], str) and (lambda r: r and r[0] >= 0 and r[1] <= 1)(self.range(i.a[0]))

    def demand(self):
        """which bits of each integer somebody reads"""
        D = self.D = collections.defaultdict(int); todo = [i for _, l in self.blocks for i in l]
        def need(a, m):
            if isinstance(a, str) and m & ~D[a]:
                D[a] |= m; j = self.ir.get(a)
                if j is not None:
                    todo.append(j)
        while todo:
            i = todo.pop(); d = D[i.name] if i.name else ALL; op, a = i.op, i.a; k = a[1][1] if len(a) > 1 and isinstance(a[1], tuple) else None
            if i.name and not d and not (op == "call" and i.x == "__tg_all"):
                continue
            up = low(d.bit_length())                        # what is above the highest bit wanted does not matter to sums and products
            if op in ("add", "sub", "mul"):
                need(a[0], up); need(a[1], up)
            elif op in ("and", "or") and k is not None:
                need(a[0], d & (k if op == "and" else ~k))
            elif op == "and" and i.ty == "i32":
                need(a[0], d & self.odd(a[1])); need(a[1], d & self.odd(a[0]))
            elif op in ("and", "or", "xor", "phi", "freeze", "zext", "trunc"):
                for x in a:
                    need(x, d)
            elif op == "sext":
                need(a[0], 1)
            elif op == "shl" and k is not None:
                need(a[0], d >> k)
            elif op == "lshr" and k is not None:
                need(a[0], u32(d << k))
            elif op == "ashr" and k is not None:
                need(a[0], u32(d << k) | (S31 if d >> 32 - k else 0))
            elif op == "select":
                need(a[0], 1); need(a[1], d); need(a[2], d)
            elif op == "icmp" and self.high(i):
                need(a[0], 0xFFFF); need(a[1], 0xFFFF)
            elif op == "icmp" and i.x in ("slt", "sge") and a[1] == ("i", 0) or op == "icmp" and i.x in ("sgt", "sle") and a[1] == ("i", ALL):
                need(a[0], S31)
            elif op == "icmp" and self.flag(i):
                need(a[0], 1)
            elif op in ("sitofp", "uitofp"):
                r = self.range(a[0]); need(a[0], 0xFFFF if r and (S16[0] <= r[0] and r[1] <= S16[1] or r[0] >= 0 and r[1] < 65536) else ALL)
            elif op == "call":
                f = i.x
                if f in ("__tg_tex", "__tg_fcvts", "__tg_emit"):
                    for x in a[:2]:
                        need(x, 0xFFFF)
                elif f == "__tg_keep":
                    need(a[0], d)
                elif f == "__tg_all":
                    need(a[0], 0x8000)
                elif f == "__tg_shade":
                    need(a[0], d | 0xFFFF); need(a[1], 0x8000)
                elif f[:7] in ("__tg_ld", "__tg_st", "__tg_do"):
                    need(a[1], 0x7FFFFF); need(a[2], ALL) if len(a) > 2 else None
                elif f.startswith("llvm.") and f[6:9] in ("min", "max") and self.min16(i):
                    need(a[0], 0xFFFF); need(a[1], 0xFFFF)
                else:
                    for x in a:
                        need(x, ALL)
            else:
                for x in a:
                    need(x, ALL)
        need("", 0)

    # ---- operands
    def g(self, a):
        """an operand of the IR -> a register, ("i", n), ("f", n) or ("k", place in C, file)"""
        if isinstance(a, tuple):
            return ("k", self.lits[a], F) if a in self.lits else a
        if a in self.conds:
            return self.truth(a)
        i = self.ir.get(a)
        if a not in self.val and i is not None and i.op == "call" and i.x in ("__tg_c", "__tg_cf"):
            if not isinstance(i.a[0], tuple):
                raise Err("tri(k), frame(k): k has to be known when the shader is compiled")
            self.val[a] = ("k", i.a[0][1], F if i.x[-1] == "f" else I)
        if a not in self.val:
            raise AssertionError(a)
        return self.val[a]

    def reg(self, x, k=None):
        """in a register: numbers and words of C get one that literals() fills"""
        if isinstance(x, V):
            if k and x.k != k:
                x = self.e1("BITS.F" if k == F else "BITS", [x], k)
            return x
        k = k or (F if x[0] == "f" or x[-1] == F else I); key = (x[0], x[1], k); b = self.code[-1][0] if self.each else None
        if (b, key) not in self.quick:
            v = self.quick[b, key] = self.new(k); self.zero[v] = ~x[1] & ALL if x[0] != "k" else 0
        return self.quick[b, key]

    def put(self, op, s, k=I, q=None, d=None, zero=0, tied=False):
        d = d or self.new(k); self.out.append(M(op, d, s, q, tied)); self.zero[d] = zero & ALL; return d

    def e1(self, op, s, k=I, q=None, zero=0):
        """the same instruction once a block"""
        key = (op, k, q, *s)
        if key not in self.near:
            self.near[key] = self.put(op, s, k, q, zero=zero)
        return self.near[key]

    known = lambda self, x: ~x[1] & ALL if isinstance(x, tuple) and x[0] in "if" else self.zero.get(x, 0) if isinstance(x, V) else 0      # bits that are 0 for sure

    def two(self, op, x, y, d=None):
        """rs a register (of either file), rt a register or a number"""
        if isinstance(x, tuple) and op in k138.SWAP and not (isinstance(y, tuple) and y[0] == "i"):
            x, y = y, x
        x = self.reg(x); y = y if isinstance(y, tuple) and y[0] in "if" else self.reg(y); a, b = self.known(x), self.known(y); n = y[1] & 31 if isinstance(y, tuple) else None; top = lambda z: 32 - (~z & ALL).bit_length()
        z = a | b if op == "AND" else a & b if op in ("OR", "XOR") else (a << n | low(n)) if op == "SHL" and n is not None else (a >> n | ALL ^ low(32 - n)) if op == "SHR" and n is not None else ALL ^ 1 if op[:3] == "CMP" else \
            ALL ^ low(33 - min(top(a), top(b))) if op == "ADD" and min(top(a), top(b)) else ALL ^ low(min(32, 64 - top(a) - top(b))) if op == "MUL" else 0
        if op == "AND" and not isinstance(y, V) and not ~a & ~y[1] & ALL and d is None:
            return x                                        # (nothing to take away)
        return self.put(op, [x, y], d=d, zero=z)

    # ---- conditions: (register, is it the opposite?, are the bits above bit 0 clear?)
    def cond2(self, a):
        if isinstance(a, tuple):
            return a, False, True
        if a in self.conds:
            return self.conds[a]
        return self.val[a], False, True

    def truth(self, a):
        """a condition as 0 or 1"""
        x, no, clear = self.conds[a]; key = ("truth", a)
        if key not in self.near:
            if not clear:
                x = self.two("AND", x, ("i", 1))
            self.near[key] = self.two("XOR", x, ("i", 1)) if no else x
        return self.near[key]

    def logic(self, op, p, q):
        """of two conditions; not a and not b: not (a or b)"""
        (x, a, c), (y, b, d) = p, q
        for (u, m, _), other in ((p, q), (q, p)):
            if isinstance(u, tuple):
                t = bool(u[1]) != m
                return other if op == "XOR" and not t or op == "AND" and t or op == "OR" and not t else (other[0], not other[1], other[2]) if op == "XOR" else (("i", int(op == "OR")), False, True)
        if op == "XOR":
            return self.two("XOR", x, y), a != b, c and d
        if a == b:
            o = {"AND": "OR", "OR": "AND"}[op] if a else op; return self.two(o, x, y), a, c or d if o == "AND" else c and d
        if a:
            x, y, c, d = y, x, d, c
        # x is as it is, y the opposite
        y = self.e1("XOR", [y, ("i", 1)], zero=self.known(y) & ~1); return self.two(op, x, y), False, c or d if op == "AND" else c and d

    def compare(self, i):
        """-> (register, opposite?, clear?)"""
        p, (a, b) = i.x, i.a; G = self.g
        if i.ta[0] == "i1":
            x = self.logic("XOR", self.cond2(a), self.cond2(b)); return x if p == "ne" else (x[0], not x[1], x[2])
        j = self.ir.get(a) if isinstance(a, str) else None
        if self.flag(i):
            x = self.reg(G(a)); return x, p == "eq", not ~self.known(x) & ALL ^ 1
        if p in ("eq", "ne") and b == ("i", 0) and j is not None and j.op == "and" and isinstance(j.a[1], tuple) and j.a[1][1] and not j.a[1][1] & j.a[1][1] - 1 and len(self.user[a]) == 1:      # one bit
            n = j.a[1][1].bit_length() - 1; x = self.reg(G(j.a[0])); x = self.two("SHR", x, ("i", n)) if n else x; return x, p == "eq", not ~self.known(x) & ALL ^ 1
        if (p, b) in (("slt", ("i", 0)), ("sge", ("i", 0)), ("sgt", ("i", ALL)), ("sle", ("i", ALL))):
            h = self.half(j) if j is not None else None
            if h is not None and self.high(i):
                x = self.two("SHR", self.reg(G(h)), ("i", 15)); return x, p in ("sge", "sgt"), not ~self.known(x) & ALL ^ 1
            return self.two("SHR", self.reg(G(a)), ("i", 15 if self.high(i) else 31)), p in ("sge", "sgt"), not self.high(i)
        x, y = G(a), G(b)
        if p in ("eq", "ne") and y == ("i", 0) and isinstance(x, V) and not ~self.known(x) & ALL ^ 1:      # 0 or 1 already
            return x, p == "eq", True
        if self.high(i):
            x, y = (("i", u32(z[1] << 16)) if isinstance(z, tuple) and z[0] == "i" else self.e1("SHL", [self.reg(z), ("i", 16)], zero=0xFFFF) for z in (x, y))
        elif i.ta[0] not in ("i32",):
            raise Err(f"a comparison of {i.ta[0]}")
        if p in ("eq", "ne"):
            return self.two("CMP.eq", x, y), p == "ne", True
        u = "u" if p[0] == "u" else ""; q = p[1:]; top = ALL if u else 0x7FFFFFFF; num = lambda z: isinstance(z, tuple) and z[0] == "i"
        if q in ("gt", "ge"):
            x, y, q = y, x, {"gt": "lt", "ge": "le"}[q]
        # now x < y or x <= y
        if q == "le" and num(y) and y[1] != top:
            y, q = ("i", u32(y[1] + 1)), "lt"
        if q == "lt" and num(x) and x[1] != top:            # n < y: not y < n + 1
            return self.two("CMP.lt" + u, y, ("i", u32(x[1] + 1))), True, True
        if q == "le" and num(x) :                           # n <= y: not y < n
            return self.two("CMP.lt" + u, y, x), True, True
        return (self.two("CMP.lt" + u, x, y), False, True) if q == "lt" else (self.two("CMP.lt" + u, y, x), True, True)

    def fcompare(self, i):
        p, x, y = i.x, *map(self.g, i.a); no = False
        if p in ("ogt", "oge", "ugt", "uge"):
            x, y, p = y, x, p[0] + "l" + p[2]
        c = {"oeq": "eq", "ueq": "eq", "une": "ne", "one": "ne", "olt": "lt", "ult": "lt", "ole": "le", "ule": "le"}.get(p)      # (the core's comparisons know no NaN)
        if c is None:
            raise Err(f"fcmp {p}")
        if c == "ne":
            c, no = "eq", True
        num = lambda z: isinstance(z, tuple) and z[0] == "f"
        if num(x) and c == "eq":
            x, y = y, x
        elif num(x) and all(j.op in ("br", "select") for j in self.user[i.name]):      # n < y: not y <= n
            x, y, c, no = y, x, {"lt": "le", "le": "lt"}[c], not no
        return self.put("CMPF." + c, [self.reg(x, F), y if num(y) else self.reg(y, F)], zero=ALL ^ 1), no, True

    def cond(self, a):
        x, no, _ = self.cond2(a) if not isinstance(a, tuple) else (a, False, True); return self.reg(x), not no

    # ---- one instruction
    def ins(self, i):
        op, G, n = i.op, self.g, i.name; a = i.a
        if op == "phi" or n and not self.D[n] and i.ty != "float" and i.ty != "void" and not (op == "call" and i.x == "__tg_all"):
            return
        if i.ty == "i1":
            c = None
            if op == "icmp":
                j = self.ir.get(a[0]) if isinstance(a[0], str) else None
                if j is not None and j.op == "call" and j.x == "__tg_all":
                    self.conds[n] = None; return            # (only a branch: end())
                c = self.compare(i)
            elif op == "fcmp":
                c = self.fcompare(i)
            elif op in ("and", "or", "xor"):
                c = self.logic(op.upper(), self.cond2(a[0]), self.cond2(a[1]))
            elif op == "select":
                p = self.cond2(a[0]); no = (p[0], not p[1], p[2])
                c = self.logic("AND", p, self.cond2(a[1])) if a[2] == ("i", 0) else self.logic("OR", p, self.cond2(a[2])) if a[1] == ("i", 1) else self.logic("AND", no, self.cond2(a[2])) if a[1] == ("i", 0) else \
                    self.logic("OR", no, self.cond2(a[1])) if a[2] == ("i", 1) else None
                if c is None:
                    self.val[n] = self.choose(a[0], G(a[1]), G(a[2]), I); return
            elif op == "trunc":
                x = self.reg(G(a[0])); c = x, False, not ~self.known(x) & ALL ^ 1
            elif op == "freeze":
                c = self.cond2(a[0])
            if c is None:
                raise Err(f"{op} i1")
            self.conds[n] = c; return
        if i.ty not in ("i32", "float", "void", "i16", "i8"):
            raise Err(f"a value of type {i.ty} ({op})")
        if i.ty in ("i16", "i8") and op not in ("trunc", "and", "or", "xor", "add", "sub", "mul", "shl"):
            raise Err(f"{op} {i.ty}")
        r = getattr(self, "i_" + op, None)
        if r is None:
            raise Err(f"not supported: {op}")
        v = r(i)
        if n and v is not None:
            self.val[n] = v

    def i_int(self, i):
        x, y = map(self.g, i.a); op = i.op.upper(); D = self.D[i.name]
        if isinstance(y, tuple) and y[0] == "i":
            n = y[1]
            if op == "AND" and not D & ~n:                  # (what it takes away nobody looks at)
                return x
            if op in ("OR", "XOR") and not D & n:
                return x
            if op == "AND" and D & ~n and not D & ~n & ~self.known(x):
                return x
            if op == "SUB":
                op, y = "ADD", ("i", u32(-n))
        if isinstance(x, tuple) and isinstance(y, tuple) and x[0] == y[0] == "i":
            raise Err("two numbers")                        # (clang works them out)
        if op == "ADD" and isinstance(y, tuple) and y[0] == "i" and y[1] == 0:
            return x
        return self.two(op, x, y)
    i_add = i_sub = i_mul = i_and = i_or = i_xor = i_int

    def i_shl(self, i):
        x, n = map(self.g, i.a)
        if len(self.user[i.name]) and all(self.half(j) is not None for j in self.user[i.name]):
            return None                                     # (i_ashr goes to what is below)
        return self.two("SHL", x, n)

    def i_lshr(self, i):
        x, n = map(self.g, i.a); return self.two("SHR", x, n)

    def i_ashr(self, i):
        d, n = self.D[i.name], self.g(i.a[1]); h = self.half(i)
        if h is not None:
            x = self.g(h)
            if not d & ~0xFFFF:
                return x
            x = self.reg(x); r = self.range(i.name)
            if self.known(x) >> 15 == low(17):
                return x
            x = self.two("AND", x, ("i", 0xFFFF)); return self.two("ADD", self.two("XOR", x, ("i", 0x8000)), ("i", u32(-0x8000)))
        x = self.reg(self.g(i.a[0]))
        if isinstance(n, tuple):
            k = n[1]
            if not d >> 32 - k or self.known(x) >> 31:      # (the sign's copies: nobody wants them, or it is 0)
                return self.two("SHR", x, n)
            return self.two("ADD", self.two("SHR", self.two("XOR", x, ("i", S31)), n), ("i", u32(-(S31 >> k))))
        return self.two("SUB", self.two("SHR", self.two("XOR", x, ("i", S31)), n), self.two("SHR", ("i", S31), n))

    def i_zext(self, i):
        return self.g(i.a[0])

    def i_sext(self, i):
        return self.two("SUB", ("i", 0), self.reg(self.g(i.a[0])))

    def i_trunc(self, i):
        return self.g(i.a[0])
    i_freeze = i_trunc

    def i_bitcast(self, i):
        x = self.g(i.a[0]); return (("f" if i.ty == "float" else "i"), x[1]) if isinstance(x, tuple) and x[0] in "if" else ("k", x[1], F if i.ty == "float" else I) if isinstance(x, tuple) else self.reg(x, F) if i.ty == "float" else x

    def choose(self, c, x, y, k):
        """c ? x : y"""
        if isinstance(c, tuple):
            return x if c[1] else y
        r, no, clear = self.cond2(c); z = lambda v: isinstance(v, tuple) and v[0] in "if" and v[1] == 0
        if no:
            x, y = y, x                                     # r ? x : y
        if k == I and z(y) and clear and not z(x):          # 0 or x: a product
            if isinstance(x, tuple) and x[0] == "i":
                return r if x[1] == 1 else self.two("SHL", r, ("i", x[1].bit_length() - 1)) if not x[1] & x[1] - 1 else self.two("MUL", r, x)
            return self.put("MUL", [self.reg(x), r], zero=self.known(x))
        o = lambda v: v if isinstance(v, tuple) and v[0] in "if" else self.reg(v, k); x, y = o(x), o(y); d = self.new(k); f = ".F" * (k == F)
        self.out += [M("MOV" + f, d, [y]), M("CMOV" + f, d, [self.reg(r), x], tied=True)]; self.zero[d] = self.known(x) & self.known(y); return d

    def i_select(self, i):
        return self.choose(i.a[0], self.g(i.a[1]), self.g(i.a[2]), F if i.ty == "float" else I)

    # ---- floating point
    def product(self, a):
        """x * C[k] -> (x, k)"""
        i = self.ir.get(a) if isinstance(a, str) else None
        if i is None or i.op != "fmul":
            return None
        k = [self.factor_of(x) for x in i.a]
        for j in (1, 0):
            if k[j] is not None and k[1 - j] is None:
                return i.a[1 - j], k[j]
        return (i.a[0], k[1]) if None not in k else None

    def fused(self, a):
        """is this product only a summand (then no instruction of its own)?"""
        u = self.user[a]; return bool(u) and self.product(a) is not None and all(j.op == "fadd" and (j.a[0] != j.a[1]) and self.pick(j) == a or j.op == "call" and j.x == "__tg_fcvti" for j in u)

    def pick(self, i):
        """which summand of an fadd goes into its FMA"""
        p = [a for a in i.a if self.product(a)]
        if len(p) < 2:
            return p[0] if p else None
        one = [a for a in p if len(self.user[a]) == 1]
        for a, b in ((p[0], p[1]), (p[1], p[0])):           # (one whose other summand is a product that has to be made anyway)
            if len(self.user[b]) > 1 and a in one:
                return a
        return p[1]

    def i_fmul(self, i):
        if self.fused(i.name):
            return None
        p = self.product(i.name)
        if p:
            return self.put("FMA", [self.reg(self.g(p[0]), F), self.reg(NEGZERO)], F, p[1])
        return self.put("FMUL", [self.reg(self.g(x), F) for x in i.a], F)

    def sum(self, i, op, k, q=None):
        """x * C[k] + y: FMA, FMAC"""
        a = q or self.pick(i); x, n = self.product(a); y = i.a[1 - i.a.index(a)]; x = self.reg(self.g(x), F)
        if op == "FMA" and n % 16 and self.factor_of(y) == n - 1:
            return self.put("FMAC", [x], F, n)
        return self.put(op, [x, self.reg(self.g(y), F)], k, n, zero=0xFFFF0000 if k == I else 0)

    def into(self, i):
        """is this sum only wanted as a 16-bit integer?"""
        u = self.user[i.name]; return len(u) == 1 and u[0].op == "call" and u[0].x == "__tg_fcvti"

    def i_fadd(self, i):
        p = self.pick(i)
        if p and self.into(i):
            x, n = self.product(p); y = i.a[1 - i.a.index(p)]
            if not (n % 16 and self.factor_of(y) == n - 1):
                return None                                 # (FMAI)
        return self.sum(i, "FMA", F) if p else self.put("FADD", [self.reg(self.g(x), F) for x in i.a], F)

    def i_fsub(self, i):
        y = self.g(i.a[1])
        if isinstance(y, tuple) and y[0] == "f":            # x - n: x + -n
            return self.put("FADD", [self.reg(self.g(i.a[0]), F), self.reg(("f", y[1] ^ S31))], F)
        return self.put("FSUB", [self.reg(self.g(x), F) for x in i.a], F)

    def i_fdiv(self, i):
        r = self.e1("FRCP", [self.reg(self.g(i.a[1]), F)], F); return r if i.a[0] == ("f", bits(1.0)) else self.put("FMUL", [self.reg(self.g(i.a[0]), F), r], F)

    def i_fneg(self, i):
        return self.put("XOR", [self.reg(self.g(i.a[0]), F), ("i", S31)], F)

    def i_sitofp(self, i):
        a = i.a[0]; r = self.range(a)
        if i.ta[0] == "i1":
            x = self.g(a); return self.put("FCVTU", [self.reg(x)], F) if i.op[0] == "u" else self.put("FCVTS", [self.two("SUB", ("i", 0), self.reg(x))], F)
        x = self.reg(self.g(a), I)
        if r and r[0] >= 0 and r[1] < 65536:
            return self.put("FCVTU", [x], F)
        if r and S16[0] <= r[0] and r[1] <= S16[1]:
            return self.put("FCVTS", [x], F)
        hi = self.put("FCVT" + ("S" if i.op[0] == "s" else "U"), [self.two("SHR", x, ("i", 16))], F)
        return self.put("FADD", [self.put("FMUL", [hi, self.reg(("f", bits(65536.0)))], F), self.put("FCVTU", [x], F)], F)
    i_uitofp = i_sitofp

    def i_call(self, i):
        f, a, G = i.x, i.a, self.g; R = lambda x, k=I: self.reg(G(x), k)
        if f in ("__tg_c", "__tg_cf", "__tg_all"):
            return G(i.name) if f != "__tg_all" else R(a[0])
        if f in ("__tg_block", "__tg_thread"):
            return self.pin(I, 29 if f[5] == "b" else 31)
        if f == "__tg_keep":
            return G(a[0])
        if f == "__tg_fcvti":
            j = self.ir.get(a[0]) if isinstance(a[0], str) else None
            if j is not None and j.op == "fadd" and a[0] not in self.val:
                return self.sum(j, "FMAI", I)
            if j is not None and j.op == "fmul":
                p = self.product(a[0])
                if p:
                    return self.put("FMAI", [R(p[0], F), self.reg(NEGZERO)], I, p[1], zero=0xFFFF0000)
                if len(self.user[a[0]]) == 1:
                    m = next(m for m in self.out if m.d is self.val[a[0]]) if any(m.d is self.val[a[0]] for m in self.out) else None
                    if m is not None:
                        self.out.remove(m); return self.put("FMULI", m.s, zero=0xFFFF0000)
            return self.put("FCVTI", [R(a[0], F)], zero=0xFFFF0000)
        if f == "__tg_fcvts":
            return self.put("FCVTS", [R(a[0])], F)
        if f in ("__tg_tex", "__tg_shade"):
            return self.put("TEX" if f[5] == "t" else "SHADE", [R(a[0]), R(a[1])], zero=0xFFFF0000 if f[5] == "t" else self.known(R(a[0])))
        if f in ("__tg_ld", "__tg_ldf"):
            b, o = self.address(a[1]); k = F if f[-1] == "f" or all(j.op == "bitcast" and j.ty == "float" for j in self.user[i.name]) else I; return self.put("LD" + ".F" * (k == F), [b], k, (o, SPACE[a[0][1]]))
        if f in ("__tg_st", "__tg_stf", "__tg_done"):
            b, o = self.address(a[1]); v = self.reg(G(a[2])); self.out.append(M("ST" + ".F" * (v.k == F), None, [b, v], (o, "d" if f[-1] == "e" else SPACE[a[0][1]]))); return None
        if f == "__tg_emit":
            self.out.append(M("EMIT", None, [R(a[0]), R(a[1])], a[2][1])); return None
        b = f.split(".")
        if b[1] in ("smin", "smax", "umin", "umax"):
            return self.least(i, b[1])
        if b[1] == "fabs":
            return self.put("AND", [R(a[0], F), ("i", 0x7FFFFFFF)], F)
        if b[1] == "abs":
            x = R(a[0]); s = self.two("SHR", x, ("i", 31)); d = self.new(I); self.out += [M("MOV", d, [x]), M("CMOV", d, [s, self.two("SUB", ("i", 0), x)], tied=True)]
            return d
        if b[1] in ("fshl", "fshr") and isinstance(a[2], tuple):
            n = a[2][1] & 31; n = n if b[1] == "fshl" else 32 - n; return self.two("OR", self.two("SHL", G(a[0]), ("i", n)), self.two("SHR", G(a[1]), ("i", 32 - n)))
        raise Err(f"not supported: {f}")

    def least(self, i, f):
        x, y = map(self.g, i.a); op = f[1:].upper()
        if self.min16(i):
            x, y = self.reg(x), self.reg(y); z = self.known(x) & 0xFFFF0000 | self.known(y) & 0xFFFF0000; r = self.range(i.name)
            t = self.put(op + "16", [x, y], zero=z)
            if not self.D[i.name] >> 16 or r[0] >= 0 and z == 0xFFFF0000:
                return t
            t = self.two("AND", t, ("i", 0xFFFF)); return t if r[0] >= 0 else self.two("ADD", self.two("XOR", t, ("i", 0x8000)), ("i", u32(-0x8000)))
        if isinstance(x, tuple):
            x, y = y, x
        u = "u" if f[0] == "u" else ""; num = isinstance(y, tuple) and y[0] == "i"
        c = self.two("CMP.lt" + u, x, y); d = self.new(I); y = y if num else self.reg(y); x = self.reg(x)      # x < y
        if op == "MIN" and num:                             # (x stays where it is)
            c = self.two("CMP.lt" + u, y, x); self.out += [M("MOV", d, [x]), M("CMOV", d, [c, y], tied=True)]
        else:
            self.out += [M("MOV", d, [y if op == "MIN" else x]), M("CMOV", d, [c, x if op == "MIN" else y], tied=True)]
        return d

    def address(self, a):
        """-> (register, number)"""
        o = 0
        while isinstance(a, str):
            i = self.ir.get(a)
            if i is not None and i.op in ("add", "or") and isinstance(i.a[1], tuple) and (i.op == "add" or not i.a[1][1] & self.odd(i.a[0])):
                o += i.a[1][1]; a = i.a[0]
            else:
                break
        if isinstance(a, tuple):
            return self.reg(("i", 0)), u32(o + a[1])
        return self.reg(self.g(a), I), u32(o)

    def odd(self, a):
        """bits that may be 1"""
        if isinstance(a, tuple):
            return a[1]
        r = self.range(a); i = self.ir.get(a); m = low(r[1].bit_length()) if r and r[0] >= 0 else ALL
        return m & (u32(self.odd(i.a[0]) << i.a[1][1]) if isinstance(i.a[0], str) else ALL) if i is not None and i.op == "shl" and isinstance(i.a[1], tuple) else m & i.a[1][1] if i is not None and i.op == "and" and isinstance(i.a[1], tuple) else m

    # ---- the ends of blocks
    def mov(self, d, x):
        if isinstance(x, tuple) and x[0] == "k":
            self.out.append(M("LDK", d, [("i", x[1])])); return d
        if isinstance(x, tuple):
            x = ("f" if d.k == F else "i", x[1])
        self.zero[d] = 0
        self.out.append(M(("MOV.F" if d.k == F else "MOV") if isinstance(x, tuple) or x.k == d.k else "BITS.F" if d.k == F else "BITS", d, [x])); return d

    def edge(self, b, t, many):
        """a loop's copies for the next turn go before its branch, where the way out does not need the old values"""
        i = next(l for n, l in self.blocks if n == b)[-1]
        if many and i.op == "br" and len(i.x) == 2:
            other = i.x[1 - i.x.index(t)]; seen, todo = set(), [other]; flow = {n: self.targets(l[-1]) for n, l in self.blocks}
            while todo:
                x = todo.pop()
                if x != t and x not in seen:
                    seen.add(x); todo += flow[x]
            here = next(l for n, l in self.blocks if n == t); phi = {j.name for j in here if j.op == "phi"}
            if other != t and self.back(b, t) and not any(j.op == "phi" and i.a[0] == j.name for j in here) and \
                    not any(a in phi for n, l in self.blocks if n in seen for j in l for a in j.a):
                c = self.copies(b, t)
                if all(self.test is not m.d for m in c):
                    self.out += c; return t
            if self.ahead and other != t and b not in self.early and not self.back(b, t) and t not in seen_back(flow, t):
                c = self.copies(b, t)
                if 0 < len(c) <= self.ahead and all(self.test is not m.d for m in c) and not any(m.d in self.phis(other) for m in c):
                    self.early.add(b); self.out += c; return t
        return super().edge(b, t, many)

    def phis(self, b):
        return {self.val[j.name] for j in next(l for n, l in self.blocks if n == b) if j.op == "phi"}

    def back(self, b, t):
        """is b -> t a loop's way back? (the blocks are in reverse postorder)"""
        n = [x for x, _ in self.blocks]; return n.index(t) <= n.index(b)
    def end(self, b, i):
        self.test = None if i.op != "br" or len(i.x) < 2 or not isinstance(i.a[0], str) or self.conds.get(i.a[0], 1) is None else self.cond(i.a[0])[0]      # (nothing may write to it before the branch)
        if i.op == "br" and len(i.x) == 2 and i.x[0] != i.x[1] and isinstance(i.a[0], str) and i.a[0] in self.conds and self.conds[i.a[0]] is None:      # all_negative
            c = self.ir[i.a[0]]; x = [self.edge(b, y, True) for y in i.x]; self.out.append(M("BRALL", None, [self.reg(self.g(c.a[0]))], to=x if c.x == "ne" else x[::-1])); return
        super().end(b, i)

    def finish(self):
        """one way out"""
        out = [l for _, l in self.code if l and l[-1].op == "EXIT"]
        if self.pixel:
            if not all(len(l) > 1 and l[-2].op == "EMIT" for l in out) or sum(m.op == "EMIT" for _, l in self.code for m in l) != len(out):
                raise Err("a pixel shader ends with one emit on every way")
            raw = {l[-2].q for l in out}
            if len(raw) > 1:
                raise Err("emit and emit_raw in one shader")
            c, z = (out[0][-2].s if len(out) == 1 else (self.new(), self.new())); e = M("EMITR" if raw.pop() else "EMITRZ", None, [c, z])
            for l in out:
                l[-2:] = [e] if len(out) == 1 else [M("MOV", c, [l[-2].s[0]]), M("MOV", z, [l[-2].s[1]]), M("BR", to=["exit"])]
            if len(out) > 1:
                self.code.append(("exit", [e]))
        elif len(out) > 1:
            for l in out:
                l[-1] = M("BR", to=["exit"])
            self.code.append(("exit", [M("EXIT")]))

    def literals(self):
        """numbers and words of C: where they are read, or at the start if that is in a loop or in several blocks"""
        at = dict(self.code); flow = {b: list(l[-1].to or ()) for b, l in self.code}; names = [b for b, _ in self.code]; loop = set()
        for b in names:                                     # (in a loop: it can be reached from itself)
            seen, todo = set(), list(flow[b])
            while todo:
                x = todo.pop()
                if x not in seen:
                    seen.add(x); todo += flow[x]
            loop |= {b} if b in seen else set()
        for (b, (kind, n, k)), v in self.quick.items():
            use = [x for x in names if any(v in m.reads() for m in at[x])]
            if not use:
                continue
            m = M("LDK", v, [("i", n)]) if kind == "k" else M("MOV.F" if k == F else "MOV", v, [("f" if k == F else "i", n)]); to = b or (use[0] if len(use) == 1 and use[0] not in loop else names[0]); at[to].insert(0, m)

    def numbering(self):
        """the same instruction once a block, registers written once only"""
        n = collections.Counter(m.d for _, l in self.code for m in l if m.d is not None); pure = {"ADD", "SUB", "AND", "OR", "XOR", "SHL", "SHR", "MUL", "MULHU", "FCVTU", "FCVTS", "FCVTI", "FRCP", "FADD", "FSUB", "FMUL", "FMA", "FMAC", "FMAI", "FMULI", "MIN16", "MAX16", "BITS", "BITS.F"}
        same = {}
        for _, l in self.code:
            seen = {}; out = []
            for m in l:
                m.s = [same.get(x, x) if isinstance(x, V) else x for x in m.s]
                if (m.op in pure or m.op[:3] == "CMP") and n[m.d] == 1 and all(not isinstance(x, V) or n[x] < 2 for x in m.s):
                    k = (m.op, m.d.k, m.q, *m.s)
                    if k in seen:
                        same[m.d] = seen[k]; continue
                    seen[k] = m.d
                out.append(m)
            l[:] = out
        for _, l in self.code:
            for m in l:
                m.s = [same.get(x, x) if isinstance(x, V) else x for x in m.s]


class Program:
    def __init__(self, text, words, info, ir):
        self.text, self.words, self.info, self.ir = text, words, info, ir


def to_ir(path, defs=(), flags=()):
    import re
    def clang(*a, text=None):
        r = subprocess.run([CLANG, *FLAGS, *flags, "-S", "-emit-llvm", "-o", "-", *a], input=text, capture_output=True, text=True)
        if r.returncode:
            raise Err("clang: " + r.stderr[:3000])
        if r.stderr:
            print(r.stderr, file=sys.stderr)
        return r.stdout
    src = [*(f"-D{k}={v}" for k, v in dict(defs).items()), "-I", HERE, path]; ir = clang(*src)
    if "reassoc arcp" in ir:                                # FAST: the pragma cannot say that the sign of 0 does not matter either, and without that clang leaves most sums alone
        ir = clang("-x", "ir", "-", text=re.sub(r"\breassoc arcp\b", "reassoc nsz arcp", clang(*src, "-Xclang", "-disable-llvm-passes")))
    return ir


def allocate(s):
    """core32.allocate with a check that done() stays behind the accesses of its memory -> the one with the fewest instructions"""
    best = err = None; temp = {v: v.temp for _, l in s.code for m in l for v in (*m.reads(), m.d) if v is not None}
    for early in (False, True):
        for eager in (False, True):
            code = [(b, [M(m.op, m.d, m.s, m.q, m.tied, m.to and list(m.to)) for m in l]) for b, l in s.code]
            for v, x in temp.items():
                v.temp = x
            try:
                if early:
                    a = core32.Alloc.__new__(core32.Alloc); a.code = code; code = core32.early(code, NREG, s.launch.pins, a.live())
                    for _, l in code:                       # (it takes a done() for another memory)
                        d = [m for m in l if m.q and m.op[:2] == "ST" and m.q[1] == "d"]; l[:] = [m for m in l if m not in d]; l[len(l) - (l[-1].op in ENDS):] = d + l[len(l) - (l[-1].op in ENDS):]
                a = core32.Alloc(code, NREG, 0, s.nv, s.launch, eager)
            except Err as e:
                err = e; continue
            if best is None or a.weight() < best.weight():
                best = a
    if best is None:
        raise err
    return best


ENDS = ("BR", "BNZ", "BZ", "BRALL", "EXIT", "EMITR", "EMITRZ")


def encode(text):
    """k138.words; done() has the kind of memory 3, which the core does not look at, until order.py has seen it"""
    l = [x for x in text.split("\n") if x.strip()]; w = [x for y, x in k138.words("\n".join(x.replace("@d", "@s") for x in l)) if not y.endswith(":")]; l = [x for x in l if not x.endswith(":")]
    if None in w:
        raise Err("an instruction without a word: " + l[w.index(None)])
    return [x | 3 << 23 if y.endswith("@d") else x for x, y in zip(w, l)]


def compile_ir(ir, fn, slots=(), order=None, loose=None):
    """slots: k of frame(k) that the host does not use and may fill with numbers of the source: info["frame"] says with which. loose: the same source with other sums allowed: the shorter program is taken"""
    best = err = None
    for text, each, ahead in ((t, e, a) for t in (ir, loose) if t for e in (False, True) for a in (0, 1, 2, 3)):
        try:
            s = Select(Reader(text), fn, slots, each, ahead); a = allocate(s)
        except Err as e:
            err = e; continue
        if best is None or a.weight() < best[0]:
            best = a.weight(), a, s, text
    if best is None:
        raise err
    _, a, s, ir = best; info = dict(fast=ir is loose, frame={k - 16: x[1] for x, k in s.lits.items()})
    if order is None or order:
        import order as O
        def alloc(code):
            for eager in (False, True):
                try:
                    return core32.Alloc(code, NREG, 0, s.nv, s.launch, eager)
                except Err:
                    pass
        info["model"] = []; a = O.order(a, s.launch, s.pixel, alloc, NREG, note=info["model"])
    t = a.text(); info.update(instructions=sum(a.count.values()), registers=(a.used[I], a.used[F])); return Program(t.replace("@d", "@s"), encode(t), info, ir)


def names(ir):
    import re
    return re.findall(r"^define [^\n]*@((?:kn|px)_\w+)\(", ir, re.M)


def compile_shader(path, name=None, defs=(), slots=(), order=None, fast=False):
    ir = to_ir(path, defs); l = names(ir); f = [x for x in l if name is None or x[3:] == name]
    if not f:
        raise Err(f"no shader {name or ''} in {path}: {[x[3:] for x in l]}")
    return compile_ir(ir, f[0], slots, order, to_ir(path, defs, LOOSE) if fast else None)


def main():
    p = argparse.ArgumentParser(description="C++ shaders for tiny-gpu with 32-bit integers"); p.add_argument("file"); p.add_argument("-f", "--name"); p.add_argument("-D", action="append", default=[]); p.add_argument("-o"); p.add_argument("--fast", action="store_true", help="sums and products may be taken in another order and 1 / x be shared (but in what the source marks EXACT)")
    p.add_argument("--slots", default="", help="k of frame(k) that are free for the compiler, with commas"); p.add_argument("--ir", action="store_true"); p.add_argument("--no-order", action="store_true"); p.add_argument("-v", action="store_true")
    a = p.parse_args(); defs = dict((x.split("=", 1) + ["1"])[:2] for x in a.D)
    try:
        if a.ir:
            print(to_ir(a.file, defs)); return
        r = compile_shader(a.file, a.name, defs, [int(x) for x in a.slots.split(",") if x], not a.no_order, a.fast)
    except Err as e:
        sys.exit(f"shc32: {e}")
    if a.v:
        print(r.info, file=sys.stderr)
    open(a.o, "w").write(r.text) if a.o else print(r.text, end="")


if __name__ == "__main__":
    main()
