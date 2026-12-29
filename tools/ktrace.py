#!/usr/bin/env python3
"""The kernels cycle by cycle: python3 tools/ktrace.py DIR [PROGRAM ..]
DIR: a run of run_frame.py with XPX=-DKTRACE; PROGRAM: bits 7:0 of a launch's program base (KERNEL LAUNCH), as c0: its instructions one by one. Without: a summary of all.
For each instruction: how often, cycles since the warp's instruction before it (sum over the four warps, in % of the launch's cycles), and for a load or a store how long
the memory works on it alone (from the end of the one before, or its own start) and how much of that is SDRAM (a cache miss)."""
import collections, os, sys
NAMES = {0: "not running", 1: "issues", 2: "instruction", 3: "memory", 4: "FP result", 5: "operand", 6: "port, branch", 7: "another warp", 8: "FP spacing", 9: "multiply spacing", 10: "memory op in flight", 11: "other"}
SRC = {"e0": "kmix.s", "f0": "kvtx.s", "f4": "kset.s", "c0": "kvtx1.s", "c4": "kset1.s", "cc": "kset2.s", "d0": "kvtx3.s", "d4": "kset3.s", "d8": "kcopy.s"}


def main():
    d = sys.argv[1]; only = sys.argv[2:]; P = {}
    text = {k: [x.strip() for x in open(os.path.join(d, f)) if x.strip() and not x.strip().endswith(":") and x.strip()[0] != ";"] for k, f in SRC.items() if os.path.isfile(os.path.join(d, f))}
    for l in open(os.path.join(d, "ktrace.txt")):
        t, pb, st, iss, w, pc, qv, qe, qw, tr, sd = l.split()
        if only and pb not in only:
            continue
        t, w, pc, tr = int(t), int(w), int(pc), int(tr)
        p = P.get(pb)
        if p is None:
            p = P[pb] = dict(n=0, iss=0, st=collections.Counter(), n_=collections.Counter(), gap=collections.Counter(), mem=collections.Counter(), miss=collections.Counter(), dur=collections.Counter(), qv=0, sd=0, tl=-9)
        if t != p["tl"] + 1:                                 # another launch
            p["last"] = {}; p["q"] = collections.deque(); p["busy"] = p["fill"] = 0
        p["tl"] = t; p["n"] += 1; p["sd"] += sd == "1"; p["qv"] += qv == "1"
        for x in st:
            p["st"][int(x, 16)] += 1
        if iss == "1":                                       # (tc_* are a cycle late)
            p["iss"] += 1; p["n_"][pc] += 1; p["gap"][pc] += t - p["last"].get(w, t); p["last"][w] = t
            if text.get(pb) and pc < len(text[pb]) and text[pb][pc][:3] in ("LDR", "STR"):
                p["q"].append(pc)
        if qv == "1":
            p["busy"] += 1; p["fill"] += tr in (3, 4)
            if qe == "1":
                k = p["q"].popleft() if p["q"] else -1
                p["mem"][k] += p["busy"]; p["miss"][k] += p["fill"]; p["dur"][min(p["busy"], 20)] += 1; p["busy"] = p["fill"] = 0
    for pb, p in P.items():
        n = p["n"]; s = sum(p["st"].values()); m = sum(p["dur"].values())
        print(f"program {pb}: {n:,} cycles, issue {100 * p['iss'] / n:.1f}%, the memory works {100 * p['qv'] / n:.1f}% (on misses {100 * sum(p['miss'].values()) / n:.1f}%), SDRAM {100 * p['sd'] / n:.1f}%")
        print("   a warp slot: " + ", ".join(f"{NAMES.get(i, i)} {100 * v / s:.1f}%" for i, v in sorted(p["st"].items())))
        print(f"   {m} memory ops, {sum(p['mem'].values()) / max(1, m):.2f} cycles each: " + ", ".join(f"{a}{'+' if a == 20 else ''}: {100 * b / max(1, m):.0f}%" for a, b in sorted(p["dur"].items())))
        if only:
            print("  address  times   since  mem  of it miss")
            for pc in sorted(p["n_"]):
                k = p["n_"][pc]; x = f"{p['mem'][pc] / k:6.1f} {p['miss'][pc] / k:6.1f}" if p["mem"][pc] else " " * 13
                print(f"   {pc:4} {k:7} {p['gap'][pc] / k:7.1f} {x}   {text[pb][pc] if pb in text and pc < len(text[pb]) else ''}")


if __name__ == "__main__":
    main()
