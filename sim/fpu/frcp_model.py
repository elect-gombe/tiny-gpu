#!/usr/bin/env python3
"""Bit-exact model of FRCP (src/frcp.sv) and its accuracy against the exact reciprocal.

FRCP x: 1 / x for FP16 or FP32-18. The significand m (1.17) indexes a 128-entry table of
r0 ~ 1 / m (10 bits), then one Newton step r1 = r0 (2 - m r0) = r0 + r0 d, d = 1 - m r0.
Usage: frcp_model.py            prints the table (for the .sv) and the accuracy
"""
import random, struct, sys
from fractions import Fraction as Fr

TB = 7                                          # table index bits
TABLE = [round(1024 / (1 + (i + 0.5) / (1 << TB))) for i in range(1 << TB)]


def unpack(x, f32):
    if f32:
        s, e, fr = (x >> 31) & 1, (x >> 23) & 0xFF, (x >> 6) & 0x1FFFF
        return s, e, fr, (e == 0xFF and ((x >> 6) & 0x1FFFF) != 0), e == 0xFF, e == 0, 127
    s, e, fr = (x >> 15) & 1, (x >> 10) & 0x1F, x & 0x3FF
    return s, e, fr << 7, (e == 31 and fr != 0), e == 31, e == 0, 15


def frcp(x, f32):
    s, e, fr, nan, inf_or_nan, zero, bias = unpack(x, f32)
    emax = 0xFF if f32 else 31
    def pack(sg, ex, frac17):
        if f32:
            return (sg << 31) | (ex << 23) | (frac17 << 6)
        return (sg << 15) | (ex << 10) | (frac17 >> 7)
    if nan:
        return 0x7FC00000 if f32 else 0x7E00
    if inf_or_nan:
        return pack(s, 0, 0)                     # 1 / inf = 0
    if zero:
        return pack(s, emax, 0)                  # 1 / 0 = inf (subnormals count as 0)
    M = (1 << 17) | fr
    R0 = TABLE[(M >> (17 - TB)) & ((1 << TB) - 1)]
    P = M * R0                                   # scale 2^-27
    D = (1 << 27) - P
    Dp = D >> 3                                  # scale 2^-24 (floor)
    R1 = (R0 << 24) + R0 * Dp                    # scale 2^-34, in (2^33, 2^34)
    eo = 2 * bias - e - 1
    if f32:
        sig = (R1 >> 16) + ((R1 >> 15) & 1)      # 1.17, rounded half up
        if sig >> 18:
            sig >>= 1; eo += 1
        frac = sig & 0x1FFFF
    else:
        sig = (R1 >> 23) + ((R1 >> 22) & 1)      # 1.10
        if sig >> 11:
            sig >>= 1; eo += 1
        frac = (sig & 0x3FF) << 7
    if eo <= 0:
        return pack(s, 0, 0)
    if eo >= emax:
        return pack(s, emax, 0)
    return pack(s, eo, frac)


def value(x, f32):
    s, e, fr, nan, inf_or_nan, zero, bias = unpack(x, f32)
    if zero:
        return Fr(0)
    mw = 17
    v = (Fr((1 << mw) | fr, 1 << mw)) * (Fr(2) ** (e - bias))
    return -v if s else v


def ulp_err(x, f32):
    """error of frcp(x) in units in the last place of the exact result"""
    y = frcp(x, f32)
    vx = value(x, f32)
    exact = 1 / vx
    got = value(y, f32)
    s, e, _, _, _, _, bias = unpack(y, f32)
    ulp = Fr(2) ** (e - bias - (17 if f32 else 10))
    return abs(got - exact) / ulp


def main():
    if "table" in sys.argv:
        for i, r in enumerate(TABLE):
            print(f"            7'd{i}: rcp_tab = 10'd{r};")
        return
    worst16, n16, exact16 = 0, 0, 0
    for e in range(1, 29):
        for fr in range(1024):
            x = (e << 10) | fr
            u = ulp_err(x, 0); n16 += 1
            worst16 = max(worst16, u)
            exact16 += (u <= Fr(1, 2))
    print(f"FP16: {n16} positive normals with a normal reciprocal, worst {float(worst16):.3f} ulp, "
          f"correctly rounded {exact16} ({100 * exact16 / n16:.1f}%)")
    rng = random.Random(3)
    worst, tot, n = 0, 0, 20000
    for _ in range(n):
        x = (rng.randint(1, 252) << 23) | (rng.getrandbits(17) << 6)
        u = ulp_err(x, 1); worst = max(worst, u); tot += u
    print(f"FP32-18: {n} random normals, worst {float(worst):.3f} ulp, mean {float(tot / n):.3f} ulp")


if __name__ == "__main__":
    main()
