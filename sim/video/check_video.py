#!/usr/bin/env python3
"""Decodes the TMDS symbols from tb_video.v back into pixels and syncs, and checks the
second frame against the colour buffer shown at 5x (640 x 480), plus the sync timing.
Usage: check_video.py <dir with fb.hex and tmds.txt>"""
import sys, os
D = sys.argv[1]
CTRL = {0b1101010100: (0, 0), 0b0010101011: (0, 1), 0b0101010100: (1, 0), 0b1010101011: (1, 1)}

def dec(q):
    if q in CTRL:
        return None, CTRL[q]
    d = q & 0xFF
    if q >> 9 & 1:
        d ^= 0xFF
    out = d & 1
    for i in range(1, 8):
        bit = ((d >> i) ^ (d >> (i - 1))) & 1
        if not (q >> 8 & 1):
            bit ^= 1
        out |= bit << i
    return out, None

fb = [int(x, 16) for x in open(os.path.join(D, "fb.hex")).read().split()]
rows = [l.split() for l in open(os.path.join(D, "tmds.txt"))]
syms = [tuple(int(x, 16) for x in r) for r in rows]
# find the start of active video: first data symbol after a vsync pulse
stream = []
for (q2, q1, q0) in syms:
    v0, c0 = dec(q0)
    v1, _ = dec(q1)
    v2, _ = dec(q2)
    stream.append((v0 is not None, (v2, v1, v0), c0))
# locate vsync falling edges (c0 = (vs, hs), vs active low -> vs bit 0 during sync)
starts = []
seen_vs = False
for i, (de, px, c) in enumerate(stream):
    if not de and c[0] == 0:
        seen_vs = True
    if seen_vs and de:
        starts.append(i); seen_vs = False
assert len(starts) >= 1, "no frame found"
s = starts[0]
bad = 0; total = 0; disparity = 0
for y in range(480):
    base = s + y * 800
    for x in range(640):
        de, (r, g, b), _ = stream[base + x]
        assert de, f"blank inside the picture at {x},{y}"
        c = fb[(y // 5) * 128 + x // 5]
        er = ((c >> 11) << 3) | ((c >> 11) >> 2)
        eg = (((c >> 5) & 63) << 2) | (((c >> 5) & 63) >> 4)
        eb = ((c & 31) << 3) | ((c & 31) >> 2)
        total += 1
        bad += (r, g, b) != (er, eg, eb)
    assert not stream[base + 640][0], "picture wider than 640"
# hsync: count low (active) symbols per line on a blank line
hs_low = sum(1 for i in range(s + 480 * 800 + 2, s + 480 * 800 + 802) if not stream[i][0] and stream[i][2][1] == 0)
vs_lines = sum(1 for k in range(525) if not stream[s + k * 800 + 700][0] and stream[s + k * 800 + 700][2][0] == 0)
# DC balance of one data line
for ch in range(3):
    ones = sum(bin(syms[s + 240 * 800 + x][2 - ch]).count("1") for x in range(640))
    disparity = max(disparity, abs(2 * ones - 640 * 10))
print(f"VIDEO pixels={total} mismatches={bad} hsync_len={hs_low} vsync_lines={vs_lines} line_disparity={disparity}")
try:
    from PIL import Image
    im = Image.new("RGB", (640, 480))
    im.putdata([stream[s + y * 800 + x][1] for y in range(480) for x in range(640)])
    im.save(os.path.join(D, "hdmi_frame.png"))
except ImportError:
    pass
sys.exit(0 if bad == 0 else 1)
