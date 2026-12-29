"""How many of a frame's quads are of one colour, dark, lit or both, from quads.txt (XPX=-DQLOG). Usage: python3 tools/quads.py RUN/quads.txt"""
import sys, struct, collections
f = lambda h: struct.unpack(">f", bytes.fromhex(h.zfill(8)))[0]
for path in sys.argv[1:]:
    rows = [l.split() for l in open(path)]
    cyc = [int(r[0]) for r in rows]
    # the map comes first: the largest gap between two quads splits it from the frame
    gaps = sorted(((b - a, i + 1) for i, (a, b) in enumerate(zip(cyc, cyc[1:]))), reverse=True)[:4]
    print(path.split("/")[-2], len(rows), "quads; largest gaps", gaps[:3])
    k = gaps[0][1]; R = rows[k:]
    n = collections.Counter(); px = collections.Counter(); cov = collections.Counter()
    for r in R:
        x0, x1, y0, y1 = (f(t) for t in r[5:9]); C = [f(t) for t in r[9:21]]
        pl = lambda j: [int(C[j] + x * C[j + 1] + y * C[j + 2]) for y in (y0, y1) for x in (x0, x1)]
        li = pl(9); m = int(r[3], 2) if set(r[3]) <= {"0", "1"} and len(r[3]) == 4 else int(r[3], 16)
        flat = all(C[j] == 0 for j in (4, 5, 7, 8, 10, 11)); dark = all(v < 1638 for v in li); lit = all(v >= 1638 for v in li)
        c = "flat" if flat else "dark" if dark else "lit" if lit else "mixed"
        n[c] += 1; px[c] += bin(m).count("1"); cov[bin(m).count("1")] += 1
    t = sum(n.values()); print("  frame:", t, "quads,", sum(px.values()), "lanes with a pixel;", {c: f"{v} ({100 * v / t:.1f}%)" for c, v in n.most_common()}, "covered lanes:", dict(sorted(cov.items())))
