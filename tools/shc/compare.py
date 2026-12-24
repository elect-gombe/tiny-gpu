#!/usr/bin/env python3
"""The compiler against the hand-written programs of syn/host and sim/raster, for the same computation (shaders/same/*.cpp): instructions a loop (a quad), and a
model's cycles: kernels: a turn of the 4 warps (sim/order_loop.py), the hand-written ones ordered by sim/sched.py, ours searched too; shaders: sim/sched.py's cost of a quad. python3 tools/shc/compare.py [-v] [NAME ..]   -v: by operation; -d DIR: writes the programs"""
import collections
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__)); TOP = os.path.join(HERE, "..", "..")
for k, v in dict(WARPS="4", FP_LANES="4", FP_FPIPE="3", LFP="10", FMA="1", FPRF="1", SB="2", FP16="0", FP_IREG="0", PAIRS="1", HASCMP="0", SUBMIT="0", LIST="1", VM="1").items():
    os.environ.setdefault(k, v)
sys.path[:0] = [HERE] + [os.path.join(TOP, x) for x in ("sim", "sim/fpu", "sim/raster", "syn/host")]
import asm
import order_loop
import run_raster as RR
import run_setup as S
import run_vtx as V
import sched
import shc

SAME = os.path.join(TOP, "shaders", "same")
b32 = lambda x: f"{hex(V.hi16(x) << 16)}UL"
L, W = (0.3, -0.6, 0.5), (1.5, 2.5)


def programs():
    """name -> (hand-written, file, function, definitions, latencies)"""
    li = dict(zip(("LA", "LB", "LC"), map(b32, L))); un = dict(zip(("WX", "WY"), map(b32, W))); v, s = (6, 4, 20), (9, 5, 34)
    S.LIT = True
    d = lambda part=0, flat=0, cull=-1: dict(YBIT=0, HR=1, HB=0, CULL=cull, FLAT=flat, PART=part, LIT=1, AWAY=S.OUT_AWAY)
    num = [(0x3F80 + k, 0x40 * k) for k in range(12)]
    px = {"TOON_THR": int(RR.TOON_THR * 8192), "TOON_K0": RR.TOON_K[0], "TOON_K1": RR.TOON_K[1]}
    two = lambda p: hex(V.fadd(p[0] << 16, p[1] << 16)) + "UL"; n = dict(zip(RR.SELF_REG, num))
    return {"plain": (V.kernel_f(4), "vertex.cpp", "plain", {"STRIDE": 4}, v),
            "lit": (V.kernel_f(4, L), "vertex.cpp", "lit", {"STRIDE": 4, **li}, v),
            "union": (V.kernel_f(8, L, union=W), "vertex.cpp", "all", {"STRIDE": 8, **li, **un}, v),
            "light": (V.kernel_l(4, 32), "vertex.cpp", "light", {"STRIDE": 4, "VIEW": 32}, v),
            "mix": (V.kernel_mix(), "vertex.cpp", "mix", {}, v),
            "copy": (V.kernel_copy(128, 128, 0, 32), "vertex.cpp", "copy", {"COPY_W": 128, "COPY_TU": 0, "COPY_TV": 32}, v),
            "setup": (S.kernel_p(), "setup.cpp", "pairs", d(), s),
            "setup cull": (S.kernel_p(cull=1), "setup.cpp", "pairs", d(cull=1), s),
            "outline": (S.kernel_p(part="outline", flat=True, cull=0), "setup.cpp", "pairs", d(1, 1, 0), s),
            "shadow": (S.kernel_p(part="shadow", flat=True, cull=0), "setup.cpp", "pairs", d(2, 1, 0), s),
            "gtexi": (RR.SHADERS["gtexi"], "pixel.cpp", "gtexi", px, RR.SHADER_LAT),
            "gdepth": (RR._gdepth_src(), "pixel.cpp", "gdepth", px, RR.SHADER_LAT),
            "gtoon": (RR._gtoon_src(), "pixel.cpp", "gtoon", px, RR.SHADER_LAT),
            "gself": (RR._gself_src(num), "pixel.cpp", "gself", {**px, "SELF": 1, "G": two(n["g"]), "UD": two(n["ud"]), "VD": two(n["vd"]), "DD": two(n["dd"])}, RR.SHADER_LAT)}


def loop(text):
    """the instructions of the part that repeats"""
    ls = [x.split(";")[0].strip() for x in text.split("\n")]; ls = [x for x in ls if x]
    if "main:" in ls:
        return [x for x in ls[ls.index("main:") + 1:] if x[-1] != ":"]
    e = max(k for k, x in enumerate(ls) if x.startswith("BR")); to = ls[e].split()[1] + ":"
    return [x for x in ls[ls.index(to):e + 1] if x[-1] != ":"]


def final(text, lat, search):
    """a kernel as it runs: (instructions of the loop, cycles of a turn of the 4 warps on sim/order_loop.py's model)"""
    g = sched._Prog(sched.schedule(asm.assemble(text), os.environ, lat, search=search)[0], 0); lin, lout = g.live()
    k = next(k for k in range(len(g.ws)) if g.br[k] == k)
    return len(g.ws[k]), order_loop.search(g.ws[k], lin[k], lout[k], sched.fields, 0)[3]


def estimate(text, lat):
    w, lb = asm.assemble(text, want_labels=True); px = "main" in lb; e = lb.get("main", 0); P = sched.params(os.environ, lat, 24 if px else 0)
    g = sched._Prog(sched.schedule(w, os.environ, lat, e, 24 if px else 0)[0] if not text.startswith("; in order") else w, e)
    b = g.fit(P)
    return b and b[0]


def one(n):
    hand, f, fn, d, lat = programs()[n]; slots = shc.Slots(8 if fn == "gself" else 16, range(16, 24) if fn == "gself" else ()) if f == "pixel.cpp" else None
    mine = shc.compile_shader(os.path.join(SAME, f), fn, d, lat, {}, slots)
    if f == "pixel.cpp":
        return n, hand, mine, [(len(loop(t)), estimate(t, lat) or 0) for t in (hand, mine)]
    return n, hand, mine, [final(hand, lat, 0), final(mine, lat, int(os.environ.get("SCHED_SEARCH", "6000")))]


def main():
    a = sys.argv[1:]; v = "-v" in a; out = a[a.index("-d") + 1] if "-d" in a else None
    only = [x for x in a if x not in ("-v", "-d", out)]
    print(f"{'':12}{'hand':>6}{'shc':>6}{'':6}{'model: hand':>12}{'shc':>8}")
    with multiprocessing.Pool(int(os.environ.get("JOBS", "4"))) as pool:
        for n, hand, mine, e in pool.imap(one, [n for n in programs() if not only or n in only]):
            h, m = loop(hand), loop(mine); (a, x), (b, y) = e
            print(f"{n:12}{a:6}{b:6}{b - a:+6}{x:12.0f}{y:8.0f}{100 * (y / x - 1):+7.1f}%", flush=True)
            if v:
                c = [collections.Counter(x.split()[0] for x in t) for t in (h, m)]
                print("            " + "  ".join(f"{k} {c[0][k]}:{c[1][k]}" for k in sorted(c[0] | c[1]) if c[0][k] != c[1][k]))
            if out:
                os.makedirs(out, exist_ok=True); q = n.replace(" ", "_")
                open(os.path.join(out, q + ".hand.s"), "w").write(hand); open(os.path.join(out, q + ".shc.s"), "w").write(mine)


os.environ.setdefault("SHC_SEARCH", "1"); RR.gen_shaders()
if __name__ == "__main__":
    main()
