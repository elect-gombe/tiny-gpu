"""Reads the text of clang's LLVM IR for a 32-bit target: one function, its allocas, the constant arrays."""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shc"))
from irread import fbits, split                             # noqa: E402
from spirv import Err                                       # noqa: E402


class Ins:
    """op, type of the result, a: operands (a name, ("i", number), ("f", bits) or ("g", global, offset)), ta: their types, x: what else there is"""
    __slots__ = ("op", "ty", "a", "ta", "x", "name")

    def __init__(self, op, ty, a=(), ta=(), x=None, name=None):
        self.op, self.ty, self.a, self.ta, self.x, self.name = op, ty, list(a), list(ta), x, name

    def __repr__(self):
        return f"{self.name or ''} = {self.op} {self.ty} {self.a} {self.x or ''}"


FL = r"(?:(?:nuw|nsw|exact|disjoint|nneg|samesign|nnan|ninf|nsz|arcp|contract|afn|reassoc|fast|inbounds|nusw|inrange\([^)]*\))\s+)*"
ATTR = re.compile(r"(?:(?:noundef|nonnull|noalias|nocapture|readonly|readnone|writeonly|signext|zeroext|returned|immarg|nofree)|align \d+|(?:dereferenceable|dereferenceable_or_null|captures|range|initializes|nofpclass|align)\((?:[^()]|\([^()]*\))*\))\s+")
BINOP = "add|sub|mul|shl|lshr|ashr|and|or|xor|udiv|sdiv|urem|srem|fadd|fsub|fmul|fdiv|frem"
CAST = "zext|sext|trunc|sitofp|uitofp|fptosi|fptoui|bitcast|freeze|ptrtoint|inttoptr|addrspacecast"


def halves(i):
    """an instruction on 64-bit integers as some on 32 bits (clang copies a vec2 as one, and puts two words together); the value x is in x.lo and x.hi"""
    out = []; n = i.name; t = iter(range(99)); lo, hi = (lambda a: ("i", a[1] & 0xFFFFFFFF) if isinstance(a, tuple) else a + ".lo"), (lambda a: ("i", a[1] >> 32) if isinstance(a, tuple) else a + ".hi")
    def p(op, a, name=None, x=None, ty="i32", ta=None):
        name = name or f"{n}.{next(t)}"; out.append(Ins(op, ty, a, ta or [ty] * len(a), x, name)); return name
    def both(a, b):
        p("freeze", [a], n + ".lo"); p("freeze", [b], n + ".hi")
    a = i.a; wide = i.ty == "i64"; c = a[1][1] if len(a) > 1 and isinstance(a[1], tuple) and a[1][0] == "i" else None
    if i.op in ("load", "store"):
        q = i.ta[-1]; n = n or f"st.{id(i)}"; up = p("gep", [a[-1], ("i", 4)], None, "i8", q, [q, "i32"])
        if i.op == "load":
            p("load", [a[0]], n + ".lo", ta=[q]); p("load", [up], n + ".hi", ta=[q])
        else:
            out += [Ins("store", "void", [f(a[0]), z], ["i32", q]) for f, z in ((lo, a[1]), (hi, up))]
    elif i.op == "zext":
        both(p("zext", a, ta=i.ta), ("i", 0))
    elif i.op == "sext":
        x = p("sext" if i.ta[0] != "i32" else "freeze", a, ta=i.ta); both(x, p("ashr", [x, ("i", 31)]))
    elif i.op == "trunc":
        p("trunc" if i.ty != "i32" else "freeze", [lo(a[0])], n, ty=i.ty, ta=["i32"])
    elif i.op in ("phi", "select", "freeze") and wide:
        k = i.op == "select"
        for f, s in ((lo, ".lo"), (hi, ".hi")):
            p(i.op, a[:k] + [f(x) for x in a[k:]], n + s, i.x, ta=i.ta[:k] + ["i32"] * (len(a) - k))
    elif i.op in ("and", "or", "xor"):
        for f, s in ((lo, ".lo"), (hi, ".hi")):
            p(i.op, [f(x) for x in a], n + s)
    elif i.op in ("shl", "lshr") and c is not None and c >= 32:
        x = p(i.op, [(lo if i.op == "shl" else hi)(a[0]), ("i", c - 32)]) if c > 32 else (lo if i.op == "shl" else hi)(a[0]); both(*((("i", 0), x) if i.op == "shl" else (x, ("i", 0))))
    elif i.op in ("shl", "lshr") and c:
        s = i.op == "shl"; x, y = (lo(a[0]), hi(a[0])) if s else (hi(a[0]), lo(a[0])); z = p(i.op, [x, ("i", c)]); w = p("or", [p(i.op, [y, ("i", c)]), p("lshr" if s else "shl", [x, ("i", 32 - c)])]); both(*((z, w) if s else (w, z)))
    elif i.op == "add":
        x = p("add", [lo(a[0]), lo(a[1])]); both(x, p("add", [p("add", [hi(a[0]), hi(a[1])]), p("zext", [p("icmp", [x, lo(a[0])], None, "ult", "i1", ["i32"] * 2)], ta=["i1"])]))
    elif i.op == "mul":
        x, y = lo(a[0]), lo(a[1]); h = p("call", [x, y], None, "__tg_mulhu"); both(p("mul", [x, y]), p("add", [h, p("add", [p("mul", [x, hi(a[1])]), p("mul", [hi(a[0]), y])])]))
    elif i.op == "icmp" and i.x in ("eq", "ne"):
        x = p("or", [p("xor", [f(a[0]), f(a[1])]) for f in (lo, hi)]); p("icmp", [x, ("i", 0)], n, i.x, "i1", ["i32"] * 2)
    else:
        raise Err(f"64-bit integers ({i.op})")
    return out


