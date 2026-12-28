#!/usr/bin/env python3
"""gpuasm.py FILE.s NAME [OUT.h]: a GPU program for the 20K build with I32 (docs/gpu-guide.md) -> a C array NAME[] of its words, two a instruction, the low one first.
The words are tools/spv/k138.py's, the wait fields sim/sbann.py's (the build has SB=2: without them it would wait for everything, which is right but slow)."""
import os, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../.."))
sys.path[:0] = [os.path.join(ROOT, p) for p in ("tools/spv", "sim")]


def words(path, order=False):
    """order: the instructions of a block are put in a better order first (sim/sched32.py)"""
    import k138, sbann, sched32
    l = k138.words("\n".join(x.split(";")[0].rstrip() for x in open(path)))
    bad = [s for s, w in l if w is None and not s.endswith(":")]; assert not bad, f"no word for: {bad}"
    w = [w for s, w in l if not s.endswith(":")]; return sbann.annotate(sched32.schedule(w) if order else w, True)


def header(path, name, order=False):
    w = words(path, order); assert len(w) <= 1024
    return "static const u32 %s[] = {%s};\n" % (name, ", ".join(f"0x{x & 0xFFFFFFFF:08x}, 0x{x >> 32:08x}" for x in w))


if __name__ == "__main__":
    h = header(sys.argv[1], sys.argv[2])
    open(sys.argv[3], "w").write(h) if len(sys.argv) > 3 else sys.stdout.write(h)
