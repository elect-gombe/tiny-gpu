#!/usr/bin/env python3
"""MMD-style vertex transform on the GPU (band_host_system over SPI) against a bit-exact model.

Per vertex, like rc_xform in mmd-idf/main/render_core.hpp: M = the vertex's skin matrix
(a bone or a pre-blended BDEF2 pair, already times view-projection, built by the host),
(x, y, z, w) = M (px, py, pz, 1), rw = FRCP(w), out_k = int16(row_k * rw + off_k) for
k = x, y, z. The host pre-scales rows x / y / z so the outputs are screen x / y in 12.4 fixed
point and a 16-bit depth (off_x = 8 W, off_y = 8 H for 16 (v W + W / 2)).

Data window (16-bit words, FP32-18 = two words, low half first):
  0 iters      loop count per thread (vertices are padded to iters * threads)
  1 step_in    threads * 7          2 step_out  threads * 3
  3 vin        input base           4 vout      output base
  5..10        off_x, off_y, off_z (FP32-18)
  0x8000..     (region 1, its own base) matrices, 32 words each, column-major m[0..15] like Matrix4
  vin + 7 v:   px, py, pz (FP32-18), then the word address of the vertex's matrix
Vertices come in groups of 4 with one matrix (the host sorts / pads them), so the 4 lanes
of a warp load the same matrix words and the data memory answers them together.
  vout + 3 v:  sx, sy, depth (int16)
Usage: python3 syn/host/run_vtx.py [N=1000] [THREADS=252] [NOSIM=1]
"""
import math, os, random, re, subprocess, sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "sim", "fpu"))
sys.path.insert(0, os.path.join(ROOT, "sim"))
import check as C
import frcp_model as R
import asm

MODEL_H = os.path.join(ROOT, "..", "mmd-idf", "main", "model1052.h")
DBASE = 0x0A0008
W, H = 320, 240
NMAT = 8


def f18(v):
    return C.encode(Fraction(v), 1, 1, 0)


def val18(b):
    d = C.decode(b, 1, 0)
    if d[0] != "num":
        return float("nan")
    return float(-d[2] if d[1] else d[2])


def fmul(a, b): return C.ref(0xC, 1, 0, a, b, 1, 0)[1]
def fadd(a, b): return C.ref(0xA, 1, 0, a, b, 1, 0)[1]
def i2f(i): return C.ref(0xE, 1, 0, i & 0xFFFF, 0, 1, 0)[1]
def f2i(a): return C.ref(0xE, 1, 1, a, 0, 1, 0)[1] & 0xFFFF


def kernel():
    """the vertex kernel (unrolled matrix loads)"""
    L = ["CONST R25, #1", "CONST R24, #0",
         "LDR R1, R24", "ADD R24, R24, R25", "LDR R2, R24", "ADD R24, R24, R25", "LDR R4, R24",
         "ADD R24, R24, R25", "LDR R0, R24", "ADD R24, R24, R25", "LDR R3, R24",
         "MUL R5, %blockIdx, %blockDim", "ADD R5, R5, %threadIdx", "OR R28, R5, R5",
         "CONST R26, #7", "MUL R27, R5, R26", "ADD R0, R0, R27",
         "CONST R26, #3", "MUL R27, R5, R26", "ADD R3, R3, R27",
         "LOOP:",
         "LDR R6, R0", "ADD R24, R0, R25"]
    for r in (7, 8, 9, 10, 11):
        L += [f"LDR R{r}, R24", "ADD R24, R24, R25"]
    L += ["LDR R5, R24"]                       # matrix address
    # the same stores as kernel_f: word 25 = 2 of vertex R28's shared-memory slot (R22, R23 hold FP32)
    L += ["CONST R26, #255", "AND R26, R28, R26", "CONST R27, #5", "SHL R26, R26, R27",
          "CONST R27, #2", "STR R26, R27, #25, @2"]
    acc = {0: 12, 1: 14, 2: 16, 3: 18}
    p = {0: 6, 1: 8, 2: 10}
    n = 0
    for c in range(4):
        for r in range(4):
            L += ["LDR R20, R5", "ADD R5, R5, R25", "LDR R21, R5"]
            n += 1
            if n < 16:
                L += ["ADD R5, R5, R25"]
            if c == 0:
                L += [f"FMUL.32 R{acc[r]}, R20, R{p[0]}"]
            elif c < 3:
                L += [f"FMUL.32 R22, R20, R{p[c]}", f"FADD.32 R{acc[r]}, R{acc[r]}, R22"]
            else:
                L += [f"FADD.32 R{acc[r]}, R{acc[r]}, R20"]
    L += ["FRCP.32 R18, R18", "CONST R24, #6"]
    for k in range(3):
        a = acc[k]
        L += [f"FMUL.32 R{a}, R{a}, R18",
              "LDR R20, R24", "ADD R24, R24, R25", "LDR R21, R24", "ADD R24, R24, R25",
              f"FADD.32 R{a}, R{a}, R20", f"FCVT.32 R26, R{a}, 1"]
        if k == 0:
            L += ["STR R3, R26", "ADD R27, R3, R25"]
        else:
            L += ["STR R27, R26"] + (["ADD R27, R27, R25"] if k == 1 else [])
    L += ["CONST R26, #0", "LDR R26, R26, #13", "ADD R28, R28, R26",
          "ADD R0, R0, R2", "ADD R3, R3, R4", "SUB R1, R1, R25", "CONST R26, #0",
          "CMP R1, R26", "BRn LOOP", "RET"]
    return "\n".join(L) + "\n"


