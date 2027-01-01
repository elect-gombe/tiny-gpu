"""LLVM IR -> assembly for a core with 32-bit integer registers and branches that each thread takes on its own (docs/vulkan-shaders.md has the instructions)."""
import os
import struct

from llir import Reader
from spirv import Err

SR = "wgx wgy wgz lidx vertex instance vout px py front helper dx dy pcx pcy".split()
DATA = 148                                                  # the constant memory's byte with the address of the program's constant arrays (tocpp.DATA)
I, F = "R", "F"
INV = {"eq": "ne", "ne": "eq", "lt": "nlt", "le": "nle", "ltu": "nltu", "leu": "nleu"}
u32 = lambda x: x & 0xFFFFFFFF
bits = lambda f: struct.unpack("<I", struct.pack("<f", f))[0]


class V:
    """a virtual register"""
    __slots__ = ("k", "n", "temp")

    def __init__(self, k, n, temp=False):
        self.k, self.n, self.temp = k, n, temp

    def __hash__(self):
        return self.n

    def __repr__(self):
        return f"{self.k}v{self.n}"


class M:
    """op; d: the register written; s: operands: V, ("i", 32 bits), ("f", 32 bits), ("c", byte of the constant memory), ("t", the triangle's word); q: offset, space or special register;
    tied: d is read too (it keeps its value in some threads or some cases); to: a branch's targets"""
    __slots__ = ("op", "d", "s", "q", "tied", "to")

    def __init__(self, op, d=None, s=(), q=None, tied=False, to=None):
        self.op, self.d, self.s, self.q, self.tied, self.to = op, d, list(s), q, tied, to

    def reads(self):
        return [x for x in self.s if isinstance(x, V)] + ([self.d] if self.tied else [])

    def effect(self):
        return self.op.split(".")[0] in ("ST", "ATOM", "CAS", "BARRIER", "KILL", "KILLIF", "EMIT", "BR", "BNZ", "BZ", "BRALL", "EXIT", "EMITR", "EMITRZ")

    def __repr__(self):
        return f"{self.op} {self.d} {self.s} {self.q or ''} {self.to or ''}"


def seen_back(flow, t):
    """the blocks that can be reached from t"""
    seen, todo = set(), list(flow[t])
    while todo:
        x = todo.pop()
        if x not in seen:
            seen.add(x); todo += flow[x]
    return seen


