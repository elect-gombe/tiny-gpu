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


def make_texture_gen(lw):
    """the texture syn/band_system.sv makes itself with TEX_GEN = 1 (texel())"""
    n = 1 << lw
    t = []
    for v in range(n):
        for u in range(n):
            b = 0x1f if ((u >> 3) ^ (v >> 3)) & 1 else 0x04
            t.append((((u >> 1) & 31) << 11) | ((v & 63) << 5) | b)
    return t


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
    writes += [(3 + i, m(edges[i][0])) for i in range(3)]
    writes += [(6 + i, m(edges[i][1])) for i in range(3)]
    writes += [(9 + i, m(edges[i][2])) for i in range(3)]
    planes = [zp, up, vp]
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

# General shading (raster ATTR = 0, GEN=1): the launcher preloads R1 the triangle's constant
# block, R2 x, R3 y (lane's pixel); the shader evaluates z, u, v from the planes there.
def _gplane(dst, w):
    """attribute plane at constant words w (a0), w + 1 (dx), w + 2 (dy) -> int16 in dst"""
    if FMA:
        return (f"        LDC.32 R8, R1, #{2 * w}\n        FMA.32 R8, R4, R8, #{w + 1}\n        FMA.32 R8, R6, R8, #{w + 2}\n"
                f"        FCVT.32 {dst}, R8, 1\n")
    return (f"        LDC.32 R8, R1, #{2 * w + 2}\n        LDC.32 R10, R1, #{2 * w + 4}\n        LDC.32 R12, R1, #{2 * w}\n"
            "        FMUL.32 R8, R8, R4\n        FMUL.32 R10, R10, R6\n        FADD.32 R8, R8, R10\n        FADD.32 R8, R8, R12\n"
            f"        FCVT.32 {dst}, R8, 1\n")
def _gxyz_src():
    return ("        CONST R15, 0x8000\n    main:\n        FCVT.32 R4, R2, 0\n        FCVT.32 R6, R3, 0\n" +
         _gplane("R14", 0) + "        ADD R14, R14, R15\n" + _gplane("R16", 3) + _gplane("R17", 6))
def gen_shaders():
    g = _gxyz_src()
    SHADERS["gtex"] = g + "        TEX R18, R16, R17\n        EMITR R18, R14\n"
    SHADERS["gfog"] = ("        CONST R19, 12\n        CONST R20, 32\n" + g +
        "        TEX R18, R16, R17\n        SHR R21, R14, R19\n        SUB R21, R20, R21\n        CSCALE R18, R18, R21\n        EMITR R18, R14\n")
gen_shaders()

# Timing stand-ins for shading in general instructions (attributes from plane equations,
# no z / u / v from the scanner; NPRE=5 gives the quad's x, y in R4, R5). The coefficients are
# made-up constants, so only the cycle counts mean something.
#   attribute A = a0 + dx * x + dy * y in FP32-18: 2 FMUL + 2 FADD, then FCVT to int16
def _plane(dst, a0, dx, dy, t1="R2", t2="R4"):
    return (f"        FMUL.32 {t1}, {dx}, R6\n        FMUL.32 {t2}, {dy}, R8\n"
            f"        FADD.32 {t1}, {t1}, {t2}\n        FADD.32 {t1}, {t1}, {a0}\n")
def _ld(pairs):
    # load FP32 pairs from the constant buffer at R16 (R17 = 1): LDR + ADD per word
    out = ""
    for p in pairs:
        n = int(p[1:])
        out += f"        LDR R{n}, R16\n        ADD R16, R16, R17\n        LDR R{n + 1}, R16\n        ADD R16, R16, R17\n"
    return out
_xy = "        FCVT.32 R6, R4, 0\n        FCVT.32 R8, R5, 0\n"
# coefficients held in registers (loaded once per warp): z (R10 R12 R14), u (R16 R18 R20), v (R22 R24 R26)
SHADERS["g_tex_reg"] = ("".join(f"        CONST R{r}, {0x3f00 + r}\n" for r in range(10, 28)) + "    main:\n" + _xy +
    _plane("z", "R10", "R12", "R14") + "        FCVT.32 R1, R2, 1\n" +
    _plane("u", "R16", "R18", "R20") + "        FCVT.32 R28, R2, 1\n" +
    _plane("v", "R22", "R24", "R26") + "        FCVT.32 R3, R2, 1\n" +
    "        TEX R6, R28, R3\n        EMITR R6, R1\n")
# the same with the 9 coefficients loaded per quad from a per-triangle constant buffer
def _attr_ld(dst):
    return _ld(["R10", "R12", "R14"]) + _plane(dst, "R10", "R12", "R14") + f"        FCVT.32 {dst}, R2, 1\n"
