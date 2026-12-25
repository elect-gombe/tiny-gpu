#!/usr/bin/env python3
"""Quick core test: the band build's core (sim/quick/quick_top.sv) runs small real kernels with
simple memory models (tb_quick.v), against a reference build of the same core. Seconds instead
of the half hour a whole band-system simulation takes.

Tests (each on a few warps' worth of work):
  vtx    syn/host/run_vtx.py's vertex kernel, 96 vertices
  setup  syn/host/run_setup.py's triangle setup kernel, 48 triangles
  gtexc  the gtexc fragment shader, 96 quads over 8 triangles (slopes kept in registers)
  gtex   the gtex fragment shader, the same quads
  vote   BRp after CMP rs, rt (all threads' rs < 0 and thread 0's rs != rt) and BRn, against the same worked out from the four words, 96 warps
Every written data word (vtx, setup) or every emitted pixel (shaders) must match the
reference build; cycles are compared with it.

SB=2 (or ANN=1) runs the programs through sim/sbann.py (barrier fields) for both builds.
Usage: python3 sim/quick/run_quick.py [SB=1] [FP_IREG=0] [FP_FPIPE=1] [FMA=0] [JIT=3] [TESTS="vtx setup"]
       REF_* sets the reference build's parameters (default SB=0 FP_IREG=1 FP_FPIPE=2, today's board build).
Prints one line per test: cycles (reference, change) and PASS / FAIL.
"""
import os, random, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "sim", "fpu"))
sys.path.insert(0, os.path.join(ROOT, "sim"))
sys.path.insert(0, os.path.join(ROOT, "sim", "raster"))
import check as C
import asm

PARAMS = ("SB", "FP_IREG", "FP_FPIPE", "FMA", "RF_BRAM_RS", "RF_BRAM_RT", "FP16", "FPRF", "ICFILL")
REF = {"SB": "0", "FP_IREG": "1", "FP_FPIPE": "2", "FMA": "0"}
BUILD = os.path.join(HERE, "build")


def sh(cmd, cwd=None, env=None):
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"failed: {' '.join(cmd)}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout


def netlist(params, name):
    out = os.path.join(BUILD, name)
    os.makedirs(out, exist_ok=True)
    srcs = sorted(os.path.join(ROOT, "src", x) for x in os.listdir(os.path.join(ROOT, "src")) if x.endswith(".sv"))
    G = " ".join(f"-G {k}={v}" for k, v in params.items())
    sh(["yowasp-yosys", "-q", "-p", f"read_slang -j 1 --top quick_top {G} {' '.join(srcs)} {os.path.join(HERE, 'quick_top.sv')}; "
        f"hierarchy -top quick_top; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr {out}/core.v"])
    return out


def gen_env(**kw):
    """the old-ISA program for the reference: the build parameters (FPRF, SB, ...) are not passed on"""
    e = {k: v for k, v in os.environ.items() if k not in PARAMS}
    return dict(e, **kw)


def gen_vtx(d):
    sh([sys.executable, os.path.join(ROOT, "syn", "host", "run_vtx.py")],
       env=gen_env(N="96", THREADS="24", NOSIM="1", OUT=d))
    return {"MODE": 1, "NBLK": 6, "DIN2": 1}


def gen_vtx_f(d):
    tp = gen_vtx(d)
    sys.path.insert(0, os.path.join(ROOT, "syn", "host"))
    import run_vtx
    open(os.path.join(d, "prog_new.hex"), "w").write("".join(f"{w:08x}\n" for w in asm.assemble(run_vtx.kernel_f())))
    return tp


def gen_setup(d):
    sh([sys.executable, os.path.join(ROOT, "syn", "host", "run_setup.py")],
       env=gen_env(SCENE="many", NTRI="48", SIZE="6", THREADS="24", NOSIM="1", OUT=d))
    os.replace(os.path.join(d, "kprog.hex"), os.path.join(d, "prog.hex"))
    return {"MODE": 1, "NBLK": 6, "B2": 0x40000, "B3": 0xE0000, "DIN2": 1}


