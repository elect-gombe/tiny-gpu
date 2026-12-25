#!/usr/bin/env python3
"""Draws a small scene on tiny-gpu's raster unit in simulation and checks every pixel.

The host side (this script) does triangle setup the way a Voodoo-1 driver does: vertices are
snapped to 1/16 pixel, and each triangle is sent as a bounding box, three edge functions and
three attribute planes (z, u, v) in fixed point. The GPU scans the box in 2x2 quads, runs the
fragment shader (prog) on its warps, and the ROP does the Z test and writes the colour buffer.

A Python model of the same fixed-point arithmetic draws the scene too; the script compares
both images pixel by pixel and saves a PNG.

Usage: run_raster.py [SCENE=scene] [SHADER=tex|fog] [WARPS=4] [FP_LANES=2] [LOGIC=1] [OUT=dir]
"""
import os, subprocess, sys
from fractions import Fraction as Fr

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'sim'))
import asm

W, H = 128, 96
TEXB = 6                      # 64 x 64 texture
SUB = 16                      # sub-pixel steps per pixel
EW = 26                       # edge function bits in the hardware
M32 = (1 << 32) - 1


def rgb565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


FONT = {  # 3 x 5 pixel letters
    "G": ["111", "100", "101", "101", "111"],
    "P": ["111", "101", "111", "100", "100"],
    "U": ["101", "101", "101", "101", "111"],
}


