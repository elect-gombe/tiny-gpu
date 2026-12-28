"""The C++ front end of shc.py: shaders in the language of tgpu.h, for the core with 32-bit integers (I32 = 1) -> clang -O2 (LLVM IR) -> the core's 64-bit instructions.

  compile_shader(path, name, defs) -> Program: text, words (without wait fields), info

> clang: inlining, constant folding, common subexpressions, loops. Which instructions: core32.Select and k138.legal, which SPIR-V's programs go through too; bits.py: only the bits of a number that somebody reads are made right.
  Here: what tgpu.h's functions are, and trying a few ways and taking the shortest program. order.py: the order.
> Results are bit-exact to the source: no contraction or reassociation of floating point (FMA rounds twice, like a product and a sum)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
sys.path[:0] = [HERE, os.path.join(ROOT, "sim")]
import clang                                                # noqa: E402
import core32                                               # noqa: E402
import k138                                                 # noqa: E402
from core32 import F, I, M, V, u32                             # noqa: E402
from llir import Reader                                     # noqa: E402
from spirv import Err                                       # noqa: E402

WARN = ["-fno-discard-value-names", "-Wall", "-Wno-unknown-attributes", "-Wno-builtin-requires-header"]
LOOSE = ["-fassociative-math", "-freciprocal-math", "-fno-signed-zeros", "-fno-trapping-math"]          # --fast
SPACE = "gsp"
NREG = {I: 29, F: 32}
PLACE = ((F, 0), (F, 1), (I, 2), (I, 3))                    # a pixel shader's arguments: registers


class Launch:
    """what core32.Alloc wants to know of a launch: registers that are filled at the start; there is no memory for registers that do not fit"""
    def __init__(self):
        self.pins, self.slots, self.made = {}, [], {}

    def spilled(self, code):
        raise Err("not enough registers")


class Select(core32.Select):
    """core32.Select with tgpu.h's functions; k138.legal does the rest, as for SPIR-V"""
    raw = True

    def __init__(self, r, fn, slots=(), ahead=0, whole=False):
        """slots: places in C[16 ..] that are free for numbers of the source that something is multiplied by; whole: a number gets one register for the whole program, not one in every block that wants it"""
        import re
        self.pixel = fn.startswith("px_"); self.given = {}; self.args = {}
        m = re.search(r"^define [^\n]*@" + fn + r"\(([^\n]*)\)[^\n]*\{$", r.text, re.M); a = [x for x in m[1].split(", ") if x]
        if not self.pixel and a:
            raise Err("a kernel has no arguments")
        if self.pixel and [x.split()[0] for x in a] not in (["float"] * 2, ["float"] * 2 + ["i32"] * 2):
            raise Err("a pixel shader has (float x, float y) or (float x, float y, int px, int py)")
        self.args = {x.split()[-1][1:]: p for x, p in zip(a, PLACE)}
        super().__init__(r, fn, ahead); self.finish(); info = {"threads": 4, "tri": 16, "free": slots}
        self.launch = k138.legal(self, M, V, info); self.whole = whole and k138.once_for_all(self, V); self.numbers = {slots[k]: x[1] for k, x in enumerate(self.launch.slots)}

    def pin(self, k, n):
        if (k, n) not in self.given:
            self.given[k, n] = self.new(k)
        return self.given[k, n]

    def g(self, a):
        if isinstance(a, str) and a in self.args:
            return self.pin(*self.args[a])
        return super().g(a)

    def ins(self, i):
        if i.op in ("load", "store", "alloca", "gep", "atomicrmw", "cmpxchg"):
            raise Err("an array or a variable in memory: only mem and ring are there (an array whose index is known when the shader is compiled is fine: UNROLL)")
        if i.op in ("sdiv", "udiv", "srem", "urem", "frem"):
            raise Err(f"not supported: {i.op} (the core divides floats only)")
        if i.op == "call" and i.x in ("__tg_c", "__tg_cf"):
            if not isinstance(i.a[0], tuple):
                raise Err("tri(k), frame(k): k has to be known when the shader is compiled")
            d = self.val[i.name] = self.new(F if i.x[-1] == "f" else I); self.out.append(M("LDK", d, [("i", i.a[0][1])])); return
        if i.op == "call" and i.x in ("__tg_block", "__tg_thread", "__tg_all"):
            self.val[i.name] = self.reg(self.g(i.a[0])) if i.x[5:] == "all" else self.pin(I, 29 if i.x[5] == "b" else 31); return
        super().ins(i)

    def call(self, i, d, n):
        f, a = i.x, i.a; R = lambda x: self.reg(self.g(x)); put = self.out.append
        if f == "__tg_keep":
            self.mov(d, self.g(a[0]))
        elif f in ("__tg_fcvti", "__tg_fcvts"):
            put(M(f[5:].upper(), d, [R(a[0])]))
        elif f in ("__tg_tex", "__tg_shade"):
            put(M(f[5:].upper(), d, [R(a[0]), R(a[1])]))
        elif f in ("__tg_ld", "__tg_ldf", "__tg_st", "__tg_stf", "__tg_done"):
            p, o = self.address(a[1]); v = R(a[2]) if len(a) > 2 else d
            put(M(("LD" if v is d else "ST") + ".F" * (v.k == F), v if v is d else None, [p] if v is d else [p, v], (o, "d" if f[5:] == "done" else SPACE[a[0][1]])))
        elif f == "__tg_emit":
            put(M("EMITR" if a[2][1] else "EMITRZ", None, [R(a[0]), R(a[1])]))
        else:
            super().call(i, d, n)

    def address(self, a, t=None):
        """an address and the numbers added to it -> (register, number)"""
        o = 0
        while isinstance(a, str) and a in self.ir and self.ir[a].op == "add" and isinstance(self.ir[a].a[1], tuple):
            o += self.ir[a].a[1][1]; a = self.ir[a].a[0]
        return (self.reg(("i", 0)), u32(o + a[1])) if isinstance(a, tuple) else (self.reg(self.g(a)), u32(o))

    def end(self, b, i):
        c = self.ir.get(i.a[0]) if i.op == "br" and len(set(i.x)) == 2 and isinstance(i.a[0], str) else None; q = self.ir.get(c.a[0]) if c is not None and c.op == "icmp" and isinstance(c.a[0], str) else None
        if q is None or q.op != "call" or q.x != "__tg_all":
            return super().end(b, i)
        self.test = self.g(c.a[0]); x = [self.edge(b, y, True) for y in i.x]; self.out.append(M("BRALL", None, [self.test], to=x if c.x == "ne" else x[::-1]))      # (all_negative)

    def finish(self):
        """a pixel shader's one way out"""
        if not self.pixel:
            return
        out = [l for _, l in self.code if l and l[-1].op == "EXIT"]; e = [m for _, l in self.code for m in l if m.op[:5] == "EMITR"]
        if not all(len(l) > 1 and l[-2].op[:5] == "EMITR" for l in out) or len(e) != len(out):
            raise Err("a pixel shader ends with one emit on every way")
        if len({m.op for m in e}) > 1:
            raise Err("emit and emit_raw in one shader")
        if len(out) == 1:
            out[0].pop(); return
        c, z = self.new(), self.new()
        for l in out:
            l[-2:] = [M("MOV", c, [l[-2].s[0]]), M("MOV", z, [l[-2].s[1]]), M("BR", to=["exit"])]
        self.code.append(("exit", [M(e[0].op, None, [c, z])]))


class Program:
    def __init__(self, text, words, info, ir):
        self.text, self.words, self.info, self.ir = text, words, info, ir


def to_ir(path, defs=(), flags=()):
    import re
    src = [*WARN, *flags, *(f"-D{k}={v}" for k, v in dict(defs).items()), path]; ir = clang.llvm_ir(*src)
    if "reassoc arcp" in ir:                                # FAST: the pragma cannot say that the sign of 0 does not matter either, and without that clang leaves most sums alone
        ir = clang.llvm_ir(*WARN, *flags, "-x", "ir", "-", text=re.sub(r"\breassoc arcp\b", "reassoc nsz arcp", clang.llvm_ir(*src, "-Xclang", "-disable-llvm-passes")))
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
    for text, ahead, whole in ((t, a, w) for t in (ir, loose) if t for a in (0, 1, 2, 3) for w in (False, True)):
        try:
            s = Select(Reader(text), fn, slots, ahead, whole)
            if whole and not s.whole:
                continue
            a = allocate(s)
        except Err as e:
            err = e; continue
        if best is None or a.weight() < best[0]:
            best = a.weight(), a, s, text
    if best is None:
        raise err
    _, a, s, ir = best; info = dict(fast=ir is loose, frame=s.numbers)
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