class Reader:
    def __init__(self, text):
        clean = lambda m: m[1] + re.sub(r"[^\w.$-]", "_", m[2])
        text = re.sub(r'([%@])"([^"]*)"', clean, text); text = re.sub(r'^()"([^"]*)"(?=:)', clean, text, flags=re.M)
        text = re.sub(r"\[\n(.*?)\n\s*\]", lambda m: "[" + " ".join(m[1].split("\n")) + "]", text, flags=re.S)       # (a switch's cases on one line)
        self.text = text; self.structs = {}
        for n, b in re.findall(r"^%([\w.$-]+) = type (\{.*\}|opaque)$", text, re.M):
            self.structs[n] = b
        self.globals = {}
        for n, sp, ty in re.findall(r"^@([\w.$-]+) = [^\n]*?(?:addrspace\((\d+)\) )?(?:constant|global) ([^\n]*)", text, re.M):
            t, p = self.type(ty, 0); self.globals[n] = (t, re.sub(r"(, (align \d+|section .*|comdat.*))+$", "", ty[p:].strip()))

    # ---- types: "i32", "float", "ptr<space>", ("arr", n, type), ("str", [types]), "void"
    def type(self, s, p):
        m = re.compile(r"\s*(i\d+|float|double|void|ptr(?: addrspace\((\d+)\))?)").match(s, p)
        if m:
            return ("ptr" + (m[2] or "0") if m[1].startswith("ptr") else m[1]), m.end()
        m = re.compile(r"\s*\[(\d+) x ").match(s, p)
        if m:
            t, p = self.type(s, m.end())
            return ("arr", int(m[1]), t), s.index("]", p) + 1
        m = re.compile(r"\s*%([\w.$-]+)").match(s, p)
        if m and m[1] in self.structs:
            return self.type(self.structs[m[1]], 0)[0], m.end()
        m = re.compile(r"\s*\{\s*").match(s, p)
        if m:
            p = m.end(); f = []
            while s[p] != "}":
                t, p = self.type(s, p); f.append(t); p = re.compile(r"\s*,?\s*").match(s, p).end()
            return ("str", f), p + 1
        raise Err(f"type {s[p: p + 40]!r}")

    def size(self, t):
        if t[0] == "arr":
            return t[1] * self.size(t[2])
        if t[0] == "str":
            return sum(self.size(x) for x in t[1])          # (words only: no padding)
        if t in ("i32", "float") or t.startswith("ptr"):
            return 4
        if t in ("i8", "i16"):
            return int(t[1:]) // 8
        raise Err(f"the size of {t}")

    def offset(self, t, ix):
        """where the numbers ix lead in a value of type t: (bytes, type)"""
        o = 0
        for i in ix:
            if t[0] == "str":
                o += sum(self.size(x) for x in t[1][:i]); t = t[1][i]
            else:
                t = t[2]; o += i * self.size(t)
        return o, t

    # ---- operands
    def value(self, s, t):
        s = s.strip()
        if s[0] == "%":
            return s[1:]
        if s[0] == "@":
            return ("g", s[1:], 0)
        if s in ("undef", "poison", "null", "zeroinitializer", "none"):
            return ("f", 0) if t == "float" else ("i", 0)
        if s in ("true", "false"):
            return ("i", int(s == "true"))
        if t == "float":
            return ("f", fbits(s))
        if re.fullmatch(r"-?\d+", s):
            return ("i", int(s) & (0xFFFFFFFFFFFFFFFF if t == "i64" else 0xFFFFFFFF))
        m = re.match(r"getelementptr " + FL + r"\((.*)\)$", s)
        if m:
            p = split(m[1]); e, _ = self.type(p[0], 0); b = self.typed(p[1])[1]; ix = [self.typed(x)[1] for x in p[2:]]
            if any(x[0] != "i" for x in ix):
                raise Err(f"constant {s}")
            n = [x[1] - 2 ** 32 if x[1] >> 31 else x[1] for x in ix]; o = n[0] * self.size(e) + self.offset(e, n[1:])[0]
            return ("g", b[1], b[2] + o) if b[0] == "g" else ("i", b[1] + o & 0xFFFFFFFF)
        m = re.match(r"(?:inttoptr|ptrtoint|bitcast|addrspacecast) \((.*) to [^()]*(?:\(\d+\))?\)$", s)
        if m:
            return self.typed(m[1])[1]
        raise Err(f"operand {s}")

    def typed(self, s):
        t, p = self.type(s, 0); s = s[p:].lstrip()
        while True:
            m = ATTR.match(s)
            if not m:
                break
            s = s[m.end():]
        return t, self.value(s, t)

    # ---- the function
    def function(self, name):
        m = re.search(r"^define [^\n]*@" + re.escape(name) + r"\([^\n]*\{\n(.*?)^\}", self.text, re.M | re.S)
        if not m:
            raise Err(f"no function {name}")
        blocks = []
        for l in m[1].split("\n"):
            l = re.sub(r"\s*;.*", "", l); l = re.sub(r"(, ![\w.]+ !\d+)+$", "", l).strip()
            if not l:
                continue
            t = re.fullmatch(r"([\w.$-]+):", l)
            if t or not blocks:
                blocks.append((t[1] if t else "entry", []))
                if t:
                    continue
            i = self.ins(l)
            if i:
                blocks[-1][1].append(i)
        # the entry block has a number too, which phis may name
        have = {b for b, _ in blocks}; miss = {b for _, l in blocks for i in l if i.op == "phi" for b in i.x} - have
        if miss:
            blocks[0] = (miss.pop(), blocks[0][1])
        return [(b, [k for i in l for k in (halves(i) if "i64" in (i.ty, *i.ta) and i.op != "call" else [i])]) for b, l in blocks]

    def ins(self, l):
        n = None; m = re.match(r"%([\w.$-]+) = (.*)", l)
        if m:
            n, l = m[1], m[2]
        m = re.match(rf"({BINOP}) ({FL})", l)
        if m:
            t, p = self.type(l, m.end()); a, b = split(l[p:])
            return Ins("add" if "disjoint" in m[2] else m[1], t, [self.value(a, t), self.value(b, t)], [t, t], None, n)
        m = re.match(rf"fneg {FL}", l)
        if m:
            t, v = self.typed(l[m.end():]); return Ins("fneg", t, [v], [t], None, n)
        m = re.match(rf"(icmp|fcmp) ({FL})(\w+) ", l)
        if m:
            t, p = self.type(l, m.end()); a, b = split(l[p:]); return Ins(m[1], "i1", [self.value(a, t), self.value(b, t)], [t, t], m[3], n)
        m = re.match(rf"(select|phi|getelementptr) {FL}", l)
        r = l[m.end():] if m else ""
        if m and m[1] == "select":
            q = [self.typed(x) for x in split(r)]; return Ins("select", q[1][0], [v for _, v in q], [t for t, _ in q], None, n)
        if m and m[1] == "phi":
            t, p = self.type(r, 0); v = [split(x[1:-1]) for x in split(r[p:])]
            return Ins("phi", t, [self.value(a, t) for a, _ in v], [t] * len(v), [b[1:] for _, b in v], n)
        if m:
            q = split(r); e, _ = self.type(q[0], 0); v = [self.typed(x) for x in q[1:]]; return Ins("gep", v[0][0], [x for _, x in v], [t for t, _ in v], e, n)
        m = re.match(rf"({CAST}) {FL}", l)
        if m:
            r = l[m.end():]; k = r.rfind(" to "); t, v = self.typed(r[:k] if k > 0 else r); return Ins(m[1], self.type(r, k + 4)[0] if k > 0 else t, [v], [t], None, n)
        m = re.match(r"br label %([\w.$-]+)", l)
        if m:
            return Ins("br", "void", [], [], [m[1]])
        m = re.match(r"br i1 (\S+), label %([\w.$-]+), label %([\w.$-]+)", l)
        if m:
            return Ins("br", "void", [self.value(m[1], "i1")], ["i1"], [m[2], m[3]])
        m = re.match(r"switch (.*), label %([\w.$-]+) \[(.*)\]", l)
        if m:
            t, v = self.typed(m[1]); return Ins("switch", "void", [v], [t], (m[2], [(int(a) & 0xFFFFFFFF, b) for a, b in re.findall(r"i\d+ (-?\d+), label %([\w.$-]+)", m[3])]))
        if l == "ret void" or l == "unreachable":
            return Ins("ret", "void")
        if l.startswith("fence"):
            return None
        m = re.match(r"alloca ", l)
        if m:
            return Ins("alloca", "ptr0", [], [], self.type(l, m.end())[0], n)
        m = re.match(r"load (?:atomic )?(?:volatile )?", l)
        if m:
            q = split(l[m.end():]); t, _ = self.type(q[0], 0); a, v = self.typed(re.sub(r" (monotonic|acquire|seq_cst)$", "", q[1])); return Ins("load", t, [v], [a], None, n)
        m = re.match(r"store (?:atomic )?(?:volatile )?", l)
        if m:
            q = [self.typed(re.sub(r" (monotonic|release|seq_cst)$", "", x)) for x in split(l[m.end():])[:2]]; return Ins("store", "void", [v for _, v in q], [t for t, _ in q])
        m = re.match(r"atomicrmw (?:volatile )?(\w+) ", l)
        if m:
            q = [self.typed(re.sub(r" (monotonic|acquire|release|acq_rel|seq_cst)$", "", x)) for x in split(l[m.end():])[:2]]; return Ins("atomicrmw", q[1][0], [v for _, v in q], [t for t, _ in q], m[1], n)
        m = re.match(r"cmpxchg (?:weak )?(?:volatile )?", l)
        if m:
            q = [self.typed(re.sub(r" (monotonic|acquire|release|acq_rel|seq_cst)( \w+)?$", "", x)) for x in split(l[m.end():])[:3]]; return Ins("cmpxchg", "pair", [v for _, v in q], [t for t, _ in q], None, n)
        m = re.match(r"extractvalue (.*), (\d+)$", l)
        if m:
            return Ins("extractvalue", None, [m[1].split()[-1][1:]], [None], int(m[2]), n)
        m = re.match(r"(?:(?:tail|musttail|notail) )?call (.*?)@([\w.$]+)\((.*)\)", l)
        if m:
            if m[2].startswith(("llvm.lifetime", "llvm.assume", "llvm.experimental", "llvm.dbg", "llvm.invariant")):
                return None
            q = [self.typed(p) for p in split(m[3])]; r = re.sub(r"^(?:(?:nnan|ninf|nsz|arcp|contract|afn|reassoc|fast|fastcc|ccc|noundef|nonnull|zeroext|signext|range\([^)]*\)|nofpclass\([^)]*\)) )*", "", m[1])
            return Ins("call", self.type(r, 0)[0], [v for _, v in q], [t for t, _ in q], m[2], n)
        if re.match(r"(?:tail )?call void asm sideeffect \"\"", l):
            return None
        raise Err(f"not supported: {l}")

    def data(self, name):
        """a constant array's words"""
        t, s = self.globals[name]
        def go(t, s):
            s = s.strip()
            if t[0] in ("arr", "str"):
                if s in ("zeroinitializer", "undef", "poison"):
                    return [0] * (self.size(t) // 4)
                s = s[s.index("[" if t[0] == "arr" else "{") + 1: -1]; r = []
                for x in split(s):
                    u, p = self.type(x, 0); r += go(u, x[p:])
                return r
            return [self.value(s, t)[1]]
        return go(t, s)