class Select:
    raw = False                                             # True: a C++ shader (cpp.py): addresses in 16-bit words, the source says what a launch's numbers are

    def __init__(self, r, fn, ahead=0):
        """ahead: so many copies that one way out of a branch needs are made before it, by all threads: that way needs no block of its own then"""
        self.ahead, self.early, self.test = ahead, set(), None
        self.r, self.blocks = r, self.sorted(r.function(fn)); self.nv = 0; self.val = {}; self.ptr = {}; self.frame = 0; self.out = []; self.code = []; self.words = []; self.at = {}; self.data = None; self.shorts = set(); self.fixed = set()      # fixed: what loads of read-only memory give
        self.ir = {i.name: i for _, l in self.blocks for i in l if i.name}; self.ty = {k: i.ty for k, i in self.ir.items()}
        self.preds = {}
        for b, l in self.blocks:
            for t in self.targets(l[-1]):
                self.preds.setdefault(t, []).append(b)
        for _, l in self.blocks:
            for i in l:
                if i.op == "phi":
                    self.val[i.name] = self.new(F if i.ty == "float" else I)
                elif i.op == "alloca":
                    self.ptr[i.name] = (None, self.frame); self.frame += self.r.size(i.x) + 3 & ~3
        for b, l in self.blocks:
            self.out = []; self.code.append((b, self.out))
            for i in l:
                if i.op not in ("br", "switch", "ret"):
                    self.ins(i)
            self.end(b, l[-1])
        if self.data is not None:
            self.code[0][1].insert(0, M("MOV", self.data, [("c", DATA)]))

    def sorted(self, blocks):
        """the blocks so that a value is made before it is used (reverse postorder)"""
        at = dict(blocks); seen, out = {blocks[0][0]}, []; st = [(blocks[0][0], iter(self.targets(blocks[0][1][-1])))]
        while st:
            t = next((t for t in st[-1][1] if t not in seen), None)
            if t is None:
                out.append(st.pop()[0])
            else:
                seen.add(t); st.append((t, iter(self.targets(at[t][-1]))))
        return [(b, at[b]) for b in reversed(out)]

    @staticmethod
    def targets(i):
        return list(dict.fromkeys(i.x)) if i.op == "br" else list(dict.fromkeys([i.x[0]] + [t for _, t in i.x[1]])) if i.op == "switch" else []

    def new(self, k=I):
        self.nv += 1
        return V(k, self.nv)

    def e(self, op, s, k=I, q=None, d=None):
        """an instruction with at most one operand that is not a register"""
        d = d or self.new(k); s = list(s); other = [j for j, x in enumerate(s) if not isinstance(x, V)]
        for j in other[1:]:
            s[j] = self.reg(s[j])
        self.out.append(M(op, d, s, q)); return d

    def reg(self, x):
        if isinstance(x, V):
            return x
        k = F if x[0] == "f" or x[-1] == F else I; d = self.new(k); self.out.append(M("MOV.F" if k == F else "MOV", d, [x])); return d

    def mov(self, d, x):
        self.out.append(M("MOV.F" if d.k == F else "MOV", d, [x])); return d

    def g(self, a):
        """an operand of the IR -> one of ours"""
        if isinstance(a, tuple):
            if a[0] == "g":
                b, o = self.address(a, None); return self.e("ADD", [b, ("i", o)])
            return a
        if a in self.ptr:
            b, o = self.ptr[a]; return ("i", u32(o)) if b is None else b if o == 0 else self.e("ADD", [b, ("i", u32(o))])
        if a not in self.val:
            self.val[a] = self.new(F if self.ty[a] == "float" else I)
        return self.val[a]

    # ---- pointers: (register or None, number)
    def address(self, a, t):
        if isinstance(a, tuple):
            if a[0] == "g":                                 # a constant array: its place after the program's others
                if a[1] not in self.at:
                    self.at[a[1]] = 4 * len(self.words); self.words += self.r.data(a[1])
                if self.data is None:
                    self.data = self.new()
                return self.data, self.at[a[1]] + a[2]
            return None, a[1]
        return self.ptr[a] if a in self.ptr else (self.g(a), 0)

    def space(self, a, t):
        """which memory a pointer goes to: its address space; 0: the thread's own (an alloca) or a constant array"""
        n = int(t[3:])
        if n:
            return "gg_s"[n]
        seen, todo, r = set(), [a], set()
        while todo:
            x = todo.pop()
            if isinstance(x, tuple):
                r.add("g" if x[0] == "g" else "p"); continue
            if x in seen:
                continue
            seen.add(x); i = self.ir[x]
            if i.op == "alloca":
                r.add("p")
            elif i.op == "gep":
                todo.append(i.a[0])
            elif i.op in ("phi", "select", "freeze"):
                todo += i.a[-2:] if i.op == "select" else i.a
            else:
                raise Err(f"a pointer from {i.op}")
        if len(r) != 1:
            raise Err("a pointer to a constant array or to a variable")
        return r.pop()

    def gep(self, i):
        b, o = self.address(i.a[0], None); t = i.x
        for n, x in enumerate(i.a[1:]):
            if n and t[0] == "str":
                o += self.r.offset(t, [x[1]])[0]; t = t[1][x[1]]; continue
            if n:
                t = t[2]
            s = self.r.size(t)
            if isinstance(x, tuple):
                o += (x[1] - 2 ** 32 if x[1] >> 31 else x[1]) * s
            else:
                y = self.times(self.g(x), s); b = y if b is None else self.e("ADD", [b, y])
        self.ptr[i.name] = (b, o)

    def times(self, x, n, d=None):
        if n and not n & (n - 1):
            return self.e("SHL", [x, ("i", n.bit_length() - 1)], d=d) if n > 1 or d else x
        return self.e("MUL", [x, ("i", u32(n))], d=d)

    # ---- helpers
    def popcount(self, x, d=None):
        e = self.e; c = lambda n: ("i", n)
        x = e("SUB", [x, e("AND", [e("SHR", [x, c(1)]), c(0x55555555)])]); x = e("ADD", [e("AND", [x, c(0x33333333)]), e("AND", [e("SHR", [x, c(2)]), c(0x33333333)])])
        x = e("AND", [e("ADD", [x, e("SHR", [x, c(4)])]), c(0x0F0F0F0F)]); return e("SHR", [e("MUL", [x, c(0x01010101)]), c(24)], d=d)

    def swaps(self, x, steps, d=None):
        for n, (s, m) in enumerate(steps):
            last = d if n == len(steps) - 1 else None
            x = self.e("OR", [self.e("SHL", [x, ("i", s)]), self.e("SHR", [x, ("i", s)])], d=last) if m is None else \
                self.e("OR", [self.e("SHL", [self.e("AND", [x, ("i", m)]), ("i", s)]), self.e("AND", [self.e("SHR", [x, ("i", s)]), ("i", m)])], d=last)
        return x

    def cmov(self, c, a, b, d):
        """d = c ? a : b"""
        self.mov(d, b); f = d.k == F
        self.out.append(M("CMOV.F" if f else "CMOV", d, [self.reg(c), a], tied=True)); return d

    def factor(self, a):
        """a product with a factor that is no register -> (the other one, the factor)"""
        m = self.ir.get(a) if isinstance(a, str) else None
        if m is None or m.op != "fmul":
            return None
        x, y = (self.g(z) for z in m.a)
        return (x, y) if isinstance(x, V) and not isinstance(y, V) else (y, x) if isinstance(y, V) and not isinstance(x, V) else None

    def cond(self, a):
        """a condition for a branch: (register, taken if it is not 0?)"""
        yes = True
        while isinstance(a, str):
            i = self.ir[a]
            if i.op == "xor" and i.a[1] == ("i", 1):
                a = i.a[0]; yes = not yes
            elif i.op == "icmp" and i.x in ("eq", "ne") and i.a[1] == ("i", 0) and not i.ta[0].startswith("ptr"):
                r = self.g(i.a[0]); return self.reg(r), yes == (i.x == "ne")
            else:
                break
        return self.reg(self.g(a)), yes

    # ---- one instruction
    def ins(self, i):
        op, G, e = i.op, self.g, self.e
        if op in ("phi", "alloca"):
            return
        if op == "gep":
            return self.gep(i)
        if op in ("inttoptr", "addrspacecast", "ptrtoint") or op == "bitcast" and i.ty.startswith("ptr"):
            self.ptr[i.name] = self.address(i.a[0], None); return
        if op == "extractvalue":
            c = self.ir[i.a[0]]
            if c.op != "cmpxchg":
                raise Err("a value of several parts")
            v = self.val[i.a[0]]; self.ty[i.name] = "i32" if i.x == 0 else "i1"
            if i.x == 0:
                self.val[i.name] = v
            else:
                self.val[i.name] = e("CMP.eq", [v, G(c.a[1])])
            return
        t = i.ty; n = int(t[1:]) if isinstance(t, str) and t[0] == "i" and t != "i32" else 32
        for j, x in enumerate(i.a):                         # (a narrow number has nothing above its bits, as a register that holds one)
            w = i.ta[j] if j < len(i.ta) and op != "select" else t
            if isinstance(x, tuple) and x[0] == "i" and w in ("i16", "i8"):
                i.a[j] = "i", x[1] & (1 << int(w[1:])) - 1
        if t not in ("i32", "float", "void", "pair") and not (isinstance(t, str) and (t.startswith("ptr") or n < 32)):
            raise Err(f"a value of type {t} ({op})")
        # values that are operands, not instructions
        if op == "call" and i.x in ("__tg_c", "__tg_cf") and isinstance(i.a[0], tuple):
            self.val[i.name] = ("c", i.a[0][1], F if t == "float" else I); return
        if op == "call" and i.x in ("__tg_t", "__tg_tf"):
            self.val[i.name] = ("t", i.a[0][1], F if t == "float" else I); return
        if op in ("zext", "freeze"):
            self.val[i.name] = G(i.a[0]); return
        d = None
        if i.name:
            d = self.val.get(i.name) or self.new(F if t == "float" else I); self.val[i.name] = d
        a = i.a; mask = lambda f: e("AND", [f(None), ("i", (1 << n) - 1)], d=d) if n < 32 else f(d)
        wide = lambda x, t: x if t == "i32" or t.startswith("ptr") else self.sext(G(x) if not isinstance(x, tuple) else x, int(t[1:]))
        if op in ("add", "sub", "mul"):
            if op == "mul" and isinstance(a[1], tuple):
                mask(lambda d: self.times(G(a[0]), a[1][1], d))
            elif op == "add" and n == 1:
                e("XOR", [G(a[0]), G(a[1])], d=d)
            else:
                mask(lambda d: e(op.upper(), [G(a[0]), G(a[1])], d=d))
        elif op in ("and", "or", "xor"):
            e(op.upper(), [G(a[0]), G(a[1])], d=d)
        elif op == "shl":
            mask(lambda d: e("SHL", [G(a[0]), G(a[1])], d=d))
        elif op == "lshr":
            e("SHR", [G(a[0]), G(a[1])], d=d)
        elif op == "ashr":
            mask(lambda d: e("SAR", [self.sext(G(a[0]), n), G(a[1])], d=d))
        elif op == "fadd":
            for x, y in ((a[0], a[1]), (a[1], a[0])):
                m = self.factor(x)
                if m:
                    y = self.reg(G(y)); self.out.append(M("FMA", d, [m[0], m[1], y])); return
            e("FADD", [G(a[0]), G(a[1])], F, d=d)
        elif op == "fsub":
            m = self.factor(a[1])
            if m and m[1][0] == "f":                        # y - x K = x (-K) + y
                y = self.reg(G(a[0])); self.out.append(M("FMA", d, [m[0], ("f", m[1][1] ^ 0x80000000), y])); return
            e("FSUB", [G(a[0]), G(a[1])], F, d=d)
        elif op == "fmul":
            e("FMUL", [G(a[0]), G(a[1])], F, d=d)
        elif op == "fdiv":
            x = a[0] == ("f", bits(1.0)); r = e("FRCP", [G(a[1])], F, d=d if x else None)
            if not x:
                e("FMUL", [G(a[0]), r], F, d=d)
        elif op == "fneg":
            e("FNEG", [G(a[0])], F, d=d)
        elif op == "icmp":
            p = i.x; x, y = a
            if p[0] == "s":
                x, y = (("i", u32((v[1] ^ 1 << int(tt[1:]) - 1) - (1 << int(tt[1:]) - 1))) if isinstance(v, tuple) and tt not in ("i32",) and tt[0] == "i" else v if isinstance(v, tuple) else wide(v, tt) for v, tt in zip(a, i.ta))
            x, y = (z if isinstance(z, V) else G(z) for z in (x, y)); q = p if p in ("eq", "ne") else p[1:]
            if q in ("gt", "ge"):
                x, y, q = y, x, {"gt": "lt", "ge": "le"}[q]
            e("CMP." + q + ("u" if p[0] == "u" else ""), [x, y], d=d)
        elif op == "fcmp":
            self.fcmp(i.x, G(a[0]), G(a[1]), d)
        elif op == "select":
            self.select(i, d)
        elif op == "sext":
            self.sext(G(a[0]), int(i.ta[0][1:]), d)
        elif op == "trunc":
            e("AND", [G(a[0]), ("i", (1 << n) - 1)], d=d)
        elif op in ("sitofp", "uitofp"):
            e("ITOF" if op[0] == "s" else "UTOF", [wide(a[0], i.ta[0]) if op[0] == "s" and i.ta[0] != "i32" else G(a[0])], F, d=d)
        elif op in ("fptosi", "fptoui"):
            mask(lambda d: e("FTOI" if op[4] == "s" else "FTOU", [G(a[0])], d=d))
        elif op == "bitcast":
            self.mov(d, G(a[0])) if (t == "float") == (i.ta[0] == "float") else e("BITS.F" if t == "float" else "BITS", [G(a[0])], d.k, d=d)
        elif op in ("load", "store"):
            p = a[-1]; tt = t if op == "load" else i.ta[0]; s = self.space(p, i.ta[-1]); b, o = self.address(p, None)
            if tt not in ("float", "i32") and not (isinstance(tt, str) and tt.startswith("ptr")):
                raise Err(f"a {op} of {tt}")
            f = ".F" if tt == "float" else ""; b = [] if b is None else [self.reg(b)]
            if op == "load":
                self.out.append(M("LD" + f, d, b, (o, s)))
            else:
                self.out.append(M("ST" + f, None, b + [self.reg(G(a[0]))], (o, s)))
        elif op == "atomicrmw":
            s = self.space(a[0], i.ta[0]); b, o = self.address(a[0], None); x = G(a[1]); k = {"xchg": "swap"}.get(i.x, i.x)
            if k == "sub":
                x = e("SUB", [("i", 0), x]); k = "add"
            if k not in ("add", "and", "or", "xor", "min", "max", "umin", "umax", "swap"):
                raise Err(f"atomic {k}")
            self.out.append(M("ATOM." + k, d or self.new(), ([] if b is None else [self.reg(b)]) + [self.reg(x)], (o, s)))
        elif op == "cmpxchg":
            s = self.space(a[0], i.ta[0]); b, o = self.address(a[0], None); y = self.reg(G(a[2])); b = [] if b is None else [self.reg(b)]; self.mov(d, G(a[1]))
            self.out.append(M("CAS", d, b + [y], (o, s), tied=True))
        elif op == "call":
            self.call(i, d, n)
        else:
            raise Err(f"not supported: {op}")

    def sext(self, x, n, d=None):
        if n == 32:
            return x
        return self.e("SUB", [("i", 0), x], d=d) if n == 1 else self.e("SAR", [self.e("SHL", [x, ("i", 32 - n)]), ("i", 32 - n)], d=d)

    def fcmp(self, p, x, y, d):
        e = self.e
        if p in ("ogt", "oge", "ugt", "uge"):
            x, y, p = y, x, p[0] + "l" + p[2]
        c = {"oeq": "eq", "une": "ne", "olt": "lt", "ole": "le", "ult": "nle", "ule": "nlt"}.get(p)
        if c:
            if p[0] == "u" and p != "une":                  # not ordered or x < y: not y <= x
                x, y = y, x
            return e("CMPF." + c, [x, y], d=d)
        if p in ("one", "ueq"):
            r = e("OR", [e("CMPF.lt", [x, y]), e("CMPF.lt", [y, x])], d=d if p == "one" else None); return r if p == "one" else e("XOR", [r, ("i", 1)], d=d)
        if p in ("ord", "uno"):
            t = "eq" if p == "ord" else "ne"; o = ("AND" if p == "ord" else "OR")
            if not isinstance(y, V):                        # (compared with a number: only x can be a NaN)
                return e("CMPF." + t, [x, x], d=d)
            return e(o, [e("CMPF." + t, [x, x]), e("CMPF." + t, [y, y])], d=d)
        raise Err(f"fcmp {p}")

    def select(self, i, d):
        c, a, b = i.a; G = self.g
        if isinstance(c, tuple):
            return self.mov(d, G(a if c[1] else b))
        while isinstance(c, str) and self.ir[c].op == "xor" and self.ir[c].a[1] == ("i", 1):
            c = self.ir[c].a[0]; a, b = b, a
        one = ("f", bits(1.0)); z = ("f", 0)
        if (a, b) == (one, z):
            return self.e("UTOF", [G(c)], F, d=d)
        if i.ty == "i1" and b == ("i", 0):
            return self.e("AND", [G(c), G(a)], d=d)
        if i.ty == "i1" and a == ("i", 1):
            return self.e("OR", [G(c), G(b)], d=d)
        a, b = G(a), G(b)
        return self.cmov(G(c), a, b, d)

    def call(self, i, d, n):
        f, G, e = i.x, self.g, self.e; a = [G(x) for x in i.a] if not f.startswith("llvm.mem") else i.a; b = f.split(".")
        if f in ("__tg_sr", "__tg_srf"):
            self.out.append(M("SR.F" if f[-1] == "f" else "SR", d, [], SR[a[0][1]]))
        elif f in ("__tg_c", "__tg_cf"):
            p, o = self.address(i.a[0], None); self.out.append(M("LDC.F" if f[-1] == "f" else "LDC", d, [self.reg(p)], (o, "c")))
        elif f in ("__tg_u", "__tg_uf"):
            p, o = self.split(i.a[0]); self.out.append(M("LD.F" if f[-1] == "f" else "LD", d, [] if p is None else [self.reg(p)], (o, "g"))); self.fixed.add(d)
        elif f in ("__tg_mulhu", "__tg_mulhs"):
            e("MULHU" if f[-1] == "u" else "MULHS", a, d=d)
        elif f == "__tg_floors":
            self.out.append(M("FLOOR", d, [self.reg(a[0])], "small"))
        elif f == "__tg_floor":
            e("FLOOR", a, d=d)
        elif f == "__tg_texel":
            if not isinstance(a[2], tuple):
                raise Err("an image chosen at run time")
            self.out.append(M("TEXEL", d, [self.reg(a[0]), self.reg(a[1])], a[2][1]))
        elif f == "__tg_quad":
            self.out.append(M("QUAD", d, [self.reg(a[0])], ("left", "right", "upper", "lower", "q0", "q1", "q2")[a[1][1]]))
        elif f in ("__tg_near", "__tg_nearf"):
            self.out.append(M("NEAR" + ".F" * (f[-1] == "f"), d, [self.reg(a[0])], a[1][1] if f[-1] == "r" else 0))
        elif f == "__tg_wrap":
            self.out.append(M("WRAP", d, [self.reg(a[0]), a[1]]))
        elif f == "__tg_place":
            self.out.append(M("PLACE", d, [self.reg(a[0])], a[1]))
        elif f == "__tg_fix":
            self.out.append(M("FIX", d, [self.reg(a[0])], (a[1], a[2])))
        elif f in ("__tg_texl", "__tg_texlf"):
            self.out.append(M("TEX.L" + "F" * (f[-1] == "f"), d, [self.reg(a[0]), self.reg(a[1])]))
        elif f == "__tg_before":                            # (k138.py, signs: the sign of a difference does as well)
            self.out.append(M("CMP.lt", d, [self.reg(x) for x in a[:2]])); self.shorts.add(d)
        elif f == "__tg_sat" and any(isinstance(x, V) or x[0] != "f" for x in a[1:3]):
            x, y = self.new(F), self.new(F); r = [self.reg(q) for q in a[:3]]; self.out += [M("FMUL", x, r[:2]), M("FADD", y, [x, r[2]]), M("FCVTI", d, [y])]
        elif f == "__tg_sat":
            self.out.append(M("SAT", d, [self.reg(a[0])], (a[1], a[2])))
        elif f in ("__tg_short", "__tg_tx"):
            self.out.append(M("SHORT" if f[-1] == "t" else "TX", d, [self.reg(a[0])]))
        elif f in ("__tg_tex", "__tg_pack"):
            self.out.append(M("TEX" if f[-1] == "x" else "PACK", d, [self.reg(x) if f[-1] == "x" else x for x in a]))
        elif f == "__tg_chan":
            self.out.append(M("CHAN", d, [self.reg(a[0])], a[1][1]))
        elif f == "__tg_killif" and a[0] == ("i", 0):       # (never)
            pass
        elif f == "__tg_killif":
            self.out.append(M("KILLIF", None, [self.reg(a[0])]))
        elif f in ("__tg_barrier", "__tg_kill"):
            self.out.append(M("BARRIER" if f[5] == "b" else "KILL"))
        elif f == "__tg_emit":
            self.out.append(M("EMIT", None, [self.reg(a[0]), self.reg(a[1])]))
        elif b[0] == "llvm" and b[1] in ("smin", "smax", "umin", "umax") and n == 32:
            e({"smin": "MIN", "smax": "MAX", "umin": "MINU", "umax": "MAXU"}[b[1]], a, d=d)
        elif b[0] == "llvm" and b[1] in ("minnum", "maxnum", "minimumnum", "maximumnum"):
            e("FMIN" if "min" in b[1][:3] else "FMAX", a, F, d=d)
        elif f == "llvm.fabs.f32":
            e("FABS", a, F, d=d)
        elif f == "llvm.copysign.f32":
            e("BITS.F", [e("OR", [e("AND", [e("BITS", [a[0]]), ("i", 0x7FFFFFFF)]), e("AND", [e("BITS", [a[1]]), ("i", 0x80000000)])])], F, d=d)
        elif f == "llvm.fmuladd.f32":
            e("FADD", [e("FMUL", a[:2], F), a[2]], F, d=d)
        elif f == "llvm.floor.f32":                         # (one that clang made: any size)
            r = e("ITOF", [e("FLOOR", [a[0]])], F); self.cmov(e("CMPF.lt", [e("FABS", [a[0]], F), ("f", bits(8388608.0))]), r, a[0], d)
        elif f == "llvm.abs.i32":
            e("MAX", [a[0], e("SUB", [("i", 0), a[0]])], d=d)
        elif f in ("llvm.fshl.i32", "llvm.fshr.i32") and isinstance(a[2], tuple) and a[2][1] % 32:
            s = a[2][1] % 32; s = s if f[-5] == "l" else 32 - s; e("OR", [e("SHL", [a[0], ("i", s)]), e("SHR", [a[1], ("i", 32 - s)])], d=d)
        elif f in ("llvm.fshl.i32", "llvm.fshr.i32"):       # the shift's other part by one less, so that 0 works
            l = f[-5] == "l"; s = e("AND", [a[2], ("i", 31)]); r = e("XOR", [s, ("i", 31)])
            e("OR", [e("SHL", [a[0], s]), e("SHR", [e("SHR", [a[1], ("i", 1)]), r])] if l else [e("SHL", [e("SHL", [a[0], ("i", 1)]), r]), e("SHR", [a[1], s])], d=d)
        elif f == "llvm.usub.sat.i32":
            e("SUB", [e("MAXU", [a[0], a[1]]), a[1]], d=d)
        elif f == "llvm.uadd.sat.i32":
            s = e("ADD", [a[0], a[1]]); self.cmov(e("CMP.ltu", [s, a[0]]), ("i", 0xFFFFFFFF), s, d)
        elif f in ("llvm.ucmp.i32.i32", "llvm.scmp.i32.i32"):
            u = "u" if f[5] == "u" else ""; e("SUB", [e("CMP.lt" + u, [a[1], a[0]]), e("CMP.lt" + u, [a[0], a[1]])], d=d)
        elif f == "llvm.ctpop.i32":
            self.popcount(a[0], d)
        elif f == "llvm.cttz.i32":
            self.popcount(e("AND", [e("XOR", [a[0], ("i", 0xFFFFFFFF)]), e("SUB", [a[0], ("i", 1)])]), d)
        elif f == "llvm.ctlz.i32":
            x = a[0]
            for s in (1, 2, 4, 8, 16):
                x = e("OR", [x, e("SHR", [x, ("i", s)])])
            e("SUB", [("i", 32), self.popcount(x)], d=d)
        elif f == "llvm.bitreverse.i32":
            self.swaps(a[0], [(1, 0x55555555), (2, 0x33333333), (4, 0x0F0F0F0F), (8, 0x00FF00FF), (16, None)], d)
        elif f == "llvm.bswap.i32":
            self.swaps(a[0], [(8, 0x00FF00FF), (16, None)], d)
        elif f.startswith(("llvm.memcpy", "llvm.memset", "llvm.memmove")):
            self.memory(i, f[8:11])
        else:
            raise Err(f"a call of {f}")

    def split(self, a):
        """an integer address -> (register, number)"""
        o = 0
        while isinstance(a, str) and a in self.ir and self.ir[a].op == "add" and isinstance(self.ir[a].a[1], tuple):
            o += self.ir[a].a[1][1]; a = self.ir[a].a[0]
        o = u32(o); o = o - 2 ** 32 if o >> 31 else o
        if isinstance(a, tuple):
            return None, u32(a[1] + o)
        return (self.g(a), o) if -32768 <= o < 32768 else (self.e("ADD", [self.g(a), ("i", u32(o))]), 0)

    def memory(self, i, what):
        """memcpy, memset of a known size, word by word"""
        n = i.a[2]
        if not isinstance(n, tuple) or n[1] % 4 or n[1] > 1024:
            raise Err("a copy of a size that is not known, or of more than 256 words")
        s, (b, o) = self.space(i.a[0], i.ta[0]), self.address(i.a[0], None); b = [] if b is None else [self.reg(b)]
        if what == "set":
            v = i.a[1][1] & 255; x = self.reg(("i", v * 0x01010101)); x = [x] * (n[1] // 4)
        else:
            s2, (b2, o2) = self.space(i.a[1], i.ta[1]), self.address(i.a[1], None); b2 = [] if b2 is None else [self.reg(b2)]; x = []
            for k in range(0, n[1], 4):
                x.append(self.new()); self.out.append(M("LD", x[-1], b2, (o2 + k, s2)))
        for k, y in enumerate(x):
            self.out.append(M("ST", None, b + [y], (o + 4 * k, s)))

    # ---- the end of a block; phis: copies in the blocks before, in a block of its own where an edge needs one
    def copies(self, b, t):
        """the moves an edge b -> t needs"""
        l = next(l for n, l in self.blocks if n == t); todo = [(self.val[i.name], i.a[i.x.index(b)]) for i in l if i.op == "phi"]; save, self.out = self.out, []
        m = [(d, self.g(a)) for d, a in todo]; m = [(d, s) for d, s in m if s is not d]
        while m:                                            # those nobody reads any more first; a cycle: one goes to a new register
            k = next((k for k, (d, _) in enumerate(m) if all(s is not d for j, (_, s) in enumerate(m) if j != k)), None)
            if k is None:
                d = m[0][0]; t2 = self.new(d.k); self.mov(t2, d); m = [(x, t2 if s is d else s) for x, s in m]
            else:
                self.mov(*m.pop(k))
        r, self.out = self.out, save
        return r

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
        c = self.copies(b, t)
        if not c:
            return t
        if not many:
            self.out += c; return t
        n = f"{b}.{t}"; self.code.append((n, c + [M("BR", to=[t])])); return n

    def phis(self, b):
        return {self.val[j.name] for j in next(l for n, l in self.blocks if n == b) if j.op == "phi"}

    def back(self, b, t):
        """is b -> t a loop's way back? (the blocks are in reverse postorder)"""
        n = [x for x, _ in self.blocks]; return n.index(t) <= n.index(b)

    def end(self, b, i):
        t = self.targets(i)
        if i.op == "ret":
            self.out.append(M("EXIT")); return
        if i.op == "br" and len(t) == 1:
            self.edge(b, t[0], False); self.out.append(M("BR", to=[t[0]])); return
        if i.op == "br":
            if isinstance(i.a[0], tuple):
                x = i.x[0 if i.a[0][1] else 1]; self.edge(b, x, False); self.out.append(M("BR", to=[x])); return
            c, yes = self.cond(i.a[0]); self.test = c; x = [self.edge(b, y, True) for y in i.x]
            self.out.append(M("BNZ" if yes else "BZ", None, [c], to=x)); return
        v = self.reg(self.g(i.a[0])); lab = {y: self.edge(b, y, True) for y in t}      # a switch: one comparison after the other
        for k, (n, y) in enumerate(i.x[1]):
            c = self.e("CMP.eq", [v, ("i", n)]) if n else v; nxt = f"{b}.{k}" if k + 1 < len(i.x[1]) else lab[i.x[0]]
            self.out.append(M("BNZ" if n else "BZ", None, [c], to=[lab[y], nxt]))
            if k + 1 < len(i.x[1]):
                self.out = []; self.code.append((nxt, self.out))
        if not i.x[1]:
            self.out.append(M("BR", to=[lab[i.x[0]]]))


# ---- registers
BRV = os.environ.get("TG_BRV") == "1"                       # BRV rs, L: VOTE rs and BRALL L in one instruction. For circuits with the parameter BRV only (bit 27 of the status word); to the others it is a branch that is never taken
PAIRS = int(os.environ.get("TG_PAIRS", 0))                  # 1: LD2, 2: ST2, 3: both: two words of the same 8 bytes with one instruction. For circuits with P2L, P2S only; the launch's addresses have to be multiples of 8 bytes


def eights(code, launch):
    """-> (base, number) -> may a pair go there: the base is a multiple of 8 bytes, and the address is one of the SDRAM on every way to it (bit 22): in the chip's own memories there is no second word.
    First: registers -> the largest power of two up to 4 that divides them (addresses in 16-bit words: 4 are 8 bytes). A launch's addresses are multiples of 4: the driver keeps to that; in a C++ shader they are the numbers of frame(k) that are used as addresses and in sums and for nothing else"""
    defs = {}; slots = launch.slots if launch else []; raw = getattr(getattr(launch, "sel", None), "raw", False); part = lambda n: 4 if n % 4 == 0 else 2 if n % 2 == 0 else 1
    for _, l in code:
        for m in l:
            if m.d:
                defs.setdefault(m.d, []).append(m)
    other = {x for _, l in code for m in l for j, x in enumerate(m.reads()) if not (m.op in ("ADD", "SUB", "MOV") or m.op == "CMOV" and x is not m.s[0] or m.op.split(".")[0] in ("LD", "ST") and j == 0)} if raw else ()
    val = {v: 4 for v in defs}; get = lambda x: val.get(x, 1) if isinstance(x, V) else part(x[1]) if x[0] == "i" else 1
    def one(m):
        s = m.s; n = s[-1][1] if s and not isinstance(s[-1], V) and s[-1][0] == "i" else None
        if m.op == "LDK":
            k = s[0][1] - 16; return 4 if raw and k >= 0 and m.d not in other or not raw and 0 <= k < len(slots) and slots[k][0] in ("half", "const", "private", "shared", "srhalf") else 1
        if m.op == "MOV":
            return get(s[0])
        if m.op in ("ADD", "SUB", "OR", "XOR", "MIN", "MAX"):
            return min(map(get, s))
        if m.op == "CMOV":
            return min(val[m.d], get(s[1]))
        if m.op == "AND":
            return max(map(get, s))
        if m.op == "MUL":
            return min(4, get(s[0]) * get(s[1]))
        return min(4, get(s[0]) << min(n & 31, 2)) if m.op == "SHL" and n is not None else 1
    while True:
        new = {v: min(one(m) for m in l) for v, l in defs.items()}
        if new == val:
            break
        val = {v: min(val[v], n) for v, n in new.items()}
    far = {v: True for v in defs}; big = lambda n: n >> 22 == 1; out = lambda x: far.get(x, False) if isinstance(x, V) else x[0] == "i" and big(x[1])
    def sdram(m):
        s = m.s
        if m.op == "LDK":
            return m.d not in other if raw and s[0][1] >= 16 else not raw and 0 <= s[0][1] - 16 < len(slots) and slots[s[0][1] - 16][0] in ("half", "const")
        return any(map(out, s)) if m.op in ("ADD", "OR") else out(s[0]) if m.op in ("SUB", "MOV") else far[m.d] and out(s[1]) if m.op == "CMOV" else False
    while True:
        new = {v: far[v] and all(map(sdram, l)) for v, l in defs.items()}
        if new == far:
            return lambda b, n: val.get(b, 1) == 4 and (far.get(b, False) or big(n))
        far = new


def stops(a, b, h):
    """may the store a not go down past b, or the other half of the load a not come up past it?"""
    o = b.op.split(".")[0]
    if o not in ("LD", "ST"):
        return b.effect()
    if h == o == "LD" or b.q[1] in "sp":
        return False
    return not (b.s[0] is a.s[0] and b.q[1] == "g" and b.q[0] != (a.q[0] ^ 2 if h == "LD" else a.q[0]))


def pairs(code, launch):
    """the other half of the same 8 bytes comes next to the first, where nothing is in the way -> {value: the one that should get the register beside it}. Alloc.text makes LD2 and ST2 of what did get them"""
    if not PAIRS or not launch:
        return {}
    val = eights(code, launch); mate = {}; mem = lambda m, h: m.op.split(".")[0] == h and len(m.q) == 2 and m.q[1] == "g" and val(m.s[0], m.q[0])
    for h, bit in (("LD", 1), ("ST", 2)):
        for _, l in code:
            k = 0
            while PAIRS & bit and k < len(l):
                a = l[k]; k += 1
                if not mem(a, h) or a.d is a.s[0]:
                    continue
                for j in range(k, len(l)):
                    b = l[j]; x, y = (a.d, b.d) if h == "LD" else (a.s[-1], b.s[-1] if b.s else None)
                    if mem(b, h) and b.s[0] is a.s[0] and a.q[0] ^ b.q[0] == 2 and x is not y and x.k == y.k and not (h == "ST" and (x in mate or y in mate)):
                        if h == "LD" and not any(y in (*m.reads(), m.d) for m in l[k: j]):
                            l.insert(k, l.pop(j)); k += 1; mate[x], mate[y] = y, x
                        elif h == "ST":
                            l.insert(j - 1, l.pop(k - 1)); k += 1 if j == k else -1; mate[x], mate[y] = y, x
                        break
                    if b.d is a.s[0] or h == "ST" and b.d is x or stops(a, b, h):
                        break
    return mate


class Alloc:
    def __init__(self, code, nreg, frame, nv, launch=None, eager=False):
        """eager: a copy's two sides get one register even where that may make the result harder to colour"""
        self.eager = eager; self.launch = launch; self.pins = launch.pins if launch else {}      # (138K: registers with a place of their own, where the threads' own memory is)
        self.code = [(b, l) for b, l in code]; self.nreg = nreg; self.frame = frame; self.nv = nv; self.spills = 0
        self.dce(); self.order(); self.col = None; self.mate = pairs(self.code, launch)
        while self.col is None:
            self.col = self.color()
        self.verify()

    def dce(self):
        while True:
            used = {v for _, l in self.code for m in l for v in m.s if isinstance(v, V)}; n = 0
            for _, l in self.code:
                k = [m for m in l if m.effect() or m.d in used]; n += len(l) - len(k); l[:] = k
            if not n:
                return

    def order(self):
        """blocks in reverse postorder (the way out of a loop after it), those nobody reaches left out"""
        at = dict(self.code); seen, out = set(), []
        def go(b):
            st = [(b, iter(at[b][-1].to or ()))]; seen.add(b)
            while st:
                x, it = st[-1]
                for t in it:
                    if t not in seen:
                        seen.add(t); st.append((t, iter(at[t][-1].to or ()))); break
                else:
                    out.append(x); st.pop()
        go(self.code[0][0]); out.reverse(); self.code = [(b, at[b]) for b in out]; self.depth = self.loops()

    def loops(self):
        pos = {b: k for k, (b, _) in enumerate(self.code)}; d = {b: 0 for b in pos}; pred = {}
        for b, l in self.code:
            for t in l[-1].to or ():
                pred.setdefault(t, []).append(b)
        for b, l in self.code:
            for t in l[-1].to or ():
                if pos[t] <= pos[b]:
                    body, todo = {t}, [b]
                    while todo:
                        x = todo.pop()
                        if x not in body:
                            body.add(x); todo += pred.get(x, [])
                    for x in body:
                        d[x] += 1
        return d

    def live(self):
        use, df = {}, {}
        for b, l in self.code:
            u, d = set(), set()
            for m in l:
                u |= {v for v in m.reads() if v not in d}
                if m.d:
                    d.add(m.d)
            use[b], df[b] = u, d
        inn = {b: set() for b, _ in self.code}; out = {}
        while True:
            ch = False
            for b, l in reversed(self.code):
                o = set().union(*(inn[t] for t in l[-1].to or ())); i = use[b] | o - df[b]; out[b] = o
                if i != inn[b]:
                    inn[b] = i; ch = True
            if not ch:
                return out

    def color(self):
        out = self.live(); adj = {}; mv = []; cost = {}
        for b, l in self.code:
            live = set(out[b]); w = 10 ** min(self.depth[b], 5)
            for m in reversed(l):
                if m.d:
                    adj.setdefault(m.d, set()); cost[m.d] = cost.get(m.d, 0) + w; s = m.s[0] if m.op in ("MOV", "MOV.F") and isinstance(m.s[0], V) else None
                    if s is not None:
                        mv.append((w, m.d, s))
                    for v in live:
                        if v is not m.d and v is not s and v.k == m.d.k:
                            adj[m.d].add(v); adj.setdefault(v, set()).add(m.d)
                    live.discard(m.d)
                for v in m.reads():
                    adj.setdefault(v, set()); cost[v] = cost.get(v, 0) + w; live.add(v)
        rep = {}
        def find(v):
            while v in rep:
                v = rep[v]
            return v
        for _, d, s in sorted(mv, key=lambda x: -x[0]):     # copies: one register for both, if the result is no harder to colour
            d, s = find(d), find(s)
            if d is s or s in adj[d] or d in self.pins and s in self.pins:
                continue
            if d in self.pins or s in self.pins:            # (a register with a place of its own takes the other in, where that leaves its neighbours as easy to colour)
                p, v = (d, s) if d in self.pins else (s, d)
                if any(x in self.pins and self.pins[x] == self.pins[p] for x in adj[v]) or not self.eager and any(x not in adj[p] and x not in self.pins and len(adj[x]) >= self.nreg[d.k] for x in adj[v]):
                    continue
                for x in adj.pop(v):
                    adj[x].discard(v); adj[x].add(p); adj[p].add(x)
                rep[v] = p; continue
            k = self.nreg[d.k]; n = adj[d] | adj[s]
            if not self.eager and sum(1 for v in n if len(adj[v]) >= k) >= k:
                continue
            for v in adj.pop(s):
                adj[v].discard(s); adj[v].add(d); adj[d].add(v)
            rep[s] = d; cost[d] += cost[s]; d.temp = d.temp or s.temp
        g = {v: set(a) for v, a in adj.items()}; stack = []; low = [v for v in g if len(g[v]) < self.nreg[v.k]]; left = dict.fromkeys(v for v in g if v not in self.pins); low = [v for v in low if v in left]; hint = {}
        for _, d, s in mv:
            for x, y in ((d, s), (s, d)):
                if find(y) in self.pins:
                    hint[find(x)] = self.pins[find(y)]
        while left:
            v = None
            while low and v is None:
                x = low.pop(); v = x if x in left else None
            if v is None:
                v = min(left, key=lambda v: (v.temp, cost[v] / (len(g[v]) + 1), v.n))
            del left[v]; stack.append(v)
            for x in g[v]:
                g[x].discard(v)
                if len(g[x]) == self.nreg[x.k] - 1:
                    low.append(x)
        col, bad = {v: c for v, c in self.pins.items() if v in adj}, []; mate = {}
        for x, y in self.mate.items():                      # (after joined copies: whoever has one place in two pairs keeps the first)
            x, y = find(x), find(y)
            if x is not y and x in adj and y in adj and x not in self.pins and y not in self.pins and mate.get(x, y) is y and mate.get(y, x) is x:
                mate[x], mate[y] = y, x
        for v in reversed(stack):
            n = self.nreg[v.k]; h = hint.get(v, n); p = mate.get(v)
            if p is not None:
                free = lambda u, c: c < n and all(col.get(x) != c for x in adj[u]); c = next((c for c in (([col[p] ^ 1] if p in col else []) if p in col or p in bad else ([h] if h < n else []) + list(range(n))) if free(v, c) and (p in col or free(p, c ^ 1))), None)
                if c is not None:
                    col[v] = c; continue
            c = next((c for c in ([h] if h < n else []) + list(range(n)) if all(col.get(x) != c for x in adj[v])), None)
            if c is None:
                bad.append(v)
            else:
                col[v] = c
        if not bad:
            self.find = find; return col
        if all(v.temp for v in bad):
            raise Err(f"not enough registers ({self.nreg})")
        self.spill([v for v in bad if not v.temp], find)
        return None

    def weight(self):
        """about how many instructions run: 8 turns a loop"""
        c = lambda v: (v.k, self.col[self.find(v)]); return sum(8 ** min(self.depth[b], 5) for b, l in self.code for m in l if not (m.op in ("MOV", "MOV.F") and isinstance(m.s[0], V) and c(m.s[0]) == c(m.d)))

    def verify(self):
        """nothing is written to a register whose value is still needed"""
        out = self.live(); c = lambda v: (v.k, self.col[self.find(v)])
        for b, l in self.code:
            live = set(out[b])
            for m in reversed(l):
                if m.d:
                    s = self.find(m.s[0]) if m.op in ("MOV", "MOV.F") and isinstance(m.s[0], V) else None
                    for v in live:
                        if self.find(v) is not self.find(m.d) and self.find(v) is not s and c(v) == c(m.d):
                            raise AssertionError(f"{m} overwrites {v}")
                    live.discard(m.d)
                live |= set(m.reads())

    def spill(self, bad, find):
        at = {}
        for v in bad:
            at[v] = self.frame; self.frame += 4; self.spills += 1
        base, div = ([self.launch.spilled(self.code)], 2) if self.launch else ([], 1)
        for _, l in self.code:
            n = []
            for m in l:
                t = {}; f = lambda v: ".F" if v.k == F else ""
                def new(v):
                    if v not in t:
                        self.nv += 1; t[v] = V(v.k, self.nv, True)
                    return t[v]
                for v in dict.fromkeys(find(x) for x in m.reads()):
                    if v in at:
                        n.append(M("LD" + f(v), new(v), list(base), (at[v] // div, "p")))
                m.s = [t.get(find(x), x) if isinstance(x, V) else x for x in m.s]; n.append(m)
                if m.d and find(m.d) in at:
                    v = find(m.d); m.d = new(v); n.append(M("ST" + f(v), None, base + [m.d], (at[v] // div, "p")))
            l[:] = n

    # ---- where the threads of a branch meet again: the nearest block that every way out goes through
    def meet(self):
        names = [b for b, _ in self.code]; pos = {b: k for k, b in enumerate(names)}; end = len(names); succ = [[pos[t] for t in l[-1].to or ()] or [end] for _, l in self.code]
        full = set(range(end + 1)); pd = [set(full) for _ in range(end)] + [{end}]; ch = True
        while ch:
            ch = False
            for b in range(end - 1, -1, -1):
                n = set.intersection(*(pd[t] for t in succ[b])) | {b}
                if n != pd[b]:
                    pd[b] = n; ch = True
        r = {}
        for b in range(end):
            c = pd[b] - {b}; j = next((x for x in c if x != end and len(pd[x]) == len(c)), None); r[names[b]] = None if j is None or len(c) == end + 1 else names[j]
        return r

    def skip(self):
        """branches to a block with nothing in it go on to where that leads"""
        c = lambda v: self.col[self.find(v)]; at = {}
        for b, l in self.code:
            l[:] = [m for m in l if not (m.op in ("MOV", "MOV.F") and isinstance(m.s[0], V) and m.s[0].k == m.d.k and c(m.s[0]) == c(m.d))]
            if len(l) == 1 and l[0].op == "BR" and l[0].to[0] != b:
                at[b] = l[0].to[0]
        def end(b):
            seen = set()
            while b in at and b not in seen:
                seen.add(b); b = at[b]
            return b
        for _, l in self.code:
            m = l[-1]
            if m.to:
                m.to = [end(b) for b in m.to]
                if len(m.to) == 2 and m.to[0] == m.to[1]:
                    l[-1] = M("BR", to=m.to[:1])
        self.order()

    def text(self):
        if self.launch:
            self.skip()
        if any(("quad", 0) in m.s for _, l in self.code for m in l):      # (four threads' memories are found by a mask)
            self.frame = 1 << (self.frame - 1).bit_length()
        meet = self.meet(); eight = eights(self.code, self.launch) if PAIRS and self.launch else None; idx = {b: k for k, (b, _) in enumerate(self.code)}; lab = lambda b: f"L{idx[b]}"; reg = lambda v: f"{v.k}{self.col[self.find(v)]}"; out = []; used = set(); n = {}; joins = set()
        def o(x):
            if isinstance(x, V):
                return reg(x)
            if x[0] == "quad":
                return f"#{-2 * self.frame}"
            if x[0] == "stride":
                return f"#{self.frame // 2}"
            if x[0] == "f":
                f = struct.unpack("<f", struct.pack("<I", x[1]))[0]; s = f"{f:.9g}"; return f"#0x{x[1]:08x}f" if f != f or abs(f) == float("inf") else f"#{s}" if "." in s or "e" in s else f"#{s}.0"
            return f"{x[0]}[{x[1]}]" if x[0] in "ct" else f"#{x[1] - 2 ** 32 if x[1] >> 31 else x[1]}"
        for k, (b, l) in enumerate(self.code):
            nxt = self.code[k + 1][0] if k + 1 < len(self.code) else None; body = []
            fused = False
            for i, m in enumerate(l):
                s = [o(x) for x in m.s]
                if m.op in ("MOV", "MOV.F") and s[0] == reg(m.d):
                    continue
                if m.op == "BR":
                    if m.to[0] != nxt:
                        body.append(f"BR {lab(m.to[0])}"); used.add(m.to[0])
                    continue
                if m.op == "BRALL":                         # (the whole warp goes one way: nobody waits for anybody)
                    body += [f"BRV {s[0]}, {lab(m.to[0])}"] if BRV else [f"VOTE {s[0]}", f"BRALL {lab(m.to[0])}"]; used.add(m.to[0])
                    if m.to[1] != nxt:
                        body.append(f"BR {lab(m.to[1])}"); used.add(m.to[1])
                    continue
                if m.op in ("BNZ", "BZ"):
                    a, c = m.to; op = m.op
                    if a == nxt:
                        a, c, op = c, a, "BZ" if op == "BNZ" else "BNZ"
                    j = meet[b]
                    if self.launch:                         # (the 138K core: L runs first. A loop is left at L, or each turn could take a level of the stack)
                        if j is None:
                            raise Err("a loop without a way out")
                        if c != j and self.depth.get(c, 0) < self.depth.get(a, 0):
                            a, c, op = c, a, "BZ" if op == "BNZ" else "BNZ"
                        joins.add(j)
                    body.append(f"{op} {s[0]}, {lab(a)}, {'-' if j is None else lab(j)}"); used |= {a, j} - {None}
                    if c != nxt:
                        body.append(f"BR {lab(c)}"); used.add(c)
                    continue
                if m.op.split(".")[0] in ("LD", "ST", "ATOM", "CAS", "LDC"):
                    mem = m.op[0] == "S" or m.op[0] in "AC"; base = s[: len(s) - 1] if mem else s; off, sp, *k = m.q; off += k[0] * self.frame // 2 if k else 0
                    if fused:
                        fused = False; continue
                    w = l[i + 1] if i + 1 < len(l) else None; h = m.op.split(".")[0]
                    if PAIRS & {"LD": 1, "ST": 2}.get(h, 0) and w is not None and w.op == m.op and sp == "g" and w.q[1:] == m.q[1:] == ("g",) and off ^ w.q[0] == 2 and o(w.s[0]) == s[0] and eight(m.s[0], m.q[0]):
                        x, y = (reg(m.d), reg(w.d)) if h == "LD" else (s[-1], o(w.s[-1]))
                        if int(x[1:]) ^ 1 == int(y[1:]) and x != s[0]:
                            fused = True; m = M(h + "2" + m.op[2:], m.d, m.s, m.q)
                            if int(x[1:]) & 1:              # (the even register's word is the one at the address)
                                off ^= 2; m.d = w.d; s = [o(z) for z in w.s]; base = s[:1]
                    ad = "[" + " + ".join(base + ([f"#{off}"] if off or not base else [])) + "]"; ops = ([] if m.d is None else [reg(m.d)]) + [ad] + (s[-1:] if mem else []); body.append(f"{m.op} {', '.join(ops)}" + (f", @{sp}" if sp != "c" else "")); continue
                if m.op in ("FMA", "FMAC", "FMAI") and self.launch:
                    body.append(f"{m.op} {', '.join([reg(m.d)] + s)}, #{m.q}"); continue
                q = [] if m.q is None else [f"c[{m.q}]" if m.op == "TEXEL" else str(m.q)]
                body.append(" ".join([m.op, ", ".join(([] if m.d is None else [reg(m.d)]) + s + q)]).strip())
            out.append((b, body))
        t = []
        for b, body in out:
            if b in used:
                t.append(f"{lab(b)}:")
            if b in joins:
                body.insert(0, "JOIN")
            t += ["    " + x for x in body]
            for x in body:
                y = x.split()[0].split(".")[0]; n[y] = n.get(y, 0) + 1
        self.count = n; self.used = {k: max([self.col[v] + 1 for v in self.col if v.k == k and v not in self.pins] or [0]) for k in (I, F)}
        return "\n".join(t) + "\n"


def early(code, nreg, pins, depth_out):
    """each block in an order that needs fewer registers: as it is while there is room, then first what sets one free (loads wait until what is there has been used)"""
    out = []
    for b, l in code:
        n = len(l); need = [set() for _ in l]; defs, reads, last, seen = {}, {}, {}, {}; wall = None      # wall: what nothing passes
        for i, m in enumerate(l):
            for v in m.reads():
                if v in defs:
                    need[i].add(defs[v])
            if m.d:
                need[i] |= reads.get(m.d, set()) | ({defs[m.d]} if m.d in defs else set()); defs[m.d] = i; reads[m.d] = set()
            for v in m.reads():
                reads.setdefault(v, set()).add(i)
            h = m.op.split(".")[0]
            if h == "LD":
                need[i] |= {x for x in (last.get(m.q[1]), wall) if x is not None}; seen.setdefault(m.q[1], set()).add(i)
            elif h == "ST":
                need[i] |= seen.pop(m.q[1], set()) | {x for x in (last.get(m.q[1]), wall) if x is not None}; last[m.q[1]] = i
            elif m.effect():
                need[i] |= set(range(i)); wall = i
            elif wall is not None:
                need[i].add(wall)
            need[i].discard(i)
        users = [[] for _ in l]
        for i, x in enumerate(need):
            for j in x:
                users[j].append(i)
        left = {}
        for m in l:
            for v in set(m.reads()):
                left[v] = left.get(v, 0) + 1
        end = depth_out[b]; live = {v for v in end if v not in defs}; first = set()
        for m in l:
            live |= {v for v in m.reads() if v not in first}
            if m.d:
                first.add(m.d)
        live = {v for v in live if v not in pins}; wait = [len(x) for x in need]; ready = [i for i in range(n) if not wait[i]]; new = []
        while ready:
            def gain(i, k):
                m = l[i]; return sum(v.k == k and v in live and left[v] == 1 and v not in end and v is not m.d for v in set(m.reads())) - (m.d is not None and m.d.k == k and m.d not in live)
            full = next((k for k in nreg if sum(v.k == k for v in live) >= nreg[k] - 1), None); ready.sort(); i = ready[0] if full is None else max(ready, key=lambda i: (min(gain(i, full), 1), -i)); ready.remove(i); m = l[i]; new.append(m)
            for v in set(m.reads()):
                left[v] -= 1
                if not left[v] and v not in end:
                    live.discard(v)
            if m.d and m.d not in pins and (left.get(m.d) or m.d in end):
                live.add(m.d)
            for j in users[i]:
                wait[j] -= 1
                if not wait[j]:
                    ready.append(j)
        assert len(new) == n; out.append((b, new))
    return out


def allocate(s, nreg, launch):
    """the best of a few: the blocks' order as it is or with fewer registers at once, copies joined carefully or all"""
    nv, keep = s.nv, launch and (list(launch.slots), dict(launch.made)); best = None; temp = {v: v.temp for _, l in s.code for m in l for v in (*m.reads(), m.d) if v is not None}
    for order in (False, True):
        for eager in (False, True):
            code = [(b, [M(m.op, m.d, m.s, m.q, m.tied, m.to and list(m.to)) for m in l]) for b, l in s.code]
            for v, x in temp.items():
                v.temp = x
            if launch:
                launch.slots[:] = keep[0]; launch.made = dict(keep[1])
            try:
                if order:
                    a = Alloc.__new__(Alloc); a.code = code; code = early(code, nreg, launch.pins if launch else {}, a.live())
                a = Alloc(code, nreg, s.frame, nv, launch, eager)
            except Err as e:
                err = e; continue
            w = a.weight()
            if best is None or w < best[0]:
                best = w, a, launch and (list(launch.slots), dict(launch.made))
            if not order and not eager and not a.spills and not any(m.op in ("MOV", "MOV.F") and isinstance(m.s[0], V) and a.depth[b] for b, l in a.code for m in l):
                break
    if best is None:
        raise err
    if launch:
        launch.slots[:], launch.made = best[2]
    return best[1]


def lowered(text, fn, nreg, info, ahead, whole):
    """one way to compile for the 138K core -> (Select, Alloc, Launch, the info for a driver), or None if it is no other than without ahead, whole"""
    import k138
    for spare in (0, 1):                                    # (1: a slot is left for the threads' own memory, if registers do not suffice)
        launch = None
        for extra in (6, 5, 4, 3, 2, 1, 0):                 # (how many slots turn out to be of no use shows at the end)
            s = Select(Reader(text), fn, ahead); n = {**(info or {}), "extra": extra, "spare": spare}
            if ahead and len(s.code) < 3:
                return None
            try:
                launch = k138.legal(s, M, V, n)
            except AssertionError as e:
                if e.args[:1] != ("slots",) or not extra:
                    raise
            if launch:
                break
        if launch is None:
            raise Err("more than 16 numbers for a launch")
        if whole and not k138.once_for_all(s, V):
            return None
        try:
            a = allocate(s, {I: min(nreg[0], k138.NREG[0]), F: min(nreg[1], k138.NREG[1])}, launch)
            if len(launch.slots) <= 16:
                n.pop("extra"); n.pop("spare"); return s, a, launch, n
        except AssertionError as e:
            if e.args[:1] != ("slots",) or spare:
                raise
    raise Err("more than 16 numbers for a launch")


def compile_ir(text, fn="sh_main", nreg=(32, 32), info=None, target="full"):
    """-> (assembly, the constant arrays' words). target: "full": every instruction of docs/vulkan-shaders.md; "138k": only what k138.py leaves"""
    launch = None
    if target == "138k":
        s, a, launch, n = lowered(text, fn, nreg, info, 0, False)
        for way in ((0, True), (1, False), (1, True)):      # (as cpp.py: the shortest of a few)
            try:
                x = lowered(text, fn, nreg, info, *way)
            except (Err, AssertionError):
                continue
            if x and x[1].weight() < a.weight():
                s, a, launch, n = x
        if info is not None:
            info.update(n)
    else:
        s = Select(Reader(text), fn); a = allocate(s, {I: nreg[0], F: nreg[1]}, launch)
    t = a.text()
    if info is not None:
        info.update(instructions=sum(a.count.values()), registers=(a.used[I], a.used[F]), frame=a.frame, spills=a.spills, data=s.words, blocks=len(a.code))
    if launch:
        info["slots"] = launch.slots
    return t, s.words
