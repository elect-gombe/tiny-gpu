#!/usr/bin/env python3
"""Triangle setup on the GPU (band_host_system over SPI) against a bit-exact model, then the
band render of the records it wrote.

One thread per triangle. The kernel reads the triangle's three vertices (screen x, y in 12.4,
16-bit depth) and its corner texture coordinates (8.8), and writes straight to SDRAM what the
host used to send over SPI as 21 register writes:
  record (raster ATTR = 0, band_ctl.sv vertex-form edges), 16 words at RBASE + id * 16:
    words 0..8   z, u, v planes (a0 at pixel (0, 0), d/dx, d/dy) in FP32-18 for the shader
    words 9..11  {ya, xa} of edge i's first vertex (counter-clockwise order)
    words 12..14 {B, A} with A = ya - yb, B = xb - xa (1/16 px)
    (band_ctl computes the x box and the edge start values itself)
  y table word {by1, by0} at ABASE + id; a culled triangle (zero area, or nothing on screen in
    y) gets {0, 0x3FF}, so no band takes it.
Then the host sets the count (CMD bit 4) and renders.

Data (16-bit words; LDR / STR rs, #k, @r: region r, offset k):
  region 0 (base):  3 v: x, y, depth of vertex v (the vertex kernel's output layout)
  region 1 (base1): 0 iters, 1 thread count; 16 + 9 j: word addresses of the 3 vertices (3 v),
                    u0 v0 u1 v1 u2 v2
  Up to 1024 triangles a launch (the triangle list's window); the host moves base1 / base2 / base3 per launch.
  region 2 (base2 = RBASE): records, 32 data words each
  region 3 (base3 = ABASE): the y table, 2 data words each
The planes use the triangle's own vertex order and signed area (they do not depend on the
winding); only the edges are put in counter-clockwise order.

Usage: python3 syn/host/run_setup.py [SCENE=many NTRI=400 SIZE=6] [SCENE=mmd] [THREADS=128] [KONLY=1] [NOSIM=1]
"""
import os, subprocess, sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "sim", "fpu"))
sys.path.insert(0, os.path.join(ROOT, "sim"))
sys.path.insert(0, os.path.join(ROOT, "sim", "raster"))
import check as C
import frcp_model as R
import asm
import run_raster as RR

W, H = 320, 240
RBASE, ABASE = 0x40000, 0xE0000
DBASE, DBASE1 = 0x0A0008, 0x0B0000
VBASE = 0
TL0 = 16
CHUNK = 1024


def f18(v): return C.encode(Fraction(v), 1, 1, 0)
def fmul(a, b): return C.ref(0xC, 1, 0, a, b, 1, 0)[1]
def fadd(a, b): return C.ref(0xA, 1, 0, a, b, 1, 0)[1]
def fsub(a, b): return C.ref(0xB, 1, 0, a, b, 1, 0)[1]
def i2f(i): return C.ref(0xE, 1, 0, i & 0xFFFF, 0, 1, 0)[1]
def frcp(a): return R.frcp(a, 1)
def s16(v): v &= 0xFFFF; return v - 0x10000 if v & 0x8000 else v
def u16(v): return v & 0xFFFF


F16 = f18(16)
F1_16 = f18(Fraction(1, 16))


