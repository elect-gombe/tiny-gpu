#!/usr/bin/env python3
"""How busy the units were: the MON lines of a run_frame.py log (XPX=-DMON). Usage: python3 tools/mon.py < log"""
import sys
R = {}
for l in sys.stdin:
    if l.startswith("KERNEL MON"):
        v = [int(x) for x in l.split()[2:]]
        R[v[0]] = v[1:]
print(f"{'':34}{'vertex':>10}{'setup':>10}{'render':>10}")
c = [r if r[0] else [1] + [0] * 15 for r in (R[0], R[1], R[3])]
print(f"{'cycles':34}" + "".join(f"{x[0]:10,}" for x in c) + f"   (between kernels {R[2][0]:,})")
for name, k, f in (("issue slot", 1, 1), ("FP lanes", 2, 2), ("LSU asks", 4, 1), ("data memory busy", 5, 1), ("  answers a lane", 6, 1),
                   ("  waits for SDRAM (misses)", 7, 1), ("SDRAM busy", 8, 1), ("  data words", 9, 1), ("  owner: raster unit", 11, 1),
                   ("  owner: data memory's misses", 13, 1), ("  owner: instructions", 14, 1), ("  owner: slot DMA", 15, 1)):
    print(f"{name:34}" + "".join(f"{100 * f * x[k] / x[0]:9.1f}%" for x in c))
