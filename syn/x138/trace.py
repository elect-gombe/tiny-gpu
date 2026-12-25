"""Stage statistics from tb.v's trace.txt (TRB=256): syn/x138/trace.py DIR [T] [WARPS] [json]
Stages: matrix pairs, vertices, triangles, drawing, between launches (run_frame.py's program addresses)."""
import json, sys
D = sys.argv[1]; T = int(sys.argv[2]) if len(sys.argv) > 2 else 16; W = int(sys.argv[3]) if len(sys.argv) > 3 else 8
NAME = {16 + 0xBE0: "mix", 16 + 0xBF0: "vertex", 16 + 0xBF4: "triangle", 16 + 0xBC0: "vertex + outline + shadow", 16 + 0xBC4: "outline triangle", 16 + 0xBCC: "shadow triangle",
        16 + 0xBD0: "light vertex", 16 + 0xBD4: "light triangle", 16 + 0xBD8: "map copy", 3: "pixel", 2: "between"}
rows = [list(map(int, l.split())) for l in open(D + "/trace.txt") if l.strip()]
st = {}
for r in rows:
    a = st.setdefault(NAME.get(r[1], str(r[1])), [0] * 39)
    for i, x in enumerate(r[2:]):
        a[i] += x
WAIT = ["not running", "issued", "fetch", "load wait", "FP result", "operand", "hazard / TEX", "another warp", "FP spacing", "mul spacing", "LSU full", "other"]
out = {}
for n, a in st.items():
    c, iss = a[0], a[1] or 1
    op = a[14:30]
    fp, mem, tex = sum(op[10:15]), op[7] + op[8], a[38]
    o = {"cycles": c, "issue %": 100 * a[1] / c, "warps": W - a[2] / c, "lanes at issue": a[30] / iss, "useful lanes": a[31] / iss,
         "threads busy %": 100 * a[31] / (T * c), "FP % of issues": 100 * fp / iss, "mem %": 100 * mem / iss, "TEX %": 100 * tex / iss, "int, other %": 100 * (a[1] - fp - mem - tex) / iss,
         "FP unit busy %": 100 * a[32] / (T * c), "FP useful %": 100 * a[33] / (T * c), "LSU full %": 100 * a[34] / c}
    if a[35]:
        o.update({"warps started": a[35], "quads a warp": a[36] / a[35], "pixels a warp": a[37] / a[35]})
    o["wait"] = {WAIT[i]: round(100 * a[2 + i] / (W * c), 1) for i in range(12)}
    out[n] = o
    print(f"== {n}"); print("  " + "  ".join(f"{k} {v:.1f}" if isinstance(v, float) else f"{k} {v}" for k, v in o.items() if k != "wait")); print("  warps' time %: " + ", ".join(f"{k} {v}" for k, v in o["wait"].items() if v))
t = sum(a[0] for a in st.values()); print("total cycles", t, " issue %.1f" % (100 * sum(a[1] for a in st.values()) / t))
if "json" in sys.argv:
    B = int(sys.argv[sys.argv.index("json") + 1]); b = []           # the course over time, B cycles a point
    acc = None
    for r in rows:
        n = NAME.get(r[1], "?")
        if acc is None or acc["n"] != n or acc["c"] >= B:
            acc = {"n": n, "c": 0, "i": 0, "u": 0, "w": 0, "f": 0}; b.append(acc)
        acc["c"] += r[2]; acc["i"] += r[3]; acc["u"] += r[33]; acc["w"] += W * r[2] - r[4]; acc["f"] += r[34]
    json.dump({"stages": out, "course": b}, open(D + "/trace.json", "w"))