X138 = bool(os.environ.get("X138"))
T = int(os.environ.get("T", "4"))            # lanes of a warp
SMASK = (2 << int(os.environ.get("SLW", "9"))) - 1 if X138 else 255      # vertex records in the shared memory (twice its slots) - 1


def kernel_f(stride=3, light=None, width=None, away=0, plain=False, union=None, view=None):
    """the vertex kernel for FPRF (F0..F31, LDR.F): the same FP ops in the same order (bit-exact).
    Positions F0..F2, accumulators F3..F6, offsets F7..F9 (loaded once), the 16 matrix words
    F10..F25, products F26..F31 in turn. The vertex record comes from dmem_sd's shared memory
    (region 2): block b takes vertices 4 (b iters + it) + threadIdx (header word 5: 4 iters),
    vertex j's record is in slot (j % 256) * 32 (bit 12: j bit 7; filled by the DMA), and word 25 = 2 gives the
    slot back once it is read. The header (words 0..13) is in region 1, before the vertex list, so a launch
    only moves base1; stride: output words a vertex (4 for dmem_sd's vertex memory).
    light, width: the vertex has a normal n (words 8 .. 13). n goes through the matrix's rows 0, 1 and 3, a rotation times one factor a row
    (right, down, away from the eye). light = (a, b, c): word 3 is a n0 + b n1 + c n3, N . L; width = (a, b): the vertex moves by a n0, b n1 on the screen (12.4), and away in depth.
    union (with light) = (a, b): one program for the vertex, its outline and its shadow, 8 words out: 0 .. 3 as above; 4: how far the outline's vertex moves,
    {b n1 + 128, a n0 + 128}; 5 .. 7 the shadow's x, y, depth, worked out from this vertex's x, y, w before the division (14 numbers at region 0, run_setup.py shadow_numbers).
    view: words 8 .. 10: x, y, depth seen from the light, 3 rows of 4 numbers (region 0, word view) times this vertex's x, y, w and 1 (no division)."""
    nrm = light is not None or width is not None
    L = ["CONST R25, #1", "CONST R24, #0",
         "LDR R1, R24, #0, @1", "LDR R2, R24, #5, @1", "LDR R4, R24, #12, @1", "LDR R3, R24, #4, @1",
         "LDR.F F7, R24, #6, @1", "LDR.F F8, R24, #8, @1", "LDR.F F9, R24, #10, @1",
         "MUL R6, %blockIdx, R2", "ADD R6, R6, %threadIdx",
         f"CONST R26, #{stride}", "MUL R27, R6, R26", "ADD R3, R3, R27",
         "LDR R2, R24, #13, @1" if X138 else "CONST R2, #4", "CONST R7, #2",
         "LOOP:",
         f"CONST R0, #{SMASK}", "AND R0, R6, R0", "CONST R26, #5", "SHL R0, R0, R26",
         "LDR.F F0, R0, #0, @2", "LDR.F F1, R0, #2, @2", "LDR.F F2, R0, #4, @2", "LDR R5, R0, #6, @2",
         *(["LDR.F F29, R0, #8, @2", "LDR.F F30, R0, #10, @2", "LDR.F F31, R0, #12, @2"] if nrm else []),
         "STR R0, R7, #25, @2"]
    nt = 3 if nrm else 6                  # products in turn
    acc = {0: 3, 1: 4, 2: 5, 3: 6}
    tmp = 26
    ld = lambda c: [f"LDR.F F{10 + 4 * c + r}, R5, #{2 * (4 * c + r)}" for r in range(4)]
    # VORD: 1 (default) loads column c + LA while computing column c (memory ops between the FP
    # ops), 0: all 16 loads first
    la = int(os.environ.get("VLA", "1"))
    vil = os.environ.get("VIL", "1") == "1"
    if la == 0:
        for c in range(4):
            L += ld(c)
    else:
        for c in range(la):
            L += ld(c)
    for c in range(4):
        if la and c + la < 4:
            L += ld(c + la)
        for r in ((3, 0, 1, 2) if (vil and c == 3) else range(4)):
            t = 10 + 4 * c + r
            if c == 0:
                L += [f"FMUL.32 F{acc[r]}, F{t}, F{c}"]
            elif c < 3:
                L += [f"FMUL.32 F{tmp}, F{t}, F{c}", f"FADD.32 F{acc[r]}, F{acc[r]}, F{tmp}"]
                tmp = 26 + (tmp - 25) % nt
            else:
                L += [f"FADD.32 F{acc[r]}, F{acc[r]}, F{t}"]
                if vil and r == 3 and not union and view is None:
                    L += ["FRCP.32 F6, F6"]
    def normal():
        o = []
        rows = (0, 1, 3) if light else (0, 1)
        for c in range(3):
            for k, r in enumerate(rows):
                o += [f"FMUL.32 F{k}, F{10 + 4 * c + r}, F29"] if c == 0 else [f"FMUL.32 F{26 + k}, F{10 + 4 * c + r}, F{29 + c}", f"FADD.32 F{k}, F{k}, F{26 + k}"]
        for k, x in enumerate(light or width):
            o += [f"CONST.F F{29 + k}, #{hi16(x)}", f"FMUL.32 F{k}, F{k}, F{29 + k}"]          # (the normal is not needed any more)
        return o + (["FADD.32 F0, F0, F1", "FADD.32 F0, F0, F2", "FCVT.32 R8, F0, 1", "STR R3, R8, #3"] if light else [])
    if nrm:
        assert vil and stride >= (8 if union else 4)
        L += normal()
    if union:                            # (sched.py renames the registers and mixes these with the rest)
        n = L.index("CONST.F F29, #%d" % hi16(light[0]))       # n0, n1 before the light multiplies them
        L[n:n] = [f"CONST.F F27, #{hi16(union[0])}", f"CONST.F F28, #{hi16(union[1])}", "FMUL.32 F27, F0, F27", "FMUL.32 F28, F1, F28", "FCVT.32 R10, F27, 1", "FCVT.32 R11, F28, 1",
                  "CONST R12, #32896", "CONST R13, #8", "SHL R11, R11, R13", "ADD R10, R10, R11", "ADD R10, R10, R12", "STR R3, R10, #4"]
        L += [f"LDR.F F{10 + i}, R24, #{2 * i}" for i in range(14)]
        for r in range(3):
            L += [f"FMUL.32 F{26 + r}, F{10 + 4 * r}, F3"]
            for k, a in ((1, 4), (2, 6)):
                L += [f"FMUL.32 F29, F{10 + 4 * r + k}, F{a}", f"FADD.32 F{26 + r}, F{26 + r}, F29"]
            L += [f"FADD.32 F{26 + r}, F{26 + r}, F{13 + 4 * r}"]
        L += ["FRCP.32 F28, F28", "FMUL.32 F26, F26, F28", "FMUL.32 F27, F27, F28", "FMUL.32 F28, F28, F23",
              "FADD.32 F26, F26, F7", "FADD.32 F27, F27, F8", "FADD.32 F28, F28, F22"]
        L += [f"FCVT.32 R{10 + k}, F{26 + k}, 1" for k in range(3)] + [f"STR R3, R{10 + k}, #{5 + k}" for k in range(3)]
    if view is not None:
        assert vil and stride >= 11
        L += [f"LDR.F F{10 + k}, R24, #{view + 2 * k}" for k in range(12)]
        for r in range(3):
            L += [f"FMUL.32 F{26 + r}, F{10 + 4 * r}, F3"]
            for k, a in ((1, 4), (2, 6)):
                L += [f"FMUL.32 F29, F{10 + 4 * r + k}, F{a}", f"FADD.32 F{26 + r}, F{26 + r}, F29"]
            L += [f"FADD.32 F{26 + r}, F{26 + r}, F{13 + 4 * r}", f"FCVT.32 R{10 + r}, F{26 + r}, 1", f"STR R3, R{10 + r}, #{8 + r}"]
    if union or view is not None:
        L += ["FRCP.32 F6, F6"]
    if vil:      # x, y, z side by side: each waits for its own result while the others run
        L += [f"FMUL.32 F{acc[k]}, F{acc[k]}, F6" for k in range(3)]
        L += [f"FADD.32 F{acc[k]}, F{acc[k]}, F{7 + k}" for k in range(3)]
        if width:
            L += ["FADD.32 F3, F3, F0", "FADD.32 F4, F4, F1"] + ([f"CONST.F F31, #{hi16(away)}", "FADD.32 F5, F5, F31"] if away else [])
        if plain:
            L += ["STR R3, R24, #3"]          # (word 3 is 0)
        L += [f"FCVT.32 R{26 + k}, F{acc[k]}, 1" for k in range(3)]
        L += [f"STR R3, R{26 + k}, #{k}" for k in range(3)]
    else:
        L += ["FRCP.32 F6, F6"]
    for k in range(0 if vil else 3):
        a = acc[k]
        L += [f"FMUL.32 F{a}, F{a}, F6", f"FADD.32 F{a}, F{a}, F{7 + k}", f"FCVT.32 R{26 + k}, F{a}, 1",
              f"STR R3, R{26 + k}, #{k}"]
    L += ["ADD R6, R6, R2", "ADD R3, R3, R4", "SUB R1, R1, R25", "CMP R1, R24", "BRn LOOP", "RET"]
    return "\n".join(L) + "\n"


