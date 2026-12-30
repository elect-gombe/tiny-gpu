#!/usr/bin/env python3
"""Triangle setup on the GPU (band_host_system over SPI) against a bit-exact model, then the
band render of the records it wrote.

One thread per triangle. The kernel reads the triangle's three vertices (screen x, y in 12.4,
16-bit depth) and its corner texture coordinates (8.8), and writes straight to SDRAM what the
host used to send over SPI as 21 register writes:
  record (raster ATTR = 0, band_ctl.sv vertex-form edges), 16 words at RBASE + id * 16:
    words 0..8   z, u, v planes (the value at the first vertex, d/dx, d/dy for 1/16 pixel) in FP32-18 for the shader, which gets
                 its pixels' centres relative to that vertex in F0, F1 (raster.sv FPIN): only gtexq and gtexi draw these records
    words 9..11  {y, x} of the three vertices, in the triangle's own order
    word 12      {bit 31: the area's sign, least vertex depth - 32768}; words 13..15 are not used
    (band_ctl computes the x box and the edges itself)
  y table word {max y - 8, min y} at ABASE + id, 12.4 (its rows of pixel centres: ceil((min - 8) / 16) .. floor((max - 8) / 16),
    none: never drawn); the low 4 bits of the first are a depth class (0 the nearest):
    band_ctl draws the nearest of the triangles waiting in its queue first.
Then the host sets the count (CMD bit 4) and renders.

Data (16-bit words; LDR / STR rs, #k, @r: region r, offset k):
  region 0 (base):  3 v: x, y, depth of vertex v (the vertex kernel's output layout)
  region 1 (base1): 0 iters, 1 thread count; 16 + 9 j: word addresses of the 3 vertices (3 v),
                    u0 v0 u1 v1 u2 v2
  512 triangles a launch (CHUNK); the host moves base1 / base2 / base3 per launch.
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
import sbann
import sched
import run_raster as RR

W, H = 320, 240
RBASE, ABASE = 0x40000, 0xE0000
DBASE, DBASE1 = 0x0A0008, 0x0B0000
VBASE = 0
TL0 = 16
# triangles a launch. A block does CHUNK / 128 iterations of 4 triangles, and the warps' blocks must stay
# within dmem_sd's 128 slots, or a load waits for a slot that only a blocked warp can free (docs/speed.md 21)
PAIRS = int(os.environ.get("PAIRS", "0"))     # 1: kernel_p, two triangles a record
LIT = int(os.environ.get("LIT", "1" if os.environ.get("SHADER") == "gtoon" or os.environ.get("X138") else "0"))       # PAIRS: 1: a fourth plane, the light at the vertices (word 3 of a vertex)
CHUNK = int(os.environ.get("CHUNK", "256" if PAIRS else "512"))       # (pairs take two slots each)
LBLK = 1 << 14        # SDRAM words between launches' triangle-list blocks (dmem_sd's DMA needs base1, base2 on 2^14)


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
    """the setup kernel for register pairs (no FPRF); the reference of sim/quick"""
    lo = lambda v: v & 0xFFFF
    hi = lambda v: v >> 16
    L = """
        CONST R0, #0
        LDR R28, R0, #0, @1
        MUL R27, %blockIdx, %blockDim
        ADD R27, R27, %threadIdx
    LOOP:
        CONST R0, #16
        MUL R26, R27, R0
        LDR R1, R26, #28, @1
        LDR R2, R26, #29, @1
        LDR R3, R26, #30, @1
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
        CONST R0, #5
        SHL R23, R27, R0
        STR R23, R4, #18, @2
        STR R23, R5, #19, @2
        STR R23, R6, #20, @2
        STR R23, R7, #21, @2
        STR R23, R8, #22, @2
        STR R23, R9, #23, @2
        LDR R0, R1, #2
        LDR R6, R2, #2
        MIN R0, R0, R6
        LDR R6, R3, #2
        MIN R0, R0, R6
        STR R23, R0, #24, @2
        CONST R6, #0
        LDR R20, R6, #4, @1
        SUB R20, R0, R20
        LDR R6, R6, #5, @1
        SHL R20, R20, R6
        CONST R6, #12
        SHR R20, R20, R6
        MIN R22, R5, R7
        MIN R22, R22, R9
        MAX R21, R5, R7
        MAX R21, R21, R9
        CONST R0, #8
        SUB R21, R21, R0
        CONST R0, #65520
        AND R21, R21, R0
        OR R21, R21, R20
        CONST R0, #1
        OR R6, R19, R0
        STR R23, R6, #25, @2
        SHL R7, R27, R0
        STR R7, R22, #0, @3
        STR R7, R21, #1, @3
        FRCP.32 R18, R18
        FMUL.32 R16, R16, R18
        FMUL.32 R12, R12, R18
        FMUL.32 R10, R10, R18
        FMUL.32 R14, R14, R18
    """.replace("{F16L}", str(lo(F16))).replace("{F16H}", str(hi(F16))) \
       .replace("{FIL}", str(lo(F1_16))).replace("{FIH}", str(hi(F1_16)))
    # the three planes: z from the vertices' depth (int16), u, v (first value, differences) from the
    # triangle list; record words 3 k .. (data 6 k ..)
    for k in range(3):
        if k == 0:
            for i, (dst, ra) in enumerate(((4, 1), (6, 2), (8, 3))):
                L += f"        LDR R0, R{ra}, #2\n        FCVT.32 R{dst}, R0, 0\n"
                if i:
                    L += f"        FSUB.32 R{dst}, R{dst}, R4\n"
        else:
            L += "        CONST R0, #16\n        MUL R26, R27, R0\n"
            for i, dst in enumerate((4, 6, 8)):
                for h in range(2):
                    L += f"        LDR R{dst + h}, R26, #{TL0 + 6 * (k - 1) + 2 * i + h}, @1\n"
        L += """        FMUL.32 R22, R6, R16
        FMUL.32 R24, R8, R12
        FSUB.32 R22, R22, R24
        FMUL.32 R24, R8, R10
        FMUL.32 R8, R6, R14
        FSUB.32 R24, R24, R8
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


def kernel_f(ybit=0, hdr="#{}, @1", hb=0):
    """The FPRF setup kernel, by hand (bit-exact with kernel()), for dmem_sd's shared memory
    (region 2, SM = 1): block b takes triangles 4 (b iters + it) + threadIdx (header words 2, 3:
    4 iters, 4), so the blocks in flight work on nearby triangles; triangle j's slot is
    (j % 256) * 32 (bit 12: j bit 7, see dmem_sd): words 0..14 hold its triangle-list entry (filled by the DMA), the
    record goes into words 0..23, 24 (the least depth of the three, for the raster unit's early Z) and 25 (odd: done,
    the DMA writes it out; bit 15: the sign of the area). Every load first (slot, vertices: x, y, depth), every
    record store last; the planes stay in F registers. Constants of the loop: R20 1, R21 0, R22 4, R23 255,
    R13 / R14 / R15 depth class: base, shift, 12; R24 5, R25 8, F30 16, F31 1/16.
    ybit = 0x4000: the y table at region 3 word 0x8000 (dmem_sd: stores without a fill); hdr: where the header is."""
    hi = lambda v: v >> 16
    L = f"""
        CONST R21, #0
        CONST R2, #{hb}
        LDR R28, R2, {hdr.format(0)}
        LDR R1, R2, {hdr.format(2)}
        LDR R22, R2, {hdr.format(3)}
        LDR R13, R2, {hdr.format(4)}
        LDR R14, R2, {hdr.format(5)}
        CONST R15, #12
        CONST R20, #1
        CONST R23, #255
        CONST R24, #5
        CONST R25, #8
        MUL R27, %blockIdx, R1
        ADD R27, R27, %threadIdx
        {'CONST R0, #%d' % ybit if ybit else ''}
        {'ADD R27, R27, R0' if ybit else ''}
    LOOP:
        AND R26, R27, R23
        SHL R26, R26, R24
        LDR R1, R26, #12, @2
        LDR R2, R26, #13, @2
        LDR R3, R26, #14, @2
        LDR.F F21, R26, #0, @2
        LDR.F F22, R26, #2, @2
        LDR.F F23, R26, #4, @2
        LDR.F F24, R26, #6, @2
        LDR.F F25, R26, #8, @2
        LDR.F F26, R26, #10, @2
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
        OR R19, R19, R20
        MIN R17, R5, R7
        MIN R17, R17, R9
        MAX R18, R5, R7
        MAX R18, R18, R9
        SHL R16, R27, R20
        STR R16, R17, #0, @3
        SUB R18, R18, R25
        CONST R0, #65520
        AND R18, R18, R0
        MIN R2, R10, R11
        MIN R2, R2, R12
        SUB R17, R2, R13
        SHL R17, R17, R14
        SHR R17, R17, R15
        OR R18, R18, R17
        STR R16, R18, #1, @3
        FRCP.32 F18, F18
        FMUL.32 F16, F16, F18
        FMUL.32 F12, F12, F18
        FMUL.32 F10, F10, F18
        FMUL.32 F14, F14, F18
        FCVT.32 F0, R10, 0
        FCVT.32 F1, R11, 0
        FSUB.32 F1, F1, F0
        FCVT.32 F2, R12, 0
        FSUB.32 F2, F2, F0
"""
    # the three planes (a0, d1, d2) -> a0, dx, dy: z F0 F3 F4, u F21 F5 F6, v F24 F7 F8
    for (a, p, q, b, c) in ((0, 1, 2, 3, 4), (21, 22, 23, 5, 6), (24, 25, 26, 7, 8)):
        L += f"""        FMUL.32 F{b}, F{p}, F16
        FMUL.32 F{c}, F{q}, F12
        FSUB.32 F{b}, F{b}, F{c}
        FMUL.32 F{c}, F{q}, F10
        FMUL.32 F{q}, F{p}, F14
        FSUB.32 F{c}, F{c}, F{q}
"""
    for k, r in enumerate((0, 3, 4, 21, 5, 6, 24, 7, 8)):
        L += f"        STR.F R26, F{r}, #{2 * k}, @2\n"
    L += """        STR R26, R2, #24, @2
        STR R26, R4, #18, @2
        STR R26, R5, #19, @2
        STR R26, R6, #20, @2
        STR R26, R7, #21, @2
        STR R26, R8, #22, @2
        STR R26, R9, #23, @2
        STR R26, R19, #25, @2
        ADD R27, R27, R22
        SUB R28, R28, R20
        CMP R28, R21
        BRn LOOP
        RET
"""
    return L