def kernel():
    lo = lambda v: v & 0xFFFF
    hi = lambda v: v >> 16
    L = """
        CONST R0, #0
        LDR R28, R0, #0, @1
        MUL R27, %blockIdx, %blockDim
        ADD R27, R27, %threadIdx
    LOOP:
        CONST R0, #9
        MUL R26, R27, R0
        LDR R1, R26, #16, @1
        LDR R2, R26, #17, @1
        LDR R3, R26, #18, @1
        LDR R4, R1, #0
        LDR R5, R1, #1
        LDR R6, R2, #0
        LDR R7, R2, #1
        LDR R8, R3, #0
        LDR R9, R3, #1
        SUB R0, R6, R4
        FCVT.32 R10, R0, 0
        SUB R0, R7, R5
        FCVT.32 R12, R0, 0
        SUB R0, R8, R4
        FCVT.32 R14, R0, 0
        SUB R0, R9, R5
        FCVT.32 R16, R0, 0
        FMUL.32 R18, R10, R16
        FMUL.32 R20, R12, R14
        FSUB.32 R18, R18, R20
        CONST R0, #15
        SHR R25, R19, R0
        OR R24, R18, R19
        CONST R0, #0
        SUB R0, R0, R24
        OR R24, R24, R0
        CONST R0, #15
        SHR R24, R24, R0
        SUB R0, R8, R6
        MUL R0, R0, R25
        ADD R6, R6, R0
        SUB R8, R8, R0
        SUB R0, R9, R7
        MUL R0, R0, R25
        ADD R7, R7, R0
        SUB R9, R9, R0
        CONST R0, #5
        SHL R23, R27, R0
        STR R23, R4, #18, @2
        STR R23, R5, #19, @2
        STR R23, R6, #20, @2
        STR R23, R7, #21, @2
        STR R23, R8, #22, @2
        STR R23, R9, #23, @2
        SUB R0, R5, R7
        STR R23, R0, #24, @2
        SUB R0, R6, R4
        STR R23, R0, #25, @2
        SUB R0, R7, R9
        STR R23, R0, #26, @2
        SUB R0, R8, R6
        STR R23, R0, #27, @2
        SUB R0, R9, R5
        STR R23, R0, #28, @2
        SUB R0, R4, R8
        STR R23, R0, #29, @2
        CONST R6, #15
        SUB R0, R5, R7
        SHR R8, R0, R6
        MUL R0, R0, R8
        ADD R22, R7, R0
        SUB R0, R22, R9
        SHR R8, R0, R6
        MUL R0, R0, R8
        ADD R22, R9, R0
        SUB R0, R5, R7
        SHR R8, R0, R6
        MUL R0, R0, R8
        SUB R21, R5, R0
        SUB R0, R21, R9
        SHR R8, R0, R6
        MUL R0, R0, R8
        SUB R21, R21, R0
        CONST R0, #16376
        ADD R22, R22, R0
        ADD R21, R21, R0
        CONST R0, #4
        SHR R22, R22, R0
        SHR R21, R21, R0
        CONST R0, #1024
        SUB R22, R22, R0
        CONST R0, #1023
        SUB R21, R21, R0
        SHR R8, R22, R6
        MUL R8, R8, R22
        SUB R22, R22, R8
        CONST R0, #1
        SHR R22, R22, R0
        SHL R22, R22, R0
        CONST R0, #{H1}
        SUB R8, R21, R0
        SHR R7, R8, R6
        MUL R8, R8, R7
        ADD R21, R0, R8
        SUB R0, R21, R22
        SHR R0, R0, R6
        CONST R7, #1
        SUB R7, R7, R24
        OR R0, R0, R7
        CONST R7, #1023
        SUB R7, R7, R22
        MUL R7, R7, R0
        ADD R22, R22, R7
        MUL R7, R21, R0
        SUB R21, R21, R7
        CONST R7, #1
        SHL R7, R27, R7
        STR R7, R22, #0, @3
        STR R7, R21, #1, @3
        FRCP.32 R18, R18
        CONST R20, #{F16L}
        CONST R21, #{F16H}
        FMUL.32 R18, R18, R20
        FMUL.32 R16, R16, R18
        FMUL.32 R12, R12, R18
        FMUL.32 R10, R10, R18
        FMUL.32 R14, R14, R18
        CONST R0, #8
        SUB R6, R0, R4
        FCVT.32 R18, R6, 0
        SUB R6, R0, R5
        FCVT.32 R20, R6, 0
        CONST R6, #{FIL}
        CONST R7, #{FIH}
        FMUL.32 R18, R18, R6
        FMUL.32 R20, R20, R6
    """.replace("{H1}", str(H - 1)).replace("{F16L}", str(lo(F16))).replace("{F16H}", str(hi(F16))) \
       .replace("{FIL}", str(lo(F1_16))).replace("{FIH}", str(hi(F1_16)))
    # the three planes: z from the vertices' depth (+ 0x8000 = int16 d - 32768), u, v from the
    # triangle list; record words 3 k .. (data 6 k ..)
    for k in range(3):
        if k == 0:
            L += "        CONST R26, #32768\n"
            for i, (dst, ra) in enumerate(((4, 1), (6, 2), (8, 3))):
                L += f"        LDR R0, R{ra}, #2\n        ADD R0, R0, R26\n        FCVT.32 R{dst}, R0, 0\n"
                if i:
                    L += f"        FSUB.32 R{dst}, R{dst}, R4\n"
        else:
            L += "        CONST R0, #9\n        MUL R26, R27, R0\n"
            for i, dst in enumerate((4, 6, 8)):
                L += f"        LDR R0, R26, #{TL0 + 3 + 2 * i + (k - 1)}, @1\n        FCVT.32 R{dst}, R0, 0\n"
                if i:
                    L += f"        FSUB.32 R{dst}, R{dst}, R4\n"
        L += """        FMUL.32 R22, R6, R16
        FMUL.32 R24, R8, R12
        FSUB.32 R22, R22, R24
        FMUL.32 R24, R8, R10
        FMUL.32 R8, R6, R14
        FSUB.32 R24, R24, R8
        FMUL.32 R6, R22, R18
        FADD.32 R4, R4, R6
        FMUL.32 R6, R24, R20
        FADD.32 R4, R4, R6
        CONST R0, #5
        SHL R26, R27, R0
"""
        for n, r in enumerate((4, 5, 22, 23, 24, 25)):
            L += f"        STR R26, R{r}, #{6 * k + n}, @2\n"
    L += """        CONST R0, #0
        LDR R0, R0, #1, @1
        ADD R27, R27, R0
        CONST R0, #1
        SUB R28, R28, R0
        CONST R0, #0
        CMP R28, R0
        BRn LOOP
        RET
"""
    return L