def kernel_f2(stride=8, light=None):
    """kernel_f for two vertices at a time (X138, V2): vertices j and j + T have the same matrix (the host's order, run_frame.py), so its
    numbers are loaded once for both. The same operations on each, bit-exact. Block b: 2 T vertices from b * word 5 on, the next word 13 later."""
    V = ((0, 3, 0, 3, 26), (10, 13, 8, 9, 11))      # each vertex: F position / normal, F sums, R slot, R out, R results
    COL, TMP = (20, 24), (17, 18, 19, 28, 29, 30, 31)
    L = ["CONST R25, #1", "CONST R24, #0",
         "LDR R1, R24, #0, @1", "LDR R2, R24, #5, @1", "LDR R4, R24, #12, @1", "LDR R3, R24, #4, @1",
         "LDR.F F7, R24, #6, @1", "LDR.F F8, R24, #8, @1", "LDR.F F9, R24, #10, @1",
         "MUL R6, %blockIdx, R2", "ADD R6, R6, %threadIdx",
         f"CONST R26, #{stride}", "MUL R27, R6, R26", "ADD R3, R3, R27",
         "LDR R2, R24, #13, @1", "CONST R7, #2", "CONST R14, #5", f"CONST R15, #{SMASK}", f"CONST R16, #{32 * T}", f"CONST R17, #{stride * T}",
         "LOOP:", "AND R0, R6, R15", "SHL R0, R0, R14", "ADD R8, R0, R16", "ADD R9, R3, R17"]
    nt = [0]
    def tmp():
        nt[0] += 1
        return TMP[(nt[0] - 1) % len(TMP)]
    for p, _, s, _, _ in V:
        L += [f"LDR.F F{p + k}, R{s}, #{2 * k}, @2" for k in range(3)]
    L += ["LDR R5, R0, #6, @2"] + ([] if light else ["STR R0, R7, #25, @2", "STR R8, R7, #25, @2"])
    def product(rows, last):
        """sums = these rows of the matrix (3 columns) x the vector; last: the 4th column is added"""
        ld = lambda c: [f"LDR.F F{COL[c % 2] + k}, R5, #{2 * (4 * c + r)}" for k, r in enumerate(rows)]
        out = ld(0)
        for c in range(3 + last):
            if c + 1 < 3 + last:
                out += ld(c + 1)
            for p, a, _, _, _ in V:
                for r in range(len(rows)):
                    m = COL[c % 2] + r
                    if c == 3:
                        out += [f"FADD.32 F{a + r}, F{a + r}, F{m}"]
                    elif c == 0:
                        out += [f"FMUL.32 F{a + r}, F{m}, F{p}"]
                    else:
                        t = tmp(); out += [f"FMUL.32 F{t}, F{m}, F{p + c}", f"FADD.32 F{a + r}, F{a + r}, F{t}"]
        return out
    L += product(range(4), 1) + [f"FRCP.32 F{a + 3}, F{a + 3}" for _, a, _, _, _ in V]
    for _, a, _, o, i in V:
        L += [f"FMUL.32 F{a + k}, F{a + k}, F{a + 3}" for k in range(3)] + [f"FADD.32 F{a + k}, F{a + k}, F{7 + k}" for k in range(3)]
        L += [f"FCVT.32 R{i + k}, F{a + k}, 1" for k in range(3)] + [f"STR R{o}, R{i + k}, #{k}" for k in range(3)]
    if light:                            # word 3: N . L, as in kernel_f
        for p, _, s, _, _ in V:
            L += [f"LDR.F F{p + k}, R{s}, #{8 + 2 * k}, @2" for k in range(3)] + [f"STR R{s}, R7, #25, @2"]
        L += product((0, 1, 3), 0)
        for k, x in enumerate(light):
            t = tmp(); L += [f"CONST.F F{t}, #{hi16(x)}"] + [f"FMUL.32 F{a + k}, F{a + k}, F{t}" for _, a, _, _, _ in V]
        for _, a, _, o, i in V:
            L += [f"FADD.32 F{a}, F{a}, F{a + 1}", f"FADD.32 F{a}, F{a}, F{a + 2}", f"FCVT.32 R{i}, F{a}, 1", f"STR R{o}, R{i}, #3"]
    L += ["ADD R6, R6, R2", "ADD R3, R3, R4", "SUB R1, R1, R25", "CMP R1, R24", "BRn LOOP", "RET"]
    return "\n".join(L) + "\n"