def kernel_p(ybit=0, hdr="#{}, @1", hb=0, cull=None, flat=False, part=None, ext=None, kind=0):
    """The setup kernel for pairs of triangles that share an edge: (v0, v1, v2) and (v0, v2, v3). One thread a pair, two of
    dmem_sd's slots (2 p, 2 p + 1), one record of 23 SDRAM words (stride 32), one y table word. Block b takes pairs
    4 (b iters + it) + threadIdx.
    In: slot 2 p: u0, u1 - u0, u2 - u0, the same of v (FP32), the 4 vertices' addresses; slot 2 p + 1: u3 - u0, v3 - v0.
    Record: 0..8 z, u, v at v0 with d/dx, d/dy of the first triangle; 9..11 {y, x} of v0 .. v2;
    12 {bit 31, 30: the areas' signs, bit 16: done, least depth of the four - 32768}; 13 {y, x} of v3;
    14..22 like 0..8 for the second triangle. No second triangle: v3 = v0.
    LIT = 1: 0 .. 11, 17 .. 27 and 29 the planes of z, u, v and the vertices' word 3; 13 .. 16 v0 .. v3 (28: the slot's flag).
    cull = 0 or 1: triangles whose area has this sign are not drawn (v1 = v0, or v3 = v0; both: no lines in the y table).
    flat: one texel and no light for the whole triangle: only the depth has a plane.
    kind (flat): the record is a shorter one (band_ctl.sv, SREC = 2 or 3; SHORT here): 1: 24 words, without the light, 2 or 3: 8 words, only the depth;
        -1: a test: 32 words, but some pairs say that they are of kind 1, of which these are records too (no light, no change of the texel's place).
    part: which vertex of kernel_f's union: "outline" (moved by word 4, OUT_AWAY further back) or "shadow" (words 5 .. 7) or "light" (8 .. 10, x and y / 16).
    ext (LIT): three planes more, of the vertices' words 8 .. 10 (a texel of the map in 8.8, the depth from the light less ext, an FP32 word): each pair has two
    numbers, 2 j as above and 2 j + 1 for these: 0 .. 8 the first triangle's, 13 .. 21 the second one's, and a y table word without lines. Its list entry has the
    addresses again, the last one in the second half."""
    L = f"""
        CONST R21, #0
        CONST R2, #{hb}
        LDR R28, R2, {hdr.format(0)}
        LDR R1, R2, {hdr.format(2)}
        LDR R22, R2, {hdr.format(3)}
        LDR R13, R2, {hdr.format(4)}
        LDR R14, R2, {hdr.format(5)}
        CONST R15, #12
        CONST R20, #1
        CONST R23, #{(1 << int(os.environ.get('SLW', '9'))) - 1 if os.environ.get('X138') else 127}
        CONST R24, #6
        CONST R25, #8
        MUL R27, %blockIdx, R1
        ADD R27, R27, %threadIdx
        {'SHL R27, R27, R20' if ext is not None else ''}
        {'CONST R0, #%d' % ybit if ybit else ''}
        {'ADD R27, R27, R0' if ybit else ''}
    LOOP:
        AND R26, R27, R23
        SHL R26, R26, R24
        LDR R1, R26, #12, @2
        LDR R2, R26, #13, @2
        LDR R3, R26, #14, @2
        LDR R4, R26, #15, @2
        LDR.F F21, R26, #0, @2
        LDR.F F22, R26, #2, @2
        LDR.F F23, R26, #4, @2
        LDR.F F24, R26, #6, @2
        LDR.F F25, R26, #8, @2
        LDR.F F26, R26, #10, @2
        LDR.F F27, R26, #32, @2
        LDR.F F28, R26, #34, @2
""" + ("".join(f"        LDR R{16 + i}, R{1 + i}, #3\n" for i in range(4)) + "".join(f"        FCVT.32 F{f}, R{16 + i}, 0\n" for i, f in enumerate((15, 29, 30, 31))) if LIT and not flat else "") + """        LDR R5, R1, #0
        LDR R6, R1, #1
        LDR R16, R1, #2
        LDR R7, R2, #0
        LDR R8, R2, #1
        LDR R17, R2, #2
        LDR R9, R3, #0
        LDR R10, R3, #1
        LDR R18, R3, #2
        LDR R11, R4, #0
        LDR R12, R4, #1
        LDR R19, R4, #2
"""
    for (f, a, b) in ((10, 7, 5), (12, 8, 6), (14, 9, 5), (16, 10, 6), (17, 11, 5), (18, 12, 6)):      # dx1 dy1 dx2 dy2 dx3 dy3
        L += f"        SUB R0, R{a}, R{b}\n        FCVT.32 F{f}, R0, 0\n"
    L += """        FMUL.32 F20, F10, F16
        FMUL.32 F4, F12, F14
        FSUB.32 F20, F20, F4
        FMUL.32 F19, F14, F18
        FMUL.32 F5, F16, F17
        FSUB.32 F19, F19, F5
        FCVT.32 R1, F20, 2
        FRCP.32 F20, F20
        FCVT.32 R2, F19, 2
        FRCP.32 F19, F19
        MIN R3, R6, R8
        MIN R3, R3, R10
        MIN R3, R3, R12
        SHL R0, R27, R20
        STR R0, R3, #0, @3
        MAX R4, R6, R8
        MAX R4, R4, R10
        MAX R4, R4, R12
        SUB R4, R4, R25
        CONST R3, #65520
        AND R4, R4, R3
        FCVT.32 F0, R16, 0
        FCVT.32 F1, R17, 0
        FCVT.32 F2, R18, 0
        FCVT.32 F3, R19, 0
        MIN R16, R16, R17
        MIN R16, R16, R18
        MIN R16, R16, R19
        SUB R17, R16, R13
        SHL R17, R17, R14
        SHR R17, R17, R15
        OR R4, R4, R17
""" + ("" if cull is None else f"""        CONST R19, #15
        SHR R18, R1, R19
        SHR R17, R2, R19
        SUB R18, {"R18, R20" if cull else "R21, R18"}
        SUB R17, {"R17, R20" if cull else "R21, R17"}
        OR R19, R17, R18
        AND R4, R4, R19
""" + "".join(f"        SUB R{r}, R{r}, R{o}\n        AND R{r}, R{r}, R{m}\n        ADD R{r}, R{r}, R{o}\n" for r, o, m in ((7, 5, 18), (8, 6, 18), (11, 5, 17), (12, 6, 17)))) + """        STR R0, R4, #1, @3
        CONST R3, #32768
        AND R1, R1, R3
        AND R2, R2, R3
        SHR R2, R2, R20
        OR R1, R1, R2
        OR R1, R1, R20
""" + (f"        CONST R3, #{kind << 2}\n        OR R1, R1, R3\n" if kind > 0 else "        CONST R3, #13\n        AND R3, R27, R3\n        SUB R3, R3, R20\n        CONST R17, #15\n        SHR R3, R3, R17\n        SUB R3, R20, R3\n        SHL R3, R3, R24\n        CONST R17, #4\n        SHR R3, R3, R17\n        OR R1, R1, R3\n" if kind < 0 else "") + """        FSUB.32 F1, F1, F0
        FSUB.32 F2, F2, F0
        FSUB.32 F3, F3, F0
        FMUL.32 F11, F16, F19
        FMUL.32 F13, F14, F19
        FMUL.32 F18, F18, F19
        FMUL.32 F17, F17, F19
        FMUL.32 F16, F16, F20
        FMUL.32 F12, F12, F20
        FMUL.32 F10, F10, F20
        FMUL.32 F14, F14, F20
"""
    # per attribute (a0, d1, d2, d3): first triangle d1, d2 with (dy2, dy1, dx1, dx2) / area, second d2, d3 with (dy3, dy2, dx2, dx3) / area
    if LIT and not flat:
        L += "".join(f"        FSUB.32 F{f}, F{f}, F15\n" for f in (29, 30, 31))
    if flat:
        for f, o in ((22, 2), (23, 4), (25, 8), (26, 10), (27, 32), (28, 34)):
            L = L.replace(f"        LDR.F F{f}, R26, #{o}, @2\n", "")
    if part == "shadow":
        for i in range(4):
            for k, r in enumerate((5 + 2 * i, 6 + 2 * i, 16 + i)):
                L = L.replace(f"LDR R{r}, R{1 + i}, #{k}\n", f"LDR R{r}, R{1 + i}, #{5 + k}\n")
    if part == "light":
        for i in range(4):
            for k, r in enumerate((5 + 2 * i, 6 + 2 * i, 16 + i)):
                L = L.replace(f"LDR R{r}, R{1 + i}, #{k}\n", f"LDR R{r}, R{1 + i}, #{8 + k}\n")
        a = "        LDR R19, R4, #10\n"
        L = L.replace(a, a + "        CONST R0, #4\n" + "".join(f"        SHR R{r}, R{r}, R0\n" for r in range(5, 13)))
    if part == "outline":
        a = "        LDR R19, R4, #2\n"
        L = L.replace(a, a + "        CONST R0, #255\n        CONST R21, #128\n" + "".join(f"        LDR R{i}, R{i}, #4\n" for i in (1, 2, 3, 4)) +
            "".join(f"        AND R15, R{i}, R0\n        SHR R{i}, R{i}, R25\n        ADD R{x}, R{x}, R15\n        SUB R{x}, R{x}, R21\n"
                    f"        ADD R{x + 1}, R{x + 1}, R{i}\n        SUB R{x + 1}, R{x + 1}, R21\n" for i, x in ((1, 5), (2, 7), (3, 9), (4, 11))) + "        CONST R21, #0\n        CONST R15, #12\n")
        L = L.replace("        SUB R17, R16, R13\n", f"        CONST R17, #{OUT_AWAY}\n        ADD R16, R16, R17\n        SUB R17, R16, R13\n")
        L += f"        CONST R17, #{OUT_AWAY}\n        FCVT.32 F4, R17, 0\n        FADD.32 F0, F0, F4\n"
    at = ((0, 1, 2, 3, 0, 30), (21, 22, 23, 27, 6, 36), (24, 25, 26, 28, 12, 42))
    if LIT:
        at = tuple((*x[:4], 6 * k, 36 + 6 * k) for k, x in enumerate(at + ((15, 29, 30, 31),)))
    if flat:
        L += "        FCVT.32 F15, R21, 0\n"
    corner = (26, 28, 30, 32)
    if kind >= 2:                         # words 8 .. 15; the slopes' upper halves: STR.F at an odd address stores only that, at the one before
        at, corner = (), (22, 28, 30, 26)
        L = L.replace("        LDR.F F21, R26, #0, @2\n", "").replace("        LDR.F F24, R26, #6, @2\n", "") + "        STR.F R26, F0, #16, @2\n"
        for (m, n, py1, py2, px1, px2, off) in ((1, 2, 16, 12, 10, 14, 18), (2, 3, 18, 11, 13, 17, 20)):
            L += f"        FMUL.32 F4, F{m}, F{py1}\n        FMUL.32 F5, F{n}, F{py2}\n        FSUB.32 F6, F4, F5\n        FMUL.32 F7, F{n}, F{px1}\n        FMUL.32 F8, F{m}, F{px2}\n        FSUB.32 F9, F7, F8\n        STR.F R26, F6, #{off}, @2\n        STR.F R26, F9, #{off + 1}, @2\n"
    for k, (a, p, q, s, o1, o2) in enumerate(at):
        if kind == 1 and k == 3:
            continue
        L += f"        STR.F R26, F{a}, #{o1}, @2\n        STR.F R26, F{a}, #{o2 - 2}, @2\n"
        if flat and k:
            L += "".join(f"        STR.F R26, F15, #{58 if o == 56 else o}, @2\n" for o in (o1 + 2, o1 + 4, *((18, 20) if kind == 1 and k == 2 else (o2, o2 + 2))))
            continue
        for (m, n, py1, py2, px1, px2, off) in ((p, q, 16, 12, 10, 14, o1 + 2), (q, s, 18, 11, 13, 17, o2)):
            L += f"""        FMUL.32 F4, F{m}, F{py1}
        FMUL.32 F5, F{n}, F{py2}
        FSUB.32 F6, F4, F5
        FMUL.32 F7, F{n}, F{px1}
        FMUL.32 F8, F{m}, F{px2}
        FSUB.32 F9, F7, F8
        STR.F R26, F6, #{off}, @2
        STR.F R26, F9, #{58 if off == 54 else off + 2}, @2
"""
    for i, r in enumerate((5, 6, 7, 8, 9, 10)):
        L += f"        STR R26, R{r}, #{corner[i // 2] + i % 2 if LIT else 18 + i}, @2\n"
    L += f"""        STR R26, R11, #{corner[3] if LIT else 26}, @2
        STR R26, R12, #{corner[3] + 1 if LIT else 27}, @2
""" + """        STR R26, R16, #24, @2
        STR R26, R20, #57, @2
        STR R26, R1, #25, @2
"""
    if ext is not None:
        L += """        CONST R1, #32767
        STR R0, R1, #2, @3
        CONST R1, #32768
        STR R0, R1, #3, @3
        CONST R1, #64
        ADD R26, R26, R1
        LDR R1, R26, #12, @2
        LDR R2, R26, #13, @2
        LDR R3, R26, #14, @2
        LDR R4, R26, #32, @2
""".replace("STR R0", "STR R19") .replace("        CONST R1, #32767\n", "        SHL R19, R27, R20\n        CONST R1, #32767\n")
        for k in range(3):
            L += "".join(f"        LDR R{5 + i}, R{1 + i}, #{8 + k}\n" for i in range(4)) + "".join(f"        FCVT.32 F{i}, R{5 + i}, 0\n" for i in range(4))
            L += "".join(f"        FSUB.32 F{i}, F{i}, F0\n" for i in (1, 2, 3))
            if k == 2:
                L += f"        CONST.F F4, #{ext >> 16}\n        FSUB.32 F0, F0, F4\n"
            L += f"        STR.F R26, F0, #{6 * k}, @2\n        STR.F R26, F0, #{26 + 6 * k}, @2\n"
            for (m, n, py1, py2, px1, px2, off) in ((1, 2, 16, 12, 10, 14, 6 * k + 2), (2, 3, 18, 11, 13, 17, 6 * k + 28)):
                L += f"""        FMUL.32 F4, F{m}, F{py1}
        FMUL.32 F5, F{n}, F{py2}
        FSUB.32 F6, F4, F5
        FMUL.32 F7, F{n}, F{px1}
        FMUL.32 F8, F{m}, F{px2}
        FSUB.32 F9, F7, F8
        STR.F R26, F6, #{off}, @2
        STR.F R26, F9, #{off + 2}, @2
"""
        L += "        STR R26, R20, #57, @2\n        STR R26, R20, #25, @2\n"
    L += """        ADD R27, R27, R22
        SUB R28, R28, R20
        CMP R28, R21
        BRn LOOP
        RET
"""
    if os.environ.get("X138"):
        L = L.replace("        STR R26, R20, #57, @2\n", "")
    return L


