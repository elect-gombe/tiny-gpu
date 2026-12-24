#!/usr/bin/env python3
"""Where the band renderer's cycles go: trace.txt of tb_host TRACE=2 -> tables.
usage: trace_render.py trace.txt [shader.s]"""
import sys
from collections import Counter, defaultdict
RS = ["IDLE", "CLR", "BAND", "FETCH", "CHK", "WR", "END", "NEXT", "DONE", "WAITNOPP", "YF", "BX", "ZW"]
ST = ["idle", "issued", "fetch", "mem_wait", "fp_wait", "operand", "hazard", "other_warp", "fp_sp", "mul_sp", "lsu", "other"]
FL = ["scanning", "prime", "quad_valid", "quad_take", "pl_busy", "tri_pend", "fl_busy", "fl_clr", "clearing", "zclearing",
      "emit", "tfill", "treq", "tlook", "tq", "tr"]
BAND_CL = {"001": "record / y table read", "010": "write-out", "100": "submit",
           "0001": "record read", "0010": "write-out", "0100": "submit", "1000": "y table read"}
SD = {"000001": "scan-out", "000100": "host", "001000": "dmem", "010000": "icache", "100000": "DMA"}
CTL = {"FETCH": "record fetch", "YF": "y table read", "CHK": "setup of the record", "BX": "setup of the record", "WR": "setup of the record",
       "ZW": "Z clear", "NEXT": "Z clear", "CLR": "first clear", "DONE": "last write-out"}

def main():
    asm = [l.split("//")[0].split(";")[0].strip() for l in open(sys.argv[2])] if len(sys.argv) > 2 else []
    asm = [l for l in asm if l and not l.endswith(":")]
    lim, idle, rsc, sd, wst, ev, nrun, perband = (Counter() for _ in range(8))
    wait = defaultdict(Counter); cnt = Counter(); pend = None; n = 0; st = iss = None
    tq0 = 1; phi = defaultdict(Counter)
    for line in open(sys.argv[1]):
        t = line.split()
        if t[0] == "C":
            st = t[2]
            if pend is None: pend = [Counter() for _ in st]
            for w in range(len(st)):
                s = ST[int(st[len(st) - 1 - w], 16)]; wst[s] += 1
                if s not in ("idle", "issued"): pend[w][s] += 1
            iss = t[3] == "1"
            fp = iss and 10 <= int(t[5], 16) <= 14
            if iss:
                w, pc = int(t[4]), int(t[6]); cnt[pc] += 1; wait[pc] += pend[w]; pend[w] = Counter()
            continue
        if t[0] != "R": continue
        n += 1
        rs = RS[int(t[2])]; band = int(t[3]); run = t[5].count("1")
        f = dict(zip(FL, (c == "1" for c in t[9])))
        rsc[rs] += 1; nrun[run] += 1; perband[band] += 1
        for k, v in f.items(): ev[k] += v
        ev["issue"] += iss
        ev["covered pixels"] += t[8].count("1") if f["quad_take"] else 0
        if f["prime"]:
            ev["triangle-bands"] += 1
            ev["triangle-bands without a covered quad"] += tq0 == 0
            tq0 = 0
        if f["quad_take"]: tq0 += 1
        if "1" in t[14]:
            ev["ROP: pixels"] += t[14].count("1"); ev["ROP: pixels that pass Z"] += t[15].count("1")
            ev["ROP: quads"] += 1; ev["ROP: quads with no pixel passing Z"] += "1" not in t[15]
        # what the front of the pipe (the scanner) does in this cycle
        if f["scanning"]:
            if f["prime"]: c = "scanner: load"
            elif not f["quad_valid"]: c = "scanner: empty quad"
            elif f["quad_take"]: c = "scanner: quad taken"
            elif run == len(st) and not f["pl_busy"]: c = "quad waits: all warps busy"
            else: c = "quad waits: preload"
        elif f["tri_pend"]: c = "scanner: load"
        elif rs == "BAND":
            c = "no triangle: band's last quads, or y walk"
        elif rs == "END": c = "no triangle: waits for the write-out" if f["fl_busy"] else "no triangle: Z clear"
        else: c = "no triangle: " + CTL.get(rs, rs)
        lim[c] += 1
        phi[c]["issue"] += iss; phi[c]["fp"] += fp
        if run == 0 and not f["pl_busy"]: idle[c] += 1
        if t[10] == "1":
            o = SD.get(t[11])
            if o is None: o = "texture" if t[12] == "001" else BAND_CL.get(t[13], "?") if t[12] == "010" else "upload"
            sd[o] += 1
        else: sd["(free)"] += 1
    p = lambda title, c, d=n: (print(f"\n{title}"), [print(f"  {v:9d} {100 * v / d:5.1f}%  {k}") for k, v in c.most_common()])
    print("render cycles", n)
    p("scanner, every cycle", lim); p("... of these with no warp running", idle); p("band_ctl state", rsc)
    p("SDRAM port", sd); p("warps running", nrun); p("flags / events (cycles)", ev); p("warp-cycles", wst, sum(wst.values()))
    print("\nshader instructions: count, cycles since the warp's last issue")
    for pc in sorted(cnt):
        c = wait[pc]
        print(f"{pc:3d} {asm[pc] if pc < len(asm) else '?':28s} n={cnt[pc]:6d} avg={sum(c.values()) / cnt[pc]:6.1f} ", " ".join(f"{a}:{b / cnt[pc]:.1f}" for a, b in c.most_common(4)))
    print("\nissue while ... (an FP instruction takes the 2 lanes for 2 cycles)")
    for c, v in lim.most_common(8): print(f"  {c:40s} issue {100 * phi[c]['issue'] / v:5.1f}%  FP lanes {200 * phi[c]['fp'] / v:5.1f}%")
    print("\ncycles per band:", " ".join(str(perband[b]) for b in sorted(perband)))
main()