def gen_shader(d, name, ref=None):
    """ref: the reference build runs this shader instead (a new-ISA shader against the old one)"""
    import run_raster as RR
    RR.gen_shaders()
    open(os.path.join(d, "prog.hex"), "w").write("".join(f"{w:08x}\n" for w in asm.assemble(RR.SHADERS[ref or name])))
    if ref:
        open(os.path.join(d, "prog_new.hex"), "w").write("".join(f"{w:08x}\n" for w in asm.assemble(RR.SHADERS[name])))
    rnd = random.Random(5)
    f18 = lambda v: C.encode(Fraction(v).limit_denominator(1 << 20), 1, 1, 0)
    cmem = [0] * 128
    for slot in range(8):
        for k, (a0, sl) in enumerate(((40000, 40), (2000, 3), (3000, 3))):    # z, u, v planes (8.8 texels)
            vals = (rnd.uniform(0, a0), rnd.uniform(-sl, sl), rnd.uniform(-sl, sl))
            for j, v in enumerate(vals):
                cmem[16 * slot + 3 * k + j] = f18(round(v, 3))
    open(os.path.join(d, "cmem.hex"), "w").write("".join(f"{w:08x}\n" for w in cmem))
    q = []
    for i in range(96):
        slot = (i // 12) % 8
        q.append((rnd.randrange(0, 300, 2) << 32) | (rnd.randrange(0, 220, 2) << 16) | (16 * slot))
    open(os.path.join(d, "quads.hex"), "w").write("".join(f"{w:012x}\n" for w in q))
    return {"MODE": 2, "NQ": len(q)}


def gen_setup_f(d):
    tp = gen_setup(d)
    sys.path.insert(0, os.path.join(ROOT, "syn", "host"))
    import run_setup
    open(os.path.join(d, "prog_new.hex"), "w").write("".join(f"{w:08x}\n" for w in asm.assemble(run_setup.kernel_f())))
    return tp


def gen_vote(d):
    rnd = random.Random(3); v = []
    for b in range(96):
        w = [rnd.randrange(0x8000, 0x10000) for _ in range(4)]
        for k in range(4):
            if b % 16 >> k & 1:
                w[k] = rnd.choice((0, 1, rnd.randrange(0x8000)))
        v += w
    open(os.path.join(d, "din.hex"), "w").write("".join(f"{v[i + 1] << 16 | v[i]:08x}\n" for i in range(0, len(v), 2)))
    head, tail = "CONST R4, #4\nCONST R3, #0\nCONST R5, #0\nCONST R6, #1\nCONST R7, #4096\nMUL R1, %blockIdx, R4\n", """ADD R1, R1, %threadIdx
ADD R1, R1, R7
STR R1, R5
ADD R1, R1, R7
STR R1, R3
RET
"""
    new = head + """ADD R2, R1, %threadIdx
LDR R2, R2
CMP R2, %threadIdx
BRp ALL
BR ONE
ALL:
OR R5, R6, R6
ONE:
CMP R2, %threadIdx
BRz END
BRn SET
BR END
SET:
OR R3, R6, R6
END:
""" + tail
    old = head + """LDR R8, R1
LDR R9, R1, #1
LDR R10, R1, #2
LDR R11, R1, #3
AND R9, R9, R8
AND R10, R10, R11
AND R9, R9, R10
CONST R12, #15
SHR R5, R9, R12
CONST R13, #0
CMP R8, R13
BRz END
OR R3, R6, R6
END:
""" + tail
    for n, t in (("prog.hex", old), ("prog_new.hex", new)):
        open(os.path.join(d, n), "w").write("".join(f"{w:08x}\n" for w in asm.assemble(t)))
    return {"MODE": 1, "NBLK": 96}


TESTS = {"vtx": gen_vtx, "vote": gen_vote, "vtxf": gen_vtx_f, "setupf": gen_setup_f, "setup": gen_setup, "gtexc": lambda d: gen_shader(d, "gtexc"), "gtex": lambda d: gen_shader(d, "gtex"),
         "gtexcs": lambda d: gen_shader(d, "gtexcs"), "gtexs": lambda d: gen_shader(d, "gtexs"),
         "gtexf": lambda d: gen_shader(d, "gtexf", "gtex"), "gtexcf": lambda d: gen_shader(d, "gtexcf", "gtexc")}


def main():
    env = os.environ
    cfg = {k: env[k] for k in PARAMS if k in env}
    ref = dict(REF, **{k[4:]: env[k] for k in env if k.startswith("REF_")})
    jit = int(env.get("JIT", "3"))
    tests = env.get("TESTS", "vtx setup gtexc gtex").split()
    ann = env.get("ANN", "1" if cfg.get("SB") == "2" else "0") == "1"
    os.makedirs(BUILD, exist_ok=True)
    with ThreadPoolExecutor(2) as ex:
        fn = ex.submit(netlist, dict(REF, **cfg), "new")
        fr = ex.submit(netlist, ref, "ref")
        dirs = {}
        for t in tests:
            d = os.path.join(BUILD, "t_" + t)
            os.makedirs(d, exist_ok=True)
            dirs[t] = (d, TESTS[t](d))
            if ann:     # barrier fields for SB=2 (harmless for the other builds)
                import sbann
                ph = os.path.join(d, "prog.hex")
                for x in ("prog.hex", "prog_new.hex"):
                    ph = os.path.join(d, x)
                    if os.path.exists(ph):
                        ws = [int(v, 16) for v in open(ph).read().split()]
                        frm = x == "prog_new.hex" and cfg.get("FPRF") == "1"
                        if frm and env.get("SCHED", "1") == "1":
                            import sched
                            ws = sched.schedule(ws, env, bias=24 if t.startswith("g") else 0)[0]
                        open(ph, "w").write("".join(f"{w:08x}\n" for w in sbann.annotate(ws, frm)))
        nd, rd = fn.result(), fr.result()

    def build(bd):  # one simulator per build: the test settings are plusargs
        sh([os.path.join(ROOT, "sim", "vcc"), "-g2012", "-o", os.path.join(bd, "sim"),
            os.path.join(HERE, "tb_quick.v"), os.path.join(bd, "core.v")])
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(build, {nd, rd}))

    def one(t, side):
        d, tp = dirs[t]
        bd = nd if side == "new" else rd
        wd = os.path.join(d, side)
        os.makedirs(wd, exist_ok=True)
        for x in ("prog.hex", "din.hex", "din1.hex", "din2.hex", "cmem.hex", "quads.hex"):
            if os.path.exists(os.path.join(d, x)):
                open(os.path.join(wd, x), "w").write(open(os.path.join(d, x)).read())
        if side == "new" and os.path.exists(os.path.join(d, "prog_new.hex")):
            open(os.path.join(wd, "prog.hex"), "w").write(open(os.path.join(d, "prog_new.hex")).read())
        P = dict(tp, JIT=jit, ICF=(dict(REF, **cfg) if side == "new" else ref).get("ICFILL", "0"))
        o = sh([os.path.join(ROOT, "sim", "vrun"), os.path.join(bd, "sim")] + [f"+{k}={int(v)}" for k, v in P.items()], cwd=wd)
        cyc = None
        for line in o.splitlines():
            if line.startswith("QUICK cycles="):
                cyc = int(line.split("=")[1])
            elif line.startswith(("QUICK", "SB_ERROR", "RF_BRAM")):
                print(f"  {t} {side}: {line}")
                if not line.startswith("QUICK"):
                    cyc = None
        outl = sorted(open(os.path.join(wd, "dout.txt")).read().split("\n"))
        return cyc, [x for x in outl if x]

    jobs = [(t, s) for t in tests for s in ("new", "ref")]
    with ThreadPoolExecutor(4) as ex:
        res = dict(zip(jobs, ex.map(lambda a: one(*a), jobs)))
    ok = True
    print("config " + (" ".join(f"{k}={v}" for k, v in cfg.items()) or "(reference)") + "  vs  " + " ".join(f"{k}={v}" for k, v in ref.items()))
    for t in tests:
        (cn, on), (cr, orf) = res[(t, "new")], res[(t, "ref")]
        same = (on == orf) and cn is not None and cr is not None
        ok &= same
        ch = f"{100 * (cn - cr) / cr:+.1f}%" if (cn and cr) else "-"
        print(f"{t:6s} cycles {cn} (ref {cr}, {ch})  outputs {len(on)}  {'PASS' if same else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