def make_pairs(tl):
    """triangles (ids, us, vs) -> pairs (ids of v0 .. v3, us, vs), each triangle in one: a greedy matching over shared edges,
    triangles with the fewest free neighbours first, the nearest in the list; (v0, v1, v2) + (v0, v2, v3). A host does it once a model.
    A triangle left over has v3 = v0."""
    import collections, heapq
    n = len(tl)
    edge = collections.defaultdict(list)
    for t, (idx, us, vs) in enumerate(tl):
        c = [(idx[i], us[i], vs[i]) for i in range(3)]
        for i in range(3):
            edge[frozenset((c[i], c[(i + 1) % 3]))].append(t)
    nb = [set() for _ in tl]
    for l in edge.values():
        for x in l:
            nb[x].update(y for y in l if y != x)
    mate = [-1] * n
    q = [(len(s), t) for t, s in enumerate(nb) if s]; heapq.heapify(q)
    while q:
        d, t = heapq.heappop(q)
        free = [u for u in nb[t] if mate[u] < 0]
        if mate[t] >= 0 or not free:
            continue
        if len(free) != d:
            heapq.heappush(q, (len(free), t)); continue
        u = min(free, key=lambda u: (abs(u - t) // 64, sum(mate[w] < 0 for w in nb[u]), abs(u - t)))
        mate[t] = u; mate[u] = t
    out = []
    for t, (idx, us, vs) in enumerate(tl):
        A = [(idx[i], us[i], vs[i]) for i in range(3)]
        if mate[t] < 0:
            P = A + [A[0]]
        elif mate[t] < t:
            continue
        else:
            i2, u2, v2 = tl[mate[t]]
            B = [(i2[i], u2[i], v2[i]) for i in range(3)]
            for r in range(3):                       # A = (a, b, c) with the shared edge c a, B's third corner d
                a, b, c = A[r], A[(r + 1) % 3], A[(r + 2) % 3]
                if a in B and c in B:
                    break
            P = [a, b, c, next(x for x in B if x not in (a, c)) if len(set(B)) == 3 else a]
        out.append(([p[0] for p in P], [p[1] for p in P], [p[2] for p in P]))
    return out


def pair_entry(us, vs, addrs):
    """a pair's two triangle-list entries (32 data words)"""
    o = []
    for a in (us, vs):
        f = [i2f(u16(x)) for x in a]
        for x in (f[0], fsub(f[1], f[0]), fsub(f[2], f[0])):
            o += [x & 0xFFFF, x >> 16]
    o += list(addrs)
    for a in (us, vs):
        x = fsub(i2f(u16(a[3])), i2f(u16(a[0])))
        o += [x & 0xFFFF, x >> 16]
    return o + [0] * (32 - len(o))


NOLINES = 0x80007FFF                       # a y table word without lines


def model_pair(xs, ys, ds, us, vs, ls=None, cull=None, flat=False, ext=None, kind=0):
    """bit-exact model of kernel_p: (record words, y word, the triangles to draw). ext: (three lists of 4 numbers, what comes off the last): the record is two then"""
    f = lambda a, b: i2f(a - b)
    dx = [0] + [f(xs[i], xs[0]) for i in (1, 2, 3)]; dy = [0] + [f(ys[i], ys[0]) for i in (1, 2, 3)]
    tri, sg = [], []
    for (p, q) in ((1, 2), (2, 3)):
        area = fsub(fmul(dx[p], dy[q]), fmul(dy[p], dx[q])); r = frcp(area)
        sg.append(area >> 31)
        tri.append((p, q, fmul(dy[q], r), fmul(dy[p], r), fmul(dx[p], r), fmul(dx[q], r)))
    hid = [s == cull for s in sg]
    ey = list(ys)
    xs = [xs[0], xs[0] if hid[0] else xs[1], xs[2], xs[0] if hid[1] else xs[3]]; ys = [ys[0], ys[0] if hid[0] else ys[1], ys[2], ys[0] if hid[1] else ys[3]]
    rec = {([13, 14, 15, 16] if LIT else [9, 10, 11, 13])[i]: u16(xs[i]) | (u16(ys[i]) << 16) for i in range(4)}
    planes = [[], []]
    for k, a in enumerate((ds, us, vs, ls)[: 3 + LIT]):
        av = [i2f((v + 0x8000) & 0xFFFF if k == 0 else u16(v)) for v in a]
        d = [0] + [fsub(av[i], av[0]) for i in (1, 2, 3)]
        for t, (p, q, p1, p2, p3, p4) in enumerate(tri):
            gx = fsub(fmul(d[p], p1), fmul(d[q], p2)); gy = fsub(fmul(d[q], p3), fmul(d[p], p4))
            if flat and k:
                gx = gy = 0
            if kind >= 2 and k == 0:
                gx, gy = (gx & 0xFFFF0000) | 0x8000, (gy & 0xFFFF0000) | 0x8000
            planes[t].append((av[0], gx, gy))
            if t == 0 or (xs[3], ys[3]) != (xs[0], ys[0]):
                o = 3 * k + (17 if LIT else 14) * t
                rec[o], rec[o + 1], rec[29 if o == 26 else o + 2] = av[0], gx, gy
    two = (xs[3], ys[3]) != (xs[0], ys[0])
    if kind == 1:
        rec = {**{k: w for k, w in rec.items() if k <= 8 or 13 <= k <= 23}, **({9: rec[24], 10: rec[25]} if two else {})}
    elif kind > 0:
        rec = {8: rec[0], 11: rec[13], 14: rec[14], 15: rec[15], 13: rec[16], 9: (rec[1] & 0xFFFF0000) | rec[2] >> 16, **({10: (rec[18] & 0xFFFF0000) | rec[19] >> 16} if two else {})}
    if ext:
        rec2 = {}
        for k, a in enumerate(ext[0]):
            av = [i2f(u16(v)) for v in a]
            d = [0] + [fsub(av[i], av[0]) for i in (1, 2, 3)]
            a0 = fsub(av[0], ext[1]) if k == 2 else av[0]
            for t, (p, q, p1, p2, p3, p4) in enumerate(tri):
                gx = fsub(fmul(d[p], p1), fmul(d[q], p2)); gy = fsub(fmul(d[q], p3), fmul(d[p], p4))
                planes[t].append((a0, gx, gy))
                if t == 0 or (xs[3], ys[3]) != (xs[0], ys[0]):
                    rec2.update({3 * k + 13 * t: a0, 3 * k + 13 * t + 1: gx, 3 * k + 13 * t + 2: gy})
    rec[12] = u16(min(ds) - 32768) | (sg[0] << 31) | (sg[1] << 30)
    yw = u16(min(ey)) | (0 if all(hid) else (u16(max(ey) - 8) & 0xFFF0 | depth_class(min(ds))) << 16)
    draws = []
    for t, (p, q) in enumerate(((1, 2), (2, 3))):
        if t and (xs[3], ys[3]) == (xs[0], ys[0]):
            break
        if hid[t]:
            continue
        ex, ey = [xs[0], xs[p], xs[q]], [ys[0], ys[p], ys[q]]
        box = draw_box(ex, ey, sg[t])
        if box:
            draws.append(dict(box, gplanes=planes[t], org=(xs[0], ys[0])))
    return ((rec, rec2) if ext else rec), yw, draws


def draw_box(ex, ey, neg):
    """the box and the edges as band_ctl computes them, None if no pixel centre is in the box"""
    by0, by1 = max(0, (min(ey) + 7) >> 4), min(H - 1, (max(ey) - 8) >> 4)
    bx0, bx1 = max(0, (min(ex) + 7) >> 4), min(W - 1, (max(ex) - 8) >> 4)
    if by0 > by1 or bx0 > bx1:
        return None
    by0 &= ~1; bx0 &= ~1
    if neg:
        ex = [ex[0], ex[2], ex[1]]; ey = [ey[0], ey[2], ey[1]]
    cx, cy = bx0 * 16 + 8, by0 * 16 + 8
    edges = []
    for i in range(3):
        j = (i + 1) % 3
        A, B = ey[i] - ey[j], ex[j] - ex[i]
        tl = A > 0 or (A == 0 and B > 0)
        edges.append((A * (cx - ex[i]) + B * (cy - ey[i]) - (0 if tl else 1), A * 16, B * 16))
    return dict(box=(bx0, bx1, by0, by1), edges=edges)


def uv_entry(us, vs):
    """a triangle-list entry's words 0..11: u0, u1 - u0, u2 - u0 and the same of v in FP32-18, as the host prepares
    them once for a model"""
    o = []
    for a in (us, vs):
        f = [i2f(u16(x)) for x in a]
        for x in (f[0], fsub(f[1], f[0]), fsub(f[2], f[0])):
            o += [x & 0xFFFF, x >> 16]
    return o


def frame_size(w, h, cols=False):
    """register 2 with TILE (src/band_ctl.sv): the picture's size; cols: the y table's words have the columns"""
    return cols << 17 | (w > 512) << 16 | (h - 1 & 63) << 8 | (h - 1) // 64 << 4 | (w - 1) // 64


def depth_class(d):
    """4 bits of a least vertex depth (unsigned) for the drawing order: header words 4 (base, int16), 5 (shift)"""
    return ((((d - 32768 - ZC[0]) & 0xFFFF) << ZC[1]) & 0xFFFF) >> 12


ZC = (0, 0)


def set_depth_classes(depths):
    """the classes cover the frame's depths (a host knows them from the model's distance and size); d outside wraps"""
    global ZC
    lo, hi = min(depths), max(depths)
    sh = 0
    while sh < 12 and (hi - lo) << (sh + 1) < 65536:
        sh += 1
    ZC = (s16(lo - 32768), sh)


def model_tri(xs, ys, ds, us, vs):
    """bit-exact model of one kernel iteration: (record words {k: 32-bit}, y word, draw dict or None)"""
    x0, x1, x2 = xs; y0, y1, y2 = ys
    fdx1 = i2f(x1 - x0); fdy1 = i2f(y1 - y0); fdx2 = i2f(x2 - x0); fdy2 = i2f(y2 - y0)
    area = fsub(fmul(fdx1, fdy2), fmul(fdy1, fdx2))
    neg = area >> 31
    ex, ey = [x0, x1, x2], [y0, y1, y2]
    rec = {9 + i: u16(ex[i]) | (u16(ey[i]) << 16) for i in range(3)}
    mn, mx = min(ey), max(ey)
    yw = u16(mn) | ((u16(mx - 8) & 0xFFF0 | depth_class(min(ds))) << 16)
    # band_ctl: the lines (none: never drawn), the edges the other way round if the area is negative
    by0 = max(0, (mn + 7) >> 4)
    by1 = min(H - 1, (mx - 8) >> 4)
    cull = by0 > by1
    by0 &= ~1
    if neg:
        ex[1], ex[2] = ex[2], ex[1]; ey[1], ey[2] = ey[2], ey[1]
    r16 = frcp(area)
    p1, p2, p3, p4 = fmul(fdy2, r16), fmul(fdy1, r16), fmul(fdx1, r16), fmul(fdx2, r16)
    planes = []
    for k, a in enumerate((ds, us, vs)):
        av = [(v + 0x8000) & 0xFFFF for v in a] if k == 0 else [u16(v) for v in a]
        a0 = i2f(av[0]); da1 = fsub(i2f(av[1]), a0); da2 = fsub(i2f(av[2]), a0)
        dadx = fsub(fmul(da1, p1), fmul(da2, p2))
        dady = fsub(fmul(da2, p3), fmul(da1, p4))
        planes.append((a0, dadx, dady))
        rec[3 * k], rec[1 + 3 * k], rec[2 + 3 * k] = a0, dadx, dady
    rec[12] = u16(min(ds) - 32768) | (neg << 31)     # (the other bits of the high half: anything)
    draw = None
    if not cull:
        # what the hardware draws: box and edges as band_ctl computes them (= host setup())
        bx0 = max(0, (min(ex) + 7) // 16)
        bx1 = min(W - 1, (max(ex) - 8) // 16)
        if bx0 <= bx1:
            bx0 &= ~1
            cx, cy = bx0 * 16 + 8, by0 * 16 + 8
            edges = []
            for i in range(3):
                j = (i + 1) % 3
                A, B = ey[i] - ey[j], ex[j] - ex[i]
                tl = A > 0 or (A == 0 and B > 0)
                edges.append((A * (cx - ex[i]) + B * (cy - ey[i]) - (0 if tl else 1), A * 16, B * 16))
            draw = dict(box=(bx0, bx1, by0, by1), edges=edges, gplanes=planes, org=(x0, y0))
    return rec, yw, draw


def build_scene(env):
    """-> vertices (x, y in 12.4, depth), triangle list (vertex ids, u, v per corner in 8.8),
    texture (texels, log2 size)"""
    RR.BAND = 1; RR.GEN = 1; RR.EW = 28; RR.FMA = int(os.environ.get("FMA", "0"))   # sim.sh reads FMA too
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
    if PAIRS:                                  # every other triangle gets a neighbour over its edge v2 v0
        for (idx, us, vs) in tl[::2]:
            mir = lambda a, b, c: a + c - b
            x, y, d = (mir(*(verts[i][k] for i in idx)) for k in range(3))
            verts.append((x, y, min(65535, max(0, d))))
            tl.append(([idx[0], idx[2], len(verts) - 1], [us[0], us[2], mir(*us)], [vs[0], vs[2], mir(*vs)]))
    return verts, tl, RR.make_texture(), 6


mmd_mix = []


def model_normals(pts, uvs):
    """the PMX file's normals for model1052.h's vertices (pmx2h.py made it from that file but left them out), found by position and u"""
    import glob
    top = os.path.dirname(os.path.realpath(__file__))
    while not os.path.isdir(os.path.join(top, "mmd-idf")):
        assert top != "/", "mmd-idf not found"
        top = os.path.dirname(top)
    sys.path.insert(0, os.path.join(top, "mmd-idf", "tools"))
    import pmx
    by = {}
    key = lambda p: tuple(float("%.6g" % x) for x in p)
    for v in pmx.load(glob.glob(os.path.join(top, "mmd-idf", "model_src", "*", "*1.032.pmx"))[0])["vertices"]:
        by.setdefault(key(v["pos"]), []).append(v)
    return [tuple(min(by[key(p)], key=lambda v: abs(v["uv"][0] % 1 - t[0] % 1))["nrm"]) for p, t in zip(pts, uvs)]


LIGHT = (-0.45, 0.75, -0.6)                # towards the light, model space (y up, the model looks towards -z)
mmd_eff = None                             # for run_frame.py's passes: camera (with the screen's scale), skin matrices, normals, plain colours


def row_scale(M, r):
    return sum(x * x for x in M[r][:3]) ** 0.5


def light_consts(M):
    """kernel_f's light: M's rows 0, 1, 3 are a rotation times one factor a row; 2^13 = 1"""
    n = sum(x * x for x in LIGHT) ** 0.5
    return tuple(8192 * sum(a * b for a, b in zip(M[r], LIGHT)) / n / row_scale(M, r) ** 2 for r in (0, 1, 3))


MAP = (184, 132, 52, 56)                  # the shadow map's place in the texture: unused by the model (x, y, width, height; multiples of 4)
MAPFB = 0x190000                           # where it is drawn, like a frame


def self_numbers(V, M, offs, accs, ext=False):
    """self-shadow: the light's view, without perspective, over the points accs (kernel_f's x, y, w): -> 12 numbers for kernel_l; RR.SELF for the pixel shader.
    The map is turned about the light so that its x does not depend on the pixel's Y."""
    import numpy as np
    B = np.array([M[0], M[1], M[3]], float); Bi = np.linalg.inv(B[:, :3]); t = B[:, 3]
    l = np.array(LIGHT) / np.linalg.norm(LIGHT)
    r = np.cross(l, Bi[:, 1]); r /= np.linalg.norm(r)
    R = np.stack([r, np.cross(l, r), -l]) @ Bi                    # from (x, y, w) to the light's axes
    q = np.array(accs, float); p = q @ R.T; lo, hi = p.min(0), p.max(0)
    mw, mh = MAP[2:]
    k = np.array([16 * (mw - 1) / (hi[0] - lo[0]), 16 * (mh - 1) / (hi[1] - lo[1]), 15000 / (hi[2] - lo[2])])      # 12.4 like a frame's pixels
    R = R * k[:, None]; c = np.array([8, 8, 600]) - lo * k
    gn = [V.f18(float(x)) for r_, c_ in zip(R, c) for x in (*r_, c_)]
    texel = max(16 / k[0], 16 / k[1]); margin = (1.5 * texel + .15) * k[2]
    if ext:                              # x, y as texture coordinates (8.8) of the map's place in the texture, for the triangles' planes
        RR.SELF = dict(ext=True, at=MAP, margin=V.f18(float(margin)) >> 16 << 16)
        s = ((16, 256 * (MAP[0] - 256)), (16, 256 * (MAP[1] - 256)), (1, 0))
        return [V.f18(float(x)) for r_, c_, (m, a) in zip(R, c, s) for x in (*(m * y for y in r_), m * c_ + a)]
    sn = shadow_numbers(V, M, offs); g12, g13 = V.val18(sn[12]), V.val18(sn[13]); o = [V.val18(x) for x in offs]
    # w = g13 / (z + 1/2 - g12); x w = (16 X + 8 - o0) w
    W_ = lambda r_: [16 * r_[0] * g13, 16 * r_[1] * g13, (r_[2] + r_[0] * (8 - o[0]) + r_[1] * (8 - o[1])) * g13]
    u, v = ([16 * x for x in W_(R[i])] for i in (0, 1)); d = W_(R[2])
    n = [.5 - g12, u[0], u[2], 16 * c[0] + 256 * (MAP[0] - 256), *v, 16 * c[1] + 256 * (MAP[1] - 256), *d, c[2] - margin]
    assert abs(u[1]) < 1e-3 * abs(u[0])
    num = []
    for x in n:                          # in two parts of 16 bits each
        a = V.f18(float(x)) >> 16
        num.append((a, V.f18(float(x) - V.val18(a << 16)) >> 16))
    N = [V.fadd(a << 16, b << 16) for a, b in num]
    def look(px, py, z):
        x, y = V.i2f(px), V.i2f(py)
        t_ = V.R.frcp(V.fadd(V.i2f(z ^ 0x8000), N[0]), 1)
        row = lambda s, c_, d_: V.f2i(V.fadd(V.fmul(V.fadd(s, c_), t_), d_))
        return (row(V.fmul(x, N[1]), N[2], N[3]), row(V.fadd(V.fmul(x, N[4]), V.fmul(y, N[5])), N[6], N[7]), row(V.fadd(V.fmul(x, N[8]), V.fmul(y, N[9])), N[10], N[11]))
    RR.SELF = dict(num=num, look=look, at=MAP, N=N)
    return gn


OUT_AWAY = 8                               # the outline so far back in depth (of 65536): what lies against the surface behind stays hidden


def shadow_numbers(V, M, offs):
    """kernel_f's union: the shadow's x, y, w before the division are 3 x 3 numbers times the vertex's own x, y, w and 3 more added; its depth is
    the 13th + the 14th / w. (x, y, w and 1 give back the point on the model: M's rows 0, 1, 3.)"""
    from fractions import Fraction as Q
    x, y, z = LIGHT
    T = V.matmul(M, [[1, -x / y, 0, 0], [0, 0, 0, 0], [0, -z / y, 1, 0], [0, 0, 0, 1]])
    B = [M[0], M[1], M[3], [0, 0, 0, 1]]
    g = []
    for r in (0, 1, 3):                    # g B = T[r]
        a = [[Q(B[j][i]) for j in range(4)] + [Q(T[r][i])] for i in range(4)]
        for i in range(4):
            p = max(range(i, 4), key=lambda j: abs(a[j][i])); a[i], a[p] = a[p], a[i]
            a[i] = [v / a[i][i] for v in a[i]]
            a = [row if j == i else [v - row[i] * w for v, w in zip(row, a[i])] for j, row in enumerate(a)]
        g += [float(row[4]) for row in a]
    al = max(((abs(M[3][k]), M[2][k] / M[3][k]) for k in range(3) if M[3][k]))[1]
    return [V.f18(v) for v in g + [al + V.val18(offs[2]), M[2][3] - al * M[3][3]]]


def shadow_matrices(V, M, skin, mix):
    """the skin matrices followed by a projection along the light onto the floor, y = 0, then the camera"""
    x, y, z = LIGHT
    F = [[1, -x / y, 0, 0], [0, 0, 0, 0], [0, -z / y, 1, 0], [0, 0, 0, 1]]
    ms = [[V.f18(T[r][c]) for c in range(4) for r in range(4)] for T in (V.matmul(M, V.matmul(F, s)) for s in skin)]
    return ms + [V.model_mix(ms[a], ms[b], wa, wb) for a, b, wa, wb in mix]


def read_pose(env, M, S, V):
    """POSE=file: a frame of a motion from the PC build of mmd-idf: a line "bones pairs vertices size", its camera matrix, the skin
    matrices (bones, then the mixed pairs; 16 numbers a line, column-major) in model space, the same behind its camera, and a line
    "matrix x y z" a vertex. POSECAM=1: seen by the motion's camera, else by M, the still model's. -> points, matrices in use, each vertex's"""
    L = open(env["POSE"]).read().split("\n")
    nb, nx, nv, _ = (int(x) for x in L[0].split())
    n = nb + nx
    mat = lambda l: [[float(l.split()[4 * c + r]) for c in range(4)] for r in range(4)]
    v = [l.split() for l in L[2 + 2 * n: 2 + 2 * n + nv]]
    used = sorted({int(x[0]) for x in v})
    mix = []                                   # GPUMIX=1 (default): the pairs in use as (a, b, wa, wb), blended by run_vtx.py's kernel_mix
    if env.get("GPUMIX", "1") == "1":
        import re
        txt = open(V.MODEL_H).read(); i = txt.index("mixedbone[] = {")
        pr = [tuple(map(int, x)) for x in re.findall(r"\{(\d+),\{(\d+),(\d+)\}\}", txt[i: txt.index("};", i)])]
        assert len(pr) == nx
        mix = [pr[b - nb] for b in used if b >= nb]
        bones = sorted({b for b in used if b < nb} | {b for _, x, y in mix for b in (x, y)})
        # pairs of the same two bones side by side, so the 4 lanes of a warp read the same matrices
        ps = sorted((b for b in used if b >= nb), key=lambda b: (sorted(pr[b - nb][1:]), b))
        mix = [(w, x, y) if x <= y else (100 - w, y, x) for w, x, y in (pr[b - nb] for b in ps)]
        used = bones + ps                      # bones first: the matrices the host sends
        mix = [(bones.index(x), bones.index(y), V.f18(1 - w / 100), V.f18(w / 100)) for w, x, y in mix]
    if env.get("POSECAM") == "1":
        near, far = 1.0, 200.0                 # rows x, y, w are the motion's; depth from w like the still camera's
        C_ = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, far / (far - near)], [0, 0, 0, 1]]
        out = []
        for b in used:
            T = V.matmul(C_, mat(L[2 + n + b])); T[2][3] -= near * far / (far - near)
            out.append(V.matmul(S, T))
        T = V.matmul(C_, mat(L[1])); T[2][3] -= near * far / (far - near)
        M = V.matmul(S, T)
    else:
        out = [V.matmul(M, mat(L[2 + b])) for b in used]
    ms = [[V.f18(T[r][c]) for c in range(4) for r in range(4)] for T in out]
    if mix:
        k = len(ms) - len(mix)
        gm = [V.model_mix(ms[a], ms[b], wa, wb) for a, b, wa, wb in mix]
        pt = [([V.f18(float(a)) for a in x[1:4]], used.index(int(x[0])) - k) for x in v]
        d = 0
        for q, b in pt:                        # how far the 18-bit blend moves a vertex on the screen
            if b >= 0:
                (p, pw), (r, rw) = V.model_vertex(*q, ms[k + b]), V.model_vertex(*q, gm[b])
                d = max([d] + [abs(V.val18(V.fmul(p[i], pw)) - V.val18(V.fmul(r[i], rw))) / 16 for i in (0, 1)])
        print(f"MIX {len(mix)} pairs from {k} bones on the GPU; a vertex moves by at most {d:.3f} pixels against blending at full precision")
        ms[k:] = gm
    global mmd_mix, mmd_eff, V18
    V18 = V.val18
    mmd_mix = mix
    mmd_eff = dict(cam=M, skin=[mat(L[2 + b]) for b in used[: len(used) - len(mix)]])
    return [tuple(float(a) for a in x[1:4]) for x in v], ms, [used.index(int(x[0])) for x in v]


PLAIN = (0x18C3, 0x6B90)                   # outline, shadow on the floor
plain_uv = None
tri_mat = None                             # each triangle's material
INNER = (0, 1, 2, 3, 5, 14, 18, 20)        # materials an outline or a shadow does not need: eyes, teeth, the nose's line, the linings (a second copy of the cloth)
HANDS = 15


def mmd_textures(txt, uvs, faces):
    """The model's four 256 x 256 textures, each at half size (2 x 2 average) in a quarter of one 256 x 256 texture, the largest the
    texture cache takes: u, v in 8.8 are -128 .. 128 texels and wrap. Every triangle samples its material's one.
    -> triangle list, texels, log2 size. Colour 0xF81F (transparent on the ESP32; the shader has no such test) becomes the
    average of the colours around it, so those parts are drawn as hair."""
    import re
    i = txt.index("materiallist[] = {")
    mats = [(int(a), int(b)) for a, b in re.findall(r"\{(\d+),(\d+)\}", txt[i: txt.index("};", i)])]
    assert sum(n for n, _ in mats) == len(faces)
    of = [k for n, k in mats for _ in range(n)]
    global tri_mat
    tri_mat = [m for m, (n, _) in enumerate(mats) for _ in range(n)]
    pos = [(-128 + 128 * (k & 1), -128 + 128 * (k >> 1)) for k in range(4)]
    tex = [0] * 65536
    for k, (x0, y0) in enumerate(pos):
        i = txt.index(f"mmd_tex{k}[65536] = {{") + 19
        s = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", txt[i: txt.index("};", i)])]
        assert len(s) == 65536
        avg = lambda q: (sum(p >> 11 for p in q) + len(q) // 2) // len(q) << 11 | (sum(p >> 5 & 63 for p in q) + len(q) // 2) // len(q) << 5 | (sum(p & 31 for p in q) + len(q) // 2) // len(q)
        h = {}
        for y in range(128):
            for x in range(128):
                q = [c for c in (s[(2 * y + b) * 256 + 2 * x + a] for b in (0, 1) for a in (0, 1)) if c != 0xF81F]
                if q:
                    h[x, y] = avg(q)
        while len(h) < 128 * 128:
            h.update({(x, y): avg(q) for y in range(128) for x in range(128) if (x, y) not in h
                      for q in [[h[c] for c in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)) if c in h]] if q})
        for (x, y), c in h.items():
            tex[((y0 + y) & 255) * 256 + ((x0 + x) & 255)] = c
    cl = lambda o, f: int(round((o + min(127.5, max(0.5, f * 128))) * 256))       # (half a texel inside: no neighbour's texels)
    tl = [(list(f), [cl(pos[k][0], uvs[i][0]) for i in f], [cl(pos[k][1], 1 - uvs[i][1]) for i in f]) for f, k in zip(faces, of)]
    if LIT:                                    # two plain texels where no triangle samples: the outline's colour and the shadow's
        used = set()
        for _, us, vs in tl:
            p = [(u / 256, v / 256) for u, v in zip(us, vs)]
            ar = (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0])
            for y in range(int(min(b for _, b in p)) - 2, int(max(b for _, b in p)) + 3):
                for x in range(int(min(a for a, _ in p)) - 2, int(max(a for a, _ in p)) + 3):
                    if ar == 0 or all(((b[0] - a[0]) * (y + .5 - a[1]) - (b[1] - a[1]) * (x + .5 - a[0])) * (1 if ar > 0 else -1) >= -2 * ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** .5 for a, b in zip(p, p[1:] + p[:1])):
                        used.add((x & 255, y & 255))
        free = [(x, y) for y in range(256) for x in range(256) if (x, y) not in used]
        assert len(free) >= len(PLAIN), "no free texels"
        global plain_uv
        plain_uv = [(((x + 128) % 256 - 128) * 256 + 128, ((y + 128) % 256 - 128) * 256 + 128) for x, y in free[: len(PLAIN)]]
        for (x, y), c in zip(free, PLAIN):
            tex[y * 256 + x] = c
    return tl, tex, 8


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
    ry = math.radians(float(env.get("ROTY", "0")))        # the model turned about its y axis
    Vm = [[math.cos(ry), 0, math.sin(ry), 0], [0, 1, 0, -10], [-math.sin(ry), 0, math.cos(ry), 30], [0, 0, 0, 1]]
    S = [[16 * W, 0, 0, 0], [0, 16 * H, 0, 0], [0, 0, 16384, 0], [0, 0, 0, 1]]
    M = V.matmul(S, V.matmul(Pm, Vm))
    mats, vm = [[V.f18(M[r][c]) for c in range(4) for r in range(4)]], [0] * len(pts)     # matrices, the one of every vertex
    global mmd_eff
    mmd_eff = dict(cam=M, skin=[[[float(r == c) for c in range(4)] for r in range(4)]])
    header = pts
    if env.get("POSE"):                        # a frame of a motion: bones and mixed pairs instead of the one matrix
        pts, mats, vm = read_pose(env, M, S, V)
    offs = [V.f18(8 * W), V.f18(8 * H), V.f18(-16384)]
    global mmd_input
    mmd_input = (pts, uvs, mats, vm, offs)   # for run_frame.py
    if LIT:
        mmd_eff["nrm"] = model_normals(header, uvs)
    verts = []
    for (px, py, pz), b in zip(pts, vm):
        acc, rw = V.model_vertex(V.f18(px), V.f18(py), V.f18(pz), mats[b])
        o = [V.f2i(V.fadd(V.fmul(acc[k], rw), offs[k])) for k in range(3)]
        verts.append((o[0], o[1], (o[2] + 32768) & 0xFFFF))
    if env.get("TEXSET") == "0":               # one texture for all, upside down (what the numbers up to docs/speed.md 34 were made with)
        tl = []
        for (a, b, c) in faces:
            us = [min(32767, int(round(uvs[i][0] * 128 * 256))) for i in (a, b, c)]
            vs = [min(32767, int(round(uvs[i][1] * 128 * 256))) for i in (a, b, c)]
            tl.append(([a, b, c], us, vs))
        i = txt.index("mmd_tex0[65536] = {")
        t256 = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", txt[i + 19:txt.index("};", i)])][:65536]
        tex = [t256[(2 * y) * 256 + 2 * x] for y in range(128) for x in range(128)]
        lw = 7
    else:
        tl, tex, lw = mmd_textures(txt, uvs, faces)
    print(f"MMD vertices={len(verts)} faces={len(faces)}")
    return verts, tl, tex, lw