def kernel_f_auto():
    """kernel() for FPRF (F0..F31): the same instructions with the FP values in F registers;
    the area's sign / zero test reads its high half (FCVT kind 2), FP constants are CONST.F (their
    low halves are 0), the planes go out with STR.F. Bit-exact with kernel()."""
    import re
    src = kernel()
    out = []
    lines = src.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        t = ln.strip()
        m = re.match(r"(\w+(?:\.32)?)\s+(.*)", t)
        if not m:
            out.append(ln); i += 1; continue
        op, args = m.group(1).upper(), [a.strip() for a in m.group(2).split(",")]
        ind = ln[:len(ln) - len(ln.lstrip())]
        toF = lambda r: "F" + r[1:] if r.upper().startswith("R") else r
        if op in ("FADD.32", "FSUB.32", "FMUL.32", "FRCP.32"):
            out.append(ind + op + " " + ", ".join(toF(a) for a in args))
            if op == "FSUB.32" and args[0] == "R18" and args[1] == "R18" and args[2] == "R20":
                out.append(ind + "FCVT.32 R19, F18, 2")         # the area's high half
        elif op == "FCVT.32":
            k = int(args[2], 0)
            a0, a1 = (toF(args[0]), args[1]) if k == 0 else (args[0], toF(args[1]))
            out.append(ind + f"FCVT.32 {a0}, {a1}, {k}")
        elif t == "OR R24, R18, R19":
            out.append(ind + "OR R24, R19, R19")              # zero iff the high half is (no subnormals)
        elif op == "CONST" and i + 1 < len(lines) and re.match(r"\s*CONST R%d," % (int(args[0][1:]) + 1), lines[i + 1]) \
                and int(args[0][1:]) in (20, 6) and "#" in args[1]:
            lo_ = int(args[1].lstrip("#"), 0); hi_ = lines[i + 1].split("#")[1].strip()
            assert lo_ == 0, "FP constant with a low half"
            out.append(ind + f"CONST.F F{args[0][1:]}, #{hi_}")
            i += 1
        elif op == "STR" and len(args) == 4 and args[0] == "R26" and args[3] == "@2" and args[1] in ("R4", "R22", "R24"):
            out.append(ind + f"STR.F {args[0]}, {toF(args[1])}, {args[2]}, @2")
        elif op == "STR" and len(args) == 4 and args[0] == "R26" and args[3] == "@2" and args[1] in ("R5", "R23", "R25"):
            pass                                               # high halves: in the STR.F above
        else:
            out.append(ln)
        i += 1
    return "\n".join(out) + "\n"


