#!/usr/bin/env python3
"""A SPIR-V shader -> a file that the driver's user part (driver/user/tg_draw.c) loads: the 138K's program and all that has to be known to start it.
Usage: tgsh.py SHADER.spvasm OUT.tgsh ['{"blend": True, "draw": [(1, 0)], ..}': spv.compile's state, a Python literal]

The file, 32-bit words: "TGSH", version, stage (0 vertex, 1 pixel, 2 compute; + 256: it looks at the pixel's row, + 512: at its neighbours: dFdx, dFdy, fwidth), bytes of a vertex's record, bytes of memory a thread, numbers of a triangle, then for each list below how many words it has, then the lists:
program | constant arrays | inputs of a pixel shader: location (or -1), component (or the constant's byte), kind (0 perspective, 1 linear, 2 flat, 3 draw: the constant at that byte), first number
| outputs of a vertex shader: location (0x100 position, 0x101 point size), component, word | slots c[16] ..: place of its formula | looked up for each triangle: number, place of the byte's formula
| planes to scale: number, factor, place of the summand's formula, 1: times 1 / w | descriptors: set << 16 | binding, byte | formulas, for a stack: a word 0x100: end; 1 b: the constant at byte b; 2 x: x; 3 k: number k of the triangle;
4 b o: the word of the memory at (the constant at b) + o; 5 n: vertex, instance, record's address, group x, y, z; 6: the copy of the constants, 7: shared, 8: the threads' own memory (addresses in 16-bit words); from 0x10 on OPS"""
import ast
import os
import re
import struct
import sys

H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, os.path.join(H, "..", "..", "sim")]
import k138                                                # noqa: E402
import sbann                                               # noqa: E402
import sched32                                             # noqa: E402
import spv                                                 # noqa: E402

OPS = "ADD SUB MUL AND OR XOR SHL SHR SAR MIN MAX MINU MAXU MULHU ITOF UTOF FADD FSUB FMUL FMIN FMAX FRCP FABS FNEG MOV BITS CMP.eq CMP.ne CMP.lt CMP.le CMP.ltu CMP.leu".split()
SR = ["vertex", "instance", "vout", "wgx", "wgy", "wgz"]; KIND = ["perspective", "linear", "flat", "draw"]
u32 = lambda x: x & 0xFFFFFFFF


def formula(x):
    k = x[0]
    if k == "expr":
        return [w for y in x[2:] for w in formula(y)] + [0x10 + OPS.index(x[1])]
    if k in ("half", "srhalf"):
        return formula(({"half": "c", "srhalf": "sr"}[k], *x[1:])) + [2, 1, 0x10 + OPS.index("SHR")]
    return {"c": lambda: [1, x[1]], "i": lambda: [2, u32(x[1])], "f": lambda: [2, u32(x[1])], "num": lambda: [2, u32(x[1])], "t": lambda: [3, x[1]], "m": lambda: [4, x[1], x[2]], "sr": lambda: [5, SR.index(x[1])],
            "const": lambda: [6], "shared": lambda: [7], "private": lambda: [8]}[k]()


def pack(sh):
    w = k138.words(sh.text); no = [l for l, x in w if x is None and not l.endswith(":")]; assert not no, f"operations without a word: {no[:5]}"
    ws = sbann.annotate(sched32.schedule([x for _, x in w if x is not None]), True); i = sh.info; assert len(ws) <= 1024 and not i["tri_pointer"], "too long, or more than 28 numbers a triangle"
    f = []
    def at(x):
        f.extend(formula(x) + [0x100]); return len(f) - len(formula(x)) - 1
    loc = lambda o: {"Position": 0x100, "PointSize": 0x101}[o["builtin"]] if o["builtin"] else o["location"]
    lists = [[y for x in ws for y in (int(x) & 0xFFFFFFFF, int(x) >> 32)], [int(x) for x in sh.data], [y for v in i["varyings"] for y in (u32(-1 if v["location"] is None else v["location"]), v["component"], KIND.index(v["kind"]), v["tri"])],
             [y for o in i["outputs"] for y in (loc(o), o["component"], o["word"])], [at(s) for s in i["slots"]], [y for k, e in i.get("derived", ()) for y in (k, at(e))],
             [y for k, m, s, *q in i.get("scaled", ()) for y in (k, m, at(s if isinstance(s, tuple) else ("i", s)), len(q))], [y for (s, b), a in i["descriptors"].items() for y in (s << 16 | b, a)]]; lists.append(f)
    head = [0x48534754, 1, ["Vertex", "Fragment", "GLCompute"].index(i["stage"]) | ("SR_PY)" in sh.cpp) << 8 | bool(re.search(r"\b(ddx|ddy|fwidth)f?\(", sh.cpp)) << 9, i.get("record", 0), i["frame"], i.get("numbers", 0), *map(len, lists)]; return struct.pack(f"<{len(head) + sum(map(len, lists))}I", *head, *(y for l in lists for y in l))


if __name__ == "__main__":
    s = spv.compile(spv.load(sys.argv[1]), ast.literal_eval(sys.argv[3]) if len(sys.argv) > 3 else {}, target="138k", threads=32, tri=28); open(sys.argv[2], "wb").write(pack(s))
    if os.environ.get("V"):
        print(s.text)
    print(os.path.basename(sys.argv[2]), s.info["instructions"], "instructions,", s.info.get("numbers", 0), "numbers a triangle, slots", s.info["slots"], "scaled", s.info.get("scaled"))