SHADERS["g_tex_ld"] = ("        CONST R17, 1\n    main:\n        CONST R16, 0\n" + _xy +
    _attr_ld("R1") + _attr_ld("R28") + _attr_ld("R3") + "        TEX R6, R28, R3\n        EMITR R6, R1\n")
# perspective without FRCP: q, s, t planes, 1/q from an integer guess on the high half and
# 2 Newton steps (y = y (2 - q y)), u = s w, v = t w
SHADERS["g_persp_ld"] = ("        CONST R17, 1\n        CONST R26, 0\n        CONST R27, 0x4000\n        CONST R28, 0x7ef0\n"
    "    main:\n        CONST R16, 0\n" + _xy +
    _ld(["R10", "R12", "R14"]) + _plane("q", "R10", "R12", "R14", "R2", "R4") + "        FCVT.32 R1, R2, 1\n" +
    _ld(["R10", "R12", "R14"]) + _plane("s", "R10", "R12", "R14", "R18", "R4") +
    _ld(["R10", "R12", "R14"]) + _plane("t", "R10", "R12", "R14", "R20", "R4") +
    "        SUB R23, R28, R3\n        CONST R22, 0\n" +
    "".join("        FMUL.32 R24, R2, R22\n        FSUB.32 R24, R26, R24\n        FMUL.32 R22, R22, R24\n" for _ in range(2)) +
    "        FMUL.32 R18, R18, R22\n        FMUL.32 R20, R20, R22\n"
    "        FCVT.32 R4, R18, 1\n        FCVT.32 R5, R20, 1\n        TEX R6, R4, R5\n        EMITR R6, R1\n")
# per-pixel Lambert: z, u, v and an interpolated normal (3 planes), normalized with a
# Newton rsqrt (2 steps), N.L, intensity 0..32 scales the texel (CSCALE). Light and 0.5,
# 1.5 in registers (R24..R28 as single halves: timing only)
_attr = lambda dst, t1="R2": _ld(["R10", "R12", "R14"]) + _plane(dst, "R10", "R12", "R14", t1, "R4")
SHADERS["g_lambert_ld"] = ("        CONST R17, 1\n" + "".join(f"        CONST R{r}, {0x3f00 + r}\n" for r in range(24, 29)) +
    "    main:\n        CONST R16, 0\n" + _xy +
    _attr("z") + "        FCVT.32 R1, R2, 1\n" +
    _attr("u") + "        FCVT.32 R0, R2, 1\n" +
    _attr("v") + "        FCVT.32 R5, R2, 1\n        TEX R0, R0, R5\n" +
    _attr("nx", "R18") + _attr("ny", "R20") + _attr("nz", "R22") +
    "        FMUL.32 R2, R18, R18\n        FMUL.32 R4, R20, R20\n        FADD.32 R2, R2, R4\n"
    "        FMUL.32 R4, R22, R22\n        FADD.32 R2, R2, R4\n"            # d = |n|^2
    "        FMUL.32 R2, R2, R24\n        SUB R11, R28, R3\n        CONST R10, 0\n" +   # d/2, guess
    "".join("        FMUL.32 R4, R10, R10\n        FMUL.32 R4, R2, R4\n        FSUB.32 R4, R26, R4\n        FMUL.32 R10, R10, R4\n" for _ in range(2)) +
    "        FMUL.32 R2, R18, R24\n        FMUL.32 R4, R20, R26\n        FADD.32 R2, R2, R4\n"
    "        FMUL.32 R4, R22, R24\n        FADD.32 R2, R2, R4\n        FMUL.32 R2, R2, R10\n"   # N.L / |n|
    "        FCVT.32 R3, R2, 1\n        CSCALE R0, R0, R3\n        EMITR R0, R1\n")
# shadow map test: z, u, v plus the light-space position (3 planes); the second TEX reads the
# stored depth, a compare picks full or half brightness
SHADERS["g_shadow_ld"] = ("        CONST R17, 1\n        CONST R24, 32\n        CONST R25, 15\n        CONST R26, 4\n"
    "    main:\n        CONST R16, 0\n" + _xy +
    _attr("z") + "        FCVT.32 R1, R2, 1\n" +
    _attr("u") + "        FCVT.32 R0, R2, 1\n" +
    _attr("v") + "        FCVT.32 R5, R2, 1\n        TEX R0, R0, R5\n" +
    _attr("lx") + "        FCVT.32 R18, R2, 1\n" + _attr("ly") + "        FCVT.32 R19, R2, 1\n" +
    _attr("lz") + "        FCVT.32 R20, R2, 1\n        TEX R21, R18, R19\n"
    "        SUB R22, R21, R20\n        SHR R22, R22, R25\n        SHL R22, R22, R26\n"   # 16 when in shadow
    "        SUB R22, R24, R22\n        CSCALE R0, R0, R22\n        EMITR R0, R1\n")