def tile_order(tex, lw, lh, ts=2):
    """texture -> SDRAM words in the cache's order: 2^ts square tiles, row by row; in a tile
    word k holds row k // 2^(ts-1), texels (k mod 2^(ts-1)) * 2 (low half) and + 1 (high half)"""
    w, h = 1 << lw, 1 << lh
    n = 1 << ts; half = n // 2
    words = []
    for tv in range(h // n):
        for tu in range(w // n):
            for k in range(n * half):
                y = tv * n + k // half; x = tu * n + (k % half) * 2
                words.append(tex[y * w + x] | (tex[y * w + x + 1] << 16))
    return words


def make_texture_big(lw):
    """2^lw square: grey checker with an orange ring every 64 texels and thin grid lines,
    so a floor shows detail far beyond the 64 x 64 window the cache holds at once"""
    n = 1 << lw
    t = [0] * (n * n)
    for v in range(n):
        for u in range(n):
            c = ((u >> 3) ^ (v >> 3)) & 1
            r, g, b = (220, 220, 225) if c else (70, 80, 95)
            du, dv = (u & 63) - 31.5, (v & 63) - 31.5
            if 20 ** 2 <= du * du + dv * dv <= 26 ** 2:
                r, g, b = 250, 140 + (u * 97 // n), 40
            if u % 32 == 0 or v % 32 == 0:
                r, g, b = 30, 40 + (v * 200 // n), 200
            t[v * n + u] = rgb565(int(r), int(g), int(b))
    return t


def make_texture():
    """64 x 64 atlas of four 32 x 32 tiles, so each triangle can wear its own:
    (0,0) grey checker for the floor, (32,0) orange with a red ring,
    (0,32) cyan stripes, (32,32) green with "GPU" written on it"""
    t = [0] * (64 * 64)
    for v in range(64):
        for u in range(64):
            tu, tv = u & 31, v & 31
            if u < 32 and v < 32:
                c = ((tu >> 2) ^ (tv >> 2)) & 1
                r, g, b = (225, 225, 225) if c else (90, 90, 100)
            elif v < 32:
                r, g, b = 250, 150, 40
                d2 = (tu - 15.5) ** 2 + (tv - 15.5) ** 2
                if 9 ** 2 <= d2 <= 12 ** 2:
                    r, g, b = 200, 20, 30
            elif u < 32:
                r, g, b = (60, 200, 230) if (tu + tv) // 4 % 2 else (20, 60, 150)
            else:
                r, g, b = 40, 170 - 3 * tv, 70
                for k, ch in enumerate("GPU"):
                    fx0, fy0, sc = 2 + 10 * k, 9, 3
                    if fx0 <= tu < fx0 + 3 * sc and fy0 <= tv < fy0 + 5 * sc:
                        if FONT[ch][(tv - fy0) // sc][(tu - fx0) // sc] == "1":
                            r, g, b = 255, 255, 255
            t[v * 64 + u] = rgb565(int(r), int(g), int(b))
    return t


# ----------------------------------------------------------------------------------------
# Triangle setup (host side)
# ----------------------------------------------------------------------------------------
GEN = 0      # 1: the shader computes z / u / v (raster ATTR = 0), see setup()
FMA = 0      # with GEN: the shader's planes use FMA (rs * C[k] + rt)


def _fpu():
    sys.path.insert(0, os.path.join(ROOT, 'sim', 'fpu'))
    import check
    return check


def fp32(v):
    """Fraction -> FP32-18 bits (round to nearest even, as alu32f)"""
    return _fpu().encode(Fr(v), 1, 1, 0)


def snap(p):
    return int(round(p * SUB))


def fx(v, frac=16):
    """value -> fixed point with `frac` fraction bits, two's complement 32-bit"""
    return int(round(v * (1 << frac))) & M32


def setup(tri):
    """tri: three vertices (x, y, z, u, v); x, y in pixels, z in [0, 1], u, v in texels.
    Returns the register writes and the model's view of the triangle (None if culled)."""
    P = [(snap(x), snap(y), z, u, v) for (x, y, z, u, v) in tri]
    (x0, y0), (x1, y1), (x2, y2) = [(p[0], p[1]) for p in P]
    area2 = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
    if area2 == 0:
        return None
    if area2 < 0:                                # make the winding counter-clockwise in y-down
        P[1], P[2] = P[2], P[1]
        area2 = -area2
    xs = [p[0] for p in P]; ys = [p[1] for p in P]
    # bounding box in pixels (pixel centre at (i + 0.5) * SUB), clipped to the screen
    bx0 = max(0, (min(xs) - SUB // 2) // SUB); bx1 = min(W - 1, (max(xs) - SUB // 2) // SUB + 1)
    by0 = max(0, (min(ys) - SUB // 2) // SUB); by1 = min(H - 1, (max(ys) - SUB // 2) // SUB + 1)
    if bx0 > bx1 or by0 > by1:
        return None
    bx0 &= ~1; by0 &= ~1
    cx = bx0 * SUB + SUB // 2; cy = by0 * SUB + SUB // 2
    edges = []
    for i in range(3):
        xa, ya = P[i][0], P[i][1]
        xb, yb = P[(i + 1) % 3][0], P[(i + 1) % 3][1]
        # E(x, y) = (x - xa) * (yb - ya) - (y - ya) * (xb - xa), >= 0 inside (y-down, CCW on screen)
        A = -(yb - ya); B = (xb - xa)
        e = -((cx - xa) * (yb - ya) - (cy - ya) * (xb - xa))
        # top-left rule: a left edge has the inside to its right (A > 0), a top edge is
        # horizontal with the inside below it (A == 0, B > 0); other edges exclude pixels on them
        top_left = A > 0 or (A == 0 and B > 0)
        if not top_left:
            e -= 1
        edges.append((e, A * SUB, B * SUB))
    # attribute planes: solve a(x, y) = a + b x + c y through the snapped vertices
    def plane(k, scale):
        a0_, a1_, a2_ = [Fr(P[i][k]) * scale for i in range(3)]
        X0, Y0 = Fr(P[0][0], SUB), Fr(P[0][1], SUB)
        X1, Y1 = Fr(P[1][0], SUB), Fr(P[1][1], SUB)
        X2, Y2 = Fr(P[2][0], SUB), Fr(P[2][1], SUB)
        det = (X1 - X0) * (Y2 - Y0) - (X2 - X0) * (Y1 - Y0)
        dadx = ((a1_ - a0_) * (Y2 - Y0) - (a2_ - a0_) * (Y1 - Y0)) / det
        dady = ((a2_ - a0_) * (X1 - X0) - (a1_ - a0_) * (X2 - X0)) / det
        org = a0_ + dadx * (Fr(cx, SUB) - X0) + dady * (Fr(cy, SUB) - Y0)
        return fx(org), fx(dadx), fx(dady)
    zp = plane(2, 65535)
    up = plane(3, 1)         # u, v in 16.16; the shader gets bits [23:8] (8.8)
    vp = plane(4, 1)
    for (e, a, b) in edges:
        lim = 1 << (EW - 1)
        for val in (e, e + a * (bx1 - bx0 + 1) + b * (by1 - by0 + 1), a, b):
            assert -lim <= val < lim, "edge function out of range"
    m = lambda v: v & ((1 << 32) - 1)
    if BAND:
        writes = [(2, bx0 | (bx1 << 16)), (25, by0 | (by1 << 16))]
    else:
        writes = [(2, bx0 | (bx1 << 8) | (by0 << 16) | (by1 << 24))]
    planes = [zp, up, vp]
    if GEN and BAND:
        # vertex-form edges (raster ATTR = 0, band_ctl.sv): {ya, xa} and {B, A} per edge; the
        # band control computes e and the steps
        h = lambda v: v & 0xFFFF
        for i in range(3):
            xa, ya = P[i][0], P[i][1]
            xb, yb = P[(i + 1) % 3][0], P[(i + 1) % 3][1]
            writes += [(3 + i, h(xa) | (h(ya) << 16))]
        for i in range(3):
            xa, ya = P[i][0], P[i][1]
            xb, yb = P[(i + 1) % 3][0], P[(i + 1) % 3][1]
            writes += [(6 + i, h(ya - yb) | (h(xb - xa) << 16))]
    else:
        writes += [(3 + i, m(edges[i][0])) for i in range(3)]
        writes += [(6 + i, m(edges[i][1])) for i in range(3)]
        writes += [(9 + i, m(edges[i][2])) for i in range(3)]
    if GEN:
        # the shader evaluates A(x, y) = a0 + dx x + dy y at the pixel index (x, y) in FP32-18:
        # z as z * 65535 - 32768 (int16 after FCVT, the shader adds 0x8000), u, v in 8.8.
        # Constant words (CDATA, register 12): a0, dx, dy for z, then u, then v.
        gp = []
        for (k, scale, off) in ((2, 65535, -32768), (3, 256, 0), (4, 256, 0)):
            a0_, a1_, a2_ = [Fr(P[i][k]) * scale for i in range(3)]
            X0, Y0 = Fr(P[0][0], SUB), Fr(P[0][1], SUB)
            X1, Y1 = Fr(P[1][0], SUB), Fr(P[1][1], SUB)
            X2, Y2 = Fr(P[2][0], SUB), Fr(P[2][1], SUB)
            det = (X1 - X0) * (Y2 - Y0) - (X2 - X0) * (Y1 - Y0)
            dadx = ((a1_ - a0_) * (Y2 - Y0) - (a2_ - a0_) * (Y1 - Y0)) / det
            dady = ((a2_ - a0_) * (X1 - X0) - (a1_ - a0_) * (X2 - X0)) / det
            org = a0_ + dadx * (Fr(1, 2) - X0) + dady * (Fr(1, 2) - Y0) + off   # pixel (0, 0) centre
            gp.append(tuple(fp32(v) for v in (org, dadx, dady)))
        writes += [(12, w) for pl in gp for w in pl]
        writes += [(1, 1)]
        return writes, dict(box=(bx0, bx1, by0, by1), edges=edges, planes=planes, gplanes=gp)
    writes += [(12 + i, planes[i][0]) for i in range(3)]
    writes += [(15 + i, planes[i][1]) for i in range(3)]
    writes += [(18 + i, planes[i][2]) for i in range(3)]
    writes += [(1, 1)]
    return writes, dict(box=(bx0, bx1, by0, by1), edges=edges, planes=planes)


# ----------------------------------------------------------------------------------------
# Shaders
# ----------------------------------------------------------------------------------------
SHADERS = {
    # texture only; EMITR sends the quad to the ROP and ends the warp
    "tex": """
        TEX R6, R2, R3
        EMITR R6, R1
    """,
    # texture, then fade with depth: each RGB565 channel times f / 32, f = 32 - (z >> 12)
    # (near pixels keep their colour, the farthest drop to about half). CSCALE does the
    # per-channel multiply. The constants are loaded once per warp: later quads start at
    # "main" (register ENTRY).
    "fog": """
        CONST R7, 12
        CONST R9, 32
    main:
        TEX R6, R2, R3
        SHR R8, R1, R7       ; z >> 12   (0..15)
        SUB R8, R9, R8       ; f = 32 - (z >> 12)
        CSCALE R6, R6, R8
        EMITR R6, R1
    """,
    # the same fog in plain integer ops (unpack, multiply, repack): 18 instructions a quad
    "fog_ops": """
        CONST R7, 12
        CONST R9, 32
        CONST R16, 11
        CONST R10, 31
        CONST R11, 63
        CONST R13, 5
    main:
        TEX R6, R2, R3
        SHR R8, R1, R7
        SUB R8, R9, R8
        SHR R12, R6, R16
        MUL R12, R12, R8
        SHR R12, R12, R13
        SHL R12, R12, R16
        SHR R14, R6, R13
        AND R14, R14, R11
        MUL R14, R14, R8
        SHR R14, R14, R13
        SHL R14, R14, R13
        AND R15, R6, R10
        MUL R15, R15, R8
        SHR R15, R15, R13
        OR R6, R12, R14
        OR R6, R6, R15
        EMITR R6, R1
    """,
    # perspective-correct texture: the scanner interpolates q = 1/w (normalized to the
    # scene's nearest vertex, in the z slot), s = u q and t = v q (6.10 in R2, R3). The shader
    # turns q back into w with FRCP (FP32-18) and multiplies in fixed point:
    # w_fix = 2048 / q (4.11), u = (s * w_fix) >> 16 << 3 (8.8). Depth is 1/w: 0xFFFF - q.
    "persp": """
        CONST R7, 1
        CONST R15, 3
        CONST R12, 0xFE00     ; K = 32767 * 2048 as FP32-18 (0x4C7FFE00), low half
        CONST R13, 0x4C7F     ; high half
        CONST R18, 0xFFFF
    main:
        SHR R8, R1, R7        ; q15 = q16 >> 1
        FCVT.32 R10, R8, 0    ; float
        FRCP.32 R10, R10      ; 1 / q15
        FMUL.32 R10, R10, R12 ; w * 2048
        FCVT.32 R8, R10, 1    ; w_fix (int16)
        MULHU R14, R2, R8
        SHL R14, R14, R15     ; u (8.8)
        MULHU R16, R3, R8
        SHL R16, R16, R15     ; v (8.8)
        TEX R6, R14, R16
        SUB R17, R18, R1      ; depth
        EMITR R6, R17
    """,
}

# timing stand-in for correcting once per quad: the same shader without the FP part, with
# R4 (the quad's x here, NPRE=4) where the scanner's per-quad w_fix would be. The picture
# is wrong; only the cycle count means something.
SHADERS["persp_q_timing"] = """
        CONST R15, 3
        CONST R18, 0xFFFF
    main:
        MULHU R14, R2, R4
        SHL R14, R14, R15
        MULHU R16, R3, R4
        SHL R16, R16, R15
        TEX R6, R14, R16
        SUB R17, R18, R1
        EMITR R6, R17
"""

# for textures up to 256 texels: s = u q (not 4 u q), so the shift is 5 (u = (s w_fix) >> 16 << 5)
SHADERS["persp8"] = SHADERS["persp"].replace("CONST R15, 3", "CONST R15, 5")

PERSP_K = 0x4C7FFE00


def persp_model(q16, s, t, sh=3):
    """bit-exact model of the persp shader's arithmetic: (u, v) in 8.8 and the depth"""
    sys.path.insert(0, os.path.join(ROOT, 'sim', 'fpu'))
    import check as C
    import frcp_model as R
    q15 = q16 >> 1
    f = C.ref(0xE, 1, 0, q15, 0, 1, 0)[1]
    r = R.frcp(f, 1)
    w = C.ref(0xC, 1, 0, r, PERSP_K, 1, 0)[1]
    wi = C.ref(0xE, 1, 1, w, 0, 1, 0)[1] & 0xFFFF
    u = (((s * wi) >> 16) << sh) & 0xFFFF
    v = (((t * wi) >> 16) << sh) & 0xFFFF
    return u, v, (0xFFFF - q16) & 0xFFFF


# General shading (raster ATTR = 0, GEN=1): the launcher preloads R1 the triangle's constant
# block, R2 x, R3 y (lane's pixel); the shader evaluates z, u, v from the planes there. LDC
# reads one 16-bit half (k even: low), so an FP32-18 constant takes two (a register pair).
def _gplane(dst, w):
    """attribute plane at constant words w (a0), w + 1 (dx), w + 2 (dy) -> int16 in dst"""
    ld = lambda r, word: f"        LDC R{r}, R1, #{2 * word}\n        LDC R{r + 1}, R1, #{2 * word + 1}\n"
    if FMA:
        return (ld(8, w) + f"        FMA.32 R8, R4, R8, #{w + 1}\n        FMA.32 R8, R6, R8, #{w + 2}\n"
                f"        FCVT.32 {dst}, R8, 1\n")
    return (ld(8, w + 1) + ld(10, w + 2) + ld(12, w) +
            "        FMUL.32 R8, R8, R4\n        FMUL.32 R10, R10, R6\n        FADD.32 R8, R8, R10\n        FADD.32 R8, R8, R12\n"
            f"        FCVT.32 {dst}, R8, 1\n")
def _gxyz_src():
    return ("        CONST R15, 0x8000\n    main:\n        FCVT.32 R4, R2, 0\n        FCVT.32 R6, R3, 0\n" +
            _gplane("R14", 0) + "        ADD R14, R14, R15\n" + _gplane("R16", 3) + _gplane("R17", 6))
def _gtexc_src():
    """gtex keeping the plane slopes in registers while a warp stays on one triangle: R0 holds
    the constant base they came from; a quad of another triangle reloads them (12 LDC). Same
    FP ops in the same order as gtex (bit-exact with gen_attrs)."""
    slope = {0: (16, 18), 1: (20, 22), 2: (24, 26)}       # plane -> (dx pair, dy pair)
    L = ["CONST R15, 0x8000", "CONST R0, 0xFFFF", "main:", "FCVT.32 R4, R3, 0", "FCVT.32 R2, R2, 0",
         "CMP R1, R0", "BRZ have", "OR R0, R1, R1"]
    for k, (rx, ry) in slope.items():
        for r, wd in ((rx, 3 * k + 1), (ry, 3 * k + 2)):
            L += [f"LDC R{r}, R1, #{2 * wd}", f"LDC R{r + 1}, R1, #{2 * wd + 1}"]
    L += ["have:"]
    def plane(dst, k):
        rx, ry = slope[k]
        return [f"LDC R10, R1, #{6 * k}", f"LDC R11, R1, #{6 * k + 1}",
                f"FMUL.32 R6, R{rx}, R2", f"FMUL.32 R8, R{ry}, R4",
                "FADD.32 R6, R6, R8", "FADD.32 R6, R6, R10", f"FCVT.32 {dst}, R6, 1"]
    L += plane("R12", 1) + plane("R13", 2) + ["TEX R12, R12, R13"] + plane("R14", 0)
    L += ["ADD R14, R14, R15", "EMITR R12, R14"]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


def _gtexcs_src(cached=True):
    """gtexc / gtex with the three planes interleaved, each on its own registers, so a
    scoreboard can overlap them (same FP ops per plane, in the same order: bit-exact).
    Pairs: x R2, y R4; plane z R6 + R8, u R10 + R12, v reuses x / y (their last use)."""
    L = ["CONST R28, 0x8000"]
    if cached:
        L += ["CONST R0, 0xFFFF"]
    L += ["main:", "FCVT.32 R4, R3, 0", "FCVT.32 R2, R2, 0"]
    if cached:
        L += ["CMP R1, R0", "BRZ have", "OR R0, R1, R1"]
        for k, (rx, ry) in {0: (16, 18), 1: (20, 22), 2: (24, 26)}.items():
            for r, wd in ((rx, 3 * k + 1), (ry, 3 * k + 2)):
                L += [f"LDC R{r}, R1, #{2 * wd}", f"LDC R{r + 1}, R1, #{2 * wd + 1}"]
        L += ["have:"]
    else:
        for k, (rx, ry) in {0: (16, 18), 1: (20, 22), 2: (24, 26)}.items():
            for r, wd in ((rx, 3 * k + 1), (ry, 3 * k + 2)):
                L += [f"LDC R{r}, R1, #{2 * wd}", f"LDC R{r + 1}, R1, #{2 * wd + 1}"]
    L += ["FMUL.32 R6, R16, R2", "FMUL.32 R10, R20, R2", "FMUL.32 R8, R18, R4", "FMUL.32 R12, R22, R4",
          "FMUL.32 R2, R24, R2", "FMUL.32 R4, R26, R4",
          "FADD.32 R6, R6, R8", "FADD.32 R10, R10, R12", "FADD.32 R2, R2, R4",
          "LDC R8, R1, #0", "LDC R9, R1, #1", "LDC R12, R1, #6", "LDC R13, R1, #7", "LDC R4, R1, #12", "LDC R5, R1, #13",
          "FADD.32 R6, R6, R8", "FADD.32 R10, R10, R12", "FADD.32 R2, R2, R4",
          "FCVT.32 R12, R10, 1", "FCVT.32 R13, R2, 1", "FCVT.32 R14, R6, 1", "ADD R14, R14, R28",
          "TEX R12, R12, R13", "EMITR R12, R14"]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


def _gtexq_src():
    """gtexf with x, y already in F0, F1 (raster FPIN), the constant term from the constant memory (FMAC) and the depth's offset
    in the EMIT: 11 instructions instead of 17, the same FP operations (bit-exact). FMA only; preload count 2."""
    L = ["main:", "FMAC.32 F11, F0, #1", "FMAC.32 F12, F0, #4", "FMAC.32 F15, F0, #7",
         "FMA.32 F11, F1, F11, #2", "FMA.32 F12, F1, F12, #5", "FMA.32 F15, F1, F15, #8",
         "FCVT.32 R12, F12, 1", "FCVT.32 R13, F15, 1", "FCVT.32 R14, F11, 1", "TEX R12, R12, R13", "EMITRZ R12, R14"]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


def _gtexi_src():
    """gtexq with the three FCVT inside the last FMAs (FMAI): 8 instructions"""
    L = ["main:", "FMAC.32 F11, F0, #1", "FMAC.32 F12, F0, #4", "FMAC.32 F15, F0, #7",
         "FMAI.32 R14, F1, F11, #2", "FMAI.32 R12, F1, F12, #5", "FMAI.32 R13, F1, F15, #8",
         "TEX R12, R12, R13", "EMITRZ R12, R14"]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


def _gtexh_src():
    """gtexi's picture at the cost of a shadow and toon shader: four more planes, two more texture reads, each after the last one (shadow depth,
    then the ramp), a chain of colour arithmetic. All of it ends in R21 - R21, added to the colour, so the frame stays gtexi's"""
    L = ["main:", "FMAC.32 F11, F0, #1", "FMAC.32 F12, F0, #4", "FMAC.32 F15, F0, #7",
         "FMAC.32 F2, F0, #1", "FMAC.32 F3, F0, #4", "FMAC.32 F4, F0, #7", "FMAC.32 F5, F0, #4",
         "FMAI.32 R14, F1, F11, #2", "FMAI.32 R12, F1, F12, #5", "FMAI.32 R13, F1, F15, #8",
         "FMAI.32 R16, F1, F3, #5", "FMAI.32 R17, F1, F4, #8", "FMA.32 F6, F1, F2, #2", "FMA.32 F7, F1, F5, #5",
         "TEX R12, R12, R13", "TEX R18, R16, R17", "FCVT.32 F8, R18, 0", "FADD.32 F8, F8, F6", "FMUL.32 F8, F8, F7", "FCVT.32 R19, F8, 1",
         "TEX R20, R19, R17", "FCVT.32 F9, R20, 0", "FCVT.32 F10, R12, 0"]
    for c in (16, 17, 18):                         # a channel: light, shadow, ramp
        L += [f"FMUL.32 F{c}, F9, F7", f"FADD.32 F{c}, F{c}, F10", f"FMUL.32 F{c}, F{c}, F6", f"FADD.32 F{c}, F{c}, F8"]
    L += ["FADD.32 F16, F16, F17", "FADD.32 F16, F16, F18", "FCVT.32 R21, F16, 1", "SUB R21, R21, R21", "ADD R12, R12, R21", "EMITRZ R12, R14"]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


TOON_THR = 0.2                       # N . L below which a pixel is in the shade
TOON_K = (0x39E7, 0x00E3)            # what the shade takes off: 1/4 of every colour, 1/8 more of green and blue (SHADE in core_pipe_wide.sv)


def _gtoon_src():
    """gtexi with a fourth plane, the light N . L worked out at the vertices (2^13 = 1): against a threshold; the shade is darker and warmer (SHADE)"""
    L = [f"CONST R24, #{int(TOON_THR * 8192)}",
         "main:", "FMAC.32 F11, F0, #1", "FMAC.32 F12, F0, #4", "FMAC.32 F15, F0, #7", "FMAC.32 F10, F0, #10",
         "FMAI.32 R14, F1, F11, #2", "FMAI.32 R12, F1, F12, #5", "FMAI.32 R13, F1, F15, #8", "FMAI.32 R15, F1, F10, #11",
         "TEX R12, R12, R13", "SUB R15, R15, R24", "SHADE R12, R12, R15", "EMITRZ R12, R14"]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


SELF = None                           # the self-shadow (syn/host/run_frame.py SELF=1): the shader's 12 numbers, what a pixel looks up, the map's place in the texture
SELF_REG = ("g", "ua", "uc", "ud", "va", "vb", "vc", "vd", "da", "db", "dc", "dd")


SELF_C = ("uc", "ua", "vc", "va", "vb", "dc", "da", "db", "one")       # the frame's constants 16 .. (raster.sv register 12)


def _gself_src(num):
    """gtoon and a look into a map of depths seen from the light, in an unused part of the texture. num: 12 numbers (FP32 words) of the frame:
    t = 1 / (depth + g) goes back to the eye's distance; u = (ua X + uc) t + ud, v and d = (a X + b Y + c) t + d: the pixel's texel in the map and its
    own depth from the light, less a margin (the map lies so that u does not need Y). No instruction of its own (FPIN: R2, R3 are X, Y); the products'
    numbers and 1 are constants 16 .. 24 of the frame (SELF_C), so a product and a sum are one instruction"""
    n = dict(zip(SELF_REG, num)); c = lambda x: 16 + SELF_C.index(x); L = []
    reg = {"g": "F16", "ud": "F17", "vd": "F18", "dd": "F19"}
    for k, f in reg.items():
        L += [f"CONST.F {f}, #{n[k][0]}", f"CONST.F F28, #{n[k][1]}", f"FADD.32 {f}, {f}, F28"]
    t = [x.strip() for x in _gtoon_src().strip().split("\n")]
    k = next(k for k, x in enumerate(t) if x.startswith("SUB R15"))
    L += t[:k + 1] + ["FCVT.32 F2, R2, 0", "FCVT.32 F3, R3, 0", "FCVT.32 F4, R14, 0", "FADD.32 F4, F4, F16", "FRCP.32 F4, F4"]
    for f, x, r in (("F5", "u", "R5"), ("F6", "v", "R6"), ("F7", "d", "R7")):
        L += [f"FMAC.32 {f}, F2, #{c(x + 'a')}"] + ([f"FMA.32 {f}, F3, {f}, #{c(x + 'b')}"] if x != "u" else []) + [f"FMUL.32 {f}, {f}, F4", f"FMAI.32 {r}, {f}, {reg[x + 'd']}, #{c('one')}"]
    L += ["TEX R8, R5, R6", "SUB R8, R8, R7", "OR R15, R15, R8", *t[k + 1:]]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


def _gselfx_src():
    """gself with the texel and the depth from the light as three planes more of the triangle (constants 16 .. 24: band_ctl ext)"""
    t = [x.strip() for x in _gtoon_src().strip().split("\n")]
    j = t.index("TEX R12, R12, R13"); k = next(k for k, x in enumerate(t) if x.startswith("SUB R15"))
    L = t[:j] + ["FMAC.32 F2, F0, #17", "FMAC.32 F3, F0, #20", "FMAC.32 F4, F0, #23", "FMAI.32 R5, F1, F2, #18", "FMAI.32 R6, F1, F3, #21", "FMAI.32 R7, F1, F4, #24"]
    L += t[j:k + 1] + ["TEX R8, R5, R6", "SUB R8, R8, R7", "OR R15, R15, R8", *t[k + 1:]]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


def _gdepth_src():
    """the depth as the colour (int16), for the map"""
    return "    main:\n        FMAC.32 F11, F0, #1\n        FMAI.32 R14, F1, F11, #2\n        EMITRZ R14, R14\n"


def toon_model(texel, light):
    return (texel - (((texel >> 2) & TOON_K[0]) + ((texel >> 3) & TOON_K[1])) * (((light - int(TOON_THR * 8192)) & 0xFFFF) >> 15)) & 0xFFFF


def _gtexf_src(cached=False):
    """gtex for FPRF (FP registers F0..F31): every constant in its own F register (LDC.F), the
    three planes interleaved; cached: the nine constants stay while R0 == R1. Same FP ops per
    plane in the same order as gtex (bit-exact)."""
    L = ["CONST R28, 0x8000"] + (["CONST R0, 0xFFFF"] if cached else [])
    L += ["main:", "FCVT.32 F0, R2, 0", "FCVT.32 F1, R3, 0"]
    if FMA:     # rs * C[k] + rt: per plane a0 from LDC.F, then x dx + a0, y dy + that (gen_attrs)
        lds = [f"LDC.F F{r}, R1, #{wd}" for r, wd in ((8, 0), (9, 3), (10, 6))]
        L += (["CMP R1, R0", "BRZ have", "OR R0, R1, R1"] + lds + ["have:"]) if cached else lds
        L += ["FMA.32 F11, F0, F8, #1", "FMA.32 F12, F0, F9, #4", "FMA.32 F15, F0, F10, #7",
              "FMA.32 F11, F1, F11, #2", "FMA.32 F12, F1, F12, #5", "FMA.32 F15, F1, F15, #8",
              "FCVT.32 R12, F12, 1", "FCVT.32 R13, F15, 1", "FCVT.32 R14, F11, 1", "ADD R14, R14, R28",
              "TEX R12, R12, R13", "EMITR R12, R14"]
        return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"
    lds = [f"LDC.F F{r}, R1, #{wd}" for r, wd in ((2, 1), (3, 2), (4, 4), (5, 5), (6, 7), (7, 8), (8, 0), (9, 3), (10, 6))]
    if cached:
        L += ["CMP R1, R0", "BRZ have", "OR R0, R1, R1"] + lds + ["have:"]
    else:
        L += lds
    L += ["FMUL.32 F11, F2, F0", "FMUL.32 F12, F4, F0", "FMUL.32 F13, F3, F1", "FMUL.32 F14, F5, F1",
          "FMUL.32 F15, F6, F0", "FMUL.32 F16, F7, F1",
          "FADD.32 F11, F11, F13", "FADD.32 F12, F12, F14", "FADD.32 F15, F15, F16",
          "FADD.32 F11, F11, F8", "FADD.32 F12, F12, F9", "FADD.32 F15, F15, F10",
          "FCVT.32 R12, F12, 1", "FCVT.32 R13, F15, 1", "FCVT.32 R14, F11, 1", "ADD R14, R14, R28",
          "TEX R12, R12, R13", "EMITR R12, R14"]
    return "\n".join("        " + x if not x.endswith(":") else "    " + x for x in L) + "\n"


SHADER_LAT = (9, 4, 30)      # sim/sched.py: assumed FP, integer, load latency
SHADER_BIAS = 24             # ... and the weight of the written order


def gen_shaders():
    SHADERS["gtexf"] = _gtexf_src(False)
    SHADERS["gtexq"] = _gtexq_src()
    SHADERS["gtexi"] = _gtexi_src()
    SHADERS["gtexh"] = _gtexh_src()
    SHADERS["gtoon"] = _gtoon_src()
    SHADERS["gdepth"] = _gdepth_src()
    if SELF:
        if SELF.get("ext"):
            SHADERS["gselfx"] = _gselfx_src()
        else:
            SHADERS["gself"] = _gself_src(SELF["num"])
    # gtexcf (and gtexc, gtexcs): R1 is the slot (one of 8) of the constants, so R1 == R0 can also be
    # another triangle in the same slot: right only while a warp never sits out 8 triangles
    SHADERS["gtexcf"] = _gtexf_src(True)
    # gtexf with a wait of about 1000 cycles before it reads its constants (test of the slots' reuse)
    SHADERS["gslow"] = SHADERS["gtexf"].replace("main:\n", "main:\n        CONST R20, 0\n        CONST R21, 1\n"
        "        CONST R22, 100\n    wait:\n        ADD R20, R20, R21\n        CMP R20, R22\n        BRn wait\n")
    SHADERS["gtexcs"] = _gtexcs_src(True)
    SHADERS["gtexs"] = _gtexcs_src(False)
    SHADERS["gtexc"] = _gtexc_src()
    g = _gxyz_src()
    SHADERS["gtex"] = g + "        TEX R18, R16, R17\n        EMITR R18, R14\n"
    SHADERS["gfog"] = ("        CONST R19, 12\n        CONST R20, 32\n" + g +
        "        TEX R18, R16, R17\n        SHR R21, R14, R19\n        SUB R21, R20, R21\n        CSCALE R18, R18, R21\n        EMITR R18, R14\n")


_cvt_cache = {}


def gen_attrs(gp, px, py, org=None):
    """the gtex / gfog shaders' arithmetic, bit-exact: z (unsigned 16), u, v (8.8)"""
    C = _fpu()
    def cvt(i):
        if i not in _cvt_cache:
            _cvt_cache[i] = C.ref(0xE, 1, 0, i, 0, 1, 0)[1]
        return _cvt_cache[i]
    # org: planes from the triangle's first vertex (12.4), the pixel's centre relative to it (run_setup.py)
    xf, yf = (cvt(px), cvt(py)) if org is None else (cvt((16 * px + 8 - org[0]) & 0xFFFF), cvt((16 * py + 8 - org[1]) & 0xFFFF))
    out = []
    for (a0, dx, dy) in gp:
        if FMA:
            t = C.ref(0xA, 1, 0, C.ref(0xC, 1, 0, xf, dx, 1, 0)[1], a0, 1, 0)[1]
            t = C.ref(0xA, 1, 0, C.ref(0xC, 1, 0, yf, dy, 1, 0)[1], t, 1, 0)[1]
        else:
            t1 = C.ref(0xC, 1, 0, dx, xf, 1, 0)[1]
            t2 = C.ref(0xC, 1, 0, dy, yf, 1, 0)[1]
            t = C.ref(0xA, 1, 0, t1, t2, 1, 0)[1]
            t = C.ref(0xA, 1, 0, t, a0, 1, 0)[1]
        out.append(C.ref(0xE, 1, 1, t, 0, 1, 0)[1] & 0xFFFF)
    return ((out[0] + 0x8000) & 0xFFFF, *out[1:])               # (and the light, gtoon's fourth plane)


def shade_model(name, texel, z):
    if name in ("tex", "gtex", "gtexc", "gtexs", "gtexcs", "gtexf", "gtexq", "gtexi", "gtexh", "gtoon", "gself", "gselfx", "gdepth", "gtexcf", "gslow"):          # (gtoon: toon_model does the rest)
        return texel
    if name in ("fog", "fog_ops", "gfog"):
        f = 32 - (z >> 12)
        r = (((texel >> 11) * f) >> 5) << 11
        g = (((((texel >> 5) & 63) * f) >> 5) << 5) & 0xFFFF
        b = ((texel & 31) * f) >> 5
        return (r | g | b) & 0xFFFF
    raise ValueError(name)


# ----------------------------------------------------------------------------------------
# Bit-exact model of scanner + shader + ROP
# ----------------------------------------------------------------------------------------
def s32(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


TEXLW = TEXLH = 6
BAND = 0


def model(tris, tex, shader, clear=0x0000, ties=None):
    """the frame, the first of two triangles of the same depth in front; ties (a dict) gets the colours of the others"""
    zb = [0xFFFF] * (W * H)
    cb = [clear] * (W * H)
    for t in tris:
        bx0, bx1, by0, by1 = t['box']
        for py in range(by0, by1 + 1):
            for px in range(bx0, bx1 + 1):
                dx, dy = px - bx0, py - by0
                inside = all(s32(e + a * dx + b * dy, EW) >= 0 for (e, a, b) in t['edges'])
                if not inside:
                    continue
                if GEN:
                    z, u, v, *li = gen_attrs(t['gplanes'], px, py, t.get('org'))
                else:
                    vals = [(o + a * dx + b * dy) & M32 for (o, a, b) in t['planes']]
                    z = vals[0] >> 16
                    u = (vals[1] >> 8) & 0xFFFF
                    v = (vals[2] >> 8) & 0xFFFF
                if shader in ("persp", "persp8"):
                    u, v, z = persp_model(z, u, v, 5 if shader == "persp8" else 3)
                texel = tex[(((v >> 8) & ((1 << TEXLH) - 1)) << TEXLW) | ((u >> 8) & ((1 << TEXLW) - 1))]
                c = texel if shader in ("persp", "persp8") else shade_model(shader, texel, z)
                if shader == "gtoon":
                    c = toon_model(c, li[0])
                elif shader == "gselfx":
                    tu, tv = (u >> 8) & 255, (v >> 8) & 255; x0, y0, mw, mh = SELF["at"]
                    assert not (x0 <= tu < x0 + mw and y0 <= tv < y0 + mh), f"texel {tu}, {tv} is in the map"
                    if len(li) > 1:           # (an outline or a shadow on the floor: its light is 0 anyway)
                        assert x0 <= li[1] >> 8 < x0 + mw and y0 <= li[2] >> 8 < y0 + mh, f"{li[1:]} at {px}, {py}: outside the map"
                    c = toon_model(c, 0 if len(li) > 1 and ((tex[(li[2] >> 8) << 8 | li[1] >> 8] - li[3]) & 0xFFFF) >> 15 else li[0])
                elif shader == "gself":
                    tu, tv = (u >> 8) & 255, (v >> 8) & 255; x0, y0, mw, mh = SELF["at"]
                    assert not (x0 <= tu < x0 + mw and y0 <= tv < y0 + mh), f"texel {tu}, {tv} is in the map"
                    mu, mv, md = SELF["look"](px, py, z)
                    c = toon_model(c, 0 if ((tex[(mv >> 8) << 8 | mu >> 8] - md) & 0xFFFF) >> 15 else li[0])
                elif shader == "gdepth":
                    c = z ^ 0x8000
                i = py * W + px
                if z < zb[i]:
                    zb[i] = z
                    cb[i] = c
                    if ties is not None:
                        ties.pop(i, None)
                elif ties is not None and z == zb[i]:
                    ties.setdefault(i, set()).add(c)
    return cb


# ----------------------------------------------------------------------------------------
# Scenes
# ----------------------------------------------------------------------------------------
def scene_basic():
    """a floor (two triangles, far at the top) and three triangles: two cut through each
    other in depth, so the Z test decides pixel by pixel along a line, and one stands in
    front, partly off the right edge of the screen"""
    tris = []
    # floor: z 0.95 at the top -> 0.6 at the bottom, grey checker tile
    a = (2, 34, 0.95, 0.5, 0.5); b = (126, 34, 0.95, 31.5, 0.5)
    c = (126, 95, 0.60, 31.5, 31.5); d = (2, 95, 0.60, 0.5, 31.5)
    tris += [(a, b, c), (a, c, d)]
    # orange: near at the left, far at the right
    tris.append(((8, 6, 0.20, 32.5, 0.5), (92, 30, 0.85, 63.5, 0.5), (26, 84, 0.30, 32.5, 31.5)))
    # cyan: far at the left, near at the right
    tris.append(((38, 22, 0.90, 0.5, 32.5), (120, 8, 0.15, 31.5, 32.5), (98, 86, 0.25, 31.5, 63.5)))
    # green "GPU" panel in front of everything, partly off the right edge
    tris.append(((84, 58, 0.05, 32.5, 33.5), (140, 58, 0.05, 63.5, 33.5), (84, 92, 0.05, 32.5, 63.5)))
    return tris


def scene_many():
    """NTRI small triangles (seeded), each about SIZE pixels across, at random places and
    depths, for measuring the cost per triangle"""
    import random
    rnd = random.Random(int(os.environ.get("SEED", "1")))
    n = int(os.environ.get("NTRI", "400")); s = float(os.environ.get("SIZE", "4"))
    tris = []
    for _ in range(n):
        cx = rnd.uniform(s, W - s); cy = rnd.uniform(s, H - s); z = rnd.uniform(0.05, 0.95)
        tu = rnd.choice((0, 32)); tv = rnd.choice((0, 32))
        pts = []
        for k in range(3):
            import math
            a = rnd.uniform(0, 2 * math.pi)
            r = s * rnd.uniform(0.4, 0.75)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a), z, tu + rnd.uniform(0.5, 31.5), tv + rnd.uniform(0.5, 31.5)))
        tris.append(tuple(pts))
    return tris


def scene_floor():
    """a checkered floor seen at a slant: y = -1, view depth w from 1.5 to 12, two triangles.
    Vertices are (x, y, w, u, v): the third value is the view depth, see main()"""
    f = 60.0
    def P(x, wz, u, v):
        return (W / 2 + f * x / wz, H / 2 + f * 1.0 / wz, wz, u, v)
    a = P(-3, 12.0, 0.5, 0.5); b = P(3, 12.0, 31.5, 0.5)
    c = P(3, 1.5, 31.5, 31.5); d = P(-3, 1.5, 0.5, 31.5)
    return [(a, b, c), (a, c, d)]


def scene_slots():
    """runs of 24 triangles without a pixel (slivers between the pixel centres, so they pass the box
    test) after each small textured one: constant slots go round while a warp still draws"""
    tris = []
    for g in range(12):
        x = 6 + 9 * g; y = 40.0
        tris.append(((x, y, 0.5, 0.5, 0.5), (x + 6, y, 0.5, 31.5, 0.5), (x, y + 5, 0.5, 0.5, 31.5)))
        for k in range(24):
            tris.append(((x + 0.55, y + 0.55, 0.3, 32.5, 32.5), (x + 0.8, y + 0.55, 0.3, 63.5, 32.5), (x + 0.55, y + 0.8, 0.3, 32.5, 63.5)))
    return tris


SCENES = {"scene": scene_basic, "many": scene_many, "floor": scene_floor, "slots": scene_slots}
W_SCENES = {"floor"}            # vertices carry the view depth w instead of z


def scene_bigfloor():
    """the slanted floor with a big texture: 8 repeats of 32 texels in u, far side at w = 12"""
    f = 60.0
    n = 1 << TEXLW
    def P(x, wz, u, v):
        return (W / 2 + f * x / wz, H / 2 + f * 1.0 / wz, wz, u, v)
    a = P(-3, 12.0, 0.5, 0.5); b = P(3, 12.0, n - 0.5, 0.5)
    c = P(3, 1.5, n - 0.5, n - 0.5); d = P(-3, 1.5, 0.5, n - 0.5)
    return [(a, b, c), (a, c, d)]


SCENES["bigfloor"] = scene_bigfloor
W_SCENES.add("bigfloor")


def main():
    global TEXLW, TEXLH, BAND, W, H, EW, GEN, FMA
    env = os.environ
    texc = int(env.get("TEXC", "0"))
    BAND = int(env.get("BAND", "0"))
    GEN = int(env.get("GEN", "0"))
    FMA = int(env.get("FMA", "0"))
    gen_shaders()
    bhb = int(env.get("BHB", "3")); pp = int(env.get("PP", "1"))
    if BAND:
        texc = 1
        EW = 28
    TEXLW = TEXLH = int(env.get("TEXLOG", "6"))
    scene = env.get("SCENE", "scene")
    shader = env.get("SHADER", "tex")
    assert bool(GEN) == shader.startswith("g"), "shaders g* read a constant block: they need GEN=1, the others GEN=0"
    assert BAND or not GEN, "GEN=1 needs BAND=1: only band_ctl turns the vertex-form edges into the scanner's"
    warps = int(env.get("WARPS", "4"))
    fpl = int(env.get("FP_LANES", "2"))
    logic = int(env.get("LOGIC", "1"))
    out = env.get("OUT", os.path.join(ROOT, "sim", "build", f"raster_{scene}_{shader}_w{warps}"))
    os.makedirs(out, exist_ok=True)

    tex = make_texture() if TEXLW == 6 else make_texture_big(TEXLW)
    if scene == "mmd":
        # model1052 as syn/host/run_setup.py builds it (vertex kernel model, 128 x 128 texture);
        # host setup here, for render timing and stats (BAND only)
        sys.path.insert(0, os.path.join(ROOT, "syn", "host"))
        import run_setup
        mv, mtl, tex, TEXLW = run_setup.build_scene(dict(SCENE="mmd"))
        TEXLH = TEXLW
        def s16(v): v &= 0xFFFF; return v - 0x10000 if v & 0x8000 else v
        tris_in = [tuple((s16(mv[i][0]) / 16 / 2.5, s16(mv[i][1]) / 16 / 2.5, (mv[i][2] & 0xFFFF) / 65535,
                          us[k] / 256, vs[k] / 256) for k, i in enumerate(idx)) for (idx, us, vs) in mtl]
    else:
        tris_in = SCENES[scene]()
    if scene in W_SCENES:
        wmin = min(p[2] for t in tris_in for p in t); wmax = max(p[2] for t in tris_in for p in t)
        if shader.startswith("persp"):
            # q = 1/w scaled so the nearest vertex has q = 1; s = 4 u q, t = 4 v q (the
            # preload's 8.8 view of them is then 6.10)
            assert wmax / wmin < 16, "w_fix (4.11) needs w / wmin < 16"
            c = 0.999 * wmin          # keeps q16 under 0x10000 at the nearest pixel
            k = 1 if shader == "persp8" else 4
            tris_in = [tuple((x, y, c / wz, k * u * c / wz, k * v * c / wz) for (x, y, wz, u, v) in t)
                       for t in tris_in]
        else:                     # affine: u, v straight, z = depth
            tris_in = [tuple((x, y, 0.05 + 0.9 * (wz - wmin) / (wmax - wmin), u, v) for (x, y, wz, u, v) in t)
                       for t in tris_in]
    if BAND:                      # scenes are drawn for 128 x 96: scale them to 320 x 240
        W, H = 320, 240
        tris_in = [tuple((p[0] * 2.5, p[1] * 2.5) + tuple(p[2:]) for p in t) for t in tris_in]
    sets = [s for s in (setup(t) for t in tris_in) if s]
    prog, labels = asm.assemble(SHADERS[shader], want_labels=True)
    import sbann
    import sched
    prog, _, entry = sched.for_env(prog, SHADERS[shader], env, SHADER_LAT, labels.get("main", 0), SHADER_BIAS)
    prog = sbann.for_env(prog, env)
    with open(os.path.join(out, "prog.hex"), "w") as f:
        f.write("".join(f"{w:08x}\n" for w in prog))
    clear = rgb565(16, 16, 24)
    npre = int(env.get("NPRE", "2" if shader in ("gtexq", "gtexi", "gtexh", "gtoon") else "3"))                  # shaders read R1 z, R2 u, R3 v only
    cmds = [f"00 {1 | (npre << 1):x}"]                # raster mode
    if texc:                                          # texture to SDRAM in tile order
        base = 0x180000
        cmds += [f"1a {base:x}", f"1b {(TEXLH << 4) | TEXLW:x}", f"15 {base:x}"]
        cmds += [f"16 {w:x}" for w in tile_order(tex, TEXLW, TEXLH, int(env.get("TCTS", "2")))]
    else:
        cmds += ["15 0"] + [f"16 {t:x}" for t in tex]     # texture upload
    cmds += [f"18 {entry:x}"]                         # ENTRY: where later quads start
    if BAND:
        # frame at 0, records, bins, active lists; colour for the band clears
        cmds += ["1c 0", "1d 40000", "1e c0000", "1f e0000", f"17 {clear:x}", "i", "c 0"]
        for rep in range(int(env.get("REPEAT", "1"))):
            if rep:
                cmds += [f"c {2 * rep}"]
            cmds += ["01 4", "i"]                     # new frame: empty bins
            for k, (writes, _) in enumerate(sets):
                cmds += ["w"] + [f"{a:02x} {d:x}" for (a, d) in writes]
            cmds += ["w", f"c {2 * rep + 100}", "01 8", "i", f"c {2 * rep + 1}"]   # render all bands
    else:
        cmds += [f"17 {clear:x}", "01 2", "i", "c 0"]     # clear
    for rep in range(0 if BAND else int(env.get("REPEAT", "1"))):    # REPEAT=2: draw again (warm texture cache)
        if rep:
            cmds += [f"17 {clear:x}", "01 2", "i", f"c {2 * rep}"]
        for k, (writes, _) in enumerate(sets):
            cmds += ["w"] + [f"{a:02x} {d:x}" for (a, d) in writes]
        cmds += ["i", f"c {2 * rep + 1}"]
    with open(os.path.join(out, "cmds.txt"), "w") as f:
        f.write("\n".join(cmds) + "\n")
    # the same commands for syn/fpga_raster.sv (texture goes in as BSRAM init data instead)
    fw = ["%010x" % ((0 << 38) | (0 << 32) | 1 | (npre << 1)), "%010x" % ((0 << 38) | (0x17 << 32) | clear),
          "%010x" % ((0 << 38) | (0x18 << 32) | entry),
          "%010x" % ((0 << 38) | (1 << 32) | 2), "%010x" % (2 << 38)]
    for (writes, _) in sets:
        fw.append("%010x" % (1 << 38))
        fw += ["%010x" % ((a << 32) | d) for (a, d) in writes]
    fw += ["%010x" % (2 << 38), "%010x" % (3 << 38)]
    with open(os.path.join(out, "cmd.hex"), "w") as f:
        f.write("\n".join(fw) + "\n")
    with open(os.path.join(out, "tex.hex"), "w") as f:
        f.write("".join(f"{t:04x}\n" for t in tex))
    if texc:
        # syn/band_system.sv: the same command list; the texture words come from its ROM
        bw, k = [], 0
        while k < len(cmds):
            c = cmds[k]
            if c.startswith("16 "):
                n = 0
                while k < len(cmds) and cmds[k].startswith("16 "):
                    n += 1; k += 1
                bw.append("%010x" % ((1 << 37) | n))
                continue
            if c == "w":
                bw.append("%010x" % (1 << 38))
            elif c == "i":
                bw.append("%010x" % (2 << 38))
            elif not c.startswith("c "):
                a_, d_ = c.split()
                bw.append("%010x" % ((int(a_, 16) << 32) | int(d_, 16)))
            k += 1
        bw.append("%010x" % (3 << 38))
        with open(os.path.join(out, "bcmd.hex"), "w") as f:
            f.write("\n".join(bw) + "\n")
        with open(os.path.join(out, "texw.hex"), "w") as f:
            f.write("".join(f"{w:08x}\n" for w in tile_order(tex, TEXLW, TEXLH, int(env.get("TCTS", "2")))))
        print(f"BCMD words={len(bw)}")
    if env.get("NOSIM"):
        return 0

    net = os.path.join(out, "gpu.v")
    srcdir = env.get("SRCDIR", os.path.join(ROOT, "src"))   # a copy of src/ to simulate instead
    srcs = " ".join(sorted(os.path.join(srcdir, x) for x in os.listdir(srcdir) if x.endswith(".sv")))
    G = (f"-G NUM_CORES=1 -G WARPS_PER_CORE={warps} -G PIPELINE=1 -G ICACHE=1 -G WIDE=1 -G FP_LANES={fpl} "
         f"-G RASTER=1 -G LOGIC={logic} -G ICACHE_LINES=128 -G DATA_MEM_DATA_BITS=16 -G PROGRAM_MEM_DATA_BITS=32 -G TEXC={texc} "
         f"-G BAND={BAND} -G BHB={bhb} -G PP={pp} -G FB_W={W} -G FB_H={H} -G ATTR={0 if GEN else 1} -G FMA={env.get('FMAHW', FMA)} "
         f"-G TCTS={env.get('TCTS', '2')} -G TCWAYS={env.get('TCWAYS', '1')}")
    for p in ("HAS_DIV", "RCP", "CSCALE", "RF_BRAM_RS", "RF_BRAM_RT", "FP_IREG", "FP_FPIPE", "SB", "FP16", "FPRF"):   # passed only when set, so the gpu.sv defaults stay otherwise
        if p in env:
            G += f" -G {p}={env[p]}"
    subprocess.run(["yowasp-yosys", "-q", "-p",
                    f"read_slang -j 1 {'-D TINYGPU_STATS ' if env.get('STATS') else ''}--top gpu {G} {srcs}; hierarchy -top gpu; proc; flatten; "
                    f"setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr {net}"], check=True)
    simbin = os.path.join(out, "sim")
    if os.path.exists(os.path.join(out, "fb.hex")):      # no stale result after a hang
        os.remove(os.path.join(out, "fb.hex"))
    extra = [os.path.join(srcdir, "sdram_ctrl.sv"),os.path.join(ROOT, "sim", "sdram", "sdram_model.v")] if (texc or BAND) else []
    subprocess.run([os.path.join(ROOT, "sim", "vcc"), "-g2012"] + (["-DRFSTATS"] if env.get("STATS") else []) +
                   (["-DTB_SD"] if texc or BAND else []) + (["-DTB_TEXC"] if texc else []) + (["-DTB_BAND"] if BAND else []) + ["-P", f"tb.WR1={env.get('WR1', '1')}", "-P", f"tb.TEXC={texc}",
                    "-P", f"tb.BAND={BAND}", "-P", f"tb.FBW={W}", "-P", f"tb.NPIX={W * H}", "-o", simbin,
                    os.path.join(HERE, "tb_raster.v"), net] + extra, check=True)
    r = subprocess.run([os.path.join(ROOT, "sim", "vrun"), simbin], cwd=out, capture_output=True, text=True)
    lines = [l for l in r.stdout.splitlines() if l.startswith(("RESULT", "MARK", "TIMEOUT", "TEXC", "SDRAM", "BAND", "RF ", "RF_BRAM", "SB_"))]
    print("\n".join(lines))

    got = [int(l, 16) for l in open(os.path.join(out, "fb.hex")).read().split()]
    ref = model([s[1] for s in sets], tex, "tex" if shader == "persp_q_timing" else shader, clear)
    bad = sum(1 for a, b in zip(got, ref) if a != b)
    drawn = sum(1 for a in got if a != clear)
    boxq = sum(((t[1]['box'][1] - t[1]['box'][0]) // 2 + 1) * ((t[1]['box'][3] - t[1]['box'][2]) // 2 + 1) for t in sets)
    print(f"STATS box_quads={boxq}")
    print(f"CHECK triangles={len(sets)} pixels={len(got)} drawn={drawn} mismatches={bad}")

    try:
        from PIL import Image
        def to_img(px, scale=4):
            im = Image.new("RGB", (W, H))
            im.putdata([(((c >> 11) & 31) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31) for c in px])
            return im.resize((W * scale, H * scale), Image.NEAREST)
        to_img(got).save(os.path.join(out, "gpu.png"))
        to_img(ref).save(os.path.join(out, "model.png"))
    except ImportError:
        pass
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
