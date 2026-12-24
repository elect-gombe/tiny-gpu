"""Three small programs that went wrong in the core or its data memory (GitHub issues 11 to 13), on the host system: python3 sim/hangs/run_hangs.py
  fp8    8 products of a warp in flight at once: the count of FP instructions had 3 bits and came back to 0, so the next one read an old register
  one    a launch of 1 thread: its first load was never chosen
  ahead  a warp far ahead of the others in the shared memory: a load of a slot 128 ahead stopped everything"""
import os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
H = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(H, "..", "..")
sys.path.insert(0, os.path.join(H, ".."))
import asm, sbann
OUT = os.environ.get("OUT", os.path.join(ROOT, "syn", "build", "hangs"))
HOST = dict(SUBMIT="0", HASCMP="0", WARPS="4", FP_LANES="4", FP_FPIPE="3", FMA="1", FPRF="1", SB="2", FP16="0", FP_IREG="0", PAIRS="1", SHADER="gtoon", TEST="2", ATTR="0")


def one(t):
    n, thr, words = t; d = os.path.abspath(os.path.join(OUT, n)); os.makedirs(d, exist_ok=True)
    w = sbann.annotate(asm.assemble(open(os.path.join(H, n + ".s")).read()), True) + [0] * 8
    open(os.path.join(d, "prog.hex"), "w").write("".join(f"{x:08x}\n" for x in w))
    for f in ("din.hex", "din1.hex"):
        open(os.path.join(d, f), "w").write("00000000\n" * 600)
    if os.path.exists(os.path.join(d, "dout.hex")):
        os.remove(os.path.join(d, "dout.hex"))
    e = dict(os.environ, **HOST, XP=f"-P tb.KTHR={thr} -P tb.KOUT=0 -P tb.KOUTN={max(words, 4)} -P tb.SIMT=3000000")
    o = subprocess.run(["sh", os.path.join(ROOT, "syn", "host", "sim.sh"), d, d], env=e, cwd=ROOT, capture_output=True, text=True).stdout
    f = os.path.join(d, "dout.hex"); g = open(f).read().split() if os.path.exists(f) else []
    bad = not g or "ERROR" in o or "TIMEOUT" in o or "rror" in o
    if n == "fp8":                                # 32 numbers, the lower half first: 12.0
        bad = bad or g[:words] != ["0000", "4140"] * (words // 2)
    return n, not bad, o if bad else ""


with ThreadPoolExecutor(3) as ex:
    r = list(ex.map(one, (("fp8", 4, 64), ("one", 1, 0), ("ahead", 16, 0))))
for n, ok, o in r:
    print(f"{n:6s} {'PASS' if ok else 'FAIL'}\n{o}".rstrip())
sys.exit(not all(x[1] for x in r))
