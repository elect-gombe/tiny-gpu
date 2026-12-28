#!/usr/bin/env python3
"""Shader compiler: C++ (tgpu.h) -> clang -O2 (LLVM IR for msp430: 16-bit integers) -> the wide core's instructions (FPRF = 1, FMA = 1).

  python3 tools/shc/wide/shc.py FILE.cpp [-f NAME] [-D X=1] [-o out.s]     the assembly before sim/sched.py, or counts with -v
  compile_shader(path, name, defs) -> assembly text, like the hand-written ones: sim/asm.py, sim/sched.py and sim/sbann.py follow.

> clang: inlining, constant folding, common subexpressions, loop unrolling, code motion out of loops. This file: which instructions
  (FMA / FMAC / FMAI with a constant-memory factor, address offsets, conditions without branches), the constants' registers, register allocation.
> Results are bit-exact to the source: no FP contraction or reassociation (FMA rounds twice, like a product and a sum).
> FMA's factor is a constant of the triangle (tri) or of the frame: 16 words the host writes before anything runs, frame(k) and numbers of the source that this file
  puts there (info["frame"]: what to write), those that save the most instructions first.
> The order: clang's or one that keeps few registers alive, what sim/sched.py's estimate finds cheaper; constants go back into the loop if registers run out."""
import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "..", "sim")]
import irread
import opt
from irread import Err

CLANG = os.environ.get("SHC_CLANG", "clang")
FLAGS = ["--target=msp430", "-std=c++20", "-O2", "-ffreestanding", "-fno-exceptions", "-fno-rtti", "-fwrapv", "-ffp-contract=off", "-fno-math-errno", "-fno-vectorize",
         "-fno-slp-vectorize", "-fno-discard-value-names", "-mllvm", "-unroll-runtime=false", "-mllvm", "-replexitval=never", "-mllvm", "-simplifycfg-sink-common=false", "-Wall", "-Wno-unknown-attributes"]
I, F = "i", "f"
NREG = {I: 29, F: 32}


class V:
    """a virtual register"""
    __slots__ = ("k", "n", "fix")

    def __init__(self, k, n, fix=None):
        self.k, self.n, self.fix = k, n, fix

    def __hash__(self):                                     # (not the address: sets in the same order, so the same registers, every time)
        return self.n

    def __repr__(self):
        return f"{self.k}{self.n}"


class M:
    """a machine instruction: d: the register written or None, s: V, ("r", special register), ("c", 16-bit number), ("f", 32 bits) or ("k", word of the constant memory);
    q: the text after the operands; two: another form that does the same, (op, which operands, q)"""
    __slots__ = ("op", "d", "s", "q", "alts", "to", "two", "line", "was")
    now = None                                               # the source line of what is being translated (SHC_LINES=1)

    def __init__(self, op, d, s, q="", alts=None, to=None):
        self.op, self.d, self.s, self.q, self.alts, self.to, self.two, self.line, self.was = op, d, list(s), q, alts, to, None, M.now, None

    def __repr__(self):
        return f"{self.op} {self.d} {self.s} {self.q}"

    def side(self):
        return self.op in ("STR", "STR.F", "EMITR", "EMITRZ", "BR", "CMP", "RET", "ARGS")

    def region(self):
        m = re.search(r"@(\d)", self.q)
        return max(int(m[1]) if m else 0, 1)


u16 = lambda x: x & 0xFFFF
POW = {1 << k: k for k in range(16)}


def f18(b):
    """the nearest number the F registers keep (the low 6 bits are 0)"""
    e = b & 0x7FFFFFFF
    r = (e + 32) >> 6 << 6
    if e & 63 == 32 and (r >> 6) & 1:
        r -= 64
    return (b & 0x80000000) | r


class Slots:
    """the frame's constants 16 .. 31. n: how many the compiler may use (0: none); the shaders of one launch list share an object of this"""
    def __init__(self, n=16, host=()):
        self.n, self.at, self.host = n, {}, set(host)        # number -> slot; slots of frame(k)

    def add(self, b):
        if b not in self.at:
            k = next((k for k in range(16, 32) if k not in self.host and k not in self.at.values()), None) if len(self.at) < self.n else None
            if k is None:
                return None
            self.at[b] = k
        return self.at[b]


ONE, MINUS = 0x3F800000, 0xBF800000


