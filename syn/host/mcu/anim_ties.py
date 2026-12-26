#!/usr/bin/env python3
"""anim_ties.py DIR FILE: the sums anim_rounds.py printed (FILE) that differ from the model's (DIR/m<K>/model.npz): does another colour at one pixel where two triangles are equally deep (a tie) explain each of them?
A pixel's change by d (in a word w places from the end) changes the sum of sums by d * w modulo 2^32: 65536 colours for a handful of ties, so rarely by chance; but a sum that differs from the model's in its upper half only is explained by almost any tie at an odd x (the change is d * 65536 there): of wrong pixels at odd places this misses some. Sums that several ties explain are looked for with the changes found one at a time (over all frames' sums)"""
import collections, re, sys
import numpy as np
D = sys.argv[1]; got = collections.defaultdict(dict)
for k, s, n in re.findall(r"frame (\d+): sum (\w+) (\d+) times", open(sys.argv[2]).read()): got[int(k)][int(s, 16)] = int(n)
bad = 0
for k, sums in sorted(got.items()):
    z = np.load(f"{D}/m{k:03d}/model.npz"); px = z["cb"].astype(np.uint64); w = (px[:, ::2] | px[:, 1::2] << np.uint64(16)).ravel(); N = len(w); want = int((w * np.arange(N, 0, -1, dtype=np.uint64)).sum()) & 0xFFFFFFFF
    one = {}
    for y, x in np.argwhere(z["tie"]):
        d = (np.arange(65536, dtype=np.int64) - int(px[y, x])) << 16 * (x & 1); s = (want + d * (N - (int(y) * px.shape[1] + int(x)) // 2)) & 0xFFFFFFFF
        for q in sums:
            for c in np.nonzero(s == q)[0]: one[int(y), int(x), int(c)] = (int(s[c]) - want) & 0xFFFFFFFF
    for q, n in sums.items():
        e = [p for p, d in one.items() if (want + d) & 0xFFFFFFFF == q] or [(p, r) for p, a in one.items() for r, b in one.items() if p[:2] < r[:2] and (want + a + b) & 0xFFFFFFFF == q]
        bad += n * (not e); print(f"frame {k}: {q:08x} {n} times: {'a tie at ' + str(e[0]) if e else 'NOT one tie'} ({int(z['tie'].sum())} ties)")
print(f"{bad} pictures not explained")
