#!/usr/bin/env python3
"""FPL=n: the FP lanes of the build (default 4).
How busy the units were: the MON lines of a run_frame.py log (XPX=-DMON). Usage: python3 tools/mon.py < log"""
import os, sys
FPD = 4 // int(os.environ.get("FPL", "4"))      # cycles of the lanes an FP instruction takes
R = {}; P = {}
for l in sys.stdin:
    if l.startswith("KERNEL LAUNCH"):
        p, n, _, c = l.split()[2:]; x = P.setdefault(p, [0, 0, 0]); x[0] += 1; x[1] += int(n); x[2] += int(c)
    if l.startswith("KERNEL MON"):
        v = [int(x) for x in l.split()[2:]]
        R[v[0]] = v[1:]
N = [(4, "pairs"), (0, "vertex"), (1, "setup"), (5, "outl. vtx"), (6, "outl. set"), (7, "shad. vtx"), (8, "shad. set"), (3, "render")]
N = [(k, n) for k, n in N if k in R and R[k][0]]
H = "".join(f"{n:>10}" for _, n in N)
if not N:                      # a log without -DMON: the launches only
    for p, x in P.items():
        print(f"program {p}: {x[0]:3} launches, {x[1]:6} entries, {x[2]:9,} cycles, {x[2] / max(1, x[1]):6.1f} an entry")
    sys.exit()
c = [R[k] for k, _ in N]
print(f"{'':34}{H}")
D = R[3] if R.get(3, [0])[0] else [1] + [0] * 69
print(f"{'cycles':34}" + "".join(f"{x[0]:10,}" for x in c) + f"   (between kernels {R[2][0]:,})")
c = [x + [0] * (70 - len(x)) + [x[1] - x[2] - x[3]] for x in c]
for name, k, f in (("issue slot", 1, 1), ("FP lanes", 2, FPD), ("integer lanes, branches, TEX", 70, 1), ("LSU asks", 4, 1), ("data memory busy", 5, 1), ("  answers a lane", 6, 1),
                   ("  waits for SDRAM (misses)", 7, 1), ("SDRAM busy", 8, 1), ("  data words", 9, 1), ("  owner: raster unit", 11, 1),
                   ("  owner: data memory's misses", 13, 1), ("  owner: instructions", 14, 1), ("  owner: slot DMA", 15, 1), ("raster: walks quads", 16, 1), ("  loads a quad", 17, 1),
                   ("  texture cache looks up", 18, 1), ("  writes pixels", 19, 1)):
    print(f"{name:34}" + "".join(f"{100 * f * x[k] / x[0]:9.1f}%" for x in c))
W = ("not running", "issues", "waits: instruction", "waits: memory", "waits: FP result", "waits: operand (or TEX)", "waits: other", "another warp issued",
     "FP spacing", "multiply spacing", "memory op in flight", "other")
print("\ndrawing: what the quad walker does")
r = D
for i, n in enumerate(("starts a triangle", "steps past an empty quad", "waits for the Z buffer", "drops a hidden quad", "hands a quad to a warp",
                       "waits: no warp free", "clears", "writes the band to SDRAM", "triangle waits", "waits for a triangle record")):
    print(f"  {n:32}{100 * r[20 + i] / r[0]:9.1f}%")
for i, n in enumerate(("no triangle known yet", "band's end: pixels still drawn", "no free constant slot", "asks", "SDRAM: first word", "SDRAM: words",
                       "edge values", "next band, Z clear", "end")):
    print(f"    {n:30}{100 * r[51 + i] / r[0]:9.1f}%")
print("  the same, only while no warp runs: " + "  ".join(f"{100 * r[60 + i] / r[0]:.1f}" for i in range(10)))
print("drawing: warps running at once: " + "  ".join(f"{i}: {100 * r[30 + i] / r[0]:.1f}%" for i in range(5)))
print(f"\n{'a warp slot (all 4), per cent':34}{H}")
for i, n in enumerate(W):
    print(f"  {n:32}" + "".join(f"{25 * x[35 + i] / x[0]:9.1f}%" for x in c))
print(f"{'warps running, mean of 4':34}" + "".join(f"{sum(i * x[30 + i] for i in range(5)) / x[0]:10.2f}" for x in c))
for p, (k, n, c) in P.items():
    print(f"program {p}: {k:3} launches, {n:6} entries, {c:9,} cycles, {c / max(1, n):6.1f} an entry")