# outline at triangle edges: z, u, v plus the 3 edge distances (planes); a pixel closer than a
# threshold to any edge is drawn black
SHADERS["g_outline_ld"] = ("        CONST R17, 1\n        CONST R24, 2\n        CONST R25, 15\n        CONST R26, 32\n        CONST R27, 5\n"
    "    main:\n        CONST R16, 0\n" + _xy +
    _attr("z") + "        FCVT.32 R1, R2, 1\n" +
    _attr("u") + "        FCVT.32 R0, R2, 1\n" +
    _attr("v") + "        FCVT.32 R5, R2, 1\n        TEX R0, R0, R5\n" +
    "".join(_attr(f"e{k}") + f"        FCVT.32 R{18 + k}, R2, 1\n        SUB R{18 + k}, R{18 + k}, R24\n        SHR R{18 + k}, R{18 + k}, R25\n" for k in range(3)) +
    "        OR R18, R18, R19\n        OR R18, R18, R20\n        SHL R18, R18, R27\n"
    "        SUB R18, R26, R18\n        CSCALE R0, R0, R18\n        EMITR R0, R1\n")
# the same shaders with the coefficients already in registers (a uniform / constant register
# file would give that): only the arithmetic is counted
def _uniform(src):
    keep = [l for l in src.splitlines() if not (l.strip().startswith("LDR R1") or l.strip() == "ADD R16, R16, R17")]
    i = keep.index("    main:")
    return "\n".join(keep[:i] + [f"        CONST R{r}, {0x3f80 + r}" for r in range(10, 16)] + keep[i:]) + "\n"
for _n in ("g_tex", "g_persp", "g_lambert", "g_shadow", "g_outline"):
    SHADERS[_n + "_u"] = _uniform(SHADERS[_n + "_ld"])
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


def shade_model(name, texel, z):
    if name in ("tex", "gtex"):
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


_cvt_cache = {}


def bin_kernel(bh):
    """SWBIN: the bin kernel (band_ctl_sw.sv). R1 triangles, R2 thread, R3 bands. Thread t
    makes the lists of bands t, t + 16, ...: for each triangle (y table at 0x8000 + id:
    {y1, y0}) it stores the id at its list pointer (0x8000 + band * 1024 + k) and moves the
    pointer on only when the triangle touches the band (a store to band 31 is dropped, so a
    miss goes there); 0xFFFF ends the list. Branches follow lane 0, which has the lowest band.
    CMP sets n when the registers differ and z when equal (the original kernels' flags)."""
    return f"""
    kern:
        CONST R4, 16
        CONST R5, 0x8000
        CONST R6, {bh}
        CONST R7, 1
        CONST R8, 0xFF
        CONST R9, 8
        CONST R10, 15
        CONST R11, 1024
        CONST R12, 0x7C00
        CONST R13, 0xFFFF
    kb:
        SUB R24, R2, R3
        SHR R24, R24, R10
        CMP R24, R7
        BRN kdone
        MUL R14, R2, R6
        ADD R15, R14, R6
        SUB R15, R15, R7
        MUL R16, R2, R11
        ADD R16, R16, R5
        CONST R17, 0
    ki:
        CMP R17, R1
        BRZ kend
        ADD R18, R5, R17
        LDR R18, R18
        AND R19, R18, R8
        SHR R20, R18, R9
        SUB R21, R15, R19
        SUB R22, R20, R14
        OR R21, R21, R22
        SHR R21, R21, R10
        SUB R22, R7, R21
        MUL R23, R21, R12
        OR R23, R23, R16
        STR R23, R17
        ADD R16, R16, R22
        ADD R17, R17, R7
        BRNZP ki
    kend:
        STR R16, R13
        ADD R2, R2, R4
        BRNZP kb
    kdone:
        RET
"""