def kernel_f():
    """The FPRF setup kernel, by hand (bit-exact with kernel()): every load first (triangle list:
    vertex addresses, u / v; vertices: x, y, depth), every record store last, in order (words
    0..29), so each cache line is touched in one stretch: the 64-line data cache no longer evicts a
    record or triangle-list line between its first and its last use. The integer registers that
    kernel() needs for FP values hold the loaded words; the three planes stay in F registers."""
    hi = lambda v: v >> 16
    tl = lambda k: TL0 + 3 + k           # u0 v0 u1 v1 u2 v2 in the triangle list
    L = f"""
        CONST R0, #0
        LDR R28, R0, #0, @1
        MUL R27, %blockIdx, %blockDim
        ADD R27, R27, %threadIdx
    LOOP:
        CONST R0, #9
        MUL R26, R27, R0
        LDR R1, R26, #{TL0}, @1
        LDR R2, R26, #{TL0 + 1}, @1
        LDR R3, R26, #{TL0 + 2}, @1
        LDR R13, R26, #{tl(0)}, @1
        LDR R14, R26, #{tl(1)}, @1
        LDR R15, R26, #{tl(2)}, @1
        LDR R16, R26, #{tl(3)}, @1
        LDR R17, R26, #{tl(4)}, @1
        LDR R18, R26, #{tl(5)}, @1
        LDR R4, R1, #0
        LDR R5, R1, #1
        LDR R10, R1, #2
        LDR R6, R2, #0
        LDR R7, R2, #1
        LDR R11, R2, #2
        LDR R8, R3, #0
        LDR R9, R3, #1
        LDR R12, R3, #2
        SUB R0, R6, R4
        FCVT.32 F10, R0, 0
        SUB R0, R7, R5
        FCVT.32 F12, R0, 0
        SUB R0, R8, R4
        FCVT.32 F14, R0, 0
        SUB R0, R9, R5
        FCVT.32 F16, R0, 0
        FMUL.32 F18, F10, F16
        FMUL.32 F20, F12, F14
        FSUB.32 F18, F18, F20
        FCVT.32 R19, F18, 2
        CONST R0, #15
        SHR R25, R19, R0
        OR R24, R19, R19
        CONST R0, #0
        SUB R0, R0, R24
        OR R24, R24, R0
        CONST R0, #15
        SHR R24, R24, R0
        SUB R0, R8, R6
        MUL R0, R0, R25
        ADD R6, R6, R0
        SUB R8, R8, R0
        SUB R0, R9, R7
        MUL R0, R0, R25
        ADD R7, R7, R0
        SUB R9, R9, R0
        CONST R20, #15
        SUB R0, R5, R7
        SHR R25, R0, R20
        MUL R0, R0, R25
        ADD R22, R7, R0
        SUB R0, R22, R9
        SHR R25, R0, R20
        MUL R0, R0, R25
        ADD R22, R9, R0
        SUB R0, R5, R7
        SHR R25, R0, R20
        MUL R0, R0, R25
        SUB R21, R5, R0
        SUB R0, R21, R9
        SHR R25, R0, R20
        MUL R0, R0, R25
        SUB R21, R21, R0
        CONST R0, #16376
        ADD R22, R22, R0
        ADD R21, R21, R0
        CONST R0, #4
        SHR R22, R22, R0
        SHR R21, R21, R0
        CONST R0, #1024
        SUB R22, R22, R0
        CONST R0, #1023
        SUB R21, R21, R0
        SHR R25, R22, R20
        MUL R25, R25, R22
        SUB R22, R22, R25
        CONST R0, #1
        SHR R22, R22, R0
        SHL R22, R22, R0
        CONST R0, #{H - 1}
        SUB R25, R21, R0
        SHR R23, R25, R20
        MUL R25, R25, R23
        ADD R21, R0, R25
        SUB R0, R21, R22
        SHR R0, R0, R20
        CONST R23, #1
        SUB R23, R23, R24
        OR R0, R0, R23
        CONST R23, #1023
        SUB R23, R23, R22
        MUL R23, R23, R0
        ADD R22, R22, R23
        MUL R23, R21, R0
        SUB R21, R21, R23
        CONST R23, #1
        SHL R23, R27, R23
        STR R23, R22, #0, @3
        STR R23, R21, #1, @3
        FRCP.32 F18, F18
        CONST.F F20, #{hi(F16)}
        FMUL.32 F18, F18, F20
        FMUL.32 F16, F16, F18
        FMUL.32 F12, F12, F18
        FMUL.32 F10, F10, F18
        FMUL.32 F14, F14, F18
        CONST R0, #8
        SUB R25, R0, R4
        FCVT.32 F18, R25, 0
        SUB R25, R0, R5
        FCVT.32 F20, R25, 0
        CONST.F F6, #{hi(F1_16)}
        FMUL.32 F18, F18, F6
        FMUL.32 F20, F20, F6
        CONST R26, #32768
"""
    # the three planes: z into F26 F27 F28, u into F29 F30 F31, v into F4 F22 F24
    def plane(base, a, b, c):
        o = ""
        for n, (dst, src) in enumerate(((a, base[0]), (6, base[1]), (8, base[2]))):
            o += f"        FCVT.32 F{dst}, R{src}, 0\n" if base[3] else f"        ADD R0, R{src}, R26\n        FCVT.32 F{dst}, R0, 0\n"
            if n:
                o += f"        FSUB.32 F{dst}, F{dst}, F{a}\n"
        return o + f"""        FMUL.32 F{b}, F6, F16
        FMUL.32 F{c}, F8, F12
        FSUB.32 F{b}, F{b}, F{c}
        FMUL.32 F{c}, F8, F10
        FMUL.32 F8, F6, F14
        FSUB.32 F{c}, F{c}, F8
        FMUL.32 F6, F{b}, F18
        FADD.32 F{a}, F{a}, F6
        FMUL.32 F6, F{c}, F20
        FADD.32 F{a}, F{a}, F6
"""
    L += plane((10, 11, 12, 0), 26, 27, 28) + plane((13, 15, 17, 1), 29, 30, 31) + plane((14, 16, 18, 1), 4, 22, 24)
    L += """        CONST R0, #5
        SHL R26, R27, R0
        STR.F R26, F26, #0, @2
        STR.F R26, F27, #2, @2
        STR.F R26, F28, #4, @2
        STR.F R26, F29, #6, @2
        STR.F R26, F30, #8, @2
        STR.F R26, F31, #10, @2
        STR.F R26, F4, #12, @2
        STR.F R26, F22, #14, @2
        STR.F R26, F24, #16, @2
        STR R26, R4, #18, @2
        STR R26, R5, #19, @2
        STR R26, R6, #20, @2
        STR R26, R7, #21, @2
        STR R26, R8, #22, @2
        STR R26, R9, #23, @2
        SUB R0, R5, R7
        STR R26, R0, #24, @2
        SUB R0, R6, R4
        STR R26, R0, #25, @2
        SUB R0, R7, R9
        STR R26, R0, #26, @2
        SUB R0, R8, R6
        STR R26, R0, #27, @2
        SUB R0, R9, R5
        STR R26, R0, #28, @2
        SUB R0, R4, R8
        STR R26, R0, #29, @2
        CONST R0, #0
        LDR R0, R0, #1, @1
        ADD R27, R27, R0
        CONST R0, #1
        SUB R28, R28, R0
        CONST R0, #0
        CMP R28, R0
        BRn LOOP
        RET
"""
    return L


