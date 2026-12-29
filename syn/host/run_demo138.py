#!/usr/bin/env python3
"""run_demo138.py DEMO FRAME OUT: one frame of a demo (knot, terrain, waves) on the Tang Console 138K's circuit, simulated; the host stands in for the CPU.
The SDRAM as the demo's C code (compiled for the computer, -DX138) and its shaders (shaders/demos, -D X138) see it -> OUT/frame.hex, the draw's registers -> OUT/cmds.txt,
then syn/x138/sim.sh of the circuit's tree (X138_TREE, default this one; branch tang-console-138k). -> OUT/fb.npy, OUT/gpu.png. NOSIM=1: stop before the simulator."""
import os, re, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "../.."))
sys.path[:0] = [os.path.join(HERE, "mcu/demos"), os.path.join(HERE, "mcu"), os.path.join(ROOT, "tools/shc"), os.path.join(ROOT, "sim")]
import demo, gpuasm                                                                                          # noqa: E402

name, frame, out = sys.argv[1], int(sys.argv[2]), os.path.abspath(sys.argv[3]); os.makedirs(out, exist_ok=True)
assert name in ("knot", "terrain", "waves"), name
TREE = os.path.abspath(os.environ.get("X138_TREE", ROOT))
demo_text = lambda p: "".join(l.split(";")[0].rstrip() + "\n" for l in open(p) if l.split(";")[0].strip())
PROG_AT, TEX_AT, LIST, DATA_AT, YTAB, RREC, FBW, FBH = 0x100000, 0x90000, 0x101800, 0x140000, 0x172000, 0x150000, 320, 240
src = os.path.join(ROOT, "shaders/demos", name + ".cpp")

# the shaders for 32 threads a warp and the 138K's records
words = {}
for p in (*demo.SHADERS[name], "knot_ps"):
    f = src if p != "knot_ps" else os.path.join(ROOT, "shaders/demos/knot.cpp")
    subprocess.run([sys.executable, os.path.join(ROOT, "tools/shc/shc.py"), f, "-f", p, "-D", "X138=1", "-D", "TG_LANES=32", "-o", f"{out}/{p}.s"], check=True)
    words[p] = [x for w in gpuasm.words(f"{out}/{p}.s") for x in (w & 0xFFFFFFFF, w >> 32)]
# the demo's C code on the computer: the data, the CPU's records, the launches
open(f"{out}/knot_ps.h", "w").write(gpuasm.header(f"{out}/knot_ps.s", "knot_ps"))
open(f"{out}/{name}_gpu.h", "w").write("".join(gpuasm.header(f"{out}/{p}.s", p) for p in demo.SHADERS[name]))
demo.HOSTFLAGS[:] = ["-DX138"]
d = np.array([int(x, 16) for x in demo.host(name, out, frame)], np.uint32)
npair, nl = int(d[0]), int(d[1]); heads = d[2: 2 + 18 * nl].reshape(nl, 18); w = d[2 + 18 * nl:]
data, tex, clear = w[: 0x34000], w[0x34000: -1], int(w[-1])

mem = {DATA_AT: data, TEX_AT: tex}
mem[PROG_AT] = np.array(words["knot_ps"], np.uint32)
for k, p in enumerate(demo.SHADERS[name]):
    mem[PROG_AT + 0x800 * (k + 1)] = np.array(words[p], np.uint32)
lst = []
for l, (prog, threads, *const) in enumerate(heads):
    lst += [3 if l == nl - 1 else 2, int(threads), DATA_AT, DATA_AT, DATA_AT, DATA_AT, PROG_AT + 0x800 * (int(prog) + 1), 0, *map(int, const)]
mem[LIST] = np.array(lst, np.uint32)
with open(f"{out}/frame.hex", "w") as f:
    for a, v in sorted(mem.items()):
        nz = np.nonzero(v)[0]
        if len(nz):
            f.write("".join(f"@{a + c[0]:x}\n" + "".join(f"{int(x):08x}\n" for x in v[c[0]: c[-1] + 1]) for c in np.split(nz, np.nonzero(np.diff(nz) > 1)[0] + 1)))
