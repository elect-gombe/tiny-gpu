#!/usr/bin/env python3
"""run_demo138_cpu.py DEMO OUT: the demo's own C program on the Tang Console 138K's circuit with its CPU (MCU = 1, syn/x138/tb_cpu.v of the tree X138_TREE), simulated.
The SDRAM starts as the demo leaves it before its first frame (the program is built with -DREEL, so it does not upload again), the CPU draws frames 0 and 1, and both
pictures are compared with the model's. FRAMES=n: n frames (the last two are compared)."""
import glob, os, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "../.."))
sys.path[:0] = [os.path.join(HERE, "mcu/demos"), os.path.join(HERE, "mcu"), os.path.join(ROOT, "tools/shc"), os.path.join(ROOT, "sim")]
import demo, gpuasm                                                                                          # noqa: E402

name, out = sys.argv[1], os.path.abspath(sys.argv[2]); os.makedirs(out, exist_ok=True)
assert name in ("knot", "terrain", "waves"), name
TREE = os.path.abspath(os.environ.get("X138_TREE", ROOT)); FRAMES = int(os.environ.get("FRAMES", "1"))
FBW, FBH, PROGRAM_AT, UBIT = 320, 240, 0x7F0000 // 4, 54
FRAME_AT = lambda n: 0x1A0000 if n % 2 == 0 else 0
# the step for the model (the launches and the painting) is run_demo138.py's
model = lambda n: subprocess.run([sys.executable, os.path.join(HERE, "run_demo138.py"), name, str(n), f"{out}/model{n}"], env=dict(os.environ, NOSIM="1"), check=True, capture_output=True)
for n in range(FRAMES + 1):
    model(n)
d = f"{out}/model0"                                                             # its shaders (the same for every frame)
open(f"{out}/knot_ps.h", "w").write(open(f"{d}/knot_ps.h").read()); open(f"{out}/{name}_gpu.h", "w").write(open(f"{d}/{name}_gpu.h").read())
src = demo.program(name)
subprocess.run(["c++", "-std=gnu++20", "-O2", "-DHOST", "-DX138", "-I", out, "-o", f"{out}/{name}_host", src], check=True)
subprocess.run([f"{out}/{name}_host", "0", f"{out}/sdram.bin"], check=True)        # the memory before the first frame
subprocess.run([f"{HERE}/mcu/mk.sh", src, f"{out}/{name}.hex", "-I", out, "-DX138", f"-DUN={(UBIT - 6) // 3}", "-DREEL=1000000"], env=dict(demo.ENV16, MAXB="16384"), check=True)
mem = np.fromfile(f"{out}/sdram.bin", np.uint32); prog = np.fromfile(f"{out}/{name}.hex.bin", np.uint32); mem[PROGRAM_AT: PROGRAM_AT + len(prog)] = prog
with open(f"{out}/frame.hex", "w") as f:
    nz = np.nonzero(mem)[0]
    for c in np.split(nz, np.nonzero(np.diff(nz) > 1)[0] + 1):
        f.write(f"@{c[0]:x}\n" + "".join(f"{int(x):08x}\n" for x in mem[c[0]: c[-1] + 1]))
print(f"program {4 * len(prog)} bytes")
if os.environ.get("NOSIM"):
    sys.exit()
if os.path.exists(f"{out}/mem.hex"):
    os.remove(f"{out}/mem.hex")
env = dict(os.environ, MCU="1", TBF=os.path.join(TREE, "syn/x138/tb_cpu.v"), TEST="6", XP=f"-P tb.LEDS={FRAMES} -P tb.UBIT={UBIT}", X138="1", T="32", FP_LANES="32", WARPS="8", SLW="10", IX="8",
           IW="64", I32="1", BW="8", CRW="2", LEAN="1", SB="2")
with open(f"{out}/sim.log", "w") as log:
    subprocess.run(["sh", "-c", f'{TREE}/syn/x138/sim.sh "{out}" "{out}"'], env=env, stdout=log, stderr=subprocess.STDOUT)
print("".join(l for l in open(f"{out}/sim.log") if l.startswith(("MARK frame", "UART", "TIMEOUT"))), end="")
if not os.path.exists(f"{out}/mem.hex"):
    sys.exit("".join(open(f"{out}/sim.log").readlines()[-15:]))
got = np.zeros(1 << 21, np.uint32); at = 0
for l in open(f"{out}/mem.hex"):
    if l.startswith("@"):
        at = int(l[1:], 16)
    elif l.strip() and not l.startswith("//"):
        got[at] = int(l, 16) if "x" not in l else 0; at += 1
# the run stops as frame FRAMES is done: it and the one before are in the two buffers
for n in (FRAMES - 1, FRAMES):
    fb = got[FRAME_AT(n): FRAME_AT(n) + 256 * FBH].reshape(FBH, 256)[:, : FBW // 2].copy().view("<u2").reshape(FBH, FBW)
    cb = np.load(f"{out}/model{n}/model.npy"); demo.png(fb, f"{out}/gpu{n}.png")
    print(f"frame {n}: {(fb != cb).sum()} of {fb.size} pixels differ from the model")