def render_files(out, env, tex, tlog, n, first=0, fb=0, clear=None, name="", more=(), last=0, lines=None):
    """prog.hex and cmds.txt for the render of n triangles from record first on; -> clear colour. tex: None: it is there already. last: the last band of 12 lines to draw (0: all); lines: the same for tiles (TILE=1)"""
    # the render: shader, texture, bases, the count from the kernel, render
    RR.gen_shaders()
    shader = env.get("SHADER", "gtex")
    prog, labels = asm.assemble(RR.SHADERS[shader], want_labels=True)
    prog, _, entry = sched.for_env(prog, RR.SHADERS[shader], env, RR.SHADER_LAT, labels.get("main", 0), RR.SHADER_BIAS)
    prog = sbann.for_env(prog, env)
    with open(os.path.join(out, f"prog{name}.hex"), "w") as f:
        f.write("".join(f"{w & 0xFFFFFFFF:08x}\n" + (f"{w >> 32:08x}\n" if env.get("IW") == "64" else "") for w in prog))
    if clear is None:
        clear = RR.rgb565(168, 180, 196) if LIT and shader != "gtexi" and shader != "gtexh" else RR.rgb565(16, 16, 24)     # (light: the shadow on the floor shows)
    base = 0x180000
    cmds = [f"00 {1 | ((2 if env.get('SHADER') in ('gtexq', 'gtexi', 'gtexh', 'gtoon', 'gdepth', 'gselfx') else 3) << 1) | (16 if env.get('SHADER') == 'gselfx' else 0):x}", f"1a {base:x}", f"1b {(tlog << 4) | tlog:x}", f"15 {base:x}"]
    if tex is not None:
        cmds += [f"16 {w:x}" for w in RR.tile_order(tex, tlog, tlog, int(env.get("TCTS", "3")))]
    cmds += [f"18 {entry:x}"] + ([f"02 {frame_size(W, lines or H):x}"] if env.get("TILE") == "1" else [])
    if shader == "gself":                 # the frame's constants
        N = dict(zip(RR.SELF_REG, RR.SELF["N"]), one=0x3F800000)
        cmds += [f"0c {N[x]:x}" for x in RR.SELF_C]
    if env.get("SHORT"):                  # the numbers of the shorter records, for each kind (raster_x.sv): run_frame.py's outline is kind 3, its shadow kind 1 (SHORT=2) or 2 (SHORT=3), no light
        tab = [0] * 64
        for k, uv in ((3, plain_uv[0]), (2, plain_uv[1])):
            tab[16 * k + 3], tab[16 * k + 6] = i2f(u16(uv[0])), i2f(u16(uv[1]))
        cmds += [f"0c {w:x}" for w in tab]
    cmds += [f"1c {fb:x}", f"1d {RBASE + (32 if PAIRS else 16) * first:x}", "1e c0000", f"1f {ABASE + first:x}", f"17 {clear:x}", "i", "c 0"]
    cmds += ["01 4", "i", f"01 {(n << 16) | 0x10:x}", "c 100", f"01 {(last << 16) | 8:x}", "i", "c 1"]
    with open(os.path.join(out, "cmds.txt"), "a" if name else "w") as f:
        f.write("\n".join([*cmds, *more]) + "\n")
    return clear