def kernel_mix():        # (X138: the results go through region 3, whose lines the cache does not read first)
    """Blends pairs of bone matrices (BDEF2): out = a wa + b wb, 16 numbers, one thread a pair; launched before the vertices.
    Pair j's slot (region 2, filled by the DMA, given back like the vertex kernel's): 0 a's, 1 b's, 2 out's address (region 0),
    4 wa, 6 wb (FP32). Header (region 1): 0 iterations, 5 four times that."""
    L = ["CONST R25, #1", "CONST R24, #0", "LDR R1, R24, #0, @1", "LDR R2, R24, #5, @1",
         "MUL R6, %blockIdx, R2", "ADD R6, R6, %threadIdx", "LDR R4, R24, #13, @1" if X138 else "CONST R4, #4", "CONST R7, #2", f"CONST R8, #{SMASK}", "CONST R9, #5",
         "LOOP:", "AND R0, R6, R8", "SHL R0, R0, R9",
         "LDR R10, R0, #0, @2", "LDR R11, R0, #1, @2", "LDR R12, R0, #2, @2", "LDR.F F0, R0, #4, @2", "LDR.F F1, R0, #6, @2",
         "STR R0, R7, #25, @2"]
    n = 8                                  # numbers at a time: a whole cache line of each matrix (the 4 warps evict each other's lines)
    for c in range(0, 16, n):
        a, b = 2, 2 + n
        L += [f"LDR.F F{a + k}, R10, #{2 * (c + k)}" for k in range(n)] + [f"LDR.F F{b + k}, R11, #{2 * (c + k)}" for k in range(n)]
        L += [f"FMUL.32 F{a + k}, F{a + k}, F0" for k in range(n)] + [f"FMUL.32 F{b + k}, F{b + k}, F1" for k in range(n)]
        L += [f"FADD.32 F{a + k}, F{a + k}, F{b + k}" for k in range(n)] + [f"STR.F R12, F{a + k}, #{2 * (c + k)}" + (", @3" if X138 else "") for k in range(n)]
    L += ["ADD R6, R6, R4", "SUB R1, R1, R25", "CMP R1, R24", "BRn LOOP", "RET"]
    return "\n".join(L) + "\n"