def gen_attrs(gp, px, py):
    """the gtex / gfog shaders' arithmetic, bit-exact: z (unsigned 16), u, v (8.8)"""
    C = _fpu()
    def cvt(i):
        if i not in _cvt_cache:
            _cvt_cache[i] = C.ref(0xE, 1, 0, i, 0, 1, 0)[1]
        return _cvt_cache[i]
    xf, yf = cvt(px), cvt(py)
    out = []
    for (a0, dx, dy) in gp:
        if FMA:
            t = C.ref(0xA, 1, 0, C.ref(0xC, 1, 0, xf, dx, 1, 0)[1], a0, 1, 0)[1]
            t = C.ref(0xA, 1, 0, C.ref(0xC, 1, 0, yf, dy, 1, 0)[1], t, 1, 0)[1]
            out.append(C.ref(0xE, 1, 1, t, 0, 1, 0)[1] & 0xFFFF)
            continue
        t1 = C.ref(0xC, 1, 0, dx, xf, 1, 0)[1]
        t2 = C.ref(0xC, 1, 0, dy, yf, 1, 0)[1]
        t = C.ref(0xA, 1, 0, t1, t2, 1, 0)[1]
        t = C.ref(0xA, 1, 0, t, a0, 1, 0)[1]
        out.append(C.ref(0xE, 1, 1, t, 0, 1, 0)[1] & 0xFFFF)
    return (out[0] + 0x8000) & 0xFFFF, out[1], out[2]


def model(tris, tex, shader, clear=0x0000):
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
                    z, u, v = gen_attrs(t['gplanes'], px, py)
                else:
                    vals = [(o + a * dx + b * dy) & M32 for (o, a, b) in t['planes']]
                    z = vals[0] >> 16
                    u = (vals[1] >> 8) & 0xFFFF
                    v = (vals[2] >> 8) & 0xFFFF
                if shader in ("persp", "persp8"):
                    u, v, z = persp_model(z, u, v, 5 if shader == "persp8" else 3)
                texel = tex[(((v >> 8) & ((1 << TEXLH) - 1)) << TEXLW) | ((u >> 8) & ((1 << TEXLW) - 1))]
                c = texel if shader in ("persp", "persp8") else shade_model(shader, texel, z)
                i = py * W + px
                if z < zb[i]:
                    zb[i] = z
                    cb[i] = c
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


