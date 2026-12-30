#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""circuit.py DIR SIMULATOR [AT_A_TIME]: what gpu.cpp kept (GPU_DUMP) once more, by the simulated circuit (Verilator, 256 MB: syn/x138/vsim.sh DIR 26); the memory behind each start has to be the same.
Says where it is not: a frame (which row and column) or something else. Status 1 if a frame differs."""
import array, concurrent.futures, os, re, subprocess, sys, time
D, SIM = sys.argv[1:3]; N = int(sys.argv[3]) if len(sys.argv) > 3 else 6; PAGE = 65536; HOLE = 0x2FC000 // 4
def pages(n): b = open(n + ".bin", "rb").read(); return {k: b[PAGE * i:PAGE * i + PAGE] for i, k in enumerate(array.array("I", open(n + ".idx", "rb").read()))}
def one(k):
    w = f"{D}/{k}"; m = pages(w + "/before"); want = pages(w + "/after"); zero = bytes(256); out = []; t = time.time()
    for n in sorted(m):
        last = False
        for a in range(0, PAGE, 256):
            b = m[n][a:a + 256]
            if b != zero: out += ([] if last else [f"@{(n * PAGE + a) // 4:x}"]) + [f"{x:08x}" for x in array.array("I", b)]
            last = b != zero
    open(w + "/frame.hex", "w").write("\n".join(out) + "\n"); h = array.array("I", m.get(HOLE * 4 // PAGE, bytes(PAGE)))[HOLE % (PAGE // 4):][:8]; open(w + "/prog.hex", "w").write("".join(f"{x:08x}\n" for x in h))    # (the bench writes a program there: what is there already)
    for f in ("mem.hex", "fb.hex"):
        if os.path.exists(f"{w}/{f}"): os.remove(f"{w}/{f}")
    subprocess.run([SIM], cwd=w, stdout=open(w + "/log.txt", "w"), stderr=subprocess.STDOUT); got = {}; at = 0
    if not os.path.exists(w + "/mem.hex"): return k, "the simulation wrote no memory: " + open(w + "/log.txt").read()[-200:], 1
    for l in open(w + "/mem.hex"):
        l = l.strip()
        if l[:1] == "@": at = int(l[1:], 16)
        elif l and l[0] != "/":
            v = 0 if "x" in l else int(l, 16)
            if v: got.setdefault(at * 4 // PAGE, array.array("I", bytes(PAGE)))[at % (PAGE // 4)] = v
            at += 1
    c = open(w + "/cmds.txt").read(); fb = re.search(r"^1c ([0-9a-f]+)$", c, re.M); is_pass = "\n01 8\n" in c; fb = int(fb[1], 16) if fb and is_pass else -1; seen = other = 0; where = set(); wrote = 0
    for n in set(got) | set(want) | set(m):
        g = got.get(n, array.array("I", bytes(PAGE))); x = array.array("I", want.get(n, bytes(PAGE))); y = array.array("I", m.get(n, bytes(PAGE)))
        if x != y: wrote += sum(a != b for a, b in zip(x, y))
        if g == x: continue
        for i in range(PAGE // 4):
            if g[i] != x[i]:
                a = n * PAGE // 4 + i - fb
                if fb >= 0 and 0 <= a < 512 * 480 and a % 512 < 320: seen += 1; where.add((a // 512, a % 512 * 2))
                else: other += 1; where.add(hex(4 * (n * PAGE // 4 + i)))
    return k, f"{'pass  ' if is_pass else 'launch'}: words that it changed {wrote}, that differ in the frame {seen}, elsewhere {other} {list(where)[:3] if where else ''} ({time.time() - t:.0f} s) {' '.join(open(w + '/log.txt').read().split())[-90:]}", seen
with concurrent.futures.ThreadPoolExecutor(N) as e: r = list(e.map(one, sorted(int(x) for x in os.listdir(D) if x.isdigit())))
for k, s, _ in r: print(k, s)
bad = sum(b for _, _, b in r); print("THE FRAMES ARE THE SAME" if not bad else "FRAMES DIFFER"); sys.exit(bad > 0)