hi16 = lambda x: f18(x) >> 16             # CONST.F: a number's high half


def model_normal(n, m, light=None, width=None):
    """bit-exact model of kernel_f's normal: N . L (int16), or how far the vertex moves (two FP32)"""
    s = [None] * 3
    for c in range(3):
        for k, r in enumerate((0, 1, 3)):
            t = fmul(m[4 * c + r], n[c]); s[k] = t if c == 0 else fadd(s[k], t)
    s = [fmul(a, hi16(x) << 16) for a, x in zip(s, light or width)]
    return f2i(fadd(fadd(s[0], s[1]), s[2])) if light else s


def kernel_l(stride, at):
    """like kernel_f, but x, y and depth are seen from the light: 3 rows of 4 numbers (region 0, word at) times this vertex's x, y, w and 1 (no division)"""
    L = kernel_f(stride, plain=True).split("\n")
    import re
    i = next(k for k, x in enumerate(L) if x.startswith("FRCP"))
    skip = {f"F{12 + 4 * c}" for c in range(4)}                  # the matrix's row 2 is not needed
    a = L[:i] + L[i + 1:next(k for k, x in enumerate(L) if x.startswith("FMUL.32 F3, F3, F6"))]
    o = []; dead = set()
    for x in a:
        d = re.match(r"\S+ (F\d+), (.*)", x)
        if d and (d[1] in skip or d[1] == "F5" or any(s in d[2].split(", ") for s in skip)):
            continue
        o.append(x)
    o += [f"LDR.F F{10 + k}, R24, #{at + 2 * k}" for k in range(12)]
    for r in range(3):
        o += [f"FMUL.32 F{26 + r}, F{10 + 4 * r}, F3"]
        for k, s in ((1, 4), (2, 6)):
            o += [f"FMUL.32 F29, F{10 + 4 * r + k}, F{s}", f"FADD.32 F{26 + r}, F{26 + r}, F29"]
        o += [f"FADD.32 F{26 + r}, F{26 + r}, F{13 + 4 * r}", f"FCVT.32 R{10 + r}, F{26 + r}, 1", f"STR R3, R{10 + r}, #{r}"]
    return "\n".join(o + ["STR R3, R24, #3"] + L[next(k for k, x in enumerate(L) if x.startswith("ADD R6, R6, R2")):])


