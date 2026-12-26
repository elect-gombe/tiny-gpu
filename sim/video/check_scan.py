#!/usr/bin/env python3
"""scan.txt of tb_scan.v: the TMDS symbols back into pixels; every field has 640 x 480 of them in 800 x 525, the syncs of 640 x 480 at 60 Hz (both low), and the frame it should have, whole. Usage: check_scan.py DIR"""
import os, sys
FW = int(os.environ.get('W', '320')); FH = FW * 3 // 4; S = 640 // FW
CTRL = {0b1101010100: 0, 0b0010101011: 1, 0b0101010100: 2, 0b1010101011: 3}      # (vs, hs)
def dec(q):
    d = q & 0xFF ^ (0xFF if q >> 9 else 0); o = d & 1
    for i in range(1, 8): o |= ((d >> i ^ d >> i - 1) & 1 ^ (q >> 8 & 1) ^ 1) << i
    return o
D = {q: dec(q) for q in range(1024)}; s = [tuple(int(x, 16) for x in l.split()) for l in open(sys.argv[1] + "/scan.txt")]
fb = [int(x, 16) for x in open(sys.argv[1] + "/fb.hex").read().split()]; assert len(fb) == FW * FH; W, H = 800, 525
def runs(v):
    r = []; a = 0
    for i in range(1, len(v) + 1):
        if i == len(v) or v[i] != v[a]: r.append((v[a], a, i - a)); a = i
    return r
de = [q[0] not in CTRL for q in s]; assert all((a in CTRL) == (b in CTRL) == (c in CTRL) for a, b, c in s), "the lanes disagree"
hs = [None if d else CTRL[q[2]] & 1 for d, q in zip(de, s)]; vs = [None if d else CTRL[q[2]] >> 1 for d, q in zip(de, s)]
act = [r for r in runs(de) if r[0]]; first = [a for k, (_, a, n) in enumerate(act) if k and a - act[k - 1][1] > 2 * W]; bad = 0      # (what is before the first vsync does not count: no row was read yet)
err = lambda t: print("BAD", t) or 1
bad += any(n != 640 for _, _, n in act[1:-1]) and err("a line has not 640 pixels")
lo = [r for r in runs([0 if h == 0 else 1 for h in hs]) if r[0] == 0][1:-1]; bad += any(n != 96 for _, _, n in lo) and err("hsync is not 96 long"); bad += any(b[1] - a[1] != W for a, b in zip(lo, lo[1:])) and err("lines are not 800 long")
L = {a for _, a, _ in act}; bad += any(a + 144 not in L and a + 144 < len(s) and min(abs(a + 144 - x) for x in L) < W for a, *_ in [r[1:] for r in lo]) and err("the line does not start 144 after hsync")
vl = [r for r in runs([0 if v == 0 else 1 for v in vs]) if r[0] == 0 and r[2] > W]; print("vsync", [(a, n) for _, a, n in vl])
bad += any(n != 2 * W for _, _, n in vl[1:-1]) and err("vsync is not 2 lines"); bad += any(b - a != W * H for a, b in zip(first, first[1:])) and err(f"fields {first}")
for k, a in enumerate(first):
    if a + W * 479 + 640 > len(s): continue
    e = [0, 0]
    for y in range(480):
        for x in range(640):
            r, g, b = (D[q] for q in s[a + W * y + x]); p = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3; w = fb[y // S * FW + x // S]; e[0] += p != w; e[1] += p != w ^ 0xFFFF
    print(f"field {k}: wrong pixels against the first frame {e[0]}, the second {e[1]}"); bad += e[k > 0] != 0
print("BAD" if bad else "PASS video mismatches=0"); sys.exit(bool(bad))