def check(out, env, recs, ytab, draws, tex, tlog, clear, konly):
    """the records, the y table and the frame of a simulation against the model"""
    n = len(recs)
    shader = env.get("SHADER", "gtex")
    # records and y table as the kernel wrote them
    got = [l.split() for l in open(os.path.join(out, "drec.txt")).read().splitlines()]
    bad = 0
    for j in range(n):
        # (a word nobody wrote is x in a netlist run: a pair's words 24 .. 31. -1: equal to nothing, if it is one that counts)
        g = {int(t.split(":")[0]): -1 if "x" in t.split(":")[1] else int(t.split(":")[1], 16) for t in got[j] if t[0] != "y"}
        gy = int([t for t in got[j] if t[0] == "y"][0].split(":")[1], 16)
        for k, w in recs[j].items():
            if (g[k] & (0xC000FFFF if PAIRS else 0x8000FFFF) if k == 12 else g[k]) != w:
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
    ref = RR.model(draws, tex, shader, clear, ties=(alt := {}))
    bads = [i for i, (a, b) in enumerate(zip(fb, ref)) if a != b]
    ties = sum(fb[i] in alt.get(i, ()) for i in bads)      # another triangle of the same depth won
    badp = len(bads) - ties
    print(f"CHECK pixels={len(fb)} drawn={sum(1 for a in fb if a != clear)} mismatches={badp} ties={ties}")
    try:
        from PIL import Image
        for nm, px in (("gpu.png", fb), ("model.png", ref)):
            im = Image.new("RGB", (W, H))
            im.putdata([(((c >> 11) & 31) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31) for c in px])
            im.resize((W * 2, H * 2), Image.NEAREST).save(os.path.join(out, nm))
    except ImportError:
        pass
    return 1 if (bad or badp) else 0



