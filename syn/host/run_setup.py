#!/usr/bin/env python3
"""Triangle setup on the GPU (band_host_system over SPI) against a bit-exact model, then the
band render of the records it wrote.

One thread per triangle. The kernel reads the triangle's three vertices (screen x, y in 12.4,
16-bit depth) and its corner texture coordinates (8.8), and writes straight to SDRAM what the
host used to send over SPI as 21 register writes:
  record (raster ATTR = 0, band_ctl.sv vertex-form edges), 16 words at RBASE + id * 16:
    words 0..8   z, u, v planes (a0 at pixel (0, 0), d/dx, d/dy) in FP32-18 for the shader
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
CHUNK = int(os.environ.get("CHUNK", "512"))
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
        CONST.F F30, #{hi(F16)}
        CONST.F F31, #{hi(F1_16)}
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
        FMUL.32 F18, F18, F30
        FMUL.32 F16, F16, F18
        FMUL.32 F12, F12, F18
        FMUL.32 F10, F10, F18
        FMUL.32 F14, F14, F18
        SUB R0, R25, R4
        FCVT.32 F18, R0, 0
        SUB R0, R25, R5
        FCVT.32 F20, R0, 0
        FMUL.32 F18, F18, F31
        FMUL.32 F20, F20, F31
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
        FMUL.32 F{p}, F{b}, F18
        FADD.32 F{a}, F{a}, F{p}
        FMUL.32 F{p}, F{c}, F20
        FADD.32 F{a}, F{a}, F{p}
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


def uv_entry(us, vs):
    """a triangle-list entry's words 0..11: u0, u1 - u0, u2 - u0 and the same of v in FP32-18, as the host prepares
    them once for a model"""
    o = []
    for a in (us, vs):
        f = [i2f(u16(x)) for x in a]
        for x in (f[0], fsub(f[1], f[0]), fsub(f[2], f[0])):
            o += [x & 0xFFFF, x >> 16]
    return o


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
            draw = dict(box=(bx0, bx1, by0, by1), edges=edges, gplanes=planes)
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
    ry = math.radians(float(env.get("ROTY", "0")))        # the model turned about its y axis
    Vm = [[math.cos(ry), 0, math.sin(ry), 0], [0, 1, 0, -10], [-math.sin(ry), 0, math.cos(ry), 30], [0, 0, 0, 1]]
    S = [[16 * W, 0, 0, 0], [0, 16 * H, 0, 0], [0, 0, 16384, 0], [0, 0, 0, 1]]
    M = V.matmul(S, V.matmul(Pm, Vm))
    m = [V.f18(M[r][c]) for c in range(4) for r in range(4)]
    offs = [V.f18(8 * W), V.f18(8 * H), V.f18(-16384)]
    global mmd_input
    mmd_input = (pts, uvs, m, offs)          # for run_frame.py
    verts = []
    for (px, py, pz) in pts:
        acc, rw = V.model_vertex(V.f18(px), V.f18(py), V.f18(pz), m)
        o = [V.f2i(V.fadd(V.fmul(acc[k], rw), offs[k])) for k in range(3)]
        verts.append((o[0], o[1], (o[2] + 32768) & 0xFFFF))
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


def render_files(out, env, tex, tlog, n):
    """prog.hex and cmds.txt for the render of n triangles; -> clear colour"""
    # the render: shader, texture, bases, the count from the kernel, render
    RR.gen_shaders()
    shader = env.get("SHADER", "gtex")
    prog, labels = asm.assemble(RR.SHADERS[shader], want_labels=True)
    prog, _, entry = sched.for_env(prog, RR.SHADERS[shader], env, RR.SHADER_LAT, labels.get("main", 0), RR.SHADER_BIAS)
    prog = sbann.for_env(prog, env)
    with open(os.path.join(out, "prog.hex"), "w") as f:
        f.write("".join(f"{w:08x}\n" for w in prog))
    clear = RR.rgb565(16, 16, 24)
    base = 0x180000
    cmds = [f"00 {1 | ((2 if env.get('SHADER') in ('gtexq', 'gtexi') else 3) << 1):x}", f"1a {base:x}", f"1b {(tlog << 4) | tlog:x}", f"15 {base:x}"]
    cmds += [f"16 {w:x}" for w in RR.tile_order(tex, tlog, tlog, int(env.get("TCTS", "3")))]
    cmds += [f"18 {entry:x}"]
    cmds += [f"1c 0", f"1d {RBASE:x}", "1e c0000", f"1f {ABASE:x}", f"17 {clear:x}", "i", "c 0"]
    cmds += ["01 4", "i", f"01 {(n << 16) | 0x10:x}", "c 100", "01 8", "i", "c 1"]
    with open(os.path.join(out, "cmds.txt"), "w") as f:
        f.write("\n".join(cmds) + "\n")
    return clear


def check(out, env, recs, ytab, draws, tex, tlog, clear, konly):
    """the records, the y table and the frame of a simulation against the model"""
    n = len(recs)
    shader = env.get("SHADER", "gtex")
    # records and y table as the kernel wrote them
    got = [l.split() for l in open(os.path.join(out, "drec.txt")).read().splitlines()]
    bad = 0
    for j in range(n):
        g = {int(t.split(":")[0]): int(t.split(":")[1], 16) for t in got[j] if t[0] != "y"}
        gy = int([t for t in got[j] if t[0] == "y"][0].split(":")[1], 16)
        for k, w in recs[j].items():
            if (g[k] & 0x8000FFFF if k == 12 else g[k]) != w:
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
    n = len(tl)
    nl = -(-n // CHUNK)
    assert VBASE + 3 * len(verts) <= 32768, "too many vertices for region 0 (32K words; NTRI <= 3640)"
    mem = [0] * (VBASE + 3 * len(verts) + 8)
    for v, (x, y, d) in enumerate(verts):
        mem[VBASE + 3 * v: VBASE + 3 * v + 3] = [u16(x), u16(y), u16(d - 32768)]
    blk = TL0 + 16 * CHUNK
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
            idx, us, vs = tl[gid] if j < nL else ([0, 0, 0], [0] * 3, [0] * 3)
            ent = uv_entry(us, vs) + [VBASE + 3 * i for i in idx]
            b[TL0 + 16 * j: TL0 + 16 * j + 15] = ent
            if L == 0 and j < 128:      # region 2 slots as the DMA fills them (for sim/quick, no DMA there)
                mem2[32 * j: 32 * j + 15] = ent
            if j < nL:
                xs = [s16(verts[i][0]) for i in idx]; ys = [s16(verts[i][1]) for i in idx]
                ds = [verts[i][2] & 0xFFFF for i in idx]
                rec, yw, draw = model_tri(xs, ys, ds, us, vs)
                recs.append(rec); ytab.append(yw)
                if draw:
                    draws.append(draw)
        mem1 += b + [0] * (2 * LBLK - len(b))   # each launch's block at a 2^14-word SDRAM boundary
    out = env.get("OUT", os.path.join(ROOT, "syn", "build", "host_setup"))
    os.makedirs(out, exist_ok=True)
    src = kernel_f() if env.get("FPRF") == "1" else kernel()
    open(os.path.join(out, "kset.s"), "w").write(src)
    words, src, _ = sched.for_env(asm.assemble(src), src, env, (9, 5, 34))
    open(os.path.join(out, "kset.s"), "w").write(src)
    words = sbann.for_env(words, env)
    print(f"SETUP tris={n} drawn={len(draws)} threads={thr} launches={nl} iters={iters_all} KERNEL {len(words)} instructions")
    assert len(words) <= 1024
    with open(os.path.join(out, "kprog.hex"), "w") as fh:
        fh.write("".join(f"{w:08x}\n" for w in words))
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
          f"-P tb.KL={nl} -P tb.KBLK={LBLK} -P tb.KCH={CHUNK}")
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
