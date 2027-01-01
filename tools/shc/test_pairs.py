#!/usr/bin/env python3
"""LD2 and ST2 (TG_PAIRS=3): random programs of loads and stores through two addresses that are the same memory in some threads and not in others, against Python; before and after order.py.
python3 tools/shc/test_pairs.py [programs, default 160]     (JOBS)"""
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

os.environ["TG_PAIRS"] = "3"; HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import numpy as np                                          # noqa: E402
import cpp as shc                                               # noqa: E402
import test_cpp as T                                        # noqa: E402

N = 16; WORDS = 32; R = lambda x: x & 0xFFFFFFFF
HEAD = '#include "tgpu.h"\n#pragma GCC diagnostic ignored "-Wall"\nKERNEL(t)() { int n_ = index(); mem<0, int> p(sdram(0) + n_ * 64), q(sdram(0) + n_ * 64 + ((n_ & 3) << 2)), o(sdram(0x8000) + n_ * 64); mem<1, int> s(n_ * 64); '


def program(rnd):
    """-> (C++, what it does: (memory of one thread, the thread) -> nothing)"""
    src, do, nv = [], [], 0; kind = {}; place = lambda: (rnd.choice("pq"), rnd.randrange(8))
    for _ in range(rnd.randrange(8, 26)):
        k = rnd.random()
        if k < .5 or nv < 2:
            w, i = place(); f = rnd.random() < .3; v = nv; nv += 1; kind[v] = f
            src.append(f"{'float' if f else 'int'} v{v} = {w}{'.as<float>()' if f else ''}[{i}];"); do.append(("ld", v, w, i))
            if rnd.random() < .6:                           # (its other half: soon)
                v = nv; nv += 1; kind[v] = f; src.append(f"{'float' if f else 'int'} v{v} = {w}{'.as<float>()' if f else ''}[{i ^ 1}];"); do.append(("ld", v, w, i ^ 1))
        elif k < .7:
            a = [v for v in range(nv) if not kind[v]]
            if a:
                x, y = rnd.choice(a), rnd.choice(a); op = rnd.choice("+-^"); v = nv; nv += 1; kind[v] = False; src.append(f"int v{v} = v{x} {op} v{y};"); do.append((op, v, x, y))
        else:
            w, i = place()
            for j in (i, i ^ 1)[: 1 + (rnd.random() < .7)]:
                v = rnd.randrange(nv); src.append(f"{w}{'.as<float>()' if kind[v] else ''}[{j}] = v{v};"); do.append(("st", v, w, j))
    for v in range(nv):
        src.append(f"o{'.as<float>()' if kind[v] else ''}[{v % 24}] = v{v};"); do.append(("o", v, 0, v % 24))

    def run(m, t):
        val = {}; out = {}; at = lambda w, i: i + (2 * (t & 3) if w == "q" else 0)
        for op, v, a, b in do:
            if op == "ld":
                val[v] = int(m[at(a, b)])
            elif op == "st":
                m[at(a, b)] = val[v]
            elif op == "o":
                out[b] = val[v]
            else:
                x, y = val[a], val[b]; val[v] = R(x + y if op == "+" else x - y if op == "-" else x ^ y)
        return out
    return HEAD + " ".join(src) + " }", run


def one(seed):
    rnd = random.Random(seed); src, run = program(rnd); text = T.ir(src); two = [0, 0]; bad = []
    for order in (False, True):
        try:
            p = shc.compile_ir(text, "kn_t", order=order)
        except shc.Err as e:
            if "registers" in str(e):
                continue
            raise
        mem = np.zeros(65536 * 2, np.uint32); mem[: N * WORDS] = [rnd.getrandbits(26) << 6 & 0x7EFFFFC0 | 0x01000000 for _ in range(N * WORDS)]; want = mem.copy()      # (no number that an F register would change)
        for t in range(N):
            for k, v in run(want[WORDS * t:], t).items():
                want[0x8000 + WORDS * t + k] = v
        m = T.sim32.Machine(p.text, mem, fp18=True, k138=dict(local=None, shared=0, slots=[])); m.r1 = None; space = T.sim32.Warp.space
        try:
            T.sim32.Warp.space = lambda self, s, w, k: (self.m.mem, w & 0x1FFFF); m.run(N, {}, warp=4)
        finally:
            T.sim32.Warp.space = space
        two = [a + p.text.count(x) for a, x in zip(two, ("LD2", "ST2"))]; d = np.nonzero(mem != want)[0]
        if len(d):
            bad.append(f"BAD seed {seed} order {order}: word {d[0]:x}: {mem[d[0]]:08x}, not {want[d[0]]:08x}\n{src}\n{p.text}")
    return two, bad


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 160
    with ProcessPoolExecutor(int(os.environ.get("JOBS", 8))) as e:
        r = list(e.map(one, range(n)))
    bad = [x for _, b in r for x in b]; print("\n".join(bad[:2])); a, b = (sum(x[k] for x, _ in r) for k in (0, 1))
    print(f"{'FAIL' if bad or not a or not b else 'PASS'}: {n} random programs, {a} LD2, {b} ST2, mismatches={len(bad)}"); return bool(bad or not a or not b)


if __name__ == "__main__":
    sys.exit(main())