def main():
    env = os.environ
    thr = int(env.get("THREADS", "128"))
    verts, tl, tex, tlog = build_scene(env)
    set_depth_classes([d for (_, _, d) in verts])
    if PAIRS:
        tl = make_pairs(tl)
    n = len(tl)                       # records
    ew = 32 if PAIRS else 16          # list words an entry
    nl = -(-n // CHUNK)
    assert VBASE + 3 * len(verts) <= 32768, "too many vertices for region 0 (32K words; NTRI <= 3640)"
    mem = [0] * (VBASE + 3 * len(verts) + 8)
    for v, (x, y, d) in enumerate(verts):
        mem[VBASE + 3 * v: VBASE + 3 * v + 3] = [u16(x), u16(y), u16(d - 32768)]
    blk = TL0 + ew * CHUNK
    assert blk % 16 == 0
    mem1 = []
    mem2 = [0] * (32 * 128)
    recs, ytab, draws = [], [], []
    iters_all = []
    for L in range(nl):
        nL = min(CHUNK, n - L * CHUNK)
        iters = -(-nL // thr)
        iters_all.append(iters)
        assert iters * thr <= CHUNK or L == nl - 1
        b = [0] * blk
        b[0:6] = iters, thr, 4 * iters, 4, u16(ZC[0]), ZC[1]
        for j in range(iters * thr):
            gid = L * CHUNK + j
            idx, us, vs = tl[gid] if j < nL else ([0] * 4, [0] * 4, [0] * 4)
            ad = [VBASE + 3 * i for i in idx]
            ent = pair_entry(us, vs, ad) if PAIRS else uv_entry(us[:3], vs[:3]) + ad[:3]
            b[TL0 + ew * j: TL0 + ew * j + len(ent)] = ent
            if not PAIRS and L == 0 and j < 128:      # region 2 slots as the DMA fills them (for sim/quick, no DMA there)
                mem2[32 * j: 32 * j + 15] = ent
            if j < nL:
                xs = [s16(verts[i][0]) for i in idx]; ys = [s16(verts[i][1]) for i in idx]
                ds = [verts[i][2] & 0xFFFF for i in idx]
                rec, yw, draw = (model_pair if PAIRS else model_tri)(xs, ys, ds, us, vs)
                recs.append(rec); ytab.append(yw)
                if draw:
                    draws += draw if PAIRS else [draw]
        mem1 += b + [0] * (2 * LBLK - len(b))   # each launch's block at a 2^14-word SDRAM boundary
    out = env.get("OUT", os.path.join(ROOT, "syn", "build", "host_setup"))
    os.makedirs(out, exist_ok=True)
    src = kernel_p() if PAIRS else kernel_f() if env.get("FPRF") == "1" else kernel()
    open(os.path.join(out, "kset.s"), "w").write(src)
    words, src, _ = sched.for_env(asm.assemble(src), src, env, (9, 5, 34))
    open(os.path.join(out, "kset.s"), "w").write(src)
    words = sbann.for_env(words, env)
    print(f"SETUP tris={n} drawn={len(draws)} threads={thr} launches={nl} iters={iters_all} KERNEL {len(words)} instructions")
    assert len(words) <= 1024
    with open(os.path.join(out, "kprog.hex"), "w") as fh:
        fh.write("".join(f"{w & 0xFFFFFFFF:08x}\n" + (f"{w >> 32:08x}\n" if env.get("IW") == "64" else "") for w in words))
    for name, mm in (("din.hex", mem), ("din1.hex", mem1), ("din2.hex", mem2)):
        if len(mm) % 2:
            mm.append(0)
        with open(os.path.join(out, name), "w") as fh:
            fh.write("".join(f"{mm[2 * i] | (mm[2 * i + 1] << 16):08x}\n" for i in range(len(mm) // 2)))
    clear = render_files(out, env, tex, tlog, n)
    if env.get("NOSIM"):
        return 0
    konly = int(env.get("KONLY", "0"))
    xp = (f"-P tb.KTHR={thr} -P tb.KREC={RBASE} -P tb.KRECN={n} -P tb.KY={ABASE} -P tb.KONLY={konly} "
          f"-P tb.KL={nl} -P tb.KBLK={LBLK} -P tb.KCH={CHUNK} -P tb.KRS={32 if PAIRS else 16}")
    xp += " " + env.get("XPX", "")          # e.g. "-P tb.TRACE=1"
    for x in ("drec.txt", "fb.hex"):     # no stale result after a failed build
        if os.path.exists(os.path.join(out, x)):
            os.remove(os.path.join(out, x))
    r = subprocess.run([os.path.join(HERE, "sim.sh"), out, out], env=dict(env, TEST="3", ATTR="0", XP=xp),
                       capture_output=True, text=True)
    print(r.stdout.strip()); print(r.stderr.strip()[-2000:])
    return check(out, env, recs, ytab, draws, tex, tlog, clear, konly)


if __name__ == "__main__":
    sys.exit(main())
