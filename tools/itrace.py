#!/usr/bin/env python3
"""Where a pixel shader's cycles go: python3 tools/itrace.py itrace.txt [OTHER ..]     (XPX=-DITRACE=cycle of run_frame.py: the circuit; tools/shc/wide/order.cpp -DTRACE: its model)
For the time a quad always waits for a warp: cycles a quad, what a warp slot does, and for each address how long a warp needs from the instruction before to this one."""
import collections, sys
NAMES = {0: "not running", 1: "issues", 2: "instruction", 3: "memory", 4: "FP result", 5: "operand, TEX", 6: "port, branch, TEX unit", 7: "another warp", 8: "FP spacing", 9: "multiply spacing", 10: "memory", 11: "other"}


def read(path):
    rows = [l.split() for l in open(path)]
    st = collections.Counter(); at = collections.defaultdict(collections.Counter); gap = collections.defaultdict(list)
    n = len(rows); busy = iss = quads = runs = 0; warps = collections.Counter()
    quad = {}; done = []; pb = "0"; miss = collections.Counter(); fill = 0
    for r in rows:
        t = int(r[0]); s = [int(c, 16) for c in reversed(r[1])]; full = r[5] == "1"       # a quad waits: no warp is free
        busy += full; iss += full and r[2] == "1"
        quads += full and r[6] == "1" and pb == "0"; pb = r[6]
        warps[sum(x != 0 for x in s)] += 1; fill += r[8] == "1"
        for w, x in enumerate(s):
            if full:
                st[x] += 1
            if x == 0:
                if w in quad and quad[w]["i"]:
                    done.append(quad.pop(w))
                else:
                    quad.pop(w, None)
            else:
                q = quad.setdefault(w, dict(t0=t, i=[], last=t, full=True)); q["full"] &= full; q["t1"] = t
                q.setdefault("wait", collections.Counter())[x] += 1
        if r[2] == "1":
            w, pc = int(r[3]), int(r[4]); q = quad.get(w)
            if q:
                q["i"].append(pc); gap[pc].append(t - q["last"]); q["last"] = t
    return dict(n=n, busy=busy, iss=iss, quads=quads, st=st, gap=gap, done=done, warps=warps, fill=fill)


def main():
    T = [read(p) for p in sys.argv[1:]]
    for p, x in zip(sys.argv[1:], T):
        b = max(1, x["busy"]); k = sum(x["st"].values())
        print(f"{p}: {x['n']:,} cycles; a quad waits in {100 * x['busy'] / x['n']:.1f}% of them: {b / max(1, x['quads']):.2f} cycles a quad, {100 * x['iss'] / b:.1f}% issue; warps running (all cycles): "
              + " ".join(f"{i}: {100 * x['warps'][i] / x['n']:.1f}%" for i in range(5)) + f"; a texture tile is loaded in {100 * x['fill'] / x['n']:.1f}%")
        print("   a warp slot: " + ", ".join(f"{NAMES[i]} {100 * v / k:.1f}%" for i, v in sorted(x["st"].items())))
        ways = collections.defaultdict(list)
        for q in x["done"]:
            ways[tuple(q["i"])].append(q)
        for w, qs in sorted(ways.items(), key=lambda a: -len(a[1]))[:4]:
            c = sum((q["wait"] for q in qs), collections.Counter())
            print(f"   {len(qs):6} quads of {len(w):3} instructions ({w[0]} .. {w[-1]}): {sum(q['t1'] - q['t0'] + 1 for q in qs) / len(qs):6.1f} cycles in a warp; " + ", ".join(f"{NAMES[i]} {v / len(qs):.1f}" for i, v in sorted(c.items())))
    pcs = sorted(set().union(*(x["gap"] for x in T)))
    print(f"{'address: cycles from the instruction before':44}" + "".join(f"{p[-24:]:>26}" for p in sys.argv[1:]))
    for pc in pcs:
        print(f"{pc:44}" + "".join(f"{sum(g) / len(g):20.2f} {len(g):5}" if (g := x['gap'].get(pc)) else " " * 26 for x in T))


if __name__ == "__main__":
    main()
