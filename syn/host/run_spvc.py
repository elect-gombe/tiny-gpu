#!/usr/bin/env python3
"""SPIR-V vertex and compute shaders (tools/spv of the vulkan-shader branch, --target 138k) on the whole 20K system with I32 = 1: each run is a launch of its own
(program, constants and memory in SDRAM, the threads' addresses through dmem_sd's cache), and every word of its memory is compared with sim32.py.
Memory of a run, as the shader sees it: byte 0 on: region 0's lower half; REGION on: region 1; bytes 0x800000 on (sim32: far): SDRAM itself.
Usage: python3 syn/host/run_spvc.py [SEED=1] [RUNS=30 at most: 31 fit] [OUT=dir] [WHAT=whole,ops,randoms]"""
import os, random, subprocess, sys
for k, v in dict(SUBMIT="0", HASCMP="0", WARPS="4", FP_LANES="4", FP_FPIPE="3", LFP="10", FMA="1", FPRF="1", SB="2", FP16="0", FP_IREG="0", PAIRS="1", LIT="1", SHADER="gtoon", ATTR="0", I32="1", RF2X="2", T="4").items():
    os.environ.setdefault(k, v)
HERE = os.path.dirname(os.path.abspath(__file__)); SPV = os.path.abspath(os.environ.get("SPV", os.path.join(HERE, "../../tools/spv"))); os.environ.setdefault("T138", os.path.join(HERE, "../..")); sys.path.insert(0, SPV)
import numpy as np
import circuit, sim32
from run_spv import dump
import sched32
annotate = circuit.sbann.annotate; circuit.sbann.annotate = lambda w, fr: annotate(sched32.schedule(w), fr)
U = np.uint32; FW = 0x2000; SLOT = 0x10000; MOST = 30; RUNS = []; NOTE = set()      # a run's SDRAM words: +0 region 0 (0x4000), +0x4000 the launch, +0x4800 the program (aligned below), +0x6000 far, +0x8000 region 1

place = lambda r: SLOT * (r + 1 + (r >= 10))                # (0bf000: the test bench's own first program)


def both(sh, ws, mem, const, n, sr, tri=()):
    """in place of circuit.both: works out what the memory must be, and keeps the run for later"""
    if len(RUNS) >= min(MOST, int(os.environ.get("RUNS", "30"))) or mem[16384: 32768].any() or mem[131072 + FW:].any():
        NOTE.add("a run whose memory has no place here" if len(RUNS) < MOST else "more runs"); return None
    m = sim32.Machine(sh.text, mem, const, tri, frame=sh.info["frame"], fp18=True, k138=sh.info); m.far = mem[131072:]; m.launch(n, sr); mem[32768: 65536] = m.r1; first = mem.copy()
    circuit.REAL(m, n, sr, warp=circuit.T); mem[32768: 65536] = m.r1; own = 32768 + m.own if sh.info["frame"] else 65536
    RUNS.append((NAME[0], ws, first, mem.copy(), [int(x) for x in m.uni], n, own)); return None


NAME = [""]


def main():
    seed = int(os.environ.get("SEED", "1")); out = os.path.abspath(os.environ.get("OUT", os.path.join(HERE, "../build/spvc"))); os.makedirs(out, exist_ok=True); circuit.both = both; what = os.environ.get("WHAT", "whole,ops,randoms").split(","); rnd = random.Random(seed)
    jobs = [k for k in ("skin", "triangle", "blur", "collatz", "layout") for _ in range(2)] * ("whole" in what) + rnd.sample(range(len(circuit.test_ops.OPS)), 60) * ("ops" in what) + ["randoms"] * 20 * ("randoms" in what)
    for j, k in enumerate(jobs):
        NAME[0] = k if isinstance(k, str) else circuit.test_ops.OPS[k][0]
        base = place(len(RUNS)); sim32.FAR = 0x200000 + base + 0x6000; circuit.FAR = 4 * sim32.FAR      # (where this run's far memory will be)
        for name, w, count in circuit.one((k, seed * 100 + j)):
            if w:
                NOTE.add(f"{name}: {w}")
    mem = {}
    with open(f"{out}/frame.hex", "w") as f:
        for r, (name, ws, a, _, uni, n, _) in enumerate(RUNS):
            b = place(r); assert len(ws) <= 512
            put = lambda at, w: f.write(f"@{at:x}\n" + "".join(f"{int(x):08x}\n" for x in w))
            put(b, a[:0x4000]); put(b + 0x4000, [0, n, b, b + 0x8000, b + 0x8000, b + 0x8000, b + 0x4800 & ~1023 or 0, 0, *uni]); put(b + 0x6000, a[131072: 131072 + FW]); put(b + 0x8000, a[32768: 65536])
            put(b + 0x4800, [x for w in ws for x in (w & 0xFFFFFFFF, w >> 32)])
    open(f"{out}/prog.hex", "w").write("f0000000\n00000000\n" * 4); open(f"{out}/cmds.txt", "w").write("\n".join(f"g {place(r) + 0x4000:x}" for r in range(len(RUNS))) + "\n")
    print(f"{len(RUNS)} launches; " + "; ".join(sorted(NOTE)))
    for x in ("mem.hex", "fb.hex"):
        if os.path.exists(f"{out}/{x}"):
            os.remove(f"{out}/{x}")
    r = subprocess.run([os.path.join(HERE, "sim.sh"), out, out], env=dict(os.environ, TEST="5", XP="-P tb.DUMP=1 " + os.environ.get("XPX", "-P tb.SIMT=60000000")), capture_output=True, text=True); o = r.stdout
    cyc = [int(l.split("cycles=")[1]) for l in o.split("\n") if l.startswith("MARK launch")]
    if not os.path.exists(f"{out}/mem.hex"):
        print(o[-1500:], r.stderr[-1500:]); return 1
    got = dump(f"{out}/mem.hex")
    bad = 0
    for r, (name, ws, a, want, _, n, own) in enumerate(RUNS):
        b = place(r); g = np.zeros(262144, U); g[:16384] = got[b: b + 16384]; g[32768: 65536] = got[b + 0x8000: b + 0x10000]; g[131072: 131072 + FW] = got[b + 0x6000: b + 0x6000 + FW]; g[own: 65536] = want[own: 65536]
        d = np.nonzero(g != want)[0]; bad += len(d) > 0; print(f"{'ok ' if not len(d) else 'BAD'} {name:12} {len(ws):4} instructions {n:4} threads {cyc[r] if r < len(cyc) else -1:7} cycles, {np.count_nonzero(a != want)} words written" + "".join(f"\n    word {x:x}: {g[x]:08x}, model {want[x]:08x}, before {a[x]:08x}" for x in d[:3]))
    print(f"SPVC runs={len(RUNS)} mismatches={bad}"); return int(bad > 0 or len(cyc) != len(RUNS))


if __name__ == "__main__":
    sys.exit(main())