def model_light(acc, g):
    """bit-exact model of kernel_l's x, y, depth"""
    o = []
    for r in range(3):
        t = fmul(g[4 * r], acc[0])
        for k, a in ((1, acc[1]), (2, acc[3])):
            t = fadd(t, fmul(g[4 * r + k], a))
        o.append(f2i(fadd(t, g[4 * r + 3])))
    return o


def kernel_copy(w, h, tu, tv, dx=0):
    """w x h pixels of a frame (region 0: 512 a line) to the texture (region 1: tiles of 8 x 8, 4 words a row) from (4 tu, 4 tv) on, 4 x 4 at a time: a block 4 lines. dx: the frame's first pixel.
    Integer registers: the F registers do not keep a word's low 6 bits"""
    n = w // 4
    L = ["CONST R20, #1", "CONST R21, #4", "CONST R22, #512", "CONST R23, #2048", "CONST R24, #64", "CONST R18, #32", f"CONST R25, #{n - 1}", f"CONST R1, #{-(-n // T)}", f"CONST R26, #{T}",
         "MUL R2, %blockIdx, R21", "MUL R3, R2, R22", *([f"CONST R4, #{dx}", "ADD R3, R3, R4"] if dx else []), f"CONST R4, #{tv}", "ADD R4, R4, %blockIdx", "AND R5, R4, R20", "SHR R4, R4, R20", "MUL R4, R4, R23", "MUL R5, R5, R18", "ADD R4, R4, R5",
         f"CONST R17, #{tu}", "OR R6, %threadIdx, %threadIdx", "CONST R19, #0",
         "LOOP:", "MIN R7, R6, R25", "MUL R8, R7, R21", "ADD R8, R8, R3",
         "ADD R7, R7, R17", "AND R10, R7, R20", "SHR R7, R7, R20", "MUL R7, R7, R24", "MUL R10, R10, R21", "ADD R9, R4, R7", "ADD R9, R9, R10"]
    for r in range(4):
        L += [f"LDR R{11 + k}, R8, #{k}" for k in range(4)] + [f"STR R9, R{11 + k}, #{8 * r + k}, @1" for k in range(4)] + (["ADD R8, R8, R22"] if r < 3 else [])
    return "\n".join(L + ["ADD R6, R6, R26", "SUB R1, R1, R20", "CMP R1, R19", "BRn LOOP", "RET"]) + "\n"


