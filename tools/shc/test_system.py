#!/usr/bin/env python3
"""Compiled programs on the whole simulated 138K circuit with its caches (the 138K's tb.v, TEST = 5, DUMP = 1), every word of the SDRAM against sim32.py; TG_PAIRS = 0 and 3, and how many cycles each takes.
python3 tools/shc/test_system.py SIMULATOR FOLDER [seeds, default 2]     SIMULATOR: the verilated tb.v; FOLDER: a new one for the jobs (JOBS: how many at a time). Needs gcc.
The jobs: the demos' vertex and setup programs one after the other (shaders/demos), the two vertex programs of the dance (shaders/toon.cpp, with their vertices in the SDRAM), and lists of random programs of test_pairs.py.
KINDS=vote: random programs with all_negative, TG_BRV = 0 and 1, for a circuit with the parameter BRV.
A pair in the shared or the vertex memory (PAIR NOTE of the circuit) counts as an error. One at 8 n + 4 does not: the compiler makes it on purpose, when the even register belongs to the second word."""
import os
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", ".."); sys.path[:0] = [HERE, os.path.join(ROOT, "sim")]
T = 16; WORDS = 1 << 21; PROG, LIST = 0x1E0000, 0x1FE000; LANES = {"TG_LANES": T}

CMP = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int no_number(unsigned x) { return (x & 0x7FFFFFFF) > 0x7F800000; }       /* (sim32.py has other signs) */
int main(int c, char **v)           /* mem.hex want.bin: how many of the first words differ, and the first of them (0x8F000 on: tb.v puts prog.hex there) */
{
    static unsigned w[1 << 21], m[1 << 21]; static char l[4096]; size_t at = 0, n = 0, bad = 0; FILE *g = fopen(v[2], "rb"), *f = fopen(v[1], "r"); if (c < 3 || !g || !f) return puts("no memory"), 1;
    size_t k = fread(w, 4, 1 << 21, g), lim = c > 3 ? atoi(v[3]) : 3;
    while (fgets(l, sizeof l, f)) {
        if (l[0] == '/' || l[0] == '\n') continue;
        if (l[0] == '@') { at = strtoul(l + 1, 0, 16); continue; }
        for (char *p = strtok(l, " \n"); p; p = strtok(0, " \n"), at++) if (at < k) m[at] = strtoul(p, 0, 16), n++;
    }
    for (size_t i = 0; i < k; i++) if (m[i] != w[i] && !(no_number(m[i]) && no_number(w[i])) && (i < 0x8F000 || i >= 0x8F800) && bad++ < lim) printf("[%zx: %08x, should be %08x] ", i, m[i], w[i]);
    printf("%zu %zu\n", n, bad); return 0;
}
"""
# what of toon.cpp this circuit does in another way: its vertex memory keeps 16 bits at a place, so the vertices go to the SDRAM; and it takes a slot of the shared memory back at a store to half word 25 (done() writes 24 and 25 as one)
TOON = (("ring<int> out(framei(15) + i * 8)", "mem<0, int> out(framei(15) + i * 8)"), ("r.as<int>().done(12, 0x20000)", "__tg_done(1, r.a + 25, 2)"))


def votes(rnd):
    """a random program with all_negative: ifs with and without else, loops that end by a vote; in about half of the warps a number is negative in all threads"""
    o = []; nv = [6]; num = lambda: f"v{rnd.randrange(6)}"; ask = lambda: f"all_negative(({num()} >> 16) | ((n_ >> 4) * {rnd.randrange(1, 8)} + {rnd.randrange(8)} & 4 ? -32768 : 0))"
    def work(n):
        return " ".join(f"{num()} {rnd.choice(['+=', '-=', '^='])} {rnd.choice([num(), str(rnd.randrange(1, 30000))])};" for _ in range(rnd.randrange(1, n + 1)))
    for _ in range(rnd.randrange(3, 9)):
        k = rnd.random(); a = ask(); no = rnd.choice(["", "!"])
        if k < .4:
            o.append(f"if ({no}{a}) {{ {work(4)} }}")
        elif k < .7:
            o.append(f"if ({no}{a}) {{ {work(3)} }} else {{ {work(3)} }}")
        elif k < .9:
            nv[0] += 1; i = f"i{nv[0]}"; o.append(f"{{ int {i} = {rnd.randrange(2, 7)}; do {{ {work(3)} if ({no}{ask()}) break; {work(2)} }} while (--{i} != 0); }}")
        else:
            o.append(f"if ({num()} & 64) {{ {work(3)} }}")          # (threads apart, and together again)
        o.append(work(2))
    return ('#include "tgpu.h"\nKERNEL(t)() { int n_ = index(); mem<0, int> p(framei(0) + n_ * 64), o(framei(1) + n_ * 64); ' + " ".join(f"int v{i} = p[{i}];" for i in range(6)) + " " + " ".join(o) + " " + " ".join(f"o[{i}] = v{i};" for i in range(6)) + " }")


def job(kind, seed):
    """-> (the memory, [(source or file, name, threads, c[16] .., records in the shared memory from word .. on or None)])"""
    import numpy as np
    import test_pairs
    U, FL = np.uint32, np.float32; r = np.random.default_rng(seed); mem = np.zeros(WORDS, U); mem[:PROG] = r.integers(0, 1 << 32, PROG, U) & U(0xFFFFFFC0)      # (an F register of sim32.py has no lower 6 bits)
    fb = lambda x: np.asarray(x, FL).view(U) & U(0xFFFFFFC0); D = os.path.join(ROOT, "shaders", "demos") + "/"; a, b = r.uniform(0, 6.28, 2); ca, sa, cb, sb = np.cos(a), np.sin(a), np.cos(b), np.sin(b)
    turn = np.array([cb, sa * sb, ca * sb, 0, ca, -sa, -sb, sa * cb, ca * cb]); view = [*turn, 45., 9000., 5120., 3840., -700000., 2000.]; f = lambda *x: list(map(int, fb(x)))
    if kind == "knot":
        m = mem[0x140000:][: 16 * 1024].reshape(-1, 16)[:, :6]; m[:, :3] = fb(r.uniform(-10, 10, (1024, 3))); m[:, 3:] = fb(r.uniform(-1, 1, (1024, 3))); m = mem[0x140000:][: 8 * 1024].reshape(-1, 8); m[:] = fb(r.uniform(-9, 9, m.shape))
        return mem, [(D + "knot.cpp", "knot_vs", 1008, [*f(*view), 0], None), (D + "knot.cpp", "knot_vs", 16, [*f(*view), 1008], None), (D + "knot.cpp", "knot_setup", 1008, [5, 31, 31, 0], None)]
    if kind == "terrain":
        mem[0x140000:][:2048] = r.integers(0, 1200, 2048, U); mem[0x140800:][:128] = r.integers(0, 12, 128, U); c = f(5000., -3000., 200., 5000., 5120., 3000., 1500., -9e7, 32000.)
        return mem, [(D + "terrain.cpp", "terrain_vs", 1008, c, None), (D + "terrain.cpp", "terrain_setup", 960, c, None)]
    if kind == "waves":
        mem[0x140000:][:64] = r.integers(0, 9000, 64, U); c = f(1., ca, sa, 9000., -2500., .9, .43, 6000., 5120., 3840., -9e7, 32000.); return mem, [(D + "waves.cpp", "waves_vs", 832, [*c, 0], None), (D + "waves.cpp", "waves_vs", 832, [*f(-1.), *c[1:], 832], None)]
    if kind in ("model", "dragon"):
        m = mem[0x0A0000:][:4096].reshape(-1, 4); m[:, :3] = fb(r.uniform(-10, 10, (1024, 3))); q = r.integers(0, 1008, (1008, 4), U); mem[0x0C0000:][:2016] = (q[:, ::2] | q[:, 1::2] << U(16) | np.array([[0, 0]], U)).ravel() | (r.integers(0, 2, 2016, U) << U(15)) * np.tile(np.array([1, 0], U), 1008)
        return mem, [(D + "model.cpp", kind + "_vs", 1008, [*f(*view), 0], None), (D + "model.cpp", "model_setup", 1008, [0, 0, 0, 0, *f(1.)], None)]
    if kind in ("dance", "light"):
        layout = open(os.path.join(ROOT, "shaders", "toon_layout.h")).read(); mats = int(re.search(r"#define MATS\s+(0x[0-9A-Fa-f]+)", layout)[1], 16); m = mem[mats:][:2048].reshape(-1, 16); m[:] = fb(r.uniform(-1, 1, m.shape)); m[:, [3, 7, 11]] = fb(r.uniform(-5, 5, (128, 3)))
        n = 240; s = mem[0x0A0000:][: 8 * n].reshape(-1, 8); s[:, :6] = fb(r.uniform(-2, 2, (n, 6))); s[:, 6] = fb(r.uniform(-1, 1, n)); w = (r.integers(0, 128, n, U) * 32) | (r.integers(0, 128, n, U) * 32) << U(12) | (r.integers(0, 129, n, U) * r.integers(0, 2, n, U)) << U(24)
        s[:, 7 if kind == "dance" else 3] = w; at = 0x400000 | 0x1A0000 * 2; c = [*f(.5, ca, -sa, sa, 5120., 9000., 3840., -9000., 30000., -90000., .6, .7, -.4, 700., .05), at] if kind == "dance" else [*f(512., 9., -21., 1024., 21., 9., 30., 13., 700., -700., -990.), 0, 0, 0, 0, at]
        return mem, [(os.path.join(ROOT, "shaders", "toon.cpp"), "toon_vs_dance" if kind == "dance" else "toon_light_vs_dance", n, c, 0x0A0000 - 8)]
    out = []; head = test_pairs.HEAD.replace("sdram(0) +", "framei(0) +").replace("sdram(0x8000) +", "framei(1) +"); k = 0
    while kind == "vote" and len(out) < 16:
        out.append((votes(random.Random(1000 * seed + k)), "t", 120, [0x400000 | 2 * (0x010000 * len(out)), 0x400000 | 2 * (0x010000 * len(out) + 0x8000)], None)); k += 1
    while len(out) < 16:
        src, _ = test_pairs.program(random.Random(1000 * seed + k)); out.append((head + src[len(test_pairs.HEAD):], "t", 120, [0x400000 | 2 * (0x010000 * len(out)), 0x400000 | 2 * (0x010000 * len(out) + 0x8000)], None)); k += 1
    return mem, out


def make(a):
    """writes a job for both settings (in processes of their own: core32.py reads TG_PAIRS once)"""
    top, kind, seed, pairs = a; import numpy as np
    import cpp, sbann, sim32, test_cpp; U = np.uint32
    mem, launches = job(kind, seed); d = f"{top}/{kind}{seed}_{pairs}"; os.makedirs(d); done = {}; L = []; out = []
    for k, (src, name, n, c, rec) in enumerate(launches):
        key = (src, name)
        if key not in done:
            if rec:
                t = open(src).read(); assert all(a in t for a, _ in TOON)
                for x in TOON:
                    t = t.replace(*x)
                src = d + "/toon.cpp"; open(src, "w").write(t)
            ir = cpp.to_ir(src, LANES, ("-I", os.path.join(ROOT, "shaders"))) if src.endswith(".cpp") else test_cpp.ir("#define TG_LANES 16\n" + src)
            try:
                p = cpp.compile_ir(ir, "kn_" + name)
            except cpp.Err as e:
                if "registers" in str(e) and kind == "random":
                    continue
                raise
            at = PROG + 0x1000 * len(done); w = [y for x in sbann.annotate(list(p.words), True) for y in (x & 0xFFFFFFFF, x >> 32)]; assert len(w) <= 0x800 and at + len(w) < LIST; done[key] = at, p, w; out.append(f"{name} {len(w) // 2} LD2 {p.text.count('LD2')} ST2 {p.text.count('ST2')}" + (f" BRV {p.text.count('BRV')} VOTE {p.text.count('VOTE')}" if kind == "vote" else ""))
        L.append((done[key], n, c, rec))
    for at, p, w in done.values():
        mem[at: at + len(w)] = np.array(w, U)
    for k, ((at, p, w), n, c, rec) in enumerate(L):
        mem[LIST + 24 * k:][:24] = np.array([2 | (k == len(L) - 1), n | (n << 16 if rec else 0), 0x40000, rec or 0x50000, 0, 0, at, 0, *c, *[0] * (16 - len(c))], U)
    with open(d + "/frame.hex", "w") as f:
        f.write("@0\n" + "\n".join(map("%08x".__mod__, mem.tolist())) + "\n")
    open(d + "/prog.hex", "w").write("\n".join("%08x" % x for x in L[0][0][2]) + "\n"); open(d + "/cmds.txt", "w").write(f"c 0\n00 0\nl {LIST:x}\ni\nc 1\n")
    chip = np.zeros(0x20000, U); far = 0x200000
    sim32.FAR = far; sim32.Warp.space = lambda self, s, w, k: (self.m.far, w - far) if w >= far else (self.m.mem, w)
    for (at, p, w), n, c, rec in L:
        if rec:
            chip[0x10000: 0x10000 + 16 * n].reshape(-1, 16)[:, :8] = mem[rec + 8:][: 8 * n].reshape(-1, 8)
        m = sim32.Machine(p.text.replace(f"#{0x20019}]", f"#{0x20018}]"), chip, fp18=True, k138=dict(local=None, shared=0, slots=[("num", x) for x in c])); m.far = mem; m.run(n, {}, warp=T)
    mem.tofile(d + "/want.bin"); return d, out


def run(sim, cmp, d):
    os.mkfifo(d + "/mem.hex")
    with open(d + "/log.txt", "w") as f:
        c = subprocess.Popen([cmp, "mem.hex", "want.bin", os.environ.get("SHOW", "3")], cwd=d, stdout=subprocess.PIPE, text=True); subprocess.run(["nice", sim], cwd=d, stdout=f, stderr=f)
    try:
        o = c.communicate(timeout=20)[0].strip()
    except subprocess.TimeoutExpired:                       # (the simulation ended without writing its memory)
        c.kill(); o = c.communicate()[0].strip() or "no memory"
    log = open(d + "/log.txt").read(); t = [int(x) for x in re.findall(r"MARK cycle=(\d+)", log)]; e = [l for l in log.split("\n") if re.search("ERROR|TIMEOUT|in the shared or the vertex memory$", l) and "odd address" not in l]; q = re.search(r"PAIR NOTE: (\d+) pairs in .*, (\d+) at", log); e += [q[0]] if q and q[1] != "0" else []; o += f", {q[2]} pairs run at 8 n + 4" if q else ""
    os.remove(d + "/mem.hex"); os.remove(d + "/frame.hex"); return (t[-1] - t[0] if len(t) > 1 else 0), o, e


def main():
    if sys.argv[1] == "make":
        for a in sys.argv[5:]:
            d, o = make((sys.argv[2], a, int(sys.argv[3]), int(sys.argv[4]))); print(d, *o, sep="; ")
        return 0
    sim, top = map(os.path.abspath, sys.argv[1:3]); seeds = int(sys.argv[3]) if len(sys.argv) > 3 else 2; os.makedirs(top); open(top + "/cmp.c", "w").write(CMP); subprocess.run(["gcc", "-O2", "-o", top + "/cmp", top + "/cmp.c"], check=True)
    J = [(k, s, p) for s in range(seeds) for k in os.environ.get("KINDS", "knot terrain waves model dragon dance light random").split() for p in ((0, 4) if k == "vote" else (0, 3))]; bad = 0
    def one(j):
        k, s, p = j; m = subprocess.run([sys.executable, __file__, "make", top, str(s), str(p), k], env={**os.environ, "TG_PAIRS": str(p & 3), "TG_BRV": str(p >> 2)}, capture_output=True, text=True)
        return (0, "not made: " + m.stderr[-600:], [], "") if m.returncode else (*run(sim, top + "/cmp", f"{top}/{k}{s}_{p}"), m.stdout.strip().split("; ", 1)[1])
    with ThreadPoolExecutor(int(os.environ.get("JOBS", 8))) as e:
        R = dict(zip(J, e.map(one, J)))
    for (k, s, p), (t, o, e, what) in R.items():
        if k == "vote" and p and not o.startswith("not made"):          # (the same numbers with BRV as without it)
            a, b = (open(f"{top}/{k}{s}_{x}/want.bin", "rb").read()[:4 * PROG] for x in (0, p)); e = e + ["TG_BRV changes the results"] * (a != b)
        ok = o.split(",")[0].split()[-1:] == ["0"] and o.split()[0] == str(WORDS) and not e and t; bad += not ok
        print(f"{'ok ' if ok else 'BAD'} {k} {s} TG_PAIRS={p & 3}{' TG_BRV=1' if p >> 2 else ''}: {t} cycles{'' if not p or not R[k, s, 0][0] else f' ({100 * t / R[k, s, 0][0] - 100:+.1f} %)'}; words, differ: {o} {' '.join(e[:5])}; {what[:300]}")
    print(f"{'FAIL' if bad else 'PASS'}: {len(R)} jobs, {bad} bad"); return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
