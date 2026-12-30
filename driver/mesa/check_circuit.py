#!/usr/bin/env python3
"""check_circuit.py SIM DIR: every job that Mesa sent (TINYGPU_DUMP=DIR) once more on the simulated circuit SIM (syn/x138/vsim.sh OUT 26): all buffers must end up the same as the model's."""
import concurrent.futures as cf, os, re, struct, subprocess, sys
import numpy as np
sim, top = os.path.abspath(sys.argv[1]), sys.argv[2]


def job(n):
    d = os.path.join(top, n); subprocess.run(["nice", sim], cwd=d, stdout=open(d + "/log.txt", "w"), stderr=subprocess.STDOUT); log = open(d + "/log.txt").read(); t = [int(a) for a in re.findall(r"MARK cycle=(\d+) tag=[01]\b", log)]
    got = np.zeros(1 << 26, np.uint32); at = 0
    for l in open(d + "/mem.hex"):
        if l[0] == "@": at = int(l[1:], 16)
        elif l[0] not in "/\n": got[at] = int(l, 16); at += 1
    b = open(d + "/after.bin", "rb").read(); p = words = bad = 0; first = []
    while p < len(b):
        a, s = struct.unpack_from("<II", b, p); want = np.frombuffer(b, np.uint32, s // 4, p + 8); q = np.flatnonzero(got[a // 4: (a + s) // 4] != want); words += s // 4; bad += len(q); first += [hex(a + 4 * int(x)) for x in q[:3]]; p += 8 + s
    return f"job {n}: {words} words, {bad} differ {first[:3]}; {t[-1] - t[0] if len(t) > 1 else '?'} cycles", bad


with cf.ThreadPoolExecutor(10) as e: r = list(e.map(job, sorted(os.listdir(top), key=int)))
print("\n".join(x for x, _ in r)); sys.exit(any(b for _, b in r))