def model_shadow(acc, g, offs):
    """bit-exact model of the union's shadow: x, y, depth (int16) from the vertex before the division"""
    s = []
    for r in range(3):
        t = fmul(g[4 * r], acc[0])
        for k, a in ((1, acc[1]), (2, acc[3])):
            t = fadd(t, fmul(g[4 * r + k], a))
        s.append(fadd(t, g[4 * r + 3]))
    w = R.frcp(s[2], 1)
    return [f2i(fadd(fmul(s[0], w), offs[0])), f2i(fadd(fmul(s[1], w), offs[1])), f2i(fadd(fmul(w, g[13]), g[12]))]


def model_mix(a, b, wa, wb):
    """bit-exact model of kernel_mix"""
    return [fadd(fmul(x, wa), fmul(y, wb)) for x, y in zip(a, b)]


def model_vertex(px, py, pz, m):
    """bit-exact model of one kernel iteration; m = 16 FP32-18 words (column-major)"""
    P = [px, py, pz]
    acc = [None] * 4
    for c in range(4):
        for r in range(4):
            t = m[4 * c + r]
            if c == 0:
                acc[r] = fmul(t, P[0])
            elif c < 3:
                acc[r] = fadd(acc[r], fmul(t, P[c]))
            else:
                acc[r] = fadd(acc[r], t)
    rw = R.frcp(acc[3], 1)
    return acc, rw