open(f"{out}/prog.hex", "w").write("".join(f"{x:08x}\n" for x in words["knot_ps"]))
cmds = ["00 0", "c 200", f"l {LIST:x}", "c 202", f"p {PROG_AT:x}", "00 5", f"1a {TEX_AT:x}", "1b 67", "18 0", "1c 0", f"1d {RREC:x}", "1e c0000", f"1f {YTAB:x}", f"17 {clear:x}",
        "i", "c 0", "01 4", "i", f"01 {npair << 16 | 0x10:x}", "c 100", "01 8", "i", "c 1"]
open(f"{out}/cmds.txt", "w").write("\n".join(cmds) + "\n")
print(f"{name} frame {frame}: {npair} pairs, {nl} launches")

# the model: the launches in sim32.py, then the same painting as for the 20K (demo.model_raster, which reads that layout of a record)
import sim32
far = data.copy(); codes = [sim32.parse(demo_text(f"{out}/{p}.s")) for p in demo.SHADERS[name]]
for prog, threads, *const in heads:
    m = sim32.Machine(codes[prog], np.zeros(32768, np.uint32), fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in const])); m.far = far
    m.run(int(threads), {}, warp=int(threads))
rec = far[RREC - DATA_AT: RREC - DATA_AT + 32 * npair].reshape(npair, 32); lines = far[YTAB - DATA_AT: YTAB - DATA_AT + npair]; on = lines != 0x80007FFF
demo.W, demo.H = FBW, FBH; demo.records = lambda *a: (rec[on].ravel(), tex, clear)
cb = demo.model_raster(name, out, frame)[0]; tie = demo.model_raster(name, out, frame)[1]; demo.png(cb, f"{out}/model.png"); np.save(f"{out}/model.npy", cb)
if os.environ.get("NOSIM"):
    sys.exit()
for x in ("fb.hex", "mem.hex") if not os.environ.get("REUSE") else ():
    if os.path.exists(f"{out}/{x}"):
        os.remove(f"{out}/{x}")
env = dict(os.environ, TEST="5", XP="-P tb.DUMP=1 -P tb.SIMT=600000000", X138="1", T="32", FP_LANES="32", WARPS="8", SLW="10", IX="8", IW="64", I32="1", BW="8", CRW="2", LEAN="1", SB="2")
if not os.environ.get("REUSE"):   # (REUSE=1: only compare the last run's files)
    r = subprocess.run([os.path.join(TREE, "syn/x138/sim.sh"), out, out], env=env, capture_output=True, text=True)
    print("\n".join(l for l in r.stdout.split("\n") if "launch " not in l))
if not os.path.exists(f"{out}/fb.hex"):
    sys.exit("no picture" if os.environ.get("REUSE") else r.stderr[-2000:] or "no picture")
fb = np.array([int(l, 16) if "x" not in l else 0 for l in open(f"{out}/fb.hex").read().split()]).reshape(FBH, FBW).astype(np.uint16)
got = np.zeros(len(far), np.uint32); at = 0
for l in open(f"{out}/mem.hex"):
    if l.startswith("@"):
        at = int(l[1:], 16)
    elif l.strip() and not l.startswith("//"):
        if 0 <= at - DATA_AT < len(got):
            got[at - DATA_AT] = int(l, 16) if "x" not in l else 0
        at += 1
g = got[RREC - DATA_AT: RREC - DATA_AT + 32 * npair].reshape(npair, 32); used = [*range(9), 12, 13, 14, 15, 16, *range(17, 26)]
print(f"y table: {(got[YTAB - DATA_AT: YTAB - DATA_AT + npair] != lines).sum()} of {npair} words differ; records: {(g[on][:, used] != rec[on][:, used]).sum()} words differ in {on.sum()} pairs")
print(f"picture: {((fb != cb) & ~tie).sum()} of {fb.size} pixels differ from the model ({tie.sum()} where two triangles are equally deep)")
np.save(f"{out}/fb.npy", fb); demo.png(fb, f"{out}/gpu.png")
print(f"pixels drawn: {(fb != clear).sum()} of {fb.size}, {len(np.unique(fb))} colours")