def model_tri(xs, ys, ds, us, vs):
    """bit-exact model of one kernel iteration: (record words {k: 32-bit}, y word, draw dict or None)"""
    x0, x1, x2 = xs; y0, y1, y2 = ys
    fdx1 = i2f(x1 - x0); fdy1 = i2f(y1 - y0); fdx2 = i2f(x2 - x0); fdy2 = i2f(y2 - y0)
    area = fsub(fmul(fdx1, fdy2), fmul(fdy1, fdx2))
    neg = area >> 31
    nz = 1 if area & 0xFFFFFFFF else 0
    ex, ey = [x0, x1, x2], [y0, y1, y2]
    if neg:
        ex[1], ex[2] = ex[2], ex[1]; ey[1], ey[2] = ey[2], ey[1]
    rec = {}
    for i in range(3):
        rec[9 + i] = u16(ex[i]) | (u16(ey[i]) << 16)
        j = (i + 1) % 3
        rec[12 + i] = u16(ey[i] - ey[j]) | (u16(ex[j] - ex[i]) << 16)
    mn, mx = min(ey), max(ey)
    by0 = max(0, ((mn + 16376) >> 4) - 1024) & ~1
    by1 = min(H - 1, ((mx + 16376) >> 4) - 1023)
    cull = (not nz) or by0 > by1
    yw = 0x3FF if cull else (by0 | (by1 << 16))
    r16 = fmul(frcp(area), F16)
    p1, p2, p3, p4 = fmul(fdy2, r16), fmul(fdy1, r16), fmul(fdx1, r16), fmul(fdx2, r16)
    ox = fmul(i2f(8 - x0), F1_16); oy = fmul(i2f(8 - y0), F1_16)
    planes = []
    for k, a in enumerate((ds, us, vs)):
        av = [(v + 0x8000) & 0xFFFF for v in a] if k == 0 else [u16(v) for v in a]
        a0 = i2f(av[0]); da1 = fsub(i2f(av[1]), a0); da2 = fsub(i2f(av[2]), a0)
        dadx = fsub(fmul(da1, p1), fmul(da2, p2))
        dady = fsub(fmul(da2, p3), fmul(da1, p4))
        org = fadd(fadd(a0, fmul(dadx, ox)), fmul(dady, oy))
        planes.append((org, dadx, dady))
        rec[3 * k], rec[1 + 3 * k], rec[2 + 3 * k] = org, dadx, dady
    draw = None
    if not cull:
        # what the hardware draws: box and edges as band_ctl computes them (= host setup())
        bx0 = max(0, (min(ex) - 8) // 16) & ~1
        bx1 = min(W - 1, (max(ex) - 8) // 16 + 1)
        if bx0 <= bx1:
            cx, cy = bx0 * 16 + 8, by0 * 16 + 8
            edges = []
            for i in range(3):
                j = (i + 1) % 3
                A, B = ey[i] - ey[j], ex[j] - ex[i]
                tl = A > 0 or (A == 0 and B > 0)
                edges.append((A * (cx - ex[i]) + B * (cy - ey[i]) - (0 if tl else 1), A * 16, B * 16))
            draw = dict(box=(bx0, bx1, by0, by1), edges=edges, gplanes=planes)
    return rec, yw, draw


def build_scene(env):
    """-> vertices (x, y in 12.4, depth), triangle list (vertex ids, u, v per corner in 8.8),
    texture (texels, log2 size)"""
    RR.BAND = 1; RR.GEN = 1; RR.EW = 28
    scene = env.get("SCENE", "many")
    if scene == "mmd":
        RR.W, RR.H = W, H
        return build_mmd(env)
    RR.W, RR.H = 128, 96                       # scenes are made for 128 x 96 (as run_raster.py)
    tris = RR.SCENES[scene]()
    RR.W, RR.H = W, H
    if scene in RR.W_SCENES:
        wmin = min(p[2] for t in tris for p in t); wmax = max(p[2] for t in tris for p in t)
        tris = [tuple((x, y, 0.05 + 0.9 * (wz - wmin) / (wmax - wmin), u, v) for (x, y, wz, u, v) in t) for t in tris]
    tris = [tuple((p[0] * 2.5, p[1] * 2.5) + tuple(p[2:]) for p in t) for t in tris]
    verts, tl = [], []
    for t in tris:
        idx = []
        for (x, y, z, u, v) in t:
            idx.append(len(verts))
            verts.append((RR.snap(x), RR.snap(y), min(65535, max(0, int(round(z * 65535))))))
        tl.append((idx, [int(round(p[3] * 256)) for p in t], [int(round(p[4] * 256)) for p in t]))
    return verts, tl, RR.make_texture(), 6


def build_mmd(env):
    """model1052 (mmd-idf): every vertex through run_vtx.py's bit-exact vertex kernel model
    (one matrix: the camera of run_vtx.py, no bones), faces as they are, one 128 x 128
    texture (mmd_tex0 halved) for all of them (u, v in 8.8 must stay under 128 texels)"""
    import re
    import run_vtx as V
    txt = open(V.MODEL_H).read()
    def arr(name):
        i = txt.index(name + "[]")
        return txt[i:txt.index("};", i)]
    pts = [tuple(float(x.rstrip("f")) for x in t) for t in
           re.findall(r"\{([-0-9.e]+f?),([-0-9.e]+f?),([-0-9.e]+f?)\}", arr("pointvec"))]
    uvs = [tuple(float(x.rstrip("f")) for x in t) for t in re.findall(r"\{([-0-9.e]+f?),([-0-9.e]+f?)\}", arr("point_uv"))]
    faces = [tuple(int(x) for x in t) for t in re.findall(r"\{(\d+),(\d+),(\d+)\}", arr("polyvec"))]
    import math
    f = 1 / math.tan(math.radians(30) / 2)
    near, far = 1.0, 100.0
    Pm = [[f / 2 * H / W, 0, 0, 0], [0, -f / 2, 0, 0],
          [0, 0, far / (far - near), -near * far / (far - near)], [0, 0, 1, 0]]
    Vm = [[1, 0, 0, 0], [0, 1, 0, -10], [0, 0, 1, 30], [0, 0, 0, 1]]
    S = [[16 * W, 0, 0, 0], [0, 16 * H, 0, 0], [0, 0, 16384, 0], [0, 0, 0, 1]]
    M = V.matmul(S, V.matmul(Pm, Vm))
    m = [V.f18(M[r][c]) for c in range(4) for r in range(4)]
    offs = [V.f18(8 * W), V.f18(8 * H), V.f18(16384)]
    verts = []
    for (px, py, pz) in pts:
        acc, rw = V.model_vertex(V.f18(px), V.f18(py), V.f18(pz), m)
        o = [V.f2i(V.fadd(V.fmul(acc[k], rw), offs[k])) for k in range(3)]
        verts.append((o[0], o[1], o[2]))
    tl = []
    for (a, b, c) in faces:
        us = [min(32767, int(round(uvs[i][0] * 128 * 256))) for i in (a, b, c)]
        vs = [min(32767, int(round(uvs[i][1] * 128 * 256))) for i in (a, b, c)]
        tl.append(([a, b, c], us, vs))
    i = txt.index("mmd_tex0[65536] = {")
    t256 = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", txt[i + 19:txt.index("};", i)])][:65536]
    tex = [t256[(2 * y) * 256 + 2 * x] for y in range(128) for x in range(128)]
    print(f"MMD vertices={len(verts)} faces={len(faces)}")
    return verts, tl, tex, 7


def main():
    env = os.environ
    thr = int(env.get("THREADS", "128"))
    verts, tl, tex, tlog = build_scene(env)
    n = len(tl)
    nl = -(-n // CHUNK)
    mem = [0] * (VBASE + 3 * len(verts) + 8)
    for v, (x, y, d) in enumerate(verts):
        mem[VBASE + 3 * v: VBASE + 3 * v + 3] = [u16(x), u16(y), d & 0xFFFF]
    blk = TL0 + 9 * CHUNK
    assert blk % 16 == 0
    mem1 = []
    recs, ytab, draws = [], [], []
    iters_all = []
    for L in range(nl):
        nL = min(CHUNK, n - L * CHUNK)
        iters = -(-nL // thr)
        iters_all.append(iters)
        assert iters * thr <= CHUNK or L == nl - 1
        b = [0] * blk
        b[0], b[1] = iters, thr
        for j in range(iters * thr):
            gid = L * CHUNK + j
            idx, us, vs = tl[gid] if j < nL else ([0, 0, 0], [0] * 3, [0] * 3)
            if TL0 + 9 * j + 9 <= blk:
                b[TL0 + 9 * j: TL0 + 9 * j + 9] = [VBASE + 3 * i for i in idx] + [u16(w) for p in zip(us, vs) for w in p]
            if j < nL:
                xs = [s16(verts[i][0]) for i in idx]; ys = [s16(verts[i][1]) for i in idx]
                ds = [verts[i][2] & 0xFFFF for i in idx]
                rec, yw, draw = model_tri(xs, ys, ds, us, vs)
                recs.append(rec); ytab.append(yw)
                if draw:
                    draws.append(draw)
        mem1 += b
    out = env.get("OUT", os.path.join(ROOT, "syn", "build", "host_setup"))
    os.makedirs(out, exist_ok=True)
    src = kernel_f() if env.get("FPRF") == "1" else kernel()
    open(os.path.join(out, "kset.s"), "w").write(src)
    import sbann
    words = sbann.for_env(asm.assemble(src), env)
    print(f"SETUP tris={n} drawn={len(draws)} threads={thr} launches={nl} iters={iters_all} KERNEL {len(words)} instructions")
    assert len(words) <= 1024
    with open(os.path.join(out, "kprog.hex"), "w") as fh:
        fh.write("".join(f"{w:08x}\n" for w in words))
    for name, mm in (("din.hex", mem), ("din1.hex", mem1)):
        if len(mm) % 2:
            mm.append(0)
        with open(os.path.join(out, name), "w") as fh:
            fh.write("".join(f"{mm[2 * i] | (mm[2 * i + 1] << 16):08x}\n" for i in range(len(mm) // 2)))
    # the render: shader, texture, bases, the count from the kernel, render
    RR.gen_shaders()
    shader = env.get("SHADER", "gtex")
    prog, labels = asm.assemble(RR.SHADERS[shader], want_labels=True)
    prog = sbann.for_env(prog, env)
    with open(os.path.join(out, "prog.hex"), "w") as f:
        f.write("".join(f"{w:08x}\n" for w in prog))
    clear = RR.rgb565(16, 16, 24)
    base = 0x180000
    cmds = [f"00 {1 | (3 << 1):x}", f"1a {base:x}", f"1b {(tlog << 4) | tlog:x}", f"15 {base:x}"]
    cmds += [f"16 {w:x}" for w in RR.tile_order(tex, tlog, tlog, int(env.get("TCTS", "3")))]
    cmds += [f"18 {labels.get('main', 0):x}"]
    cmds += [f"1c 0", f"1d {RBASE:x}", "1e c0000", f"1f {ABASE:x}", f"17 {clear:x}", "i", "c 0"]
    cmds += ["01 4", "i", f"01 {(n << 16) | 0x10:x}", "c 100", "01 8", "i", "c 1"]
    with open(os.path.join(out, "cmds.txt"), "w") as f:
        f.write("\n".join(cmds) + "\n")
    if env.get("NOSIM"):
        return 0
    konly = int(env.get("KONLY", "0"))
    xp = (f"-P tb.KTHR={thr} -P tb.KREC={RBASE} -P tb.KRECN={n} -P tb.KY={ABASE} -P tb.KONLY={konly} "
          f"-P tb.KL={nl} -P tb.KBLK={blk // 2} -P tb.KCH={CHUNK}")
    r = subprocess.run([os.path.join(HERE, "sim.sh"), out, out], env=dict(env, TEST="3", ATTR="0", XP=xp),
                       capture_output=True, text=True)
    print(r.stdout.strip()); print(r.stderr.strip()[-2000:])
    # records and y table as the kernel wrote them
    got = [l.split() for l in open(os.path.join(out, "drec.txt")).read().splitlines()]
    bad = 0
    for j in range(n):
        g = {int(t.split(":")[0]): int(t.split(":")[1], 16) for t in got[j] if t[0] != "y"}
        gy = int([t for t in got[j] if t[0] == "y"][0].split(":")[1], 16)
        for k, w in recs[j].items():
            if g[k] != w:
                bad += 1
                if bad <= 8:
                    print(f"  tri {j} word {k}: got {g[k]:08x} want {w:08x}")
        if gy != ytab[j]:
            bad += 1
            if bad <= 8:
                print(f"  tri {j} y: got {gy:08x} want {ytab[j]:08x}")
    print(f"CHECK records={n} word_mismatches={bad}")
    if konly:
        return 1 if bad else 0
    fb = [int(l, 16) for l in open(os.path.join(out, "fb.hex")).read().split()]
    RR.TEXLW = RR.TEXLH = tlog
    ref = RR.model(draws, tex, shader, clear)
    badp = sum(1 for a, b in zip(fb, ref) if a != b)
    print(f"CHECK pixels={len(fb)} drawn={sum(1 for a in fb if a != clear)} mismatches={badp}")
    try:
        from PIL import Image
        for nm, px in (("gpu.png", fb), ("model.png", ref)):
            im = Image.new("RGB", (W, H))
            im.putdata([(((c >> 11) & 31) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31) for c in px])
            im.resize((W * 2, H * 2), Image.NEAREST).save(os.path.join(out, nm))
    except ImportError:
        pass
    return 1 if (bad or badp) else 0


if __name__ == "__main__":
    sys.exit(main())