def load_positions(n):
    txt = open(MODEL_H).read()
    i = txt.index("pointvec[] = {")
    body = txt[i:txt.index("};", i)]
    pts = [tuple(float(x.rstrip("f")) for x in t) for t in re.findall(r"\{([-0-9.e]+f?),([-0-9.e]+f?),([-0-9.e]+f?)\}", body)]
    step = max(1, len(pts) // n)
    return pts[::step][:n], len(pts)


def matmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def main():
    env = os.environ
    N = int(env.get("N", "1000")); THR = int(env.get("THREADS", "252"))
    rng = random.Random(1)
    pts, nv_all = load_positions(N)
    N = len(pts)
    iters = -(-N // THR); NP = iters * THR
    # camera: eye (0, 10, -30) looking +z; x_ndc, y_ndc in [-0.5, 0.5] like rc_xform
    f = 1 / math.tan(math.radians(30) / 2)
    near, far = 1.0, 100.0
    Pm = [[f / 2 * H / W, 0, 0, 0], [0, -f / 2, 0, 0],
          [0, 0, far / (far - near), -near * far / (far - near)], [0, 0, 1, 0]]
    V = [[1, 0, 0, 0], [0, 1, 0, -10], [0, 0, 1, 30], [0, 0, 0, 1]]
    S = [[16 * W, 0, 0, 0], [0, 16 * H, 0, 0], [0, 0, 16384, 0], [0, 0, 0, 1]]   # pre-scale rows
    PV = matmul(S, matmul(Pm, V))
    mats = []
    for b in range(NMAT):
        a = rng.uniform(-0.4, 0.4)
        B = [[math.cos(a), 0, math.sin(a), rng.uniform(-1, 1)], [0, 1, 0, rng.uniform(-1, 1)],
             [-math.sin(a), 0, math.cos(a), rng.uniform(-1, 1)], [0, 0, 0, 1]]
        M = matmul(PV, B)
        mats.append([f18(M[r][c]) for c in range(4) for r in range(4)])   # column-major
    offs = [f18(8 * W), f18(8 * H), f18(-16384)]      # depth: z * 16384 + 16384 - 32768
    vin = 16
    vout = vin + 7 * NP                 # kernel(): records at vin (7 words); kernel_f: slots (mem1)
    mat0 = (vout + 3 * NP + 31) // 32 * 32
    assert mat0 + 32 * NMAT <= 0x8000, "region 0 lower half"
    mem = [0] * (mat0 + 32 * NMAT)
    mem1 = [0] * (16 + 16 * NP)         # region 1: the DMA reads record j at word 16 + 16 j
    mem2 = [0] * (32 * 128)             # the shared memory as the DMA fills it (sim/quick only)
    mem[0:5] = [iters, 7 * THR, 3 * THR, vin, vout]
    mem[5] = 4 * iters                  # the offsets at 6..11 (LDR.F: even addresses)
    mem[12:14] = [12, THR]
    for k, o in enumerate(offs):
        mem[6 + 2 * k], mem[7 + 2 * k] = o & 0xFFFF, o >> 16
    for b, m in enumerate(mats):
        for k, x in enumerate(m):
            mem[mat0 + 32 * b + 2 * k], mem[mat0 + 32 * b + 2 * k + 1] = x & 0xFFFF, x >> 16
    mem1[0:14] = mem[0:14]              # kernel_f reads the header there
    verts = []
    for v in range(NP):
        px, py, pz = pts[v] if v < N else pts[0]
        q = [f18(px), f18(py), f18(pz)]
        bone = (v // 4 * 5 + 3) % NMAT if env.get("GROUP", "1") == "1" else rng.randrange(NMAT)
        verts.append((q, bone))
        base = vin + 7 * v
        for k in range(3):
            mem[base + 2 * k], mem[base + 2 * k + 1] = q[k] & 0xFFFF, q[k] >> 16
        mem[base + 6] = mat0 + 32 * bone
        mem1[16 + 16 * v: 16 + 16 * v + 7] = mem[base: base + 7]
        if v < 128:
            mem2[32 * v: 32 * v + 7] = mem[base: base + 7]
    # expected outputs
    want, errs = [], []
    for v, (q, bone) in enumerate(verts):
        acc, rw = model_vertex(q[0], q[1], q[2], mats[bone])
        o = [f2i(fadd(fmul(acc[k], rw), offs[k])) for k in range(3)]
        want += o
        # float reference (same pre-scaled matrix, exact arithmetic)
        mf = [val18(x) for x in mats[bone]]; pf = [val18(x) for x in q] + [1.0]
        xyzw = [sum(mf[4 * c + r] * pf[c] for c in range(4)) for r in range(4)]
        fo = [xyzw[k] / xyzw[3] + val18(offs[k]) for k in range(3)]
        errs.append(max(abs(C.to_int16(o[k]) - fo[k]) for k in range(2)) / 16)
    print(f"VTX N={N} (of {nv_all} model vertices) threads={THR} iters={iters} words={len(mem)}"
          f" max xy error vs float {max(errs):.3f} px")
    out = env.get("OUT", os.path.join(ROOT, "syn", "build", "host_vtx"))
    os.makedirs(out, exist_ok=True)
    src = kernel_f() if env.get("FPRF") == "1" else kernel()
    open(os.path.join(out, "kvtx.s"), "w").write(src)
    import sbann
    import sched
    words, src, _ = sched.for_env(asm.assemble(src), src, env, (6, 4, 20))
    open(os.path.join(out, "kvtx.s"), "w").write(src)
    words = sbann.for_env(words, env)
    print(f"KERNEL {len(words)} instructions")
    with open(os.path.join(out, "prog.hex"), "w") as fh:
        fh.write("".join(f"{w:08x}\n" for w in words))
    for name, mm in (("din.hex", mem), ("din1.hex", mem1), ("din2.hex", mem2)):
        if len(mm) % 2:
            mm.append(0)
        with open(os.path.join(out, name), "w") as fh:
            fh.write("".join(f"{mm[2 * i] | (mm[2 * i + 1] << 16):08x}\n" for i in range(len(mm) // 2)))
    if env.get("NOSIM"):
        return 0
    xp = f"-P tb.KTHR={THR} -P tb.KOUT={vout} -P tb.KOUTN={3 * NP}"
    xp += " " + os.environ.get("XPX", "")      # e.g. "-P tb.TRACE=1"
    if os.path.exists(os.path.join(out, "dout.hex")):
        os.remove(os.path.join(out, "dout.hex"))       # no stale result after a failed build
    r = subprocess.run([os.path.join(HERE, "sim.sh"), out, out], env=dict(env, TEST="2", XP=xp),
                       capture_output=True, text=True)
    print(r.stdout.strip()); print(r.stderr.strip()[-2000:])
    got = [int(l, 16) for l in open(os.path.join(out, "dout.hex")).read().split()]
    bad = [i for i in range(len(want)) if got[i] != want[i]]
    print(f"CHECK vertices={NP} outputs={len(want)} mismatches={len(bad)}")
    for i in bad[:8]:
        print(f"  v{i // 3}.{i % 3}: got {got[i]:04x} want {want[i]:04x}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