class Select:
    def __init__(self, fn, args, blocks, slots=None):
        self.fn, self.pixel, self.slots = fn, fn.startswith("px_"), slots or Slots(0)
        self.ir = {i.name: i for b in blocks for i in b.ins if i.name}
        self.nuse = {}
        for b in blocks:
            for i in b.ins:
                for a in i.a:
                    if isinstance(a, str):
                        self.nuse[a] = self.nuse.get(a, 0) + 1
        self.user = {}
        for i in self.ir.values():
            for a in i.a:
                if isinstance(a, str):
                    self.user.setdefault(a, []).append(i)
        self.frame(blocks)
        self.nv, self.val, self.cond, self.blocks = 0, {}, {}, []
        self.args = []
        if self.pixel:
            want = [("float", F, 0), ("float", F, 1), ("i16", I, 2), ("i16", I, 3)]
            if len(args) not in (2, 4) or [t for t, _ in args] != [w[0] for w in want[: len(args)]]:
                raise Err("a pixel shader has (float x, float y) or (float x, float y, int px, int py)")
            for j, (_, k, r) in enumerate(want):            # (the raster unit writes all of them, whether the shader takes them or not)
                v = self.new(k, r); self.args.append(v)
                if j < len(args):
                    self.val[args[j][1]] = v
            self.base = self.new(I, 1); self.args.append(self.base)
        elif args:
            raise Err("a kernel has no arguments")
        self.diverge(blocks)
        self.anchors(blocks)
        for b in blocks:                                    # (phis and values of later blocks: registers first)
            for i in b.ins:
                if i.op == "phi":
                    if i.ty not in ("i16", "float"):
                        raise Err(f"a value of type {i.ty} over a branch")
                    self.val[i.name] = self.new(F if i.ty == "float" else I)
        for b in blocks:
            self.out = []; self.near = {}
            for i in b.ins:
                M.now = i.line; self.ins(i)
            self.blocks.append([b.name, self.out])
        M.now = None
        self.phis(blocks)

    # ---- what may differ between the lanes of a warp: no branch may depend on it
    def diverge(self, blocks):
        dv = set()
        while True:
            n = len(dv)
            for i in self.ir.values():
                if i.op == "call" and i.x in ("__tg_thread", "__tg_tex") or not (i.op == "call" and i.x in ("__tg_same", "__tg_all")) and any(isinstance(a, str) and (a in dv or a not in self.ir) for a in i.a):
                    dv.add(i.name)
            if len(dv) == n:
                break
        self.dv = dv
        for b in blocks:
            t = b.ins[-1]
            if t.op == "br" and t.a and isinstance(t.a[0], str) and t.a[0] in dv:
                raise Err(f"{self.fn}: a branch depends on the thread or the pixel (the 4 lanes go one way: compute both ways, or min / max / below; all_differ for the end of a loop)")

    # ---- registers, constants
    def new(self, k, fix=None):
        self.nv += 1
        return V(k, self.nv, fix)

    def g(self, a):
        """an operand of the IR -> one of ours"""
        if isinstance(a, int):
            return ("c", u16(a))
        if isinstance(a, tuple):
            return ("f", f18(a[1]))
        if a in self.ir and self.ir[a].op == "call" and self.ir[a].x == "__tg_frame":
            return ("k", self.trik(a))
        if a in self.ir and self.ir[a].op == "call" and self.ir[a].x == "__tg_same":
            return self.g(self.ir[a].a[0])
        if a in self.cond:
            return self.bool(self.cond[a])
        if a not in self.val:
            self.val[a] = self.new(F if self.ir[a].ty == "float" else I)
        return self.val[a]

    def e(self, op, s, k=I, q="", alts=None, d=None):
        d = d or self.new(k)
        self.out.append(M(op, d, s, q, alts)); return d

    # ---- integer helpers; x: an operand, c: a number
    def addc(self, x, c, d=None):
        c = u16(c)
        if x[0] == "c" if isinstance(x, tuple) else False:
            return ("c", u16(x[1] + c))
        return self.e("ADD", [x, ("c", c)], alts=[("ADD", x, ("c", c)), ("SUB", x, ("c", u16(-c)))], d=d)

    def shl(self, x, n, d=None):
        if n == 1:
            return self.e("ADD", [x, x], d=d)
        return self.e("SHL", [x, ("c", n)], alts=[("SHL", x, ("c", n)), ("MUL", x, ("c", 1 << n))], d=d)

    def shr(self, x, n, d=None):
        return self.e("SHR", [x, ("c", n)], alts=[("SHR", x, ("c", n)), ("MULHU", x, ("c", 1 << (16 - n)))], d=d)

    def neg(self, x, d=None):
        return self.e("SUB", [("c", 0), x], d=d)

    def nonzero(self, x, d=None):
        """1 if x is not 0"""
        return self.shr(self.e("OR", [x, self.neg(x)]), 15, d)

    def bool(self, c, d=None):
        """a condition -> 0 or 1"""
        if c[0] == "v":                                     # a 0 / 1 value already
            return c[1]
        p, a, b = c
        if p[0] == "o" or p in ("une", "ult", "ule", "ugt", "uge") and b is not None and self.isf(a, b):
            q = p[1:]
            if q in ("gt", "le"):
                a, b, q = b, a, {"gt": "lt", "le": "ge"}[q]
            if q not in ("lt", "ge"):
                raise Err("floats are compared with < <= > >= only")
            r = self.shr(self.hi(self.e("FSUB.32", [a, b], F) if b != ("f", 0) else a), 15, d if q == "lt" else None)
            return r if q == "lt" else self.e("SUB", [("c", 1), r], d=d)
        if p in ("eq", "ne"):
            x = a if b == ("c", 0) else self.e("SUB", [a, b])
            r = self.nonzero(x, d if p == "ne" else None)
            return r if p == "ne" else self.e("SUB", [("c", 1), r], d=d)
        s, q = p[0], p[1:]
        if q in ("gt", "le"):
            if b[0] == "c" if isinstance(b, tuple) else False:       # a > c: a >= c + 1
                b = ("c", u16(b[1] + 1)); q = {"gt": "ge", "le": "lt"}[q]
            else:
                a, b, q = b, a, {"gt": "lt", "le": "ge"}[q]
        inv = q == "ge"
        t = None if inv else d
        if s == "s" and b == ("c", 0):
            r = self.shr(a, 15, t)
        elif s == "u" and b == ("c", 0x8000):
            r = self.shr(a, 15, t); inv = not inv
            if not inv and d:
                r = self.shr(a, 15, d)
        else:
            if s == "u":
                a, b = self.addc(a, 0x8000), self.addc(b, 0x8000)
            r = self.nonzero(self.e("SUB", [self.e("MAX", [a, b]), a]), t)
        return self.e("SUB", [("c", 1), r], d=d) if inv else r

    def isf(self, *v):
        return any(x.k == F if isinstance(x, V) else x[0] in "fk" for x in v)

    def hi(self, x, d=None):
        return self.e("FCVT.32", [x], q=", 2", d=d)

    def pick(self, c, a, b, d):
        """d = c ? a : b"""
        if self.isf(a, b):
            m = self.e("FCVT.32", [self.bool(c)], F, ", 0")
            if b == ("f", 0):
                return self.e("FMUL.32", [a, m], F, d=d)
            n = self.e("FSUB.32", [("f", 0x3F800000), m], F)
            y = self.e("FMUL.32", [b, n], F)
            return self.e("FADD.32", [self.e("FMUL.32", [a, m], F), y], F, d=d) if a != ("f", 0) else self.e("FADD.32", [y, ("f", 0)], F, d=d)
        if a == ("c", 0):                                   # c ? 0 : b
            x = self.inv(c)
            return self.pick(x, b, a, d)
        if b == ("c", 0):
            if a == ("c", 1):
                return self.mov(self.bool(c), d)
            if a == ("c", 0xFFFF):
                return self.neg(self.bool(c), d)
            return self.e("MUL", [a, self.bool(c)], d=d)
        if isinstance(a, tuple) and isinstance(b, tuple) and a[0] == b[0] == "c":
            return self.addc(self.e("MUL", [self.bool(c), ("c", u16(a[1] - b[1]))]), b[1], d)
        return self.e("ADD", [b, self.e("MUL", [self.e("SUB", [a, b]), self.bool(c)])], d=d)

    INV = {"eq": "ne", "ne": "eq", "slt": "sge", "sge": "slt", "sgt": "sle", "sle": "sgt", "ult": "uge", "uge": "ult", "ugt": "ule", "ule": "ugt",
           "olt": "oge", "oge": "olt", "ogt": "ole", "ole": "ogt"}

    def inv(self, c):
        if c[0] == "v":
            return ("v", self.e("SUB", [("c", 1), c[1]]))
        return (self.INV[c[0]], c[1], c[2])

    def mov(self, x, d):
        self.out.append(M("MOV", d, [x])); return d

    # ---- addresses
    def strip(self, a):
        """an address -> (value or None, number)"""
        c = 0
        while isinstance(a, str) and a in self.ir:
            i = self.ir[a]
            if i.op in ("add", "or") and isinstance(i.a[1], int) and (i.op == "add" or self.disjoint(i)):
                c += i.a[1]; a = i.a[0]
            elif i.op in ("shl", "mul") and isinstance(i.a[1], int) and isinstance(i.a[0], str) and i.a[0] in self.ir \
                    and self.ir[i.a[0]].op == "add" and isinstance(self.ir[i.a[0]].a[1], int):
                j = self.ir[i.a[0]]
                c += j.a[1] << i.a[1] if i.op == "shl" else j.a[1] * i.a[1]; a = (i.op, j.a[0], i.a[1])       # (x + c) << n = (x << n) + (c << n)
            else:
                break
        if isinstance(a, int):
            return None, u16(a + c)
        return a, c - 0x10000 if u16(c) >= 0x8000 else u16(c)

    def disjoint(self, i):
        x, n = i.a[0], i.a[1]                               # the low bits the constant uses are 0 in x
        while isinstance(x, str) and x in self.ir:
            j = self.ir[x]
            if j.op == "shl" and isinstance(j.a[1], int):
                return n < 1 << j.a[1]
            if j.op == "mul" and isinstance(j.a[1], int):
                return n < (j.a[1] & -j.a[1])
            if j.op == "and" and isinstance(j.a[1], int):
                if n < (j.a[1] & -j.a[1]):
                    return True
                x = j.a[0]; continue
            if j.op == "add" and isinstance(j.a[1], int) and n < (j.a[1] & -j.a[1]):
                x = j.a[0]; continue
            return False
        return False

    def anchors(self, blocks):
        """per base: which numbers to add first so that the rest fits into 0 .. 63"""
        want = {}
        for b in blocks:
            for i in b.ins:
                if i.op == "call" and i.x in ("__tg_ld", "__tg_ldf", "__tg_st", "__tg_stf"):
                    v, c = self.strip(i.a[1]); want.setdefault(v, set()).add(c)
        self.anch = {}
        for v, cs in want.items():
            a = {}
            rest = sorted(c for c in cs if not 0 <= c < 63 + 1)
            for c in cs - set(rest):
                a[c] = 0
            while rest:
                c0 = rest[0]
                for c in [c for c in rest if c - c0 < 63]:
                    a[c] = c0; rest.remove(c)
            self.anch[v] = a

    def addr(self, a):
        """-> (register operand, offset 0 .. 63)"""
        v, c = self.strip(a)
        a0 = self.anch[v][c]; k = (v, a0)
        if k not in self.near:
            if v is None:
                b = ("c", u16(a0))
            else:
                b = self.near.get((v, 0)) or (self.g(v) if isinstance(v, str) else self.shl(self.g(v[1]), v[2]) if v[0] == "shl" else self.e("MUL", [self.g(v[1]), ("c", u16(v[2]))]))
                self.near[(v, 0)] = b
                if a0:
                    b = self.addc(b, a0)
            self.near[k] = b
        return self.near[k], c - a0

    # ---- products with a factor in the constant memory
    def trik(self, a):
        """the constant memory's word k if the value is there: tri(k), frame(k) or a number of the source with a slot"""
        if isinstance(a, tuple):
            return self.slots.at.get(f18(a[1]))
        i = self.ir.get(a) if isinstance(a, str) else None
        if i is None or i.op != "call" or i.x not in ("__tg_tri", "__tg_frame"):
            return None
        return i.a[0] + 16 * (i.x == "__tg_frame")

    def product(self, a, any_k=False):
        """a product that takes no instruction of its own -> (factor, k, its sign) or None: one of its factors is in the constant memory and everything that uses it
        is a sum. any_k: numbers of the source without a slot count (k: ("f", bits))"""
        m = self.ir.get(a) if isinstance(a, str) else None
        if m is None or m.op != "fmul" or not all(u.op in ("fadd", "fsub") and u.a.count(a) == 1 and (u.op == "fadd" or u.a[1] == a and isinstance(self.other(m), tuple)) for u in self.user[a]):
            return None
        for p, q in sorted(((m.a[1], m.a[0]), (m.a[0], m.a[1])), key=lambda x: isinstance(x[0], tuple)):       # (tri and frame before numbers)
            k = self.trik(p)
            if k is None and any_k and isinstance(p, tuple):
                k = ("f", f18(p[1]))
            if k is not None:
                return q, k, p
        return None

    def other(self, m):
        return next((x for x in m.a if isinstance(x, tuple)), None)

    def fma(self, i, any_k=False):
        """an fadd or fsub -> (factor, k, the other summand) or None"""
        if i.op == "fsub":                                  # x - y K: x + y (-K)
            m = self.product(i.a[1], any_k)
            if m and isinstance(m[2], tuple):
                b = m[2][1] ^ 0x80000000; k = self.trik(("f", b))
                return (m[0], ("f", f18(b)) if k is None else k, i.a[0]) if k is not None or any_k else None
            return None
        c = []
        for x, y in ((i.a[0], i.a[1]), (i.a[1], i.a[0])):
            m = self.product(x, any_k)
            if m:
                c.append((self.trik(y) != (m[1] - 1 if isinstance(m[1], int) else None), len(c), m[0], m[1], y))
        return min(c, key=lambda c: c[:2])[2:] if c else None

    def to_int_of(self, i, any_k=False):
        """an fptosi's sum or product: one with a factor in the constant memory, or one that nothing else needs"""
        f = self.ir.get(i.a[0]) if isinstance(i.a[0], str) else None
        if f is None or f.op not in ("fadd", "fsub", "fmul"):
            return None
        return f if self.nuse[i.a[0]] == 1 or f.op != "fmul" and self.fma(f, any_k) else None

    def frame(self, blocks):
        """which numbers of the source get one of the frame's constants: those that save the most instructions"""
        for i in self.ir.values():
            if i.op == "call" and i.x == "__tg_frame":
                if not (isinstance(i.a[0], int) and 0 <= i.a[0] < 16):
                    raise Err("frame(k): k = 0 .. 15")
                self.slots.host.add(16 + i.a[0])
        if any(k in self.slots.host for k in self.slots.at.values()):
            raise Err("frame(k): this constant is taken by a number of a shader compiled before")
        if not self.slots.n:
            return
        gain, seen = {}, set()
        def add(k, n=1):
            gain[k[1]] = gain.get(k[1], 0) + n
        for b in blocks:
            for i in b.ins:
                if i.op in ("fadd", "fsub"):
                    m = self.fma(i, True)
                    if m and isinstance(m[1], tuple):
                        add(m[1])
                elif i.op == "fptosi" and self.to_int_of(i, True):
                    f = self.to_int_of(i, True)
                    if f.op == "fmul":
                        c = self.other(f)
                        if c is not None:
                            add(("f", f18(c[1])))
                    elif not self.fma(f, True):
                        add(("f", ONE if f.op == "fadd" else MINUS))
        if self.pixel:                                      # (a sum as x 1 + y: as many instructions, but no gap after another warp's multiply)
            for i in self.ir.values():
                if i.op in ("fadd", "fsub") and not self.fma(i, True):
                    gain.setdefault(ONE if i.op == "fadd" else MINUS, 0)
        for b in sorted(gain, key=lambda b: (-gain[b], b)):
            self.slots.add(b)

    # ---- one instruction of the IR
    def ins(self, i):
        op, a = i.op, i.a
        G = self.g
        if op == "phi" or op == "call" and i.x in ("__tg_frame", "__tg_same", "__tg_all"):
            return
        if op in ("icmp", "fcmp"):
            if op == "icmp" and self.ir_i1(a[0]):
                raise Err("a comparison of conditions")
            self.cond[i.name] = (i.x, G(a[0]), G(a[1])); return
        if op == "br":
            if a:
                x = next((x for x in self.ir.values() if x.name == a[0]), None); y = x is not None and x.op == "icmp" and isinstance(x.a[0], str) and self.ir.get(x.a[0])
                if y and y.op == "call" and y.x == "__tg_all":            # rs != rt (thread 0's number: 0) and rs < 0 in all threads
                    assert x.a[1] == 0 and x.x in ("eq", "ne"), x.a
                    self.out.append(M("CMP", None, [G(y.a[0]), ("r", 31)])); self.out.append(M("BR", None, [], "all", to=list(i.x) if x.x == "ne" else list(i.x)[::-1]))
                    return
                c = self.cond.get(a[0]) or ("ne", G(a[0]), ("c", 0)); c = ("ne", c[1], ("c", 0)) if c[0] == "v" else c
                if c[0] not in ("eq", "ne") or self.isf(c[1], c[2]):      # the core compares for equality only (HASCMP = 0)
                    c = ("ne", self.bool(c), ("c", 0))
                self.out.append(M("CMP", None, [c[1], c[2]]))
                self.out.append(M("BR", None, [], c[0], to=list(i.x)))
            else:
                self.out.append(M("BR", None, [], "", to=list(i.x)))
            return
        if op == "ret":
            if not (self.out and self.out[-1].op.startswith("EMIT")):
                self.out.append(M("RET", None, []))
            return
        if i.ty == "i1":
            if op in ("and", "or", "xor", "select"):
                x = [("v", self.bool(self.cond[v])) if v in self.cond else ("c", v) for v in a]
                y = [v[1] if v[0] == "v" else ("c", v[1]) for v in x]
                if op == "xor":
                    if y[1] == ("c", 1):
                        self.cond[i.name] = self.inv(self.cond[a[0]]); return
                    r = self.e("SUB", [self.e("OR", y), self.e("AND", y)])
                elif op == "select":                        # c ? x : false, c ? true : x
                    r = self.e("AND", [y[0], y[1]]) if y[2] == ("c", 0) else self.e("OR", [y[0], y[2]]) if y[1] == ("c", 1) else self.pick(("v", y[0]), y[1], y[2], self.new(I))
                else:
                    r = self.e(op.upper(), y)
                self.cond[i.name] = ("v", r); return
            if op == "trunc":
                self.cond[i.name] = ("v", self.e("AND", [G(a[0]), ("c", 1)])); return
            raise Err(f"not supported: {i}")
        if i.ty not in ("i16", "float", "void"):
            raise Err(f"{op} to {i.ty}: only int (16 bits) and float")
        d = None
        if i.name:
            d = self.val.get(i.name) or self.new(F if i.ty == "float" else I); self.val[i.name] = d
        num = a and isinstance(a[-1], int)
        if op == "add":
            if num:
                self.addc(G(a[0]), a[1], d)
            else:
                self.e("ADD", [G(a[0]), G(a[1])], d=d)
        elif op == "sub":
            self.e("SUB", [G(a[0]), G(a[1])], d=d)
        elif op == "mul":
            self.shl(G(a[0]), POW[a[1]], d) if num and a[1] in POW else self.e("MUL", [G(a[0]), G(a[1])], d=d)
        elif op in ("shl", "lshr"):
            if num:
                (self.shl if op == "shl" else self.shr)(G(a[0]), a[1], d)
            else:
                self.e("SHL" if op == "shl" else "SHR", [G(a[0]), G(a[1])], d=d)
        elif op == "ashr":
            if not num:
                raise Err(">> of a negative number by a variable: use (uint)")
            if a[1] == 15:
                self.neg(self.shr(G(a[0]), 15), d)
            else:                                           # (x + 2^15) >> n, less 2^(15 - n)
                self.addc(self.shr(self.addc(G(a[0]), 0x8000), a[1]), -(0x8000 >> a[1]), d)
        elif op in ("and", "or"):
            if op == "or" and num and self.disjoint(i):
                self.addc(G(a[0]), a[1], d)
            else:
                self.e(op.upper(), [G(a[0]), G(a[1])], d=d)
        elif op == "xor":
            if num and u16(a[1]) == 0x8000:
                self.addc(G(a[0]), 0x8000, d)
            elif num and u16(a[1]) == 0xFFFF:
                self.e("SUB", [("c", 0xFFFF), G(a[0])], d=d)
            else:
                x, y = G(a[0]), G(a[1])
                self.e("SUB", [self.e("OR", [x, y]), self.e("AND", [x, y])], d=d)
        elif op in ("fadd", "fsub") and self.fma(i):
            self.muladd(self.fma(i), F, d)
        elif op in ("fadd", "fsub"):
            n = [self.ir.get(x) if isinstance(x, str) else None for x in a]
            if op == "fadd" and n[1] is not None and n[1].op == "fneg":
                a, op = [a[0], n[1].a[0]], "fsub"
            elif op == "fadd" and n[0] is not None and n[0].op == "fneg":
                a, op = [a[1], n[0].a[0]], "fsub"
            self.e("FADD.32" if op == "fadd" else "FSUB.32", [G(a[0]), G(a[1])], F, d=d)
            k = self.slots.at.get(ONE if op == "fadd" else MINUS)
            if k is not None:
                self.out[-1].two = "FMA.32", (0, 1) if op == "fadd" else (1, 0), f", #{k}"
        elif op == "fmul":
            self.e("FMUL.32", [G(a[0]), G(a[1])], F, d=d)
        elif op == "fneg":
            self.e("FSUB.32", [("f", 0x80000000), G(a[0])], F, d=d)
        elif op == "fdiv":
            one = a[0] == ("f", 0x3F800000)
            r = self.e("FRCP.32", [G(a[1])], F, d=d if one else None)
            if not one:
                self.e("FMUL.32", [G(a[0]), r], F, d=d)
        elif op == "sitofp" and i.x == "i16":
            self.e("FCVT.32", [G(a[0])], F, ", 0", d=d)
        elif op == "uitofp" and i.x == "i16":
            self.e("FADD.32", [self.e("FCVT.32", [self.addc(G(a[0]), 0x8000)], F, ", 0"), ("f", 0x47000000)], F, d=d)
        elif op == "uitofp" and i.x == "i1":
            self.e("FCVT.32", [self.bool(self.cond[a[0]])], F, ", 0", d=d)
        elif op == "fptosi":
            f = self.to_int_of(i)
            if f is not None and f.op != "fmul" and self.fma(f):         # (also next to an FMA of the same if the number itself is needed too)
                self.muladd(self.fma(f), I, d)
            elif f is not None and f.op == "fmul" and self.other(f) is not None and self.trik(self.other(f)) is not None:
                self.muladd((next(x for x in f.a if isinstance(x, str)), self.trik(self.other(f)), ("f", 0x80000000)), I, d)
            elif f is not None and f.op == "fadd" and self.trik(("f", ONE)) is not None:                  # a sum: a 1 + b
                x, y = f.a if isinstance(f.a[0], str) else f.a[::-1]
                self.muladd((x, self.trik(("f", ONE)), y), I, d)
            elif f is not None and f.op == "fsub" and isinstance(f.a[1], str) and self.trik(("f", MINUS)) is not None:
                self.muladd((f.a[1], self.trik(("f", MINUS)), f.a[0]), I, d)
            else:
                self.e("FCVT.32", [G(a[0])], I, ", 1", d=d)
        elif op == "fptoui":
            self.addc(self.e("FCVT.32", [self.e("FSUB.32", [G(a[0]), ("f", 0x47000000)], F)], I, ", 1"), 0x8000, d)
        elif op in ("zext", "sext") and i.x == "i1":
            c = self.cond[a[0]]
            if op == "sext":
                self.neg(self.bool(c), d)
            elif c[0] == "v":
                self.mov(c[1], d)
            else:
                self.bool(c, d)
        elif op == "select":
            self.pick(self.cond[a[0]], G(a[1]), G(a[2]), d)
        elif op == "freeze":
            self.mov(G(a[0]), d)
        elif op == "call":
            self.call(i, d)
        else:
            raise Err(f"not supported on this GPU: {op} ({i.x or i.ty})")

    def muladd(self, m, kind, d):
        """x C[k] + y: y may be C[k - 1]"""
        x, k, y = m; j = self.trik(y)
        if j is not None and j == k - 1 and (j < 16) == (k < 16):
            self.e("FMAC.32" if kind == F else "FMACI.32", [self.g(x)], kind, f", #{k}", d=d)
        else:
            self.e("FMA.32" if kind == F else "FMAI.32", [self.g(x), self.g(y)], kind, f", #{k}", d=d)

    def ir_i1(self, a):
        return isinstance(a, str) and a in self.ir and self.ir[a].ty == "i1"

    def call(self, i, d):
        n, a, G = i.x, i.a, self.g
        n = {"llvm.smin.i16": "__tg_min", "llvm.smax.i16": "__tg_max"}.get(n, n)
        if n in ("__tg_block", "__tg_thread"):
            self.val[i.name] = ("r", 29 if n == "__tg_block" else 31)
        elif n in ("__tg_ld", "__tg_ldf", "__tg_st", "__tg_stf"):
            if not isinstance(a[0], int):
                raise Err("the region of a memory access is a constant")
            b, k = self.addr(a[1]); q = f", #{k}" + (f", @{a[0]}" if a[0] else ""); f = n.endswith("f")
            if n[5:7] == "ld":
                self.e("LDR.F" if f else "LDR", [b], F if f else I, q, d=d)
            else:
                self.out.append(M("STR.F" if f else "STR", None, [b, G(a[2])], q))
        elif n == "__tg_tri":
            if not (self.pixel and isinstance(a[0], int) and 0 <= a[0] < 16):
                raise Err("tri(k): in a pixel shader, k = 0 .. 15")
            self.e("LDC.F", [self.base], F, f", #{a[0]}", d=d)
        elif n == "__tg_tex":
            self.e("TEX", [G(a[0]), G(a[1])], d=d)
        elif n == "__tg_rcp":
            self.e("FRCP.32", [G(a[0])], F, d=d)
        elif n == "__tg_hi":
            k = self.trik(a[0]) if isinstance(a[0], str) else None
            if k is None:
                self.hi(G(a[0]), d)
            else:                                           # half a word of the constant memory
                self.e("LDC", [self.base if k < 16 else ("c", 16)], I, f", #{2 * (k & 15) + 1}", d=d)
        elif n in ("__tg_mulhu", "__tg_min", "__tg_max", "__tg_shade"):
            self.e({"__tg_mulhu": "MULHU", "__tg_min": "MIN", "__tg_max": "MAX", "__tg_shade": "SHADE"}[n], [G(a[0]), G(a[1])], d=d)
        elif n in ("llvm.umin.i16", "llvm.umax.i16"):
            self.addc(self.e("MIN" if "min" in n else "MAX", [self.addc(G(a[0]), 0x8000), self.addc(G(a[1]), 0x8000)]), 0x8000, d)
        elif n == "llvm.usub.sat.i16":
            x, y = G(a[0]), G(a[1])
            self.e("SUB", [self.e("MAX", [self.addc(x, 0x8000), self.addc(y, 0x8000)]), self.addc(y, 0x8000)], d=d)
        elif n == "llvm.abs.i16":
            x = G(a[0]); self.e("MAX", [x, self.neg(x)], d=d)
        elif n in ("llvm.fshl.i16", "llvm.fshr.i16") and isinstance(a[2], int):
            s = a[2] & 15; s = s if "shl" in n else 16 - s
            self.e("ADD", [self.shl(G(a[0]), s), self.shr(G(a[1]), 16 - s)], d=d)
        elif n == "llvm.bswap.i16":
            x = G(a[0]); self.e("ADD", [self.shl(x, 8), self.shr(x, 8)], d=d)
        elif n == "__tg_emit":
            if not self.pixel:
                raise Err("emit in a kernel")
            self.out.append(M("EMITR" if a[2] else "EMITRZ", None, [G(a[0]), G(a[1])]))
        else:
            raise Err(f"a call of {n}: only what tgpu.h has (is a function not inlined?)")

    # ---- phis: copies at the end of the blocks before
    def phis(self, blocks):
        at = {n: l for n, l in self.blocks}
        for b in blocks:
            ph = [i for i in b.ins if i.op == "phi"]
            for p in {p for i in ph for p in i.x}:
                todo = [(self.val[i.name], self.g_late(i.a[i.x.index(p)])) for i in ph]
                l = at[p]; e = len(l)
                while e and l[e - 1].op in ("BR", "CMP"):
                    e -= 1
                tmp = {}
                for d, s in todo:                           # (a phi read by another copy after it was written)
                    if any(s2 is d for _, s2 in todo) and s is not d:
                        tmp[d] = self.new(d.k); l.insert(e, M("MOV", tmp[d], [d])); e += 1
                for d, s in todo:
                    if s is not d:
                        l.insert(e, M("MOV", d, [tmp.get(s, s) if isinstance(s, V) else s])); e += 1

    def g_late(self, a):
        if isinstance(a, str) and a in self.cond:
            raise Err("a condition over a branch")
        return self.g(a)