SCENES = {"scene": scene_basic, "many": scene_many, "floor": scene_floor}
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
    warps = int(env.get("WARPS", "4"))
    fpl = int(env.get("FP_LANES", "2"))
    logic = int(env.get("LOGIC", "1"))
    out = env.get("OUT", os.path.join(ROOT, "sim", "build", f"raster_{scene}_{shader}_w{warps}"))
    os.makedirs(out, exist_ok=True)

    tex = make_texture_gen(TEXLW) if env.get("TEXGEN") == "1" else make_texture() if TEXLW == 6 else make_texture_big(TEXLW)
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
    swbin = BAND and env.get("SWBIN") == "1"
    src = SHADERS[shader] + (bin_kernel(1 << int(env.get("BHB", "3"))) if swbin else "")
    prog, labels = asm.assemble(src, want_labels=True)
    entry = labels.get("main", 0)
    with open(os.path.join(out, "prog.hex"), "w") as f:
        f.write("".join(f"{w:08x}\n" for w in prog))
    clear = rgb565(16, 16, 24)
    npre = int(env.get("NPRE", "3"))                  # shaders read R1 z, R2 u, R3 v only
    cmds = [f"00 {1 | (npre << 1):x}"]                # raster mode
    if texc:                                          # texture to SDRAM in tile order
        base = 0x180000
        cmds += [f"1a {base:x}", f"1b {(TEXLH << 4) | TEXLW:x}", f"15 {base:x}"]
        cmds += [f"16 {w:x}" for w in tile_order(tex, TEXLW, TEXLH, int(env.get("TCTS", "2")))]
    else:
        cmds += ["15 0"] + [f"16 {t:x}" for t in tex]     # texture upload
    cmds += [f"18 {entry:x}"]                         # ENTRY: where later quads start
    if swbin:
        cmds += [f"0d {labels['kern']:x}"]           # KENTRY: the bin kernel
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
        tw = tile_order(tex, TEXLW, TEXLH, int(env.get("TCTS", "2")))
        with open(os.path.join(out, "boot.hex"), "w") as f:     # band_system's boot ROM
            if env.get("TEXGEN") != "1":
                f.write("".join(f"{w:08x}\n" for w in tw))
            for c in bw:
                v = int(c, 16)
                f.write(f"{v >> 32:08x}\n{v & 0xffffffff:08x}\n")
        print(f"BCMD words={len(bw)} BOOT words={len(tw) + 2 * len(bw)} TEX words={len(tw)}")
    if env.get("NOSIM"):
        return 0

    if env.get("SYS") == "1":     # syn/band_system.sv as the board builds it
        net = os.path.join(out, "sys.v")
        srcs = " ".join(sorted(os.path.join(ROOT, "src", x) for x in os.listdir(os.path.join(ROOT, "src")) if x.endswith(".sv")))
        nboot = sum(1 for _ in open(os.path.join(out, "boot.hex")))
        G = (f"-G WARPS_PER_CORE={warps} -G FP_LANES={fpl} -G LOGIC={logic} -G BHB={bhb} -G PP={pp} "
             f"-G TCTS={env.get('TCTS', '2')} -G TCWAYS={env.get('TCWAYS', '1')} -G TEX_WORDS={0 if env.get('TEXGEN') == '1' else len(tw)} -G TEX_GEN={env.get('TEXGEN', '0')} -G TEX_LW={TEXLW} -G TEX_TS={env.get('TCTS', '2')} -G BOOT_WORDS={nboot} "
             f'-G SD_INIT=20 -G ATTR={0 if GEN else 1} -G FMA={env.get('FMAHW', FMA)} -G SWBIN={env.get('SWBIN', '0')} -G PROG_HEX="{out}/prog.hex" -G BOOT_HEX="{out}/boot.hex"')
        subprocess.run(["yowasp-yosys", "-q", "-p",
                        f"read_slang -j 1 --top band_system {G} {srcs} {os.path.join(ROOT, 'syn', 'band_system.sv')}; hierarchy -top band_system; proc; flatten; "
                        f"setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr {net}"], check=True)
        simbin = os.path.join(out, "sim")
        subprocess.run(["iverilog", "-g2012", "-P", f"tb.FBW={W}", "-P", f"tb.NPIX={W * H}", "-o", simbin,
                        os.path.join(HERE, "tb_band_sys.v"), net, os.path.join(ROOT, "sim", "sdram", "sdram_model.v")], check=True)
        r = subprocess.run(["vvp", "-n", simbin], cwd=out, capture_output=True, text=True)
        print("\n".join(l for l in r.stdout.splitlines() if l.startswith(("RESULT", "TIMEOUT", "SDRAM", "PROGRESS"))))
    else:
        net = os.path.join(out, "gpu.v")
        srcs = " ".join(sorted(os.path.join(ROOT, "src", x) for x in os.listdir(os.path.join(ROOT, "src")) if x.endswith(".sv")))
        G = (f"-G NUM_CORES=1 -G WARPS_PER_CORE={warps} -G PIPELINE=1 -G ICACHE=1 -G WIDE=1 -G FP_LANES={fpl} "
             f"-G RASTER=1 -G LOGIC={logic} -G ICACHE_LINES=128 -G DATA_MEM_DATA_BITS=16 -G PROGRAM_MEM_DATA_BITS=32 -G TEXC={texc} "
             f"-G BAND={BAND} -G BHB={bhb} -G PP={pp} -G FB_W={W} -G FB_H={H} -G ATTR={0 if GEN else 1} -G FMA={env.get('FMAHW', FMA)} -G SWBIN={env.get('SWBIN', '0')} "
             f"-G TCTS={env.get('TCTS', '2')} -G TCWAYS={env.get('TCWAYS', '1')} -G TCFW={2 if env.get('SD2X', '0') == '1' else 1}")
        subprocess.run(["yowasp-yosys", "-q", "-p",
                        f"read_slang -j 1 --top gpu {G} {srcs}; hierarchy -top gpu; proc; flatten; "
                        f"setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr {net}"], check=True)
        simbin = os.path.join(out, "sim")
        extra = [os.path.join(ROOT, "src", x) for x in ("sdram_ctrl.sv", "sdram_2x.sv")] + \
            [os.path.join(ROOT, "sim", "sdram", "sdram_model.v")] if (texc or BAND) else []
        subprocess.run(["iverilog", "-g2012", "-P", f"tb.WR1={env.get('WR1', '1')}", "-P", f"tb.TEXC={texc}",
                        "-P", f"tb.BAND={BAND}", "-P", f"tb.SD2X={env.get('SD2X', '0')}", "-P", f"tb.FBW={W}", "-P", f"tb.NPIX={W * H}", "-o", simbin,
                        os.path.join(HERE, "tb_raster.v"), net] + extra, check=True)
        r = subprocess.run(["vvp", "-n", simbin], cwd=out, capture_output=True, text=True)
        lines = [l for l in r.stdout.splitlines() if l.startswith(("RESULT", "MARK", "TIMEOUT", "TEXC", "SDRAM", "BAND"))]
        print("\n".join(lines))

    got = [int(l, 16) for l in open(os.path.join(out, "fb.hex")).read().split()]
    ref = model([s[1] for s in sets], tex, "tex" if shader == "persp_q_timing" or shader.startswith("g_") else shader, clear)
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
