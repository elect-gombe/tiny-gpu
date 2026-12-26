#!/usr/bin/env python3
"""test.py [INV] [wide|x8]: with top.v on the board.
wide: a write of some bytes (word B, data L, enables f), idle cycles, a write of other bytes (word A, data D, enables be): the DISABLED bits of A by (old bit, D's bit, L's bit), damaged / all.
      The first two columns are d0's halves, then d1's, then d2 (2 x SDPX9B x18). x8 (KIND = 2): bytes written in random order, then all read. INV: 1 for a circuit built with INV = 1"""
import random, sys
from play import B, step, NOP
SH = "1" in sys.argv[1:]; b = B(); rng = random.Random(9); R = lambda: rng.getrandbits(32); N = 120
def wide(f, be, gap):
    A = rng.sample(range(512), 2 * N); W = A[N:]; A = A[:N]; O, D, L = [[R() for _ in A] for _ in range(3)]; st = [step(a, 15, o) for a, o in zip(A, O)]; n = (391 - N) // (2 + gap)
    for i in range(min(n, N)): st += [step(W[i], f, L[i])] + [NOP] * gap + [step(A[i], be, D[i])]
    n = min(n, N); st += [NOP]; at = len(st) - SH; st += [step(ra=a) for a in A[:n]]; q = b.play(st); o = []
    for k, bits in ((0, range(16, 32)), (0, range(16)), (1, range(16, 32)), (1, range(16)), (2, range(32))):
        c = {}
        for i in range(n):
            for j in bits:
                if not be >> j // 8 & 1: v = c.setdefault("%d%d%d" % (O[i] >> j & 1, D[i] >> j & 1, L[i] >> j & 1), [0, 0]); v[0] += (q[k][at + i] ^ O[i]) >> j & 1; v[1] += 1
        o.append(" ".join("%s:%d/%d" % (x, *c[x]) for x in sorted(c) if c[x][0]) or "0")
    print("%s then %s, idle %d" % (format(f, "04b"), format(be, "04b"), gap), *("%s %s" % x for x in zip(("| d0 high", "| d0 low", "| d1 high", "| d1 low", "| d2"), o)), flush=True)
def x8():
    n = bad0 = bad1 = 0
    for t in range(20):
        base = rng.randrange(0, 1792); w = rng.sample(range(256), 256) if t % 2 else [rng.randrange(64) for _ in range(256)]; mem = {}; st = []
        for a in w: mem[a] = rng.getrandbits(8); x = base + a; st.append(mem[a] | (x >> 2) << 32 | (x & 3) << 50 | 1 << 54)
        k = sorted(mem)[:255]; st.append(NOP); at = len(st) - SH; st += [((base + a) >> 2) << 41 | ((base + a) & 3) << 52 | 1 << 55 for a in k]; q = b.play(st)
        for i, a in enumerate(k): n += 1; bad0 += q[0][at + i] & 255 != mem[a]; bad1 += q[1][at + i] & 255 != mem[a]
    print("bytes read %d, wrong: DPB x8 %d, SDPB x8 %d" % (n, bad0, bad1))
if "x8" in sys.argv: x8()
else:
    for x in ((15, 15, 0), (15, 1, 0), (15, 1, 1), (15, 1, 4), (15, 3, 1), (15, 12, 1), (3, 1, 1), (12, 1, 1), (4, 8, 0), (4, 8, 1), (8, 4, 0), (1, 2, 0), (2, 1, 1)): wide(*x)