from backend import finish                                  # noqa: E402  (registers and output)


MORE = ["-mllvm", "-unroll-threshold=4000"]                   # unrolls longer loops too (some versions of clang stop at one that others unroll)


def to_ir(path, defs=(), more=()):
    r = subprocess.run([CLANG, *FLAGS, *more, *(["-gline-tables-only"] if os.environ.get("SHC_LINES") == "1" else []), "-I", HERE, *(f"-D{d}" for d in defs), "-S", "-emit-llvm", "-o", "-", path], capture_output=True, text=True)
    if r.returncode:
        raise Err(r.stderr)
    if r.stderr.strip():
        print(r.stderr, file=sys.stderr)
    return r.stdout


def names(ir):
    return re.findall(r"^define [^\n]*@((?:px|kn)_\w+)\(", ir, re.M)


def compile_ir(ir, fn, lat=None, info=None, slots=None):
    """slots: the frame's constants the shader may use (Slots). None: all 16 for a pixel shader, none for a kernel"""
    args, blocks = irread.parse(ir, fn); blocks = opt.run(blocks)
    return finish(Select, M, fn, args, blocks, lat, info, slots or Slots(16 if fn.startswith("px_") else 0))


def compile_shader(path, name=None, defs=(), lat=None, info=None, slots=None):
    """-> assembly text. name: PIXEL(name) or KERNEL(name), or the file's only one. lat: (FP, integer, load) latencies sim/sched.py will be called with.
    info["frame"]: {k: bits}, the frame's constants the host has to write (register 12) besides frame(k)"""
    ir = to_ir(path, [f"{k}={v}" for k, v in defs.items()] if isinstance(defs, dict) else defs)
    n = names(ir)
    fn = next((x for x in n if x[3:] == name), None) if name else n[0] if len(n) == 1 else None
    if fn is None:
        raise Err(f"{path}: which one? {', '.join(x[3:] for x in n) or 'no PIXEL or KERNEL in it'}")
    if re.search(r"^define [^\n]*@" + fn + r"\((?:(?!^\}).)*= alloca ", ir, re.M | re.S):      # an array is left: only a loop that is not unrolled keeps one
        ir = to_ir(path, [f"{k}={v}" for k, v in defs.items()] if isinstance(defs, dict) else defs, MORE)
    return compile_ir(ir, fn, lat, info, slots)


def main():
    p = argparse.ArgumentParser(description="C++ shaders for tiny-gpu's wide core")
    p.add_argument("file"); p.add_argument("-f", "--function"); p.add_argument("-D", action="append", default=[], dest="defs"); p.add_argument("-o")
    p.add_argument("--ir", action="store_true", help="clang's output"); p.add_argument("-v", action="store_true", help="counts, to stderr")
    a = p.parse_args()
    try:
        if a.ir:
            print(to_ir(a.file, a.defs)); return
        info = {}
        t = compile_shader(a.file, a.function, a.defs, info=info)
        if a.v:
            print("  ".join(f"{k} {v}" for k, v in info.items()), file=sys.stderr)
        open(a.o, "w").write(t) if a.o else print(t, end="")
    except Err as e:
        sys.exit(f"shc: {e}")


if __name__ == "__main__":
    main()
