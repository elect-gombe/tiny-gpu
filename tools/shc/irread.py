"""Reads the text of clang's LLVM IR (the part of it that shaders use): one function -> blocks of instructions."""
import os
import re
import struct


class Err(Exception):
    pass


class Ins:
    """op, type of the result, operands (values or numbers), extra (predicate, callee, phi's blocks, targets)"""
    __slots__ = ("op", "ty", "a", "x", "name", "blk", "line")

    def __init__(self, op, ty, a, x=None, name=None):
        self.op, self.ty, self.a, self.x, self.name, self.blk, self.line = op, ty, a, x, name, None, None

    def __repr__(self):
        return f"{self.name or ''}={self.op}:{self.ty} {self.a} {self.x or ''}"


class Block:
    def __init__(self, name):
        self.name, self.ins = name, []


def split(s):
    out, d, cur = [], 0, ""
    for c in s:
        if c in "([{<":
            d += 1
        elif c in ")]}>":
            d -= 1
        if c == "," and d == 0:
            out.append(cur.strip()); cur = ""
        else:
            cur += c
    return out + [cur.strip()] if cur.strip() else out


def fbits(t):
    """the 32 bits of a float literal (hexadecimal ones are written as doubles)"""
    v = struct.unpack(">d", bytes.fromhex(t[2:].rjust(16, "0")))[0] if t.startswith("0x") else float(t)
    return struct.unpack(">I", struct.pack(">f", v))[0]


def value(t, ty):
    t = t.strip()
    if t.startswith("%"):
        return t[1:]
    if t in ("undef", "poison", "zeroinitializer"):
        return ("f", 0) if ty == "float" else 0
    if t in ("true", "false"):
        return int(t == "true")
    if ty == "float":
        return ("f", fbits(t))
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    raise Err(f"operand {t} is not supported")


def typed(t):
    """'i16 noundef signext %a' -> (type, value)"""
    w = t.split()
    return w[0], value(w[-1], w[0])


FLAGS = r"(?:(?:nuw|nsw|exact|disjoint|nneg|samesign|nnan|ninf|nsz|arcp|contract|afn|reassoc|fast)\s+)*"


def lines(text):
    """!dbg number -> the line of the source itself (of the innermost call that is in it, not in a header); empty without -g"""
    md = dict(re.findall(r"^(!\d+) = (?:distinct )?(![A-Z]\w+\(.*\))$", text, re.M)); ref = lambda m, k: (re.search(rf"\b{k}: (!\d+)", md.get(m, "")) or [None, None])[1]
    cu = next((m for m, t in md.items() if t.startswith("!DICompileUnit")), None); main = ref(cu, "file"); part = lambda f, k: (re.search(rf'\b{k}: "([^"]*)"', md.get(f, "")) or [None, ""])[1]
    name = lambda f: os.path.normpath(os.path.join(part(f, "directory"), part(f, "filename")))
    out = {}
    for m, t in md.items():
        at = m
        while at and md[at].startswith("!DILocation"):
            if name(ref(ref(at, "scope"), "file")) == name(main):
                out[m] = int(re.search(r"line: (\d+)", md[at])[1]); break
            at = ref(at, "inlinedAt")
    return out


def parse(text, fn):
    at = lines(text)
    text = re.sub(r'%"([^"]*)"', lambda m: "%" + re.sub(r"[^\w.$-]", "_", m[1]), text)
    text = re.sub(r'^"([^"]*)":', lambda m: re.sub(r"[^\w.$-]", "_", m[1]) + ":", text, flags=re.M)
    m = re.search(r"^define [^\n]*@" + re.escape(fn) + r"\((.*?)\)[^\n]*\{\n(.*?)^\}", text, re.M | re.S)
    if not m:
        raise Err(f"no function {fn} in the source")
    args = [(p.split()[0], p.split()[-1][1:]) for p in split(m[1])]
    blocks = []
    for raw in m[2].split("\n"):
        l = re.sub(r"\s*;.*", "", raw)
        l = re.sub(r"(, ![\w.]+ !\d+|, !srcloc !\d+)+$", "", l).rstrip()
        if not l.strip():
            continue
        t = re.fullmatch(r"([\w.$-]+):", l)
        if t:
            blocks.append(Block(t[1])); continue
        if not blocks:
            blocks.append(Block("entry"))
        i = _ins(l.strip())
        if i:
            i.blk = blocks[-1]; blocks[-1].ins.append(i); d = re.search(r"!dbg (!\d+)", raw); i.line = d and at.get(d[1])
    return args, blocks


def _ins(l):
    name = None
    m = re.match(r"%([\w.$-]+) = (.*)", l)
    if m:
        name, l = m[1], m[2]
    m = re.match(r"(add|sub|mul|shl|lshr|ashr|and|or|xor|udiv|sdiv|urem|srem|fadd|fsub|fmul|fdiv) (" + FLAGS + r")(\S+) (.*)", l)
    if m:
        a, b = split(m[4])
        return Ins("add" if "disjoint" in m[2] else m[1], m[3], [value(a, m[3]), value(b, m[3])], None, name)
    m = re.match(r"fneg " + FLAGS + r"(\S+) (.*)", l)
    if m:
        return Ins("fneg", m[1], [value(m[2], m[1])], None, name)
    m = re.match(r"(icmp|fcmp) (" + FLAGS + r")(\w+) (\S+) (.*)", l)
    if m:
        a, b = split(m[5]); p = m[3]
        if "samesign" in m[2] and p[0] == "u":
            p = "s" + p[1:]
        return Ins(m[1], m[4], [value(a, m[4]), value(b, m[4])], p, name)
    m = re.match(r"select " + FLAGS + r"i1 (\S+), (.*)", l)
    if m:
        a, b = split(m[2])
        return Ins("select", a.split()[0], [value(m[1], "i1"), typed(a)[1], typed(b)[1]], None, name)
    m = re.match(r"(zext|sext|trunc|sitofp|uitofp|fptosi|fptoui|bitcast|freeze) " + FLAGS + r"(\S+) (\S+)(?: to (\S+))?", l)
    if m:
        return Ins(m[1], m[4] or m[2], [value(m[3], m[2])], m[2], name)
    m = re.match(r"phi " + FLAGS + r"(\S+) (.*)", l)
    if m:
        v = [split(p[1:-1]) for p in split(m[2])]
        return Ins("phi", m[1], [value(a, m[1]) for a, _ in v], [b.strip()[1:] for _, b in v], name)
    m = re.match(r"br label %([\w.$-]+)", l)
    if m:
        return Ins("br", "void", [], [m[1]])
    m = re.match(r"br i1 (\S+), label %([\w.$-]+), label %([\w.$-]+)", l)
    if m:
        return Ins("br", "void", [value(m[1], "i1")], [m[2], m[3]])
    if l == "ret void":
        return Ins("ret", "void", [])
    m = re.match(r"(?:(?:tail|musttail|notail) )?call (.*?)@([\w.$]+)\((.*)\)", l)
    if m:
        if m[2].startswith(("llvm.lifetime", "llvm.assume", "llvm.experimental", "llvm.dbg")):
            return None
        ty = next(w for w in re.sub(r"\([^)]*\)", "", m[1]).split() if w in ("void", "float", "i16", "i1", "i32", "i8"))
        return Ins("call", ty, [typed(p)[1] for p in split(m[3])], m[2], name)
    raise Err(f"not supported on this GPU: {l}")
